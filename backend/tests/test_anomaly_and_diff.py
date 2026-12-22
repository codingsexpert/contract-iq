"""Tests for Anomaly / Outlier Detection and Semantic Clause Diffing."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.anomaly import detect_deal_anomalies
from app.ai.semantic_diff import compute_semantic_diff, scan_legal_risk_traps
from app.api.deals import _build_grounded_sample_docs
from app.main import app
from app.schemas.contract import DocumentType
from app.validators.engine import validate_and_reconcile_deal


def test_anomaly_detection_flags_globex_net60_outlier():
    sample_ids = ["acme_clean", "globex_conflict", "initech_math_mismatch", "soylent_usage_tiers"]
    loaded = {
        sid: (
            validate_and_reconcile_deal(sid, _build_grounded_sample_docs(sid)),
            _build_grounded_sample_docs(sid),
        )
        for sid in sample_ids
    }
    target_val, target_docs = loaded["globex_conflict"]
    baseline = [(sid, v, d) for sid, (v, d) in loaded.items() if sid != "globex_conflict"]
    report = detect_deal_anomalies("globex_conflict", target_val, target_docs, baseline)
    assert report.baseline_deal_count == 3
    assert any(f.field_name == "payment_terms_days" for f in report.findings)
    assert report.overall_anomaly_score > 0


def test_semantic_diff_detects_supersede_and_risk_traps():
    docs = _build_grounded_sample_docs("globex_conflict")
    report = compute_semantic_diff("globex_conflict", docs, use_live_embeddings=False)
    assert len(report.documents_compared) == 3
    assert len(report.diff_items) >= 1
    assert any(d.status in ("SUPERSEDED", "MODIFIED", "ADDED") for d in report.diff_items)
    assert any(t.rule == "supersedes_clause" for t in report.risk_traps)

    traps = scan_legal_risk_traps([
        (
            "test_msa.pdf",
            DocumentType.MSA,
            1,
            "Fees are non-refundable with an annual price increase of 7% tied to CPI and uncapped overage fees.",
        )
    ])
    rules = {t.rule for t in traps}
    assert {"auto_price_uplift", "cpi_escalator", "uncapped_overage", "non_refundable"}.issubset(rules)


def test_anomaly_and_diff_endpoints():
    client = TestClient(app)
    r_anom = client.get("/api/v1/ai/anomalies/globex_conflict")
    assert r_anom.status_code == 200
    assert r_anom.json()["deal_id"] == "globex_conflict"

    r_diff = client.get("/api/v1/ai/diff/globex_conflict")
    assert r_diff.status_code == 200
    assert len(r_diff.json()["documents_compared"]) == 3
