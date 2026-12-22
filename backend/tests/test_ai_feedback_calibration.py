"""Tests for Active Learning Feedback Loop and Confidence Calibration."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.calibration import (
    calibrate_deal,
    calibrate_probability,
    compute_brier_and_ece,
    route_band,
)
from app.ai.feedback import FeedbackStore
from app.api.deals import _build_grounded_sample_docs
from app.main import app
from app.schemas.contract import DocumentType


def test_feedback_store_generates_dynamic_few_shot_block():
    fb = FeedbackStore()
    assert fb.get_few_shot_block(DocumentType.ORDER_FORM) == ""
    fb.record_override(
        deal_id="globex_conflict",
        field_name="payment_terms_days",
        model_value=30,
        corrected_value=60,
        doc_type=DocumentType.ORDER_FORM,
        quote_snippet="Payment Terms: Net 60",
        model_confidence=0.92,
        sync_remote=False,
    )
    block = fb.get_few_shot_block(DocumentType.ORDER_FORM)
    assert "payment_terms_days" in block
    assert "30" in block and "60" in block
    assert fb.get_field_error_rates()["payment_terms_days"] > 0
    stats = fb.get_stats()
    assert stats.total_examples == 1
    assert stats.active_few_shot_enabled is True


def test_temperature_calibration_and_routing_bands():
    raw = 0.96
    cal = calibrate_probability(raw, temperature=1.35, field_penalty=0.0, grounded=True)
    assert cal < raw  # temperature > 1 reduces overconfidence
    ungrounded = calibrate_probability(raw, temperature=1.35, grounded=False)
    assert ungrounded < cal

    assert route_band(0.93) == "auto_pass"
    assert route_band(0.82) == "spot_check"
    assert route_band(0.65) == "needs_review"

    brier, ece = compute_brier_and_ece([(0.9, 1), (0.8, 1), (0.2, 0)])
    assert 0.0 <= brier <= 0.1
    assert 0.0 <= ece <= 0.25


def test_calibrate_deal_and_ai_endpoints():
    docs = _build_grounded_sample_docs("globex_conflict")
    fb = FeedbackStore()
    fb.record_override(
        deal_id="globex_conflict",
        field_name="payment_terms_days",
        model_value=30,
        corrected_value=60,
        doc_type=DocumentType.ORDER_FORM,
        sync_remote=False,
    )
    summary = calibrate_deal("globex_conflict", docs, feedback_store=fb)
    assert summary.auto_pass_count + summary.spot_check_count + summary.needs_review_count == len(summary.fields)
    assert any(f.field_name == "payment_terms_days" and f.field_penalty > 0 for f in summary.fields)

    client = TestClient(app)
    res_cal = client.get("/api/v1/ai/calibration/globex_conflict")
    assert res_cal.status_code == 200
    assert res_cal.json()["deal_id"] == "globex_conflict"

    res_fb = client.get("/api/v1/ai/feedback")
    assert res_fb.status_code == 200
    assert "active_few_shot_enabled" in res_fb.json()
