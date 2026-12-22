"""Confidence Calibration (temperature scaling, Brier score, ECE, routing bands)."""

from __future__ import annotations

import math
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.ai.feedback import FeedbackStore, get_feedback_store
from app.schemas.contract import ExtractedContractTerms, ExtractedField

RoutingBand = Literal["auto_pass", "spot_check", "needs_review"]

_CALIBRATED_FIELDS = [
    "vendor_name",
    "customer_name",
    "effective_date",
    "end_date",
    "term_months",
    "currency",
    "billing_cycle",
    "payment_terms_days",
    "late_fee_percent",
    "total_contract_value",
    "annual_recurring_revenue",
    "minimum_annual_commitment",
    "auto_renew",
    "renewal_notice_days",
]


class CalibratedFieldScore(BaseModel):
    field_name: str
    source_doc_id: str
    raw_confidence: float = Field(..., ge=0.0, le=1.0)
    calibrated_confidence: float = Field(..., ge=0.0, le=1.0)
    field_penalty: float = 0.0
    has_bbox_grounding: bool = False
    routing_band: RoutingBand


class CalibrationSummary(BaseModel):
    deal_id: str
    temperature: float
    brier_score: float
    ece: float
    auto_pass_count: int
    spot_check_count: int
    needs_review_count: int
    fields: list[CalibratedFieldScore] = Field(default_factory=list)
    note: str


def _logit(p: float) -> float:
    clamped = max(1e-4, min(1.0 - 1e-4, p))
    return math.log(clamped / (1.0 - clamped))


def _sigmoid(z: float) -> float:
    if z >= 0:
        ez = math.exp(-z)
        return 1.0 / (1.0 + ez)
    ez = math.exp(z)
    return ez / (1.0 + ez)


def calibrate_probability(
    raw_confidence: float,
    temperature: float = 1.35,
    field_penalty: float = 0.0,
    grounded: bool = True,
) -> float:
    """Apply temperature scaling (>1 reduces LLM overconfidence) + grounding/feedback adjustments."""
    t = max(0.5, min(4.0, temperature))
    scaled = _sigmoid(_logit(raw_confidence) / t)
    if not grounded:
        scaled -= 0.12
    scaled -= max(0.0, field_penalty)
    return round(max(0.05, min(0.99, scaled)), 3)


def route_band(calibrated_conf: float) -> RoutingBand:
    if calibrated_conf >= 0.90:
        return "auto_pass"
    if calibrated_conf >= 0.75:
        return "spot_check"
    return "needs_review"


def compute_brier_and_ece(
    observations: list[tuple[float, int]],
    num_bins: int = 5,
) -> tuple[float, float]:
    """Compute Brier score and Expected Calibration Error (ECE) over (prob, correct) pairs."""
    if not observations:
        return 0.0, 0.0
    n = len(observations)
    brier = sum((p - y) ** 2 for p, y in observations) / n

    ece = 0.0
    for b in range(num_bins):
        lo = b / num_bins
        hi = (b + 1) / num_bins
        bucket = [
            (p, y)
            for p, y in observations
            if (lo <= p < hi) or (b == num_bins - 1 and p == hi)
        ]
        if not bucket:
            continue
        avg_conf = sum(p for p, _ in bucket) / len(bucket)
        avg_acc = sum(y for _, y in bucket) / len(bucket)
        ece += (len(bucket) / n) * abs(avg_conf - avg_acc)

    return round(brier, 4), round(ece, 4)


def calibrate_deal(
    deal_id: str,
    documents: list[ExtractedContractTerms],
    feedback_store: Optional[FeedbackStore] = None,
    temperature: float = 1.35,
) -> CalibrationSummary:
    """Compute calibrated confidence scores and HITL routing bands for a deal."""
    fb = feedback_store or get_feedback_store()
    penalties = fb.get_field_error_rates()

    fields: list[CalibratedFieldScore] = []
    auto_pass = spot_check = needs_review = 0

    for doc in documents:
        for fname in _CALIBRATED_FIELDS:
            fld: Optional[ExtractedField[Any]] = getattr(doc, fname, None)
            if fld is None or fld.effective_value is None:
                continue
            raw_conf = fld.evidence.confidence if fld.evidence else 0.85
            grounded = bool(fld.evidence and fld.evidence.bbox_norm is not None)
            penalty = penalties.get(fname, 0.0)
            cal = calibrate_probability(
                raw_confidence=raw_conf,
                temperature=temperature,
                field_penalty=penalty,
                grounded=grounded,
            )
            band = route_band(cal)
            if band == "auto_pass":
                auto_pass += 1
            elif band == "spot_check":
                spot_check += 1
            else:
                needs_review += 1
            fields.append(
                CalibratedFieldScore(
                    field_name=fname,
                    source_doc_id=doc.source_doc_id,
                    raw_confidence=round(raw_conf, 3),
                    calibrated_confidence=cal,
                    field_penalty=round(penalty, 3),
                    has_bbox_grounding=grounded,
                    routing_band=band,
                )
            )

    # Seed calibration diagnostics from observed grounding + human feedback corrections.
    observations: list[tuple[float, int]] = [
        (f.calibrated_confidence, 1 if f.has_bbox_grounding and f.field_penalty == 0 else 0)
        for f in fields
    ]
    for ex in fb.get_examples_for_prompt(limit=50):
        obs_conf = ex.model_confidence if ex.model_confidence is not None else 0.90
        observations.append((obs_conf, 0))  # Human had to override => model prediction was wrong

    brier, ece = compute_brier_and_ece(observations)
    note = (
        f"Temperature T={temperature} softens LLM overconfidence; "
        f"{len(fb.get_examples_for_prompt(limit=50))} human override(s) folded into field penalties."
    )
    return CalibrationSummary(
        deal_id=deal_id,
        temperature=temperature,
        brier_score=brier,
        ece=ece,
        auto_pass_count=auto_pass,
        spot_check_count=spot_check,
        needs_review_count=needs_review,
        fields=fields,
        note=note,
    )
