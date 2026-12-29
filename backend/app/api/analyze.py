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
from app.guardrails import (
    enforce_page_limit,
    enforce_rate_limit,
    read_upload_capped,
    sanitize_actor,
    sanitize_deal_id,
    sanitize_filename,
    validate_override_payload,
    validate_pdf_upload,
)
from starlette.concurrency import run_in_threadpool
from app.parser.pdf_parser import render_page_to_png_bytes
from app.rag.store import get_clause_store
from app.schemas.validation import DealAnalysisResponse
from app.validators.engine import generate_billing_config

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", tags=["analysis"])

# Shared in-memory graph + bounded PDF/deal caches (prevents unbounded RAM growth on Cloud Run).
_workflow = build_contract_workflow()
_CACHE_LOCK = threading.RLock()
_MAX_CACHED_THREADS = 25
_MAX_CACHED_BYTES = 128 * 1024 * 1024  # 128 MB hard byte budget
_MAX_CACHED_PNG_PAGES = 64
_CACHE_TTL_SECONDS = 3600
_UPLOADED_PDF_CACHE: OrderedDict[str, tuple[float, dict[str, bytes]]] = OrderedDict()
_UPLOADED_PNG_CACHE: OrderedDict[tuple[str, str, int], bytes] = OrderedDict()
_THREAD_TO_DEAL_ID: dict[str, str] = {}
_THREAD_DECISIONS: dict[str, tuple[str, dict[str, Any], DealAnalysisResponse]] = {}


def _evict_thread(thread_id: str) -> None:
    with _CACHE_LOCK:
        _UPLOADED_PDF_CACHE.pop(thread_id, None)
        _THREAD_DECISIONS.pop(thread_id, None)
        stale_png_keys = [k for k in _UPLOADED_PNG_CACHE if k[0] == thread_id]
        for k in stale_png_keys:
            _UPLOADED_PNG_CACHE.pop(k, None)
        deal_id = _THREAD_TO_DEAL_ID.pop(thread_id, None)
        # Drop LangGraph MemorySaver checkpoint bytes so evicted threads free RAM
        cp = getattr(_workflow, "checkpointer", None)
        if cp is not None and hasattr(cp, "delete_thread"):
            try:
                cp.delete_thread(thread_id)
            except Exception as exc:
                logger.debug("Checkpointer delete_thread skipped for %s: %s", thread_id, exc)
        # Only evict from _DEAL_STORE when no newer thread still maps to the same deal_id
        if deal_id and deal_id not in _THREAD_TO_DEAL_ID.values():
            from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG, _STORE_LOCK

            if all(m.deal_id != deal_id for m in _SAMPLE_CATALOG):
                with _STORE_LOCK:
                    _DEAL_STORE.pop(deal_id, None)


def _cached_total_bytes_locked() -> int:
    return sum(len(b) for _, fdict in _UPLOADED_PDF_CACHE.values() for b in fdict.values())


def _prune_pdf_cache() -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        expired = [k for k, (ts, _) in _UPLOADED_PDF_CACHE.items() if (now - ts) > _CACHE_TTL_SECONDS]
        for k in expired:
            _evict_thread(k)
        while len(_UPLOADED_PDF_CACHE) > _MAX_CACHED_THREADS or (
            len(_UPLOADED_PDF_CACHE) > 1 and _cached_total_bytes_locked() > _MAX_CACHED_BYTES
        ):
            oldest_key = next(iter(_UPLOADED_PDF_CACHE))
            _evict_thread(oldest_key)


def _store_pdf_cache(thread_id: str, files: dict[str, bytes], deal_id: Optional[str] = None) -> None:
    with _CACHE_LOCK:
        _UPLOADED_PDF_CACHE[thread_id] = (time.monotonic(), files)
        _UPLOADED_PDF_CACHE.move_to_end(thread_id)
        if deal_id:
            _THREAD_TO_DEAL_ID[thread_id] = deal_id
        _prune_pdf_cache()


