"""FastAPI endpoints for advanced AI concepts: feedback loop, calibration, anomalies, diff, multi-agent, cache."""

from __future__ import annotations

import time
from functools import lru_cache
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.ai.anomaly import AnomalyReport, detect_deal_anomalies
from app.ai.calibration import CalibrationSummary, calibrate_deal
from app.ai.context_cache import ContextCacheStats, get_context_cache_manager
from app.ai.feedback import FeedbackExample, FeedbackStats, get_feedback_store
from app.ai.semantic_diff import SemanticDiffReport, compute_semantic_diff
from app.config import get_settings
from app.graph.copilot_agent import (
    CopilotAgentRequest,
    CopilotAgentResponse,
    run_copilot_agent,
    run_copilot_agent_stream,
)
from app.graph.multi_agent import MultiAgentReport, run_multi_agent_review
from app.guardrails import (
    ALLOWED_OVERRIDE_FIELDS,
    enforce_rate_limit,
    redact_pii,
    sanitize_actor,
    sanitize_deal_id,
    sanitize_untrusted_text,
)
from app.schemas.contract import DocumentType

router = APIRouter(prefix="/api/v1/ai", tags=["ai-intelligence"])


class DealInsightsResponse(BaseModel):
    """Unified single-roundtrip payload for AI Copilot panel."""

    deal_id: str
    calibration: CalibrationSummary
    anomalies: AnomalyReport
    diff: SemanticDiffReport
    feedback: FeedbackStats
    latency_ms: float


class ManualFeedbackRequest(BaseModel):
    deal_id: str = Field(..., min_length=1, max_length=64)
    field_name: str = Field(..., min_length=1, max_length=64)
    model_value: Any = None
    corrected_value: Any
    doc_type: DocumentType = DocumentType.UNKNOWN
    quote_snippet: Optional[str] = Field(default=None, max_length=500)
    model_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    actor: str = Field(default="finance-reviewer", max_length=120)


@lru_cache(maxsize=8)
def _cached_sample_validated_raw(deal_id: str):
    from app.api.deals import _build_grounded_sample_docs
    from app.validators.engine import validate_and_reconcile_deal

    docs = _build_grounded_sample_docs(deal_id)
    val = validate_and_reconcile_deal(deal_id=deal_id, documents=docs)
    return tuple(docs), val


def _cached_sample_validated(deal_id: str):
    """Return defensive deep copies so routes can never mutate cached sample state."""
    docs, val = _cached_sample_validated_raw(deal_id)
    return [d.model_copy(deep=True) for d in docs], val.model_copy(deep=True)


def _resolve_deal_docs(deal_id: str):
    """Fetch extracted documents from active deal store or cached grounded sample docs."""
    from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG

    entry = _DEAL_STORE.get(deal_id)
    if entry is not None:
        return entry["documents"], entry["validation"]
    if any(m.deal_id == deal_id for m in _SAMPLE_CATALOG):
        return _cached_sample_validated(deal_id)
    raise HTTPException(status_code=404, detail=f"Deal '{deal_id}' not found.")


def _build_baseline_deals(exclude_deal_id: str):
    from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG

    baseline = []
    seen: set[str] = set()
    for meta in _SAMPLE_CATALOG:
        if meta.deal_id == exclude_deal_id:
            continue
        b_docs, b_val = _cached_sample_validated(meta.deal_id)
        baseline.append((meta.deal_id, b_val, b_docs))
        seen.add(meta.deal_id)
    for other_id, entry in _DEAL_STORE.items():
        if other_id != exclude_deal_id and other_id not in seen:
            baseline.append((other_id, entry["validation"], entry["documents"]))
    return baseline


def _find_uploaded_pdf_lookup(deal_id: str):
    from app.api.analyze import _CACHE_LOCK, _THREAD_TO_DEAL_ID, _UPLOADED_PDF_CACHE

    with _CACHE_LOCK:
        for tid, mapped_deal_id in _THREAD_TO_DEAL_ID.items():
            if mapped_deal_id == deal_id:
                entry = _UPLOADED_PDF_CACHE.get(tid)
                if entry is not None:
                    return entry[1]
    return None


@router.get("/feedback", response_model=FeedbackStats)
def get_feedback_stats() -> FeedbackStats:
    """Return active-learning feedback flywheel stats and recent human corrections."""
    return get_feedback_store().get_stats()


@router.post("/feedback", response_model=FeedbackExample)
def submit_feedback(request: Request, payload: ManualFeedbackRequest) -> FeedbackExample:
    """Record a verified human correction for dynamic few-shot prompting."""
    settings = get_settings()
    enforce_rate_limit(request, "ai_feedback", max_requests=settings.ai_rate_limit_per_min)
    clean_deal_id = sanitize_deal_id(payload.deal_id)
    if payload.field_name not in ALLOWED_OVERRIDE_FIELDS:
        raise HTTPException(status_code=422, detail=f"Unsupported feedback field: {payload.field_name}")
    safe_quote = sanitize_untrusted_text(payload.quote_snippet or "", max_chars=500).strip() or None
    if safe_quote and settings.enable_pii_redaction:
        safe_quote, _ = redact_pii(safe_quote, include_contact=True)
    return get_feedback_store().record_override(
        deal_id=clean_deal_id,
        field_name=payload.field_name,
        model_value=payload.model_value,
        corrected_value=payload.corrected_value,
        doc_type=payload.doc_type,
        quote_snippet=safe_quote,
        model_confidence=payload.model_confidence,
        actor=sanitize_actor(payload.actor),
        sync_remote=True,
    )


