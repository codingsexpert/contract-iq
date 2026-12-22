"""Tests verifying Phase-V2 AI optimizations."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.calibration import fit_temperature
from app.main import app
from app.rag.chat import _verify_citations
from app.rag.hybrid_retriever import BM25Index
from evals.llm_judge import deterministic_judge


def test_bm25_index_and_billing_query_expansion():
    idx = BM25Index(
        doc_ids=["d1", "d2"],
        docs=[
            "Annual Recurring Revenue is $48,000 with Net 30 invoice terms.",
            "Dedicated onboarding support package.",
        ],
    )
    scores = idx.score_subset("ARR payment", ["d1", "d2"])
    assert scores[0] > scores[1]


def test_citation_verifier_flags_out_of_range_refs():
    ok, bad = _verify_citations("Payment is Net 60 [1] under Order Form [2].", max_index=3)
    assert ok and bad == []
    ok2, bad2 = _verify_citations("Value is $50k [1] and $71k [9].", max_index=3)
    assert not ok2 and bad2 == [9]


def test_fit_temperature_auto_fits_when_enough_observations():
    t_default, fitted_default = fit_temperature([(0.9, 1), (0.8, 0)])
    assert not fitted_default and t_default == 1.35
    obs = [(0.95, 1)] * 6 + [(0.95, 0)] * 6
    t_fit, fitted = fit_temperature(obs)
    assert fitted is True
    assert t_fit > 1.35  # overconfident predictions should increase temperature


def test_judge_catches_fabricated_pct_and_net_terms():
    ctx = "Payment Terms: Net 30. Late fee is 1.5% per month. TCV $48,000.00."
    out = "Payment Terms are Net 90 [1] with a 10% late fee and TCV $48,000.00."
    score = deterministic_judge("Summarize terms", ctx, out)
    assert score.no_hallucination <= 2


def test_unified_insights_endpoint_returns_all_panels():
    client = TestClient(app)
    res = client.get("/api/v1/ai/insights/globex_conflict")
    assert res.status_code == 200
    body = res.json()
    assert body["deal_id"] == "globex_conflict"
    assert "calibration" in body and "anomalies" in body and "diff" in body and "feedback" in body
    assert body["latency_ms"] >= 0
