"""Renewal Radar & Obligation Deadline Engine.

Scans all contracts in the portfolio and flags approaching auto-renewal notice
windows so finance teams never miss a cancellation deadline unintentionally.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.validation import ValidationReport

UrgencyLevel = Literal["EXPIRED", "CRITICAL", "WARNING", "UPCOMING", "SAFE"]


class RenewalAlert(BaseModel):
    deal_id: str
    customer_name: str
    currency: str = "USD"
    value_at_risk: float = 0.0
    auto_renew: bool = False
    end_date: Optional[str] = None
    renewal_notice_days: Optional[int] = None
    notice_deadline_date: Optional[str] = None
    days_until_deadline: Optional[int] = None
    urgency: UrgencyLevel
    action_note: str


class RenewalRadarReport(BaseModel):
    as_of_date: str
    total_deals_scanned: int
    total_value_at_risk: float
    critical_count: int
    alerts: list[RenewalAlert] = Field(default_factory=list)


def _to_float(val: Any) -> float:
    if val is None or isinstance(val, bool):
        return 0.0
    try:
        return float(val)
    except (TypeError, ValueError):
        return 0.0


def build_renewal_radar(
    deals: list[tuple[str, ValidationReport]],
    as_of: Optional[date] = None,
) -> RenewalRadarReport:
    """Compute auto-renew notice deadline alerts across a portfolio of validated deals."""
    today = as_of or date.today()
    alerts: list[RenewalAlert] = []

    for deal_id, val in deals:
        t = val.resolved_terms
        customer = str(t.get("customer_name") or deal_id)
        currency = str(t.get("currency") or "USD").upper()
        value = (
            _to_float(t.get("total_contract_value"))
            or _to_float(t.get("annual_recurring_revenue"))
            or _to_float(t.get("minimum_annual_commitment"))
        )
        auto_renew = bool(t.get("auto_renew") is True)
        end_raw = t.get("end_date")
        notice_days = int(t["renewal_notice_days"]) if t.get("renewal_notice_days") is not None else None

        if not auto_renew or not end_raw:
            alerts.append(
                RenewalAlert(
                    deal_id=deal_id,
                    customer_name=customer,
                    currency=currency,
                    value_at_risk=0.0,
                    auto_renew=auto_renew,
                    end_date=str(end_raw) if end_raw else None,
                    renewal_notice_days=notice_days,
                    urgency="SAFE",
                    action_note="Non-auto-renewing or missing end date; no silent lock-in risk.",
                )
            )
            continue

        try:
            end_dt = date.fromisoformat(str(end_raw))
        except ValueError:
            continue

        deadline = end_dt - timedelta(days=notice_days or 30)
        days_left = (deadline - today).days

        if days_left < 0:
            urgency: UrgencyLevel = "EXPIRED"
            note = f"Cancellation notice window closed {abs(days_left)} day(s) ago ({deadline.isoformat()})."
        elif days_left <= 30:
            urgency = "CRITICAL"
            note = f"Cancel/renegotiate within {days_left} day(s) (by {deadline.isoformat()}) to avoid auto-renewal."
        elif days_left <= 60:
            urgency = "WARNING"
            note = f"Notice deadline approaches in {days_left} day(s) ({deadline.isoformat()})."
        elif days_left <= 90:
            urgency = "UPCOMING"
            note = f"Schedule renewal review ahead of {deadline.isoformat()} ({days_left} days left)."
        else:
            urgency = "SAFE"
            note = f"{days_left} day(s) until notice deadline ({deadline.isoformat()})."

        alerts.append(
            RenewalAlert(
                deal_id=deal_id,
                customer_name=customer,
                currency=currency,
                value_at_risk=round(value, 2),
                auto_renew=True,
                end_date=end_dt.isoformat(),
                renewal_notice_days=notice_days,
                notice_deadline_date=deadline.isoformat(),
                days_until_deadline=days_left,
                urgency=urgency,
                action_note=note,
            )
        )

    urgency_order = {"CRITICAL": 0, "WARNING": 1, "UPCOMING": 2, "EXPIRED": 3, "SAFE": 4}
    alerts.sort(
        key=lambda a: (
            urgency_order[a.urgency],
            a.days_until_deadline if a.days_until_deadline is not None else 9999,
        )
    )
    at_risk = round(
        sum(a.value_at_risk for a in alerts if a.urgency in ("CRITICAL", "WARNING", "UPCOMING")),
        2,
    )
    critical = sum(1 for a in alerts if a.urgency == "CRITICAL")

    return RenewalRadarReport(
        as_of_date=today.isoformat(),
        total_deals_scanned=len(deals),
        total_value_at_risk=at_risk,
        critical_count=critical,
        alerts=alerts,
    )
