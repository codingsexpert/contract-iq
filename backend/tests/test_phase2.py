"""Phase 2 deterministic tests: validator, conflict engine, billing config, and LangGraph HITL."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from langgraph.types import Command

from app.graph.workflow import build_contract_workflow
from app.schemas.contract import (
    BillingCycle,
    BoundingBox,
    ClauseEvidence,
    DocumentType,
    ExtractedContractTerms,
    ExtractedField,
    FieldStatus,
    LineItem,
)
from app.validators.engine import generate_billing_config, validate_and_reconcile_deal

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"


def _ev(doc_id: str, doc_type: DocumentType, page: int = 1, conf: float = 0.96) -> ClauseEvidence:
    return ClauseEvidence(
        source_doc_id=doc_id,
        doc_type=doc_type,
        page_number=page,
        bbox_norm=BoundingBox(x0=0.1, y0=0.2, x1=0.8, y1=0.25),
        verbatim_quote="Sample contract clause.",
        confidence=conf,
    )


def _field(name: str, val, doc_id: str, doc_type: DocumentType, page: int = 1, conf: float = 0.96):
    return ExtractedField(
        field_name=name,
        value=val,
        evidence=_ev(doc_id, doc_type, page=page, conf=conf),
    )


def _acme_docs() -> list[ExtractedContractTerms]:
    msa = ExtractedContractTerms(
        source_doc_id="acme_clean_msa.pdf",
        doc_type=DocumentType.MSA,
        vendor_name=_field("vendor_name", "CloudPulse Inc.", "acme_clean_msa.pdf", DocumentType.MSA),
        customer_name=_field("customer_name", "Acme Logistics Corp.", "acme_clean_msa.pdf", DocumentType.MSA),
        effective_date=_field("effective_date", date(2026, 1, 1), "acme_clean_msa.pdf", DocumentType.MSA),
        currency=_field("currency", "USD", "acme_clean_msa.pdf", DocumentType.MSA),
        payment_terms_days=_field("payment_terms_days", 30, "acme_clean_msa.pdf", DocumentType.MSA),
        auto_renew=_field("auto_renew", True, "acme_clean_msa.pdf", DocumentType.MSA),
        renewal_notice_days=_field("renewal_notice_days", 60, "acme_clean_msa.pdf", DocumentType.MSA),
    )
    order = ExtractedContractTerms(
        source_doc_id="acme_clean_order_form.pdf",
        doc_type=DocumentType.ORDER_FORM,
        effective_date=_field("effective_date", date(2026, 1, 1), "acme_clean_order_form.pdf", DocumentType.ORDER_FORM),
        end_date=_field("end_date", date(2026, 12, 31), "acme_clean_order_form.pdf", DocumentType.ORDER_FORM),
        currency=_field("currency", "USD", "acme_clean_order_form.pdf", DocumentType.ORDER_FORM),
        billing_cycle=_field("billing_cycle", BillingCycle.ANNUAL, "acme_clean_order_form.pdf", DocumentType.ORDER_FORM),
        payment_terms_days=_field("payment_terms_days", 30, "acme_clean_order_form.pdf", DocumentType.ORDER_FORM),
        total_contract_value=_field("total_contract_value", Decimal("48000.00"), "acme_clean_order_form.pdf", DocumentType.ORDER_FORM),
        annual_recurring_revenue=_field("annual_recurring_revenue", Decimal("48000.00"), "acme_clean_order_form.pdf", DocumentType.ORDER_FORM),
        line_items=[
            LineItem(
                description="CloudPulse Enterprise Platform",
                quantity=Decimal("40"),
                unit_price=Decimal("1000.00"),
                billing_cycle=BillingCycle.ANNUAL,
                annual_amount=Decimal("40000.00"),
            ),
            LineItem(
                description="Dedicated Onboarding Package",
                quantity=Decimal("1"),
                unit_price=Decimal("8000.00"),
                billing_cycle=BillingCycle.ANNUAL,
                annual_amount=Decimal("8000.00"),
            ),
        ],
    )
    return [msa, order]


def test_clean_deal_passes_validation_with_zero_risk():
    report = validate_and_reconcile_deal("acme_clean", _acme_docs())
    assert report.requires_human_review is False
    assert report.should_retry_extraction is False
    assert report.risk_score == 0.0
    assert report.conflicts == []
    assert report.issues == []
    assert report.resolved_terms["total_contract_value"] == 48000.0


def test_globex_detects_cross_doc_conflicts_and_applies_precedence():
    msa = ExtractedContractTerms(
        source_doc_id="globex_conflict_msa.pdf",
        doc_type=DocumentType.MSA,
        vendor_name=_field("vendor_name", "DataForge Systems", "globex_conflict_msa.pdf", DocumentType.MSA),
        customer_name=_field("customer_name", "Globex Manufacturing Ltd.", "globex_conflict_msa.pdf", DocumentType.MSA),
        effective_date=_field("effective_date", date(2026, 2, 1), "globex_conflict_msa.pdf", DocumentType.MSA),
        currency=_field("currency", "USD", "globex_conflict_msa.pdf", DocumentType.MSA),
        payment_terms_days=_field("payment_terms_days", 30, "globex_conflict_msa.pdf", DocumentType.MSA),
        auto_renew=_field("auto_renew", True, "globex_conflict_msa.pdf", DocumentType.MSA),
        renewal_notice_days=_field("renewal_notice_days", 60, "globex_conflict_msa.pdf", DocumentType.MSA),
    )
    order = ExtractedContractTerms(
        source_doc_id="globex_conflict_order_form.pdf",
        doc_type=DocumentType.ORDER_FORM,
        billing_cycle=_field("billing_cycle", BillingCycle.ANNUAL, "globex_conflict_order_form.pdf", DocumentType.ORDER_FORM),
        payment_terms_days=_field("payment_terms_days", 60, "globex_conflict_order_form.pdf", DocumentType.ORDER_FORM),
        renewal_notice_days=_field("renewal_notice_days", 30, "globex_conflict_order_form.pdf", DocumentType.ORDER_FORM),
        total_contract_value=_field("total_contract_value", Decimal("50000.00"), "globex_conflict_order_form.pdf", DocumentType.ORDER_FORM),
    )
    amendment = ExtractedContractTerms(
        source_doc_id="globex_conflict_amendment.pdf",
        doc_type=DocumentType.AMENDMENT,
        total_contract_value=_field("total_contract_value", Decimal("71250.00"), "globex_conflict_amendment.pdf", DocumentType.AMENDMENT),
    )

    # Deliberately pass out of order to verify precedence sorting
    report = validate_and_reconcile_deal("globex_conflict", [amendment, order, msa])
    conflict_fields = {c.field_name for c in report.conflicts}
    assert conflict_fields == {"payment_terms_days", "renewal_notice_days", "total_contract_value"}
    assert report.resolved_terms["payment_terms_days"] == 60
    assert report.resolved_terms["renewal_notice_days"] == 30
    assert report.resolved_terms["total_contract_value"] == 71250.0
    assert report.requires_human_review is True
    assert order.payment_terms_days.status == FieldStatus.CONFLICT


def test_math_mismatch_flags_error_and_requests_retry():
    order = ExtractedContractTerms(
        source_doc_id="initech_math_mismatch_order_form.pdf",
        doc_type=DocumentType.ORDER_FORM,
        customer_name=_field("customer_name", "Initech Solutions", "initech_math_mismatch_order_form.pdf", DocumentType.ORDER_FORM),
        effective_date=_field("effective_date", date(2026, 4, 1), "initech_math_mismatch_order_form.pdf", DocumentType.ORDER_FORM),
        end_date=_field("end_date", date(2027, 3, 31), "initech_math_mismatch_order_form.pdf", DocumentType.ORDER_FORM),
        currency=_field("currency", "USD", "initech_math_mismatch_order_form.pdf", DocumentType.ORDER_FORM),
        billing_cycle=_field("billing_cycle", BillingCycle.ANNUAL, "initech_math_mismatch_order_form.pdf", DocumentType.ORDER_FORM),
        payment_terms_days=_field("payment_terms_days", 45, "initech_math_mismatch_order_form.pdf", DocumentType.ORDER_FORM),
        annual_recurring_revenue=_field("annual_recurring_revenue", Decimal("58000.00"), "initech_math_mismatch_order_form.pdf", DocumentType.ORDER_FORM),
        line_items=[
            LineItem(description="Core", quantity=Decimal("1"), unit_price=Decimal("32000.00"), billing_cycle=BillingCycle.ANNUAL, annual_amount=Decimal("32000.00")),
            LineItem(description="SLA", quantity=Decimal("1"), unit_price=Decimal("12000.00"), billing_cycle=BillingCycle.ANNUAL, annual_amount=Decimal("12000.00")),
            LineItem(description="API", quantity=Decimal("2"), unit_price=Decimal("4000.00"), billing_cycle=BillingCycle.ANNUAL, annual_amount=Decimal("8000.00")),
        ],
    )
    report = validate_and_reconcile_deal("initech", [order])
    assert report.should_retry_extraction is True
    assert any(i.rule == "line_items_sum_equals_arr" for i in report.issues)


def test_low_confidence_and_missing_mandatory_fields():
    doc = ExtractedContractTerms(
        source_doc_id="sparse.pdf",
        doc_type=DocumentType.ORDER_FORM,
        customer_name=_field("customer_name", "Mystery Co.", "sparse.pdf", DocumentType.ORDER_FORM, conf=0.62),
    )
    report = validate_and_reconcile_deal("sparse", [doc])
    assert doc.customer_name.status == FieldStatus.LOW_CONFIDENCE
    assert report.requires_human_review is True
    assert any(i.rule == "missing_mandatory_field" for i in report.issues)
    assert any(i.rule == "missing_monetary_value" for i in report.issues)


def test_generate_billing_config_annual_and_monthly_schedules():
    docs = _acme_docs()
    report = validate_and_reconcile_deal("acme_clean", docs)
    annual_cfg = generate_billing_config("acme_clean", docs, report, approved_by="mukesh")
    assert len(annual_cfg.schedule) == 1
    assert annual_cfg.schedule[0].amount == Decimal("48000.00")
    assert annual_cfg.stripe_payload["items"][0]["unit_amount_cents"] == 100000

    monthly_cfg = generate_billing_config(
        "acme_clean",
        docs,
        report,
        human_overrides={"billing_cycle": "MONTHLY"},
        approved_by="mukesh",
    )
    assert len(monthly_cfg.schedule) == 12
    assert monthly_cfg.schedule[0].amount == Decimal("4000.00")


def test_langgraph_retry_hitl_interrupt_and_resume_approve():
    calls = []

    def fake_extractor(parsed_doc, pdf_bytes, force_pro, feedback):
        calls.append((parsed_doc.filename, force_pro, bool(feedback)))
        if not force_pro:
            # First pass has an intentional math mismatch to trigger 1 retry.
            return (
                ExtractedContractTerms(
                    source_doc_id=parsed_doc.filename,
                    doc_type=DocumentType.ORDER_FORM,
                    customer_name=_field("customer_name", "Initech", parsed_doc.filename, DocumentType.ORDER_FORM),
                    effective_date=_field("effective_date", date(2026, 4, 1), parsed_doc.filename, DocumentType.ORDER_FORM),
                    currency=_field("currency", "USD", parsed_doc.filename, DocumentType.ORDER_FORM),
                    billing_cycle=_field("billing_cycle", BillingCycle.ANNUAL, parsed_doc.filename, DocumentType.ORDER_FORM),
                    payment_terms_days=_field("payment_terms_days", 45, parsed_doc.filename, DocumentType.ORDER_FORM),
                    annual_recurring_revenue=_field("annual_recurring_revenue", Decimal("58000.00"), parsed_doc.filename, DocumentType.ORDER_FORM),
                    line_items=[
                        LineItem(description="Core", quantity=Decimal("1"), unit_price=Decimal("52000.00"), billing_cycle=BillingCycle.ANNUAL, annual_amount=Decimal("52000.00")),
                    ],
                ),
                "gemini-2.5-flash",
            )
        # Retry pass fixes the number cleanly.
        return (
            ExtractedContractTerms(
                source_doc_id=parsed_doc.filename,
                doc_type=DocumentType.ORDER_FORM,
                customer_name=_field("customer_name", "Initech", parsed_doc.filename, DocumentType.ORDER_FORM),
                effective_date=_field("effective_date", date(2026, 4, 1), parsed_doc.filename, DocumentType.ORDER_FORM),
                currency=_field("currency", "USD", parsed_doc.filename, DocumentType.ORDER_FORM),
                billing_cycle=_field("billing_cycle", BillingCycle.ANNUAL, parsed_doc.filename, DocumentType.ORDER_FORM),
                payment_terms_days=_field("payment_terms_days", 45, parsed_doc.filename, DocumentType.ORDER_FORM),
                annual_recurring_revenue=_field("annual_recurring_revenue", Decimal("52000.00"), parsed_doc.filename, DocumentType.ORDER_FORM),
                line_items=[
                    LineItem(description="Core", quantity=Decimal("1"), unit_price=Decimal("52000.00"), billing_cycle=BillingCycle.ANNUAL, annual_amount=Decimal("52000.00")),
                ],
            ),
            "gemini-2.5-pro",
        )

    workflow = build_contract_workflow(extractor_fn=fake_extractor)
    pdf_bytes = (SAMPLE_DIR / "initech_math_mismatch_order_form.pdf").read_bytes()
    config = {"configurable": {"thread_id": "test-thread-1"}}

    # First run retries once via Pro, then pauses at HITL interrupt.
    paused = workflow.invoke(
        {"deal_id": "initech", "raw_files": [("initech_math_mismatch_order_form.pdf", pdf_bytes)]},
        config=config,
    )
    assert paused["retry_count"] == 1
    assert paused["models_used"] == ["gemini-2.5-flash", "gemini-2.5-pro"]
    assert "__interrupt__" in paused
    assert any(force_pro for _, force_pro, _ in calls)

    # Human approves with override on payment terms.
    resumed = workflow.invoke(
        Command(resume={"action": "APPROVE", "approved_by": "mukesh", "overrides": {"payment_terms_days": 30}}),
        config=config,
    )
    assert resumed["status"] == "APPROVED"
    assert resumed["billing_config"].payment_terms_days == 30
    assert resumed["billing_config"].annual_recurring_revenue == Decimal("52000.00")


def test_langgraph_reject_skips_billing_config():
    def clean_extractor(parsed_doc, pdf_bytes, force_pro, feedback):
        return _acme_docs()[1], "gemini-2.5-flash"

    workflow = build_contract_workflow(extractor_fn=clean_extractor)
    pdf_bytes = (SAMPLE_DIR / "acme_clean_order_form.pdf").read_bytes()
    config = {"configurable": {"thread_id": "test-thread-reject"}}

    workflow.invoke(
        {"deal_id": "acme", "raw_files": [("acme_clean_order_form.pdf", pdf_bytes)]},
        config=config,
    )
    resumed = workflow.invoke(
        Command(resume={"action": "REJECT", "approved_by": "mukesh"}),
        config=config,
    )
    assert resumed["status"] == "REJECTED"
    assert resumed.get("billing_config") is None