@router.get("/insights/{deal_id}", response_model=DealInsightsResponse)
def get_unified_insights(deal_id: str) -> DealInsightsResponse:
    """Single-roundtrip endpoint bundling calibration, anomalies, semantic diff, and feedback."""
    t0 = time.perf_counter()
    docs, validation = _resolve_deal_docs(deal_id)
    cal = calibrate_deal(deal_id=deal_id, documents=docs)
    anom = detect_deal_anomalies(
        deal_id=deal_id,
        target_validation=validation,
        target_docs=docs,
        baseline_deals=_build_baseline_deals(deal_id),
    )
    diff = compute_semantic_diff(
        deal_id=deal_id,
        documents=docs,
        raw_pdf_lookup=_find_uploaded_pdf_lookup(deal_id),
        use_live_embeddings=False,
    )
    fb = get_feedback_store().get_stats()
    return DealInsightsResponse(
        deal_id=deal_id,
        calibration=cal,
        anomalies=anom,
        diff=diff,
        feedback=fb,
        latency_ms=round((time.perf_counter() - t0) * 1000, 2),
    )


@router.get("/calibration/{deal_id}", response_model=CalibrationSummary)
def get_calibration(deal_id: str, temperature: Optional[float] = None) -> CalibrationSummary:
    """Return NLL-fitted or default temperature-scaled confidence calibration, Brier, ECE & bands."""
    docs, _ = _resolve_deal_docs(deal_id)
    return calibrate_deal(
        deal_id=deal_id,
        documents=docs,
        temperature=temperature,
    )


@router.get("/anomalies/{deal_id}", response_model=AnomalyReport)
def get_anomalies(deal_id: str) -> AnomalyReport:
    """Run Modified Z-Score (MAD) + policy outlier detection against cached portfolio baseline."""
    docs, validation = _resolve_deal_docs(deal_id)
    return detect_deal_anomalies(
        deal_id=deal_id,
        target_validation=validation,
        target_docs=docs,
        baseline_deals=_build_baseline_deals(deal_id),
    )


@router.get("/diff/{deal_id}", response_model=SemanticDiffReport)
def get_semantic_diff(deal_id: str) -> SemanticDiffReport:
    """Run semantic clause-by-clause diffing and legal billing-trap risk scanning."""
    docs, _ = _resolve_deal_docs(deal_id)
    return compute_semantic_diff(
        deal_id=deal_id,
        documents=docs,
        raw_pdf_lookup=_find_uploaded_pdf_lookup(deal_id),
        use_live_embeddings=False,
    )


@router.post("/multi-agent/{deal_id}", response_model=MultiAgentReport)
def run_multi_agent(request: Request, deal_id: str) -> MultiAgentReport:
    """Execute the parallel fan-out/fan-in 4-agent LangGraph audit pipeline."""
    enforce_rate_limit(request, "multi_agent", max_requests=get_settings().ai_rate_limit_per_min)
    docs, validation = _resolve_deal_docs(deal_id)
    return run_multi_agent_review(
        deal_id=deal_id,
        documents=docs,
        validation=validation,
        raw_pdf_lookup=_find_uploaded_pdf_lookup(deal_id),
    )


@router.get("/cache-stats", response_model=ContextCacheStats)
def get_cache_stats() -> ContextCacheStats:
    """Return Gemini Context Caching telemetry."""
    return get_context_cache_manager().get_stats()


@router.post("/agent", response_model=CopilotAgentResponse)
def run_agent_copilot(request: Request, payload: CopilotAgentRequest) -> CopilotAgentResponse:
    """Run the bounded tool-calling Finance Copilot Agent across 13 read-only MCP tools."""
    enforce_rate_limit(request, "ai_agent", max_requests=get_settings().rag_rate_limit_per_min)
    return run_copilot_agent(
        question=payload.question,
        deal_id=payload.deal_id,
        max_steps=payload.max_steps,
        use_llm=payload.use_llm,
    )


@router.post("/agent/stream")
def stream_agent_copilot(request: Request, payload: CopilotAgentRequest) -> StreamingResponse:
    """Stream live tool execution trace steps (SSE) followed by the final structured report."""
    enforce_rate_limit(request, "ai_agent", max_requests=get_settings().rag_rate_limit_per_min)
    return StreamingResponse(
        run_copilot_agent_stream(
            question=payload.question,
            deal_id=payload.deal_id,
            max_steps=payload.max_steps,
            use_llm=payload.use_llm,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/traces")
def get_ai_traces(limit: int = 40) -> dict[str, Any]:
    """Return persisted local SQLite AI call observability (latency, fallback rate, est. tokens)."""
    from app.storage.local_store import get_local_store

    return get_local_store().get_ai_traces(limit=max(1, min(200, limit)))
