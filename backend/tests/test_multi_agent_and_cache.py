"""Tests for LangGraph Multi-Agent pipeline and Gemini Context Caching."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.context_cache import GeminiContextCacheManager
from app.api.deals import _build_grounded_sample_docs
from app.graph.multi_agent import run_multi_agent_review
from app.main import app


def test_context_cache_hits_and_tracks_short_docs():
    mgr = GeminiContextCacheManager(ttl_seconds=60)
    name1, status1 = mgr.lookup_or_register("msa_v1.pdf", "short text")
    assert name1 is None and status1 == "below_min_tokens"
    name2, status2 = mgr.lookup_or_register("msa_v1.pdf", "short text")
    assert name2 is None and status2 == "cache_hit"
    stats = mgr.get_stats()
    assert stats.hits == 1
    assert stats.estimated_tokens_saved >= 1


def test_multi_agent_pipeline_verdicts():
    globex_docs = _build_grounded_sample_docs("globex_conflict")
    globex_report = run_multi_agent_review("globex_conflict", globex_docs)
    assert [s.agent for s in globex_report.steps] == [
        "classifier_agent",
        "pricing_table_agent",
        "legal_risk_agent",
        "critic_verifier_agent",
    ]
    assert globex_report.verdict == "NEEDS_HUMAN_REVIEW"
    assert 0.0 <= globex_report.faithfulness_score <= 1.0

    initech_docs = _build_grounded_sample_docs("initech_math_mismatch")
    initech_report = run_multi_agent_review("initech_math_mismatch", initech_docs)
    pricing_step = next(s for s in initech_report.steps if s.agent == "pricing_table_agent")
    assert pricing_step.status == "FLAGGED"

    acme_docs = _build_grounded_sample_docs("acme_clean")
    acme_report = run_multi_agent_review("acme_clean", acme_docs)
    assert acme_report.verdict in ("PASS", "PASS_WITH_WARNINGS")


def test_multi_agent_and_cache_endpoints():
    client = TestClient(app)
    r = client.post("/api/v1/ai/multi-agent/globex_conflict")
    assert r.status_code == 200
    body = r.json()
    assert len(body["steps"]) == 4
    assert "context_cache" in body

    c = client.get("/api/v1/ai/cache-stats")
    assert c.status_code == 200
    assert "hits" in c.json()
