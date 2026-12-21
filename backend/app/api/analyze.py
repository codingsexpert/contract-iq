"""Phase 2 analysis & HITL approval endpoints backed by LangGraph."""

from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from langgraph.types import Command
from pydantic import BaseModel, Field

from app.graph.workflow import build_contract_workflow
from app.schemas.validation import DealAnalysisResponse

router = APIRouter(prefix="/api/v1", tags=["analysis"])

# Shared in-memory graph for Phase 2 (swapped to Supabase PostgresSaver in Phase 3).
_workflow = build_contract_workflow()


class ApprovalRequest(BaseModel):
    action: str = Field(default="APPROVE", pattern="^(APPROVE|REJECT)$")
    approved_by: str = "finance-reviewer"
    overrides: Optional[dict[str, Any]] = None


@router.post("/analyze", response_model=DealAnalysisResponse)
async def analyze_deal(
    deal_id: str = Form(default=""),
    files: list[UploadFile] = File(...),
) -> DealAnalysisResponse:
    """Upload one or more contract PDFs, run extraction + validation, pause at HITL."""
    if not files:
        raise HTTPException(status_code=400, detail="Upload at least one PDF file.")

    raw_files: list[tuple[str, bytes]] = []
    for upload in files:
        filename = upload.filename or "contract.pdf"
        if not filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail=f"Only PDF files are supported: {filename}")
        data = await upload.read()
        if not data:
            raise HTTPException(status_code=400, detail=f"Empty PDF uploaded: {filename}")
        raw_files.append((filename, data))

    resolved_deal_id = deal_id.strip() or f"deal-{uuid.uuid4().hex[:8]}"
    thread_id = f"{resolved_deal_id}-{uuid.uuid4().hex[:6]}"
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

    return DealAnalysisResponse(
        thread_id=thread_id,
        deal_id=result["deal_id"],
        status=result.get("status", "APPROVED"),
        retry_count=result.get("retry_count", 0),
        models_used=result.get("models_used", []),
        documents=result.get("extracted_docs", []),
        validation=result["validation"],
        billing_config=result.get("billing_config"),
    )
