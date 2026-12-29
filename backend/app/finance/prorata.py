"""Exact deterministic financial calculators for B2B SaaS contracts.

Zero floating-point drift: uses `Decimal` rounded with `ROUND_HALF_UP` to 2 decimals.
Covers:
1. Mid-term pro-rata amendment billing (unused old-rate credit + new-rate charge + net catch-up).
2. Multi-year ramp schedules with optional annual uplift / escalator percentages.
3. Graduated & volume usage-tier invoice simulation with minimum commitment true-up.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal, Optional

from pydantic import BaseModel, Field

_Q2 = Decimal("0.01")


def _money(val: Decimal) -> Decimal:
    return val.quantize(_Q2, rounding=ROUND_HALF_UP)


class ProrataRequest(BaseModel):
    term_start: date
    term_end: date
    amendment_effective_date: date
    old_annual_amount: Decimal = Field(..., ge=0)
    new_annual_amount: Decimal = Field(..., ge=0)
    currency: str = "USD"
    already_billed_amount: Optional[Decimal] = Field(default=None, ge=0)


class ProrataBreakdown(BaseModel):
    currency: str
    term_start: date
    term_end: date
    amendment_effective_date: date
    total_term_days: int
    days_at_old_rate: int
    days_at_new_rate: int
    old_daily_rate: float
    new_daily_rate: float
    old_period_earned: float
    new_period_charge: float
    unused_old_rate_credit: float
    blended_term_total: float
    already_billed: float
    net_catchup_invoice: float
    annualized_delta: float
    explanation: str


def compute_prorata_amendment(req: ProrataRequest) -> ProrataBreakdown:
    """Calculate exact day-count pro-rata billing for a mid-term amendment."""
    if req.term_end < req.term_start:
        raise ValueError("term_end must be on or after term_start.")

    total_days = (req.term_end - req.term_start).days + 1
    if req.amendment_effective_date <= req.term_start:
        days_old = 0
        days_new = total_days
    elif req.amendment_effective_date > req.term_end:
        days_old = total_days
        days_new = 0
    else:
        days_old = (req.amendment_effective_date - req.term_start).days
        days_new = total_days - days_old

    old_daily = req.old_annual_amount / Decimal(total_days)
    new_daily = req.new_annual_amount / Decimal(total_days)

    old_earned = _money(old_daily * Decimal(days_old))
    new_charge = _money(new_daily * Decimal(days_new))
    unused_credit = _money(old_daily * Decimal(days_new))
    blended_total = _money(old_earned + new_charge)
    already_billed = _money(
        req.already_billed_amount if req.already_billed_amount is not None else req.old_annual_amount
    )
    net_catchup = _money(blended_total - already_billed)
    annual_delta = _money(req.new_annual_amount - req.old_annual_amount)

    direction = "additional invoice" if net_catchup >= 0 else "credit memo"
    explanation = (
        f"{days_old} day(s) at {req.currency} {req.old_annual_amount:,.2f}/yr ({old_earned:,.2f}) "
        f"+ {days_new} day(s) at {req.currency} {req.new_annual_amount:,.2f}/yr ({new_charge:,.2f}) "
        f"= blended total {req.currency} {blended_total:,.2f}. "
        f"Against {req.currency} {already_billed:,.2f} already billed, issue a {direction} "
        f"of {req.currency} {abs(net_catchup):,.2f}."
    )

    return ProrataBreakdown(
        currency=req.currency.upper(),
        term_start=req.term_start,
        term_end=req.term_end,
        amendment_effective_date=req.amendment_effective_date,
        total_term_days=total_days,
        days_at_old_rate=days_old,
        days_at_new_rate=days_new,
        old_daily_rate=float(old_daily.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
        new_daily_rate=float(new_daily.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)),
        old_period_earned=float(old_earned),
        new_period_charge=float(new_charge),
        unused_old_rate_credit=float(unused_credit),
        blended_term_total=float(blended_total),
        already_billed=float(already_billed),
        net_catchup_invoice=float(net_catchup),
        annualized_delta=float(annual_delta),
        explanation=explanation,
    )


def default_prorata_for_validation(
    validation: object,
    amendment_effective_date: Optional[date] = None,
    new_annual_amount: Optional[Decimal] = None,
    old_annual_amount: Optional[Decimal] = None,
) -> ProrataBreakdown:
    """Build a default mid-term pro-rata calculation directly from a deal's ValidationReport."""
    t = getattr(validation, "resolved_terms", {}) or {}
    conflicts = getattr(validation, "conflicts", []) or []
    start = date.fromisoformat(str(t.get("effective_date") or "2026-02-01"))
    end = date.fromisoformat(str(t.get("end_date") or "2027-01-31"))
    currency = str(t.get("currency") or "USD")
    tcv_conflict = next((c for c in conflicts if c.field_name == "total_contract_value"), None)
    if tcv_conflict:
        old_amt = Decimal(str(tcv_conflict.lower_value))
        new_amt = Decimal(str(tcv_conflict.higher_value))
        default_eff = date(start.year, min(12, start.month + 1), 15) if start.month < 12 else start
    else:
        amt = Decimal(
            str(
                t.get("total_contract_value")
                or t.get("annual_recurring_revenue")
                or t.get("minimum_annual_commitment")
                or 50000
            )
        )
        old_amt = amt
        new_amt = amt
        default_eff = start
    return compute_prorata_amendment(
        ProrataRequest(
            term_start=start,
            term_end=end,
            amendment_effective_date=amendment_effective_date or default_eff,
            old_annual_amount=old_annual_amount if old_annual_amount is not None else old_amt,
            new_annual_amount=new_annual_amount if new_annual_amount is not None else new_amt,
            currency=currency,
        )
    )


