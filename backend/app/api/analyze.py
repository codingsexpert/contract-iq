"""Phase 2/4 analysis, uploaded PDF page rendering, & HITL approval endpoints."""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections import OrderedDict
from typing import Any, Optional

import pymupdf
from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.ai.feedback import get_feedback_store
from app.config import get_settings
from app.db.repository import (
    persist_audit_log_async,
    persist_billing_config_async,
    persist_deal_snapshot_async,
)
from app.graph.workflow import build_contract_workflow
from app.guardrails import enforce_page_limit, enforce_rate_limit, validate_pdf_upload
from app.parser.pdf_parser import render_page_to_png_bytes
from app.rag.store import get_clause_store
from app.schemas.validation import DealAnalysisResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["analysis"])

# Shared in-memory graph + bounded PDF/deal caches (prevents unbounded RAM growth on Cloud Run).
_workflow = build_contract_workflow()
_MAX_CACHED_THREADS = 25
_CACHE_TTL_SECONDS = 3600
_UPLOADED_PDF_CACHE: OrderedDict[str, tuple[float, dict[str, bytes]]] = OrderedDict()
_THREAD_TO_DEAL_ID: dict[str, str] = {}
_THREAD_DECISIONS: dict[str, tuple[str, dict[str, Any], DealAnalysisResponse]] = {}


def _evict_thread(thread_id: str) -> None:
    _UPLOADED_PDF_CACHE.pop(thread_id, None)
    _THREAD_DECISIONS.pop(thread_id, None)
    deal_id = _THREAD_TO_DEAL_ID.pop(thread_id, None)
    if deal_id:
        from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG

        if all(m.deal_id != deal_id for m in _SAMPLE_CATALOG):
            _DEAL_STORE.pop(deal_id, None)


def _prune_pdf_cache() -> None:
    now = time.monotonic()
    expired = [k for k, (ts, _) in _UPLOADED_PDF_CACHE.items() if (now - ts) > _CACHE_TTL_SECONDS]
    for k in expired:
        _evict_thread(k)
    while len(_UPLOADED_PDF_CACHE) > _MAX_CACHED_THREADS:
        oldest_key = next(iter(_UPLOADED_PDF_CACHE))
        _evict_thread(oldest_key)


def _store_pdf_cache(thread_id: str, files: dict[str, bytes], deal_id: Optional[str] = None) -> None:
    _UPLOADED_PDF_CACHE[thread_id] = (time.monotonic(), files)
    _UPLOADED_PDF_CACHE.move_to_end(thread_id)
    if deal_id:
        _THREAD_TO_DEAL_ID[thread_id] = deal_id
    _prune_pdf_cache()


class ApprovalRequest(BaseModel):
    action: str = Field(default="APPROVE", pattern="^(APPROVE|REJECT)$")
    approved_by: str = "finance-reviewer"
    overrides: Optional[dict[str, Any]] = None


@router.post("/analyze", response_model=DealAnalysisResponse)
async def analyze_deal(
    request: Request,
    deal_id: str = Form(default=""),
    files: list[UploadFile] = File(...),
) -> DealAnalysisResponse:
    """Upload one or more contract PDFs, run extraction + validation, pause at HITL."""
    settings = get_settings()
    enforce_rate_limit(request, "analyze", max_requests=settings.analyze_rate_limit_per_min)

    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one PDF file.")

    raw_files: list[tuple[str, bytes]] = []
    cache_entry: dict[str, bytes] = {}
    for upload in files:
        filename = upload.filename or "contract.pdf"
        data = await upload.read()
        validate_pdf_upload(data, filename, max_mb=settings.max_pdf_size_mb)
        try:
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                page_count = pdf.page_count
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Corrupt PDF '{filename}': {exc}") from exc
        enforce_page_limit(page_count, filename, max_pages=settings.max_pdf_pages)
        raw_files.append((filename, data))
        cache_entry[filename] = data

    resolved_deal_id = deal_id.strip() or f"deal-{uuid.uuid4().hex[:8]}"
    thread_id = f"{resolved_deal_id}-{uuid.uuid4().hex[:6]}"
    _store_pdf_cache(thread_id, cache_entry, deal_id=resolved_deal_id)
    config = {"configurable": {"thread_id": thread_id}}

    try:
        result = _workflow.invoke(
            {"deal_id": resolved_deal_id, "raw_files": raw_files},
            config=config,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Analysis pipeline failed: {exc}") from exc

    persist_audit_log_async(
        deal_id=resolved_deal_id,
        action="ANALYZE",
        actor="contractiq-engine",
        note=f"Analyzed {len(raw_files)} uploaded PDF(s).",
    )
    persist_deal_snapshot_async(
        deal_id=resolved_deal_id,
        documents=result.get("extracted_docs", []),
        risk_score=result["validation"].risk_score,
        status="NEEDS_REVIEW",
    )
    from app.api.deals import _DEAL_STORE

    _DEAL_STORE[resolved_deal_id] = {
        "deal_id": resolved_deal_id,
        "documents": result.get("extracted_docs", []),
        "validation": result["validation"],
        "status": "NEEDS_REVIEW",
        "billing_config": result.get("billing_config"),
    }
    if result.get("parsed_docs"):
        parsed_docs_snapshot = result["parsed_docs"]
        extracted_docs_snapshot = result.get("extracted_docs")

        def _bg_index() -> None:
            try:
                get_clause_store().index_parsed_documents(
                    deal_id=resolved_deal_id,
                    parsed_docs=parsed_docs_snapshot,
                    extracted_docs=extracted_docs_snapshot,
                    sync_remote=True,
                )
            except Exception as exc:
                logger.warning("Background RAG indexing failed for %s: %s", resolved_deal_id, exc)

        threading.Thread(target=_bg_index, daemon=True, name="rag-index").start()

    return DealAnalysisResponse(
        thread_id=thread_id,
        deal_id=resolved_deal_id,
        status="NEEDS_REVIEW",
        retry_count=result.get("retry_count", 0),
        models_used=result.get("models_used", []),
        documents=result.get("extracted_docs", []),
        validation=result["validation"],
        billing_config=result.get("billing_config"),
    )


def _sse_frame(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, default=str)}\n\n"


