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
    auto_fitted: bool = False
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


def fit_temperature(
    observations: list[tuple[float, int]],
    default_temperature: float = 1.35,
) -> tuple[float, bool]:
    """Fit temperature T in [0.6, 3.5] by minimizing Negative Log-Likelihood (NLL)."""
    if len(observations) < 10:
        return default_temperature, False
    best_t = default_temperature
    best_nll = float("inf")
    # 30-step grid search (sub-millisecond in pure Python, zero scipy overhead)
    for step in range(30):
        t = 0.6 + step * 0.1
        nll = 0.0
        for raw_p, y in observations:
            p = max(1e-4, min(1.0 - 1e-4, _sigmoid(_logit(raw_p) / t)))
            nll -= y * math.log(p) + (1 - y) * math.log(1.0 - p)
        if nll < best_nll:
            best_nll = nll
            best_t = round(t, 2)
    return best_t, True


def fit_temperature_cv(
    grouped_observations: dict[str, list[tuple[float, int]]],
    default_temperature: float = 1.35,
) -> tuple[float, float]:
    """Leave-one-deal-out cross-validated temperature fitting to reduce small-sample overfitting.

    Returns `(mean_fitted_temperature, held_out_brier_score)`.
    """
    keys = [k for k, v in grouped_observations.items() if v]
    if len(keys) < 2:
        all_obs = [o for v in grouped_observations.values() for o in v]
        t, _ = fit_temperature(all_obs, default_temperature=default_temperature)
        brier, _ = compute_brier_and_ece([( _sigmoid(_logit(p) / t), y) for p, y in all_obs])
        return t, brier

    temps: list[float] = []
    held_out: list[tuple[float, int]] = []
    for hold_key in keys:
        train_obs = [o for k in keys if k != hold_key for o in grouped_observations[k]]
        test_obs = grouped_observations[hold_key]
        t_fold, _ = fit_temperature(train_obs, default_temperature=default_temperature)
        temps.append(t_fold)
        for p, y in test_obs:
            held_out.append((_sigmoid(_logit(p) / t_fold), y))

    mean_t = round(sum(temps) / len(temps), 2)
    brier, _ = compute_brier_and_ece(held_out)
    return mean_t, brier


def calibrate_deal(
    deal_id: str,
    documents: list[ExtractedContractTerms],
    feedback_store: Optional[FeedbackStore] = None,
    temperature: Optional[float] = None,
) -> CalibrationSummary:
    """Compute calibrated confidence scores and HITL routing bands for a deal."""
    fb = feedback_store or get_feedback_store()
    penalties = fb.get_field_error_rates()
    feedback_examples = fb.get_examples_for_prompt(limit=50)

    # Auto-fit temperature via NLL minimization when enough historical feedback exists
    fit_obs: list[tuple[float, int]] = []
    for doc in documents:
        for fname in _CALIBRATED_FIELDS:
            fld: Optional[ExtractedField[Any]] = getattr(doc, fname, None)
            if fld is None or fld.effective_value is None:
                continue
            raw_conf = fld.evidence.confidence if fld.evidence else 0.85
            grounded = bool(fld.evidence and fld.evidence.bbox_norm is not None)
            fit_obs.append((raw_conf, 1 if grounded and penalties.get(fname, 0.0) == 0 else 0))
    for ex in feedback_examples:
        fit_obs.append((ex.model_confidence if ex.model_confidence is not None else 0.90, 0))

    if temperature is not None:
        active_t, auto_fitted = temperature, False
    elif feedback_examples:
        active_t, auto_fitted = fit_temperature(fit_obs)
    else:
        active_t, auto_fitted = 1.35, False

    fields: list[CalibratedFieldScore] = []
    auto_pass = spot_check = needs_review = 0

    for doc in documents:
        for fname in _CALIBRATED_FIELDS:
            fld = getattr(doc, fname, None)
            if fld is None or fld.effective_value is None:
                continue
            raw_conf = fld.evidence.confidence if fld.evidence else 0.85
            grounded = bool(fld.evidence and fld.evidence.bbox_norm is not None)
            penalty = penalties.get(fname, 0.0)
            cal = calibrate_probability(
                raw_confidence=raw_conf,
                temperature=active_t,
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

    observations: list[tuple[float, int]] = [
        (f.calibrated_confidence, 1 if f.has_bbox_grounding and f.field_penalty == 0 else 0)
        for f in fields
    ]
    for ex in feedback_examples:
        obs_conf = ex.model_confidence if ex.model_confidence is not None else 0.90
        observations.append((obs_conf, 0))

    brier, ece = compute_brier_and_ece(observations)
    fit_label = "NLL auto-fitted" if auto_fitted else "default prior"
    note = (
        f"Temperature T={active_t} ({fit_label}) softens LLM overconfidence; "
        f"{len(feedback_examples)} human override(s) folded into field penalties."
    )
    return CalibrationSummary(
        deal_id=deal_id,
        temperature=active_t,
        auto_fitted=auto_fitted,
        brier_score=brier,
        ece=ece,
        auto_pass_count=auto_pass,
        spot_check_count=spot_check,
        needs_review_count=needs_review,
        fields=fields,
        note=note,
    )
