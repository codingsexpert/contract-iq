"""Regression tests for P0/P1/P2 audit hardening fixes."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from app.exports.memo import generate_approval_memo_pdf
from app.integrations.stripe_sandbox import sync_deal_to_stripe
from app.schemas.contract import BillingCycle, DocumentType, ExtractedContractTerms, ExtractedField
from app.schemas.validation import ValidationReport
from app.security.audit_ledger import AuditChainVerification, stamp_audit_entry, verify_audit_chain
from app.validators.engine import generate_billing_config
from evals.llm_judge import check_regression_gate, deterministic_judge


def test_memo_pdf_escapes_xml_special_chars():
    val = ValidationReport(
        deal_id="att_deal",
        requires_human_review=False,
        should_retry_extraction=False,
        risk_score=0.1,
        issues=[],
        conflicts=[],
        resolved_terms={
            "customer_name": "AT&T <Enterprise> & Co.",
            "vendor_name": "R&D Billing",
            "currency": "USD",
            "billing_cycle": "ANNUAL",
            "payment_terms_days": 30,
            "total_contract_value": 10000,
        },
    )
    doc = ExtractedContractTerms(source_doc_id="a&b<1>.pdf", doc_type=DocumentType.MSA, page_count=1)
    chain = AuditChainVerification(
        deal_id="att_deal",
        valid=True,
        entries_checked=0,
        head_hash="0" * 64,
        reason="ok",
    )
    pdf = generate_approval_memo_pdf(
        deal_id="att_deal",
        status="APPROVED",
        documents=[doc],
        validation=val,
        chain_verification=chain,
        risk_traps=[{"risk_level": "HIGH", "rule": "cap<1>", "explanation": "A & B < C"}],
    )
    assert pdf.startswith(b"%PDF-")


def test_audit_chain_rejects_blanked_hashes_and_uses_max_seq():
    e1 = stamp_audit_entry(
        {"deal_id": "d", "action": "ANALYZE", "actor": "sys", "created_at": "2026-01-01T00:00:00Z"},
        [],
    )
    tampered = dict(e1)
    tampered["row_hash"] = ""
    tampered["prev_hash"] = ""
    res = verify_audit_chain("d", [tampered])
    assert res.valid is False

    # Sequence strictly increments above max(seq) even if prior rows were sparse
    e_next = stamp_audit_entry(
        {"deal_id": "d", "action": "APPROVE", "actor": "u", "created_at": "2026-01-01T01:00:00Z"},
        [{**e1, "seq": 5}],
    )
    assert e_next["seq"] == 6


def test_semi_annual_and_penny_rounding_reconcile_exact():
    doc = ExtractedContractTerms(
        source_doc_id="o.pdf",
        doc_type=DocumentType.ORDER_FORM,
        page_count=1,
        billing_cycle=ExtractedField(field_name="billing_cycle", value=BillingCycle.SEMI_ANNUAL),
        total_contract_value=ExtractedField(field_name="total_contract_value", value=Decimal("100.01")),
    )
    val = ValidationReport(
        deal_id="d",
        requires_human_review=False,
        should_retry_extraction=False,
        risk_score=0.0,
        issues=[],
        conflicts=[],
        resolved_terms={
            "billing_cycle": "SEMI_ANNUAL",
            "total_contract_value": 100.01,
            "currency": "USD",
            "payment_terms_days": 30,
        },
    )
    cfg = generate_billing_config("d", [doc], val)
    assert len(cfg.schedule) == 2
    assert sum(r.amount for r in cfg.schedule) == Decimal("100.01")

    doc_q = doc.model_copy(update={"billing_cycle": ExtractedField(field_name="billing_cycle", value=BillingCycle.QUARTERLY)})
    val_q = val.model_copy(update={"resolved_terms": {**val.resolved_terms, "billing_cycle": "QUARTERLY"}})
    cfg_q = generate_billing_config("d", [doc_q], val_q)
    assert len(cfg_q.schedule) == 4
    assert sum(r.amount for r in cfg_q.schedule) == Decimal("100.01")


def test_stripe_idempotency_key_changes_with_amount_or_customer():
    p1 = {"customer_name": "Acme", "currency": "usd", "days_until_due": 30, "items": [{"unit_amount_cents": 10000, "quantity": 1}]}
    p2 = {"customer_name": "Acme", "currency": "usd", "days_until_due": 30, "items": [{"unit_amount_cents": 20000, "quantity": 1}]}
    r1 = sync_deal_to_stripe("d1", p1)
    r2 = sync_deal_to_stripe("d1", p2)
    assert r1.idempotency_key != r2.idempotency_key


def test_llm_judge_fail_closed_and_no_empty_source_bypass():
    ok, reasons = check_regression_gate({"field_exact_match": 1.0}, baseline_path=Path("/nonexistent/baseline.json"))
    assert ok is False
    assert reasons

    score = deterministic_judge(
        task="Summarize terms",
        source_context="This agreement contains no monetary figures.",
        candidate_output="The total contract value is $99,999 with Net 60 terms.",
    )
    assert score.no_hallucination < 5


def test_generate_billing_config_accepts_formatted_human_overrides():
    doc = ExtractedContractTerms(
        source_doc_id="order.pdf",
        doc_type=DocumentType.ORDER_FORM,
        page_count=1,
    )
    val = ValidationReport(
        deal_id="orion_fmt",
        requires_human_review=False,
        should_retry_extraction=False,
        risk_score=0.0,
        issues=[],
        conflicts=[],
        resolved_terms={
            "customer_name": "Orion Healthcare Pvt. Ltd.",
            "currency": "USD",
            "billing_cycle": "ANNUAL",
            "payment_terms_days": 45,
            "total_contract_value": 50000,
        },
    )
    cfg = generate_billing_config(
        "orion_fmt",
        [doc],
        val,
        human_overrides={
            "total_contract_value": "$90",
            "term_months": "34 months",
            "late_fee_percent": "3.5%",
            "payment_terms_days": "Net 60",
            "renewal_notice_days": "30 days notice",
            "auto_renew": "Yes",
            "billing_cycle": "Semi-Annual",
        },
        approved_by="mukesh@finance.com",
    )
    assert cfg.total_contract_value == Decimal("90")
    assert cfg.payment_terms_days == 60
    assert cfg.renewal_notice_days == 30
    assert cfg.auto_renew is True
    assert cfg.billing_cycle == BillingCycle.SEMI_ANNUAL
    assert len(cfg.schedule) == 2

    cfg_k = generate_billing_config("orion_fmt", [doc], val, human_overrides={"total_contract_value": "$50.5k"})
    assert cfg_k.total_contract_value == Decimal("50500.0")


def test_generate_billing_config_rejects_invalid_numeric_overrides():
    import pytest

    doc = ExtractedContractTerms(source_doc_id="o.pdf", doc_type=DocumentType.ORDER_FORM, page_count=1)
    val = ValidationReport(
        deal_id="bad_ovr",
        requires_human_review=False,
        should_retry_extraction=False,
        risk_score=0.0,
        issues=[],
        conflicts=[],
        resolved_terms={"currency": "USD", "billing_cycle": "ANNUAL", "payment_terms_days": 30},
    )
    with pytest.raises(ValueError, match="Total Contract Value"):
        generate_billing_config("bad_ovr", [doc], val, human_overrides={"total_contract_value": "not-a-number"})
    with pytest.raises(ValueError, match="cannot be negative"):
        generate_billing_config("bad_ovr", [doc], val, human_overrides={"total_contract_value": "-100"})
    with pytest.raises(ValueError, match="Billing Cycle"):
        generate_billing_config("bad_ovr", [doc], val, human_overrides={"billing_cycle": "weekly-ish"})


def test_approve_endpoint_handles_formatted_overrides_and_reapprove():
    from fastapi.testclient import TestClient

    from app.api.deals import _DEAL_STORE
    from app.main import app

    client = TestClient(app)
    doc = ExtractedContractTerms(source_doc_id="orion.pdf", doc_type=DocumentType.ORDER_FORM, page_count=1)
    val = ValidationReport(
        deal_id="upload-reapprove-test",
        requires_human_review=False,
        should_retry_extraction=False,
        risk_score=0.0,
        issues=[],
        conflicts=[],
        resolved_terms={
            "customer_name": "Orion Healthcare Pvt. Ltd.",
            "currency": "USD",
            "billing_cycle": "ANNUAL",
            "payment_terms_days": 45,
            "total_contract_value": 50000,
        },
    )
    _DEAL_STORE["upload-reapprove-test"] = {
        "deal_id": "upload-reapprove-test",
        "documents": [doc],
        "validation": val,
        "status": "NEEDS_REVIEW",
        "billing_config": None,
    }
    try:
        r1 = client.post(
            "/api/v1/deals/upload-reapprove-test-abc123/approve",
            json={
                "action": "APPROVE",
                "approved_by": "mukesh@finance.com",
                "overrides": {
                    "total_contract_value": "$90",
                    "term_months": "34 months",
                    "late_fee_percent": "3.5%",
                },
            },
        )
        assert r1.status_code == 200, r1.text
        assert Decimal(str(r1.json()["billing_config"]["total_contract_value"])) == Decimal("90")

        r2 = client.post(
            "/api/v1/deals/upload-reapprove-test-abc123/approve",
            json={
                "action": "APPROVE",
                "approved_by": "mukesh@finance.com",
                "overrides": {"total_contract_value": "$1,250.50"},
            },
        )
        assert r2.status_code == 200, r2.text
        assert Decimal(str(r2.json()["billing_config"]["total_contract_value"])) == Decimal("1250.50")

        r_bad = client.post(
            "/api/v1/deals/upload-reapprove-test-abc123/approve",
            json={
                "action": "APPROVE",
                "approved_by": "mukesh@finance.com",
                "overrides": {"total_contract_value": "abc"},
            },
        )
        assert r_bad.status_code == 422
        assert "Total Contract Value" in r_bad.json()["detail"]
    finally:
        _DEAL_STORE.pop("upload-reapprove-test", None)
