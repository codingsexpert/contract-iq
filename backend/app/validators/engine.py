"""Pure Python deterministic validation, cross-doc conflict detection, and billing config builder.

Core principle:
- LLMs extract unstructured commercial language.
- This module enforces math, date sanity, mandatory fields, confidence thresholds,
  and legal precedence (MSA < ORDER_FORM < AMENDMENT) with zero hallucinations.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from app.schemas.contract import (
    BillingCycle,
    DocumentType,
    ExtractedContractTerms,
    ExtractedField,
    FieldStatus,
)
from app.schemas.validation import (
    BillingConfig,
    BillingScheduleEntry,
    ConflictIssue,
    ValidationIssue,
    ValidationReport,
    ValidationSeverity,
)

_LOW_CONFIDENCE_THRESHOLD = 0.80
_MATH_TOLERANCE = Decimal("0.01")

_RECONCILABLE_FIELDS = [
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

_MANDATORY_BILLING_FIELDS = [
    "customer_name",
    "effective_date",
    "billing_cycle",
    "payment_terms_days",
    "currency",
]


def _serialize_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, BillingCycle):
        return value.value
    return value


def _values_equal(a: Any, b: Any) -> bool:
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return abs(a - b) <= _MATH_TOLERANCE
    if isinstance(a, str) and isinstance(b, str):
        return a.strip().lower() == b.strip().lower()
    return a == b


def _get_field(doc: ExtractedContractTerms, field_name: str) -> Optional[ExtractedField]:
    return getattr(doc, field_name, None)


def _check_single_document(doc: ExtractedContractTerms) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    # 1. Confidence checks on every populated field
    for field_name in _RECONCILABLE_FIELDS:
        field = _get_field(doc, field_name)
        if field is None or field.effective_value is None:
            continue
        conf = field.evidence.confidence if field.evidence else 1.0
        if conf < _LOW_CONFIDENCE_THRESHOLD:
            field.status = FieldStatus.LOW_CONFIDENCE
            issues.append(
                ValidationIssue(
                    rule="low_confidence",
                    severity=ValidationSeverity.WARNING,
                    message=f"{field_name} has low extraction confidence ({conf:.2f} < {_LOW_CONFIDENCE_THRESHOLD:.2f}).",
                    source_doc_id=doc.source_doc_id,
                    field_name=field_name,
                    expected=f">= {_LOW_CONFIDENCE_THRESHOLD:.2f}",
                    actual=round(conf, 3),
                )
            )

    # 2. Date sanity checks
    eff_field = doc.effective_date
    end_field = doc.end_date
    if eff_field and end_field and eff_field.effective_value and end_field.effective_value:
        if end_field.effective_value <= eff_field.effective_value:
            issues.append(
                ValidationIssue(
                    rule="end_date_after_effective_date",
                    severity=ValidationSeverity.ERROR,
                    message=(
                        f"end_date ({end_field.effective_value}) must be after "
                        f"effective_date ({eff_field.effective_value})."
                    ),
                    source_doc_id=doc.source_doc_id,
                    field_name="end_date",
                    expected=f"> {eff_field.effective_value.isoformat()}",
                    actual=end_field.effective_value.isoformat(),
                )
            )

    # 3. Auto-renew notice sanity
    if doc.auto_renew and doc.auto_renew.effective_value is True:
        notice = doc.renewal_notice_days.effective_value if doc.renewal_notice_days else None
        if notice is not None and (notice <= 0 or notice >= 365):
            issues.append(
                ValidationIssue(
                    rule="renewal_notice_window_sanity",
                    severity=ValidationSeverity.WARNING,
                    message=f"renewal_notice_days ({notice}) is outside typical (1..364) range.",
                    source_doc_id=doc.source_doc_id,
                    field_name="renewal_notice_days",
                    expected="1..364",
                    actual=notice,
                )
            )

    # 4. Line-item math checks
    if doc.line_items:
        line_sum = Decimal("0")
        has_annual = False
        for idx, item in enumerate(doc.line_items):
            if (
                item.quantity is not None
                and item.unit_price is not None
                and item.annual_amount is not None
                and item.billing_cycle in (None, BillingCycle.ANNUAL)
            ):
                expected_item = item.quantity * item.unit_price
                if abs(expected_item - item.annual_amount) > _MATH_TOLERANCE:
                    issues.append(
                        ValidationIssue(
                            rule="line_item_qty_times_price",
                            severity=ValidationSeverity.ERROR,
                            message=(
                                f"Line item '{item.description}' mismatch: "
                                f"{item.quantity} * {item.unit_price} = {expected_item}, "
                                f"stated annual_amount = {item.annual_amount}."
                            ),
                            source_doc_id=doc.source_doc_id,
                            field_name=f"line_items[{idx}].annual_amount",
                            expected=float(expected_item),
                            actual=float(item.annual_amount),
                        )
                    )
            if item.annual_amount is not None:
                line_sum += item.annual_amount
                has_annual = True

        if has_annual:
            arr_field = doc.annual_recurring_revenue or doc.total_contract_value
            if arr_field and arr_field.effective_value is not None:
                stated = Decimal(str(arr_field.effective_value))
                if abs(line_sum - stated) > _MATH_TOLERANCE:
                    rule_name = (
                        "line_items_sum_equals_arr"
                        if doc.annual_recurring_revenue
                        else "line_items_sum_equals_tcv"
                    )
                    issues.append(
                        ValidationIssue(
                            rule=rule_name,
                            severity=ValidationSeverity.ERROR,
                            message=(
                                f"Math mismatch: sum(line_items.annual_amount) = {line_sum:.2f}, "
                                f"but stated {arr_field.field_name} = {stated:.2f} "
                                f"(diff = {abs(line_sum - stated):.2f})."
                            ),
                            source_doc_id=doc.source_doc_id,
                            field_name=arr_field.field_name,
                            expected=float(line_sum),
                            actual=float(stated),
                        )
                    )

    return issues


def validate_and_reconcile_deal(
    deal_id: str,
    documents: list[ExtractedContractTerms],
) -> ValidationReport:
    """Validate all documents in a deal and detect cross-document conflicts.

    Documents are ordered by legal precedence: MSA (1) < ORDER_FORM (2) < AMENDMENT (3).
    """
    ordered = sorted(documents, key=lambda d: d.doc_type.precedence_rank)
    issues: list[ValidationIssue] = []
    conflicts: list[ConflictIssue] = []
    resolved_terms: dict[str, Any] = {}
    winners: dict[str, tuple[ExtractedContractTerms, ExtractedField]] = {}

    for doc in ordered:
        issues.extend(_check_single_document(doc))

        for field_name in _RECONCILABLE_FIELDS:
            field = _get_field(doc, field_name)
            if field is None or field.effective_value is None:
                continue

            if field_name in winners:
                prev_doc, prev_field = winners[field_name]
                if not _values_equal(prev_field.effective_value, field.effective_value):
                    note = (
                        f"{doc.source_doc_id} ({doc.doc_type.value}) overrides "
                        f"{prev_doc.source_doc_id} ({prev_doc.doc_type.value}): "
                        f"{_serialize_value(prev_field.effective_value)} -> "
                        f"{_serialize_value(field.effective_value)}."
                    )
                    field.status = FieldStatus.CONFLICT
                    field.conflict_note = note
                    prev_field.status = FieldStatus.CONFLICT
                    prev_field.conflict_note = note

                    conflicts.append(
                        ConflictIssue(
                            field_name=field_name,
                            lower_doc_id=prev_doc.source_doc_id,
                            lower_doc_type=prev_doc.doc_type,
                            lower_value=_serialize_value(prev_field.effective_value),
                            lower_page=prev_field.evidence.page_number if prev_field.evidence else None,
                            higher_doc_id=doc.source_doc_id,
                            higher_doc_type=doc.doc_type,
                            higher_value=_serialize_value(field.effective_value),
                            higher_page=field.evidence.page_number if field.evidence else None,
                            recommended_value=_serialize_value(field.effective_value),
                            note=note,
                        )
                    )

            winners[field_name] = (doc, field)
            resolved_terms[field_name] = _serialize_value(field.effective_value)

    # Mandatory billing field checks across the reconciled deal
    for mandatory in _MANDATORY_BILLING_FIELDS:
        if mandatory not in resolved_terms:
            issues.append(
                ValidationIssue(
                    rule="missing_mandatory_field",
                    severity=ValidationSeverity.ERROR,
                    message=f"Mandatory billing field '{mandatory}' is missing across all documents.",
                    field_name=mandatory,
                )
            )

    if (
        "total_contract_value" not in resolved_terms
        and "annual_recurring_revenue" not in resolved_terms
        and "minimum_annual_commitment" not in resolved_terms
    ):
        issues.append(
            ValidationIssue(
                rule="missing_monetary_value",
                severity=ValidationSeverity.ERROR,
                message=(
                    "At least one monetary value (total_contract_value, "
                    "annual_recurring_revenue, or minimum_annual_commitment) is required."
                ),
                field_name="total_contract_value",
            )
        )

    # Risk score heuristic (0.0 clean -> 1.0 high risk)
    error_count = sum(1 for i in issues if i.severity == ValidationSeverity.ERROR)
    warning_count = sum(1 for i in issues if i.severity == ValidationSeverity.WARNING)
    risk_score = min(1.0, round(error_count * 0.30 + len(conflicts) * 0.20 + warning_count * 0.10, 2))

    # Retry extraction once if deterministic math/date errors occur
    retryable_rules = {
        "line_item_qty_times_price",
        "line_items_sum_equals_arr",
        "line_items_sum_equals_tcv",
        "end_date_after_effective_date",
    }
    should_retry = any(i.rule in retryable_rules for i in issues)
    requires_review = error_count > 0 or len(conflicts) > 0 or warning_count > 0

    return ValidationReport(
        deal_id=deal_id,
        requires_human_review=requires_review,
        should_retry_extraction=should_retry,
        risk_score=risk_score,
        issues=issues,
        conflicts=conflicts,
        resolved_terms=resolved_terms,
    )


def generate_billing_config(
    deal_id: str,
    documents: list[ExtractedContractTerms],
    validation: ValidationReport,
    human_overrides: Optional[dict[str, Any]] = None,
    approved_by: str = "human-reviewer",
) -> BillingConfig:
    """Build final approved BillingConfig and Stripe-compatible payload."""
    terms = dict(validation.resolved_terms)
    if human_overrides:
        terms.update(human_overrides)

    ordered = sorted(documents, key=lambda d: d.doc_type.precedence_rank)
    line_items = []
    for doc in reversed(ordered):
        if doc.line_items:
            line_items = doc.line_items
            break

    raw_cycle = terms.get("billing_cycle", BillingCycle.ANNUAL.value)
    billing_cycle = (
        raw_cycle if isinstance(raw_cycle, BillingCycle) else BillingCycle(raw_cycle)
    )
    currency = str(terms.get("currency") or "USD").upper()
    payment_terms_days = int(terms.get("payment_terms_days") or 30)

    tcv = Decimal(str(terms["total_contract_value"])) if terms.get("total_contract_value") is not None else None
    arr = Decimal(str(terms["annual_recurring_revenue"])) if terms.get("annual_recurring_revenue") is not None else None
    min_commit = (
        Decimal(str(terms["minimum_annual_commitment"]))
        if terms.get("minimum_annual_commitment") is not None
        else None
    )

    primary_amount = tcv or arr or min_commit or Decimal("0")
    schedule: list[BillingScheduleEntry] = []

    if billing_cycle == BillingCycle.MONTHLY or billing_cycle == BillingCycle.USAGE_BASED:
        monthly_amt = (primary_amount / Decimal("12")).quantize(Decimal("0.01"))
        for month in range(1, 13):
            schedule.append(
                BillingScheduleEntry(
                    period_index=month,
                    label=f"Month {month} Invoice",
                    amount=monthly_amt,
                    currency=currency,
                    payment_terms_days=payment_terms_days,
                )
            )
    elif billing_cycle == BillingCycle.QUARTERLY:
        q_amt = (primary_amount / Decimal("4")).quantize(Decimal("0.01"))
        for q in range(1, 5):
            schedule.append(
                BillingScheduleEntry(
                    period_index=q,
                    label=f"Quarter {q} Invoice",
                    amount=q_amt,
                    currency=currency,
                    payment_terms_days=payment_terms_days,
                )
            )
    else:
        schedule.append(
            BillingScheduleEntry(
                period_index=1,
                label="Annual Upfront Invoice",
                amount=primary_amount.quantize(Decimal("0.01")),
                currency=currency,
                payment_terms_days=payment_terms_days,
            )
        )

    stripe_interval = {
        BillingCycle.MONTHLY: "month",
        BillingCycle.QUARTERLY: "month",
        BillingCycle.SEMI_ANNUAL: "month",
        BillingCycle.ANNUAL: "year",
        BillingCycle.USAGE_BASED: "month",
        BillingCycle.ONE_TIME: "one_time",
    }[billing_cycle]

    stripe_payload = {
        "customer_name": terms.get("customer_name", "Unknown Customer"),
        "currency": currency.lower(),
        "collection_method": "send_invoice",
        "days_until_due": payment_terms_days,
        "billing_cycle_interval": stripe_interval,
        "metadata": {
            "deal_id": deal_id,
            "source_docs": [d.source_doc_id for d in ordered],
            "approved_by": approved_by,
        },
        "items": [
            {
                "description": item.description,
                "quantity": float(item.quantity) if item.quantity is not None else 1,
                "unit_amount_cents": (
                    int((item.unit_price * 100).quantize(Decimal("1")))
                    if item.unit_price is not None
                    else None
                ),
            }
            for item in line_items
        ],
    }

    return BillingConfig(
        deal_id=deal_id,
        customer_name=str(terms.get("customer_name") or "Unknown Customer"),
        vendor_name=terms.get("vendor_name"),
        currency=currency,
        billing_cycle=billing_cycle,
        payment_terms_days=payment_terms_days,
        effective_date=terms.get("effective_date"),
        end_date=terms.get("end_date"),
        auto_renew=terms.get("auto_renew"),
        renewal_notice_days=terms.get("renewal_notice_days"),
        total_contract_value=tcv,
        annual_recurring_revenue=arr,
        minimum_annual_commitment=min_commit,
        line_items=line_items,
        schedule=schedule,
        stripe_payload=stripe_payload,
        approved_by=approved_by,
    )