class ApprovalRequest(BaseModel):
    action: str = Field(default="APPROVE", pattern="^(APPROVE|REJECT)$")
    approved_by: str = Field(default="finance-reviewer", max_length=120)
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
        data = await read_upload_capped(upload, max_mb=settings.max_pdf_size_mb)
        validate_pdf_upload(data, filename, max_mb=settings.max_pdf_size_mb)
        try:
            def _count_pages(blob: bytes) -> int:
                with pymupdf.open(stream=blob, filetype="pdf") as pdf:
                    return pdf.page_count

            page_count = await run_in_threadpool(_count_pages, data)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Corrupt PDF '{filename}'.") from exc
        enforce_page_limit(page_count, filename, max_pages=settings.max_pdf_pages)
        raw_files.append((filename, data))
        cache_entry[filename] = data

    cleaned_deal_id = sanitize_deal_id(deal_id)
    from app.api.deals import _SAMPLE_CATALOG

    if cleaned_deal_id and any(m.deal_id == cleaned_deal_id for m in _SAMPLE_CATALOG):
        raise HTTPException(status_code=400, detail=f"deal_id '{cleaned_deal_id}' is reserved for a sample deal.")
    resolved_deal_id = cleaned_deal_id or f"deal-{uuid.uuid4().hex[:8]}"
    thread_id = f"{resolved_deal_id}-{uuid.uuid4().hex[:6]}"
    config = {"configurable": {"thread_id": thread_id}}

    try:
        result = await run_in_threadpool(
            _workflow.invoke,
            {"deal_id": resolved_deal_id, "raw_files": raw_files},
            config,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Analysis pipeline failed for %s", resolved_deal_id)
        raise HTTPException(status_code=500, detail="Analysis pipeline failed.") from exc

    # Store PDF bytes only after analysis succeeds so failed uploads never evict valid deals
    _store_pdf_cache(thread_id, cache_entry, deal_id=resolved_deal_id)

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
        filename = sanitize_filename(upload.filename or "contract.pdf")
        data = await read_upload_capped(upload, max_mb=settings.max_pdf_size_mb)
        validate_pdf_upload(data, filename, max_mb=settings.max_pdf_size_mb)
        try:
            def _count_pages(blob: bytes) -> int:
                with pymupdf.open(stream=blob, filetype="pdf") as pdf:
                    return pdf.page_count

            page_count = await run_in_threadpool(_count_pages, data)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Corrupt PDF '{filename}'.") from exc
        enforce_page_limit(page_count, filename, max_pages=settings.max_pdf_pages)
        raw_files.append((filename, data))
        cache_entry[filename] = data

    cleaned_deal_id = sanitize_deal_id(deal_id)
    from app.api.deals import _SAMPLE_CATALOG

    if cleaned_deal_id and any(m.deal_id == cleaned_deal_id for m in _SAMPLE_CATALOG):
        raise HTTPException(status_code=400, detail=f"deal_id '{cleaned_deal_id}' is reserved for a sample deal.")
    resolved_deal_id = cleaned_deal_id or f"deal-{uuid.uuid4().hex[:8]}"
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
def get_uploaded_pdf_page_image(
    thread_id: str,
    filename: str,
    page_number: int,
) -> Response:
    """Render a 1-indexed page of a user-uploaded PDF to PNG (LRU + browser cached)."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    _prune_pdf_cache()
    png_key = (thread_id, filename, page_number)
    with _CACHE_LOCK:
        cached_png = _UPLOADED_PNG_CACHE.get(png_key)
        if cached_png is not None:
            _UPLOADED_PNG_CACHE.move_to_end(png_key)
            return Response(
                content=cached_png,
                media_type="image/png",
                headers={"Cache-Control": "private, max-age=3600"},
            )
        cached = _UPLOADED_PDF_CACHE.get(thread_id)
        pdf_bytes = cached[1].get(filename) if cached is not None else None
    if pdf_bytes is None:
        raise HTTPException(status_code=404, detail="Uploaded PDF page not found in cache.")
    try:
        png_bytes = render_page_to_png_bytes(pdf_bytes, page_number=page_number, dpi=150)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    with _CACHE_LOCK:
        _UPLOADED_PNG_CACHE[png_key] = png_bytes
        _UPLOADED_PNG_CACHE.move_to_end(png_key)
        while len(_UPLOADED_PNG_CACHE) > _MAX_CACHED_PNG_PAGES:
            _UPLOADED_PNG_CACHE.popitem(last=False)
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.post("/deals/{thread_id}/approve", response_model=DealAnalysisResponse)
def approve_deal(request: Request, thread_id: str, payload: ApprovalRequest) -> DealAnalysisResponse:
    """Resume a paused LangGraph HITL review thread (or re-approve edited terms)."""
    enforce_rate_limit(request, "decision", max_requests=get_settings().decision_rate_limit_per_min)
    new_overrides = validate_override_payload(payload.overrides)
    actor = sanitize_actor(payload.approved_by)
    sanitized_payload = payload.model_copy(update={"approved_by": actor, "overrides": new_overrides or None})
    with _CACHE_LOCK:
        prior = _THREAD_DECISIONS.get(thread_id)
    if prior is not None:
        prior_action, prior_overrides, prior_resp = prior
        if prior_action == payload.action and prior_overrides == new_overrides:
            return prior_resp

    config = {"configurable": {"thread_id": thread_id}}
    result: dict[str, Any]
    try:
        snapshot = _workflow.get_state(config)
        has_values = bool(getattr(snapshot, "values", None))
        is_paused = bool(getattr(snapshot, "next", ()))
        if has_values and is_paused:
            result = _workflow.invoke(
                Command(resume=sanitized_payload.model_dump()),
                config=config,
            )
        elif has_values and not is_paused:
            # Thread already reached END; support Re-Approve Changes on edited terms.
            saved = dict(snapshot.values)
            action = sanitized_payload.action.upper()
            if action == "REJECT":
                saved["status"] = "REJECTED"
                saved["billing_config"] = None
            else:
                saved["billing_config"] = generate_billing_config(
                    deal_id=saved["deal_id"],
                    documents=saved["extracted_docs"],
                    validation=saved["validation"],
                    human_overrides=new_overrides or None,
                    approved_by=actor,
                )
                saved["status"] = "APPROVED"
            result = saved
        else:
            # Fallback if in-memory checkpointer was reset (e.g. server reload).
            from app.api.deals import _DEAL_STORE, _STORE_LOCK

            with _CACHE_LOCK:
                mapped_deal_id = _THREAD_TO_DEAL_ID.get(thread_id)
            candidate_ids = [cid for cid in (mapped_deal_id, thread_id.rsplit("-", 1)[0]) if cid]
            fallback = None
            with _STORE_LOCK:
                for cid in candidate_ids:
                    if cid in _DEAL_STORE:
                        fallback = _DEAL_STORE[cid]
                        break
            if fallback is None:
                raise HTTPException(
                    status_code=404,
                    detail="Review session expired. Please re-upload the PDF and try again.",
                )
            action = sanitized_payload.action.upper()
            billing_cfg_fb = None
            if action == "REJECT":
                status_fb = "REJECTED"
            else:
                billing_cfg_fb = generate_billing_config(
                    deal_id=fallback["deal_id"],
                    documents=fallback["documents"],
                    validation=fallback["validation"],
                    human_overrides=new_overrides or None,
                    approved_by=actor,
                )
                status_fb = "APPROVED"
            result = {
                "deal_id": fallback["deal_id"],
                "status": status_fb,
                "extracted_docs": fallback["documents"],
                "validation": fallback["validation"],
                "billing_config": billing_cfg_fb,
                "retry_count": 0,
                "models_used": [],
            }
    except HTTPException:
        raise
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Review thread not found.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("approve_deal failed for thread %s", thread_id)
        raise HTTPException(status_code=500, detail="Failed to apply approval decision.") from exc

    status = result.get("status", "APPROVED")
    billing_cfg = result.get("billing_config")
    from app.api.deals import _DEAL_STORE, _STORE_LOCK

    with _STORE_LOCK:
        _DEAL_STORE[result["deal_id"]] = {
            "deal_id": result["deal_id"],
            "documents": result.get("extracted_docs", []),
            "validation": result["validation"],
            "status": status,
            "billing_config": billing_cfg,
        }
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
                    actor=actor,
                )
    persist_audit_log_async(
        deal_id=result["deal_id"],
        action=sanitized_payload.action,
        actor=actor,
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