class RampRequest(BaseModel):
    base_annual_amount: Decimal = Field(..., ge=0)
    years: int = Field(default=3, ge=1, le=10)
    annual_uplift_percent: Decimal = Field(default=Decimal("5.0"), ge=0, le=50)
    billing_cycle: Literal["ANNUAL", "QUARTERLY", "MONTHLY"] = "ANNUAL"
    start_year: int = 2026
    currency: str = "USD"


class RampYearRow(BaseModel):
    year_index: int
    calendar_year: int
    annual_amount: float
    per_invoice_amount: float
    invoices_count: int
    cumulative_total: float
    uplift_from_prior_percent: float


class RampScheduleResponse(BaseModel):
    currency: str
    billing_cycle: str
    total_contract_value: float
    average_annual_value: float
    years: list[RampYearRow]


def compute_multi_year_ramp(req: RampRequest) -> RampScheduleResponse:
    """Build a multi-year SaaS ramp schedule with compounding annual uplift."""
    invoices_per_year = {"ANNUAL": 1, "QUARTERLY": 4, "MONTHLY": 12}[req.billing_cycle]
    uplift_mult = Decimal("1") + (req.annual_uplift_percent / Decimal("100"))
    rows: list[RampYearRow] = []
    running = Decimal("0")
    curr_annual = _money(req.base_annual_amount)

    for y in range(1, req.years + 1):
        if y > 1:
            curr_annual = _money(curr_annual * uplift_mult)
        per_inv = _money(curr_annual / Decimal(invoices_per_year))
        running = _money(running + curr_annual)
        rows.append(
            RampYearRow(
                year_index=y,
                calendar_year=req.start_year + y - 1,
                annual_amount=float(curr_annual),
                per_invoice_amount=float(per_inv),
                invoices_count=invoices_per_year,
                cumulative_total=float(running),
                uplift_from_prior_percent=0.0 if y == 1 else float(req.annual_uplift_percent),
            )
        )

    avg_annual = _money(running / Decimal(req.years))
    return RampScheduleResponse(
        currency=req.currency.upper(),
        billing_cycle=req.billing_cycle,
        total_contract_value=float(running),
        average_annual_value=float(avg_annual),
        years=rows,
    )


