"""FastAPI endpoints for advanced AI concepts: feedback loop, calibration, anomalies, diff, multi-agent, cache."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ai.anomaly import AnomalyReport, detect_deal_anomalies
from app.ai.calibration import CalibrationSummary, calibrate_deal
from app.ai.context_cache import ContextCacheStats, get_context_cache_manager
from app.ai.feedback import FeedbackExample, FeedbackStats, get_feedback_store
from app.ai.semantic_diff import SemanticDiffReport, compute_semantic_diff
from app.graph.multi_agent import MultiAgentReport, run_multi_agent_review
from app.schemas.contract import DocumentType

router = APIRouter(prefix="/api/v1/ai", tags=["ai-intelligence"])


class ManualFeedbackRequest(BaseModel):
    deal_id: str = Field(..., min_length=1)
    field_name: str = Field(..., min_length=1)
    model_value: Any = None
    corrected_value: Any
    doc_type: DocumentType = DocumentType.UNKNOWN
    quote_snippet: Optional[str] = None
    model_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    actor: str = "finance-reviewer"


def _resolve_deal_docs(deal_id: str):
    """Fetch extracted documents from active deal store or build grounded sample docs."""
    from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG, _build_grounded_sample_docs

    entry = _DEAL_STORE.get(deal_id)
    if entry is not None:
        return entry["documents"], entry["validation"]
    if any(m.deal_id == deal_id for m in _SAMPLE_CATALOG):
        docs = _build_grounded_sample_docs(deal_id)
        from app.validators.engine import validate_and_reconcile_deal

        return docs, validate_and_reconcile_deal(deal_id=deal_id, documents=docs)
    raise HTTPException(status_code=404, detail=f"Deal '{deal_id}' not found.")


@router.get("/feedback", response_model=FeedbackStats)
async def get_feedback_stats() -> FeedbackStats:
    """Return active-learning feedback flywheel stats and recent human corrections."""
    return get_feedback_store().get_stats()


@router.post("/feedback", response_model=FeedbackExample)
async def submit_feedback(payload: ManualFeedbackRequest) -> FeedbackExample:
    """Record a verified human correction for dynamic few-shot prompting."""
    return get_feedback_store().record_override(
        deal_id=payload.deal_id,
        field_name=payload.field_name,
        model_value=payload.model_value,
        corrected_value=payload.corrected_value,
        doc_type=payload.doc_type,
        quote_snippet=payload.quote_snippet,
        model_confidence=payload.model_confidence,
        actor=payload.actor,
        sync_remote=True,
    )


@router.get("/calibration/{deal_id}", response_model=CalibrationSummary)
async def get_calibration(deal_id: str, temperature: float = 1.35) -> CalibrationSummary:
    """Return temperature-scaled confidence calibration, Brier score, ECE, and routing bands."""
    docs, _ = _resolve_deal_docs(deal_id)
    return calibrate_deal(
        deal_id=deal_id,
        documents=docs,
        temperature=temperature,
    )


@router.get("/anomalies/{deal_id}", response_model=AnomalyReport)
async def get_anomalies(deal_id: str) -> AnomalyReport:
    """Run Modified Z-Score (MAD) + policy outlier detection against portfolio baseline."""
    from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG, _build_grounded_sample_docs
    from app.validators.engine import validate_and_reconcile_deal

    docs, validation = _resolve_deal_docs(deal_id)
    baseline = []
    seen: set[str] = set()
    for meta in _SAMPLE_CATALOG:
        if meta.deal_id == deal_id:
            continue
        b_docs = _build_grounded_sample_docs(meta.deal_id)
        b_val = validate_and_reconcile_deal(meta.deal_id, b_docs)
        baseline.append((meta.deal_id, b_val, b_docs))
        seen.add(meta.deal_id)
    for other_id, entry in _DEAL_STORE.items():
        if other_id != deal_id and other_id not in seen:
            baseline.append((other_id, entry["validation"], entry["documents"]))
    return detect_deal_anomalies(
        deal_id=deal_id,
        target_validation=validation,
        target_docs=docs,
        baseline_deals=baseline,
    )


@router.get("/diff/{deal_id}", response_model=SemanticDiffReport)
async def get_semantic_diff(deal_id: str) -> SemanticDiffReport:
    """Run semantic clause-by-clause diffing and legal billing-trap risk scanning."""
    from app.api.analyze import _UPLOADED_PDF_CACHE

    docs, _ = _resolve_deal_docs(deal_id)
    raw_lookup = None
    for tid, (_, file_map) in _UPLOADED_PDF_CACHE.items():
        if tid.startswith(deal_id):
            raw_lookup = file_map
            break
    return compute_semantic_diff(
        deal_id=deal_id,
        documents=docs,
        raw_pdf_lookup=raw_lookup,
        use_live_embeddings=False,
    )


@router.post("/multi-agent/{deal_id}", response_model=MultiAgentReport)
async def run_multi_agent(deal_id: str) -> MultiAgentReport:
    """Execute the 4-agent LangGraph audit pipeline (Classifier -> Pricing -> Risk -> Critic)."""
    from app.api.analyze import _UPLOADED_PDF_CACHE

    docs, validation = _resolve_deal_docs(deal_id)
    raw_lookup = None
    for tid, (_, file_map) in _UPLOADED_PDF_CACHE.items():
        if tid.startswith(deal_id):
            raw_lookup = file_map
            break
    return run_multi_agent_review(
        deal_id=deal_id,
        documents=docs,
        validation=validation,
        raw_pdf_lookup=raw_lookup,
    )


@router.get("/cache-stats", response_model=ContextCacheStats)
async def get_cache_stats() -> ContextCacheStats:
    """Return Gemini Context Caching telemetry."""
    return get_context_cache_manager().get_stats()