@router.post("/analyze/stream")
async def analyze_deal_stream(
    request: Request,
    deal_id: str = Form(default=""),
    files: list[UploadFile] = File(...),
) -> StreamingResponse:
    """Stream real-time Server-Sent Events (SSE) progress during contract PDF analysis."""
    settings = get_settings()
    enforce_rate_limit(request, "analyze", max_requests=settings.analyze_rate_limit_per_min)

    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one PDF file.")

    raw_files: list[tuple[str, bytes]] = []
    cache_entry: dict[str, bytes] = {}
    for upload in files:
        filename = upload.filename or "contract.pdf"
        data = await upload.read()
        validate_pdf_upload(data, filename, max_mb=settings.max_pdf_size_mb)
        try:
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                page_count = pdf.page_count
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Corrupt PDF '{filename}': {exc}") from exc
        enforce_page_limit(page_count, filename, max_pages=settings.max_pdf_pages)
        raw_files.append((filename, data))
        cache_entry[filename] = data

    resolved_deal_id = deal_id.strip() or f"deal-{uuid.uuid4().hex[:8]}"
    thread_id = f"{resolved_deal_id}-{uuid.uuid4().hex[:6]}"
    _store_pdf_cache(thread_id, cache_entry, deal_id=resolved_deal_id)
    config = {"configurable": {"thread_id": thread_id}}

    def _event_gen():
        t0 = time.perf_counter()
        yield _sse_frame(
            {
                "stage": "parsing",
                "label": f"Parsing {len(raw_files)} PDF(s) & running Gemini extraction...",
                "pct": 28,
            }
        )
        try:
            final_state: dict[str, Any] = {}
            stage_map = {
                "parse_docs": ("extracting", "Parsed PDFs — extracting billing terms with Gemini...", 52),
                "extract_terms": ("validating_math", "Running deterministic math, date & conflict checks...", 78),
                "re_extract_pro": ("retrying", "Re-extracting with Pro model to resolve math discrepancy...", 84),
                "validate_deterministic": ("grounding", "Finalizing clause evidence & HITL review state...", 90),
            }
            for event in _workflow.stream(
                {"deal_id": resolved_deal_id, "raw_files": raw_files},
                config=config,
                stream_mode="updates",
            ):
                if not isinstance(event, dict):
                    continue
                for node_name, update in event.items():
                    if isinstance(update, dict):
                        final_state.update(update)
                    if node_name in stage_map:
                        stg, lbl, pct = stage_map[node_name]
                        yield _sse_frame(
                            {
                                "stage": stg,
                                "label": lbl,
                                "pct": pct,
                                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                            }
                        )

            extracted_docs = final_state.get("extracted_docs", [])
            validation = final_state["validation"]

            persist_audit_log_async(
                deal_id=resolved_deal_id,
                action="ANALYZE",
                actor="contractiq-engine",
                note=f"Analyzed {len(raw_files)} uploaded PDF(s) via SSE pipeline.",
            )
            persist_deal_snapshot_async(
                deal_id=resolved_deal_id,
                documents=extracted_docs,
                risk_score=validation.risk_score,
                status="NEEDS_REVIEW",
            )
            from app.api.deals import _DEAL_STORE

            _DEAL_STORE[resolved_deal_id] = {
                "deal_id": resolved_deal_id,
                "documents": extracted_docs,
                "validation": validation,
                "status": "NEEDS_REVIEW",
                "billing_config": final_state.get("billing_config"),
            }
            if final_state.get("parsed_docs"):
                pdocs = final_state["parsed_docs"]

                def _bg_idx() -> None:
                    try:
                        get_clause_store().index_parsed_documents(
                            deal_id=resolved_deal_id,
                            parsed_docs=pdocs,
                            extracted_docs=extracted_docs,
                            sync_remote=True,
                        )
                    except Exception as exc:
                        logger.warning("Background SSE RAG indexing failed for %s: %s", resolved_deal_id, exc)

                threading.Thread(target=_bg_idx, daemon=True, name="rag-index-sse").start()

            response_obj = DealAnalysisResponse(
                thread_id=thread_id,
                deal_id=resolved_deal_id,
                status="NEEDS_REVIEW",
                retry_count=final_state.get("retry_count", 0),
                models_used=final_state.get("models_used", []),
                documents=extracted_docs,
                validation=validation,
                billing_config=final_state.get("billing_config"),
            )
            yield _sse_frame(
                {
                    "stage": "complete",
                    "label": "Analysis ready for review.",
                    "pct": 100,
                    "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "result": response_obj.model_dump(mode="json"),
                }
            )
        except Exception as exc:
            logger.warning("SSE analysis failed for %s: %s", resolved_deal_id, exc)
            yield _sse_frame(
                {
                    "stage": "error",
                    "message": f"Analysis pipeline failed: {exc}",
                }
            )

    return StreamingResponse(
        _event_gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/deals/{thread_id}/page/{filename}/{page_number}")
async def get_uploaded_pdf_page_image(
    thread_id: str,
    filename: str,
    page_number: int,
) -> Response:
    """Render a 1-indexed page of a user-uploaded PDF to PNG for bbox highlighting."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    _prune_pdf_cache()
    cached = _UPLOADED_PDF_CACHE.get(thread_id)
    if cached is None or filename not in cached[1]:
        raise HTTPException(status_code=404, detail="Uploaded PDF page not found in cache.")
    _, cache_entry = cached
    try:
        png_bytes = render_page_to_png_bytes(cache_entry[filename], page_number=page_number, dpi=150)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=png_bytes, media_type="image/png")


@router.post("/deals/{thread_id}/approve", response_model=DealAnalysisResponse)
async def approve_deal(thread_id: str, payload: ApprovalRequest) -> DealAnalysisResponse:
    """Resume a paused LangGraph HITL review thread and emit final BillingConfig."""
    new_overrides = payload.overrides or {}
    prior = _THREAD_DECISIONS.get(thread_id)
    if prior is not None:
        prior_action, prior_overrides, prior_resp = prior
        if prior_action == payload.action and prior_overrides == new_overrides:
            return prior_resp

    config = {"configurable": {"thread_id": thread_id}}
    try:
        result = _workflow.invoke(
            Command(resume=payload.model_dump()),
            config=config,
        )
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Review thread error: {exc}") from exc

    status = result.get("status", "APPROVED")
    billing_cfg = result.get("billing_config")
    if new_overrides:
        fb_store = get_feedback_store()
        resolved_before = result["validation"].resolved_terms
        for k, new_val in new_overrides.items():
            old_val = resolved_before.get(k)
            if old_val != new_val:
                fb_store.record_override(
                    deal_id=result["deal_id"],
                    field_name=k,
                    model_value=old_val,
                    corrected_value=new_val,
                    actor=payload.approved_by,
                )
    persist_audit_log_async(
        deal_id=result["deal_id"],
        action=payload.action,
        actor=payload.approved_by,
        note=f"HITL decision: {status}.",
    )
    if billing_cfg is not None:
        persist_billing_config_async(billing_cfg.model_dump(mode="json"))

    response = DealAnalysisResponse(
        thread_id=thread_id,
        deal_id=result["deal_id"],
        status=status,
        retry_count=result.get("retry_count", 0),
        models_used=result.get("models_used", []),
        documents=result.get("extracted_docs", []),
        validation=result["validation"],
        billing_config=billing_cfg,
    )
    _THREAD_DECISIONS[thread_id] = (payload.action, dict(new_overrides), response)
    return response