class UsageTierBracket(BaseModel):
    min_units: int = Field(..., ge=0)
    max_units: Optional[int] = Field(default=None, ge=0)
    unit_price: Decimal = Field(..., ge=0)


class UsageSimulationRequest(BaseModel):
    units_consumed: int = Field(..., ge=0)
    model: Literal["GRADUATED", "VOLUME"] = "GRADUATED"
    minimum_commitment: Decimal = Field(default=Decimal("0"), ge=0)
    tiers: list[UsageTierBracket] = Field(default_factory=list)
    currency: str = "USD"
    unit_label: str = "API call"


class TierChargeRow(BaseModel):
    range_label: str
    units_billed: int
    unit_price: float
    subtotal: float


class UsageSimulationResponse(BaseModel):
    currency: str
    model: str
    units_consumed: int
    usage_subtotal: float
    minimum_commitment: float
    true_up_amount: float
    total_invoice: float
    effective_unit_cost: float
    breakdown: list[TierChargeRow]


DEFAULT_SOYLENT_TIERS: list[UsageTierBracket] = [
    UsageTierBracket(min_units=0, max_units=100_000, unit_price=Decimal("0.010")),
    UsageTierBracket(min_units=100_000, max_units=500_000, unit_price=Decimal("0.008")),
    UsageTierBracket(min_units=500_000, max_units=None, unit_price=Decimal("0.005")),
]


def simulate_usage_invoice(req: UsageSimulationRequest) -> UsageSimulationResponse:
    """Simulate graduated or volume tiered usage billing with minimum commitment true-up."""
    tiers = sorted(req.tiers or DEFAULT_SOYLENT_TIERS, key=lambda t: t.min_units)
    breakdown: list[TierChargeRow] = []
    usage_subtotal = Decimal("0")

    if req.model == "VOLUME":
        matched = tiers[-1]
        for t in tiers:
            if req.units_consumed >= t.min_units and (t.max_units is None or req.units_consumed <= t.max_units):
                matched = t
                break
        usage_subtotal = _money(Decimal(req.units_consumed) * matched.unit_price)
        label = (
            f"{matched.min_units:,}–{matched.max_units:,}"
            if matched.max_units is not None
            else f"{matched.min_units:,}+"
        )
        breakdown.append(
            TierChargeRow(
                range_label=label,
                units_billed=req.units_consumed,
                unit_price=float(matched.unit_price),
                subtotal=float(usage_subtotal),
            )
        )
    else:
        for t in tiers:
            if req.units_consumed <= t.min_units:
                continue
            upper = min(req.units_consumed, t.max_units) if t.max_units is not None else req.units_consumed
            units_in_band = max(0, upper - t.min_units)
            if units_in_band == 0:
                continue
            band_total = _money(Decimal(units_in_band) * t.unit_price)
            usage_subtotal = _money(usage_subtotal + band_total)
            label = (
                f"{t.min_units:,}–{t.max_units:,}"
                if t.max_units is not None
                else f"{t.min_units:,}+"
            )
            breakdown.append(
                TierChargeRow(
                    range_label=label,
                    units_billed=units_in_band,
                    unit_price=float(t.unit_price),
                    subtotal=float(band_total),
                )
            )

    min_commit = _money(req.minimum_commitment)
    true_up = _money(max(Decimal("0"), min_commit - usage_subtotal))
    total_invoice = _money(usage_subtotal + true_up)
    eff_cost = (
        float((total_invoice / Decimal(req.units_consumed)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP))
        if req.units_consumed > 0
        else 0.0
    )

    return UsageSimulationResponse(
        currency=req.currency.upper(),
        model=req.model,
        units_consumed=req.units_consumed,
        usage_subtotal=float(usage_subtotal),
        minimum_commitment=float(min_commit),
        true_up_amount=float(true_up),
        total_invoice=float(total_invoice),
        effective_unit_cost=eff_cost,
        breakdown=breakdown,
    )
