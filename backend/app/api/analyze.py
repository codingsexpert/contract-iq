"""Phase 2/4 analysis, uploaded PDF page rendering, & HITL approval endpoints."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.config import get_settings
from app.db.repository import persist_audit_log, persist_billing_config
from app.graph.workflow import build_contract_workflow
from app.guardrails import enforce_rate_limit, validate_pdf_upload
from app.parser.pdf_parser import render_page_to_png_bytes
from app.schemas.validation import DealAnalysisResponse

router = APIRouter(prefix="/api/v1", tags=["analysis"])

# Shared in-memory graph + uploaded PDF cache (for instant page PNG rendering).
_workflow = build_contract_workflow()
_UPLOADED_PDF_CACHE: dict[str, dict[str, bytes]] = {}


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
        raw_files.append((filename, data))
        cache_entry[filename] = data

    resolved_deal_id = deal_id.strip() or f"deal-{uuid.uuid4().hex[:8]}"
    thread_id = f"{resolved_deal_id}-{uuid.uuid4().hex[:6]}"
    _UPLOADED_PDF_CACHE[thread_id] = cache_entry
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

    persist_audit_log(
        deal_id=resolved_deal_id,
        action="ANALYZE",
        actor="contractiq-engine",
        note=f"Analyzed {len(raw_files)} uploaded PDF(s).",
    )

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


@router.get("/deals/{thread_id}/page/{filename}/{page_number}")
async def get_uploaded_pdf_page_image(
    thread_id: str,
    filename: str,
    page_number: int,
) -> Response:
    """Render a 1-indexed page of a user-uploaded PDF to PNG for bbox highlighting."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    cache_entry = _UPLOADED_PDF_CACHE.get(thread_id)
    if cache_entry is None or filename not in cache_entry:
        raise HTTPException(status_code=404, detail="Uploaded PDF page not found in cache.")
    try:
        png_bytes = render_page_to_png_bytes(cache_entry[filename], page_number=page_number, dpi=150)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(content=png_bytes, media_type="image/png")


@router.post("/deals/{thread_id}/approve", response_model=DealAnalysisResponse)
async def approve_deal(thread_id: str, payload: ApprovalRequest) -> DealAnalysisResponse:
    """Resume a paused LangGraph HITL review thread and emit final BillingConfig."""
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
    persist_audit_log(
        deal_id=result["deal_id"],
        action=payload.action,
        actor=payload.approved_by,
        note=f"HITL decision: {status}.",
    )
    if billing_cfg is not None:
        persist_billing_config(billing_cfg.model_dump(mode="json"))

    return DealAnalysisResponse(
        thread_id=thread_id,
        deal_id=result["deal_id"],
        status=status,
        retry_count=result.get("retry_count", 0),
        models_used=result.get("models_used", []),
        documents=result.get("extracted_docs", []),
        validation=result["validation"],
        billing_config=billing_cfg,
    )
