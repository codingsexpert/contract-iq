"""FastAPI endpoints for advanced AI concepts: feedback loop, calibration, anomalies, diff, multi-agent, cache."""

from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.ai.calibration import CalibrationSummary, calibrate_deal
from app.ai.feedback import FeedbackExample, FeedbackStats, get_feedback_store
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
