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


def test_cached_sample_validated_returns_defensive_copies():
    from app.api.ai import _cached_sample_validated

    docs1, val1 = _cached_sample_validated("globex_conflict")
    val1.risk_score = 0.0
    docs1[0].doc_type = docs1[0].doc_type.UNKNOWN
    docs2, val2 = _cached_sample_validated("globex_conflict")
    assert val2.risk_score > 0.0
    assert docs2[0].doc_type.value == "MSA"


def test_rate_bucket_pruning_and_mcp_rate_limit():
    from app import guardrails
    from app.api.analyze import _MAX_CACHED_THREADS, _store_pdf_cache
    from app.api.deals import _DEAL_STORE

    guardrails.reset_rate_limits()
    for i in range(guardrails._MAX_RATE_BUCKETS + 5):
        guardrails._RATE_BUCKETS[("test", f"10.0.0.{i}")].append(0.0)
    assert len(guardrails._RATE_BUCKETS) > guardrails._MAX_RATE_BUCKETS

    class _DummyClient:
        host = "127.0.0.9"

    class _DummyReq:
        headers: dict[str, str] = {}
        client = _DummyClient()

    guardrails.enforce_rate_limit(_DummyReq(), "test", max_requests=5, window_seconds=60)
    assert len(guardrails._RATE_BUCKETS) <= guardrails._MAX_RATE_BUCKETS
    guardrails.reset_rate_limits()

    # Verify uploaded deal eviction helper caps _DEAL_STORE entries too
    for idx in range(_MAX_CACHED_THREADS + 2):
        did = f"tmp-upload-{idx}"
        _DEAL_STORE[did] = {"deal_id": did}
        _store_pdf_cache(f"t-{idx}", {"a.pdf": b"%PDF-"}, deal_id=did)
    assert "tmp-upload-0" not in _DEAL_STORE
    # Cleanup test entries
    from app.api.analyze import _evict_thread, _UPLOADED_PDF_CACHE

    for k in list(_UPLOADED_PDF_CACHE.keys()):
        if k.startswith("t-"):
            _evict_thread(k)

    # Verify MCP JSON-RPC rate limit fires HTTP 429 cleanly
    client = TestClient(app)
    statuses = [
        client.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).status_code
        for _ in range(35)
    ]
    assert 429 in statuses
    guardrails.reset_rate_limits()


def test_sample_line_items_use_phrase_level_pdf_bboxes():
    from app.api.deals import _build_grounded_sample_docs

    docs = _build_grounded_sample_docs("initech_math_mismatch")
    assert docs[0].line_items
    for item in docs[0].line_items:
        assert item.evidence is not None
        assert item.evidence.bbox_norm is not None
        # Phrase-level search_for box should be tightly narrower than a full-width page block
        assert (item.evidence.bbox_norm.x1 - item.evidence.bbox_norm.x0) < 0.65
