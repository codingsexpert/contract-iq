"""Robust statistical anomaly & outlier detection for B2B billing terms.

Uses Modified Z-Score (Median Absolute Deviation / MAD) and IQR fences so small
contract portfolios still yield stable, explainable outlier flags without needing
heavy ML runtime dependencies on Cloud Run.
"""

from __future__ import annotations

import statistics
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.contract import ExtractedContractTerms
from app.schemas.validation import ValidationReport

SeverityLevel = Literal["LOW", "MEDIUM", "HIGH"]


class AnomalyFinding(BaseModel):
    field_name: str
    value: float
    baseline_median: float
    baseline_min: float
    baseline_max: float
    modified_z_score: float
    severity: SeverityLevel
    method: str
    reason: str


class AnomalyReport(BaseModel):
    deal_id: str
    baseline_deal_count: int
    overall_anomaly_score: float = Field(default=0.0, ge=0.0, le=1.0)
    findings: list[AnomalyFinding] = Field(default_factory=list)
    summary: str


def _safe_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _extract_numeric_profile(
    validation: ValidationReport,
    documents: list[ExtractedContractTerms],
) -> dict[str, float]:
    t = validation.resolved_terms
    profile: dict[str, float] = {}
    for field in ("payment_terms_days", "late_fee_percent", "renewal_notice_days", "term_months"):
        v = _safe_float(t.get(field))
        if v is not None:
            profile[field] = v

    monetary = (
        _safe_float(t.get("total_contract_value"))
        or _safe_float(t.get("annual_recurring_revenue"))
        or _safe_float(t.get("minimum_annual_commitment"))
    )
    if monetary is not None:
        profile["contract_value"] = monetary

    # Highest-precedence seat unit price if present
    for doc in sorted(documents, key=lambda d: d.doc_type.precedence_rank, reverse=True):
        if doc.line_items:
            prices = [float(li.unit_price) for li in doc.line_items if li.unit_price is not None]
            if prices:
                profile["avg_unit_price"] = round(sum(prices) / len(prices), 2)
                break
    return profile


def _modified_z_score(value: float, baseline: list[float]) -> tuple[float, float, float, float]:
    med = statistics.median(baseline)
    abs_devs = [abs(x - med) for x in baseline]
    mad = statistics.median(abs_devs)
    lo, hi = min(baseline), max(baseline)
    if mad <= 1e-9:
        # Fallback to IQR / spread when MAD collapses on tightly clustered terms (e.g. Net 30, 30, 30, 60)
        mean = statistics.fmean(baseline)
        stdev = statistics.pstdev(baseline)
        if stdev <= 1e-9:
            return (0.0 if abs(value - med) <= 1e-9 else 3.5), med, lo, hi
        z = (value - mean) / stdev
        return round(z, 2), med, lo, hi
    # Standard Iglewicz & Hoaglin Modified Z-Score scaling factor 0.6745
    mz = 0.6745 * (value - med) / mad
    return round(mz, 2), med, lo, hi


def detect_deal_anomalies(
    deal_id: str,
    target_validation: ValidationReport,
    target_docs: list[ExtractedContractTerms],
    baseline_deals: list[tuple[str, ValidationReport, list[ExtractedContractTerms]]],
) -> AnomalyReport:
    """Compare a deal's commercial terms against historical baseline deals."""
    target_profile = _extract_numeric_profile(target_validation, target_docs)
    baseline_profiles: list[dict[str, float]] = [
        _extract_numeric_profile(val, docs)
        for bid, val, docs in baseline_deals
        if bid != deal_id
    ]
    # Also include self only if baseline is otherwise empty
    if not baseline_profiles:
        baseline_profiles = [target_profile]

    findings: list[AnomalyFinding] = []
    labels = {
        "payment_terms_days": ("Payment Terms", "days"),
        "contract_value": ("Contract Value", ""),
        "late_fee_percent": ("Late Fee", "%/mo"),
        "renewal_notice_days": ("Renewal Notice", "days"),
        "term_months": ("Term Length", "months"),
        "avg_unit_price": ("Avg Unit Price", ""),
    }

    for field, value in target_profile.items():
        peers = [bp[field] for bp in baseline_profiles if field in bp]
        label, unit = labels.get(field, (field, ""))
        if len(peers) >= 2:
            mz, med, lo, hi = _modified_z_score(value, peers)
            abs_z = abs(mz)
            if abs_z >= 2.5:
                severity: SeverityLevel = "HIGH" if abs_z >= 4.0 else "MEDIUM"
                direction = "above" if value > med else "below"
                findings.append(
                    AnomalyFinding(
                        field_name=field,
                        value=round(value, 2),
                        baseline_median=round(med, 2),
                        baseline_min=round(lo, 2),
                        baseline_max=round(hi, 2),
                        modified_z_score=mz,
                        severity=severity,
                        method="modified_z_score_mad",
                        reason=(
                            f"{label} ({value:g} {unit}) is significantly {direction} "
                            f"portfolio median ({med:g} {unit}, peer range {lo:g}–{hi:g}, z={mz:+.2f})."
                        ).replace(" )", ")"),
                    )
                )
        # Domain policy outlier checks (cash-flow & renewal-risk heuristics)
        if field == "payment_terms_days" and value >= 60 and not any(
            f.field_name == "payment_terms_days" for f in findings
        ):
            med = statistics.median(peers) if peers else value
            findings.append(
                AnomalyFinding(
                    field_name=field,
                    value=value,
                    baseline_median=round(med, 2),
                    baseline_min=round(min(peers) if peers else value, 2),
                    baseline_max=round(max(peers) if peers else value, 2),
                    modified_z_score=round(_modified_z_score(value, peers)[0], 2) if len(peers) >= 2 else 0.0,
                    severity="MEDIUM" if value < 90 else "HIGH",
                    method="cash_flow_policy",
                    reason=(
                        f"Extended payment window (Net {int(value)}) delays cash collection "
                        f"relative to typical Net 30 B2B terms."
                    ),
                )
            )
        if field == "renewal_notice_days" and (value <= 30 or value >= 90) and not any(
            f.field_name == "renewal_notice_days" for f in findings
        ):
            med = statistics.median(peers) if peers else value
            findings.append(
                AnomalyFinding(
                    field_name=field,
                    value=value,
                    baseline_median=round(med, 2),
                    baseline_min=round(min(peers) if peers else value, 2),
                    baseline_max=round(max(peers) if peers else value, 2),
                    modified_z_score=round(_modified_z_score(value, peers)[0], 2) if len(peers) >= 2 else 0.0,
                    severity="LOW" if value == 30 else "MEDIUM",
                    method="renewal_risk_policy",
                    reason=(
                        f"Non-standard renewal notice window ({int(value)} days) — "
                        "verify auto-renewal calendar reminder."
                    ),
                )
            )

    weights = {"HIGH": 0.45, "MEDIUM": 0.25, "LOW": 0.12}
    score = min(1.0, round(sum(weights[f.severity] for f in findings), 2))
    if findings:
        summary = f"Detected {len(findings)} outlier/policy signal(s) against {len(baseline_profiles)} baseline deal(s)."
    else:
        summary = f"All numeric billing terms align within normal bounds across {len(baseline_profiles)} baseline deal(s)."

    return AnomalyReport(
        deal_id=deal_id,
        baseline_deal_count=len(baseline_profiles),
        overall_anomaly_score=score,
        findings=findings,
        summary=summary,
    )
