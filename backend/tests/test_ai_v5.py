"""Tests for AI Engineering V5 upgrades:
- Deterministic fact-pinning guardrail on Copilot Agent reports
- SSE live trace stream endpoint (/api/v1/ai/agent/stream)
- Claim-level citation support verification
- Relevance-ranked few-shot feedback selection
- Cross-validated temperature fitting (fit_temperature_cv)
- SQLite AI traces observability (/api/v1/ai/traces)
"""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.ai.calibration import fit_temperature_cv
from app.ai.feedback import FeedbackStore
from app.graph.copilot_agent import (
    AgentMetric,
    AgentSection,
    AgentStructuredReport,
    AgentToolTrace,
    _pin_facts_from_tools,
)
from app.main import app
from app.rag.chat import _verify_claim_support
from app.rag.schemas import ClauseChunk, RetrievalHit
from app.schemas.contract import DocumentType


def test_fact_pinning_fixes_severity_and_prorata_catchup():
    raw_report = AgentStructuredReport(
        overall_status="OK",
        executive_summary="Everything looks fine with $21,250 expansion.",
        key_metrics=[AgentMetric(label="TCV", value="$71,250.00", tone="accent")],
        sections=[
            AgentSection(
                title="Contractual Conflicts & Precedence",
                category="CONFLICTS",
                severity="OK",
                summary="Resolved.",
            ),
            AgentSection(
                title="Renewal Risk Analysis",
                category="RENEWAL",
                severity="INFO",
                summary="Upcoming.",
            ),
        ],
        next_steps=["Verify the $21,250 expansion invoice in Stripe."],
    )
    executed = [
        (
            AgentToolTrace(step=1, tool="get_open_conflicts", status="OK", latency_ms=1.0, summary="", result_preview=""),
            [{"field_name": "total_contract_value"}, {"field_name": "payment_terms_days"}],
        ),
        (
            AgentToolTrace(step=2, tool="simulate_prorata", status="OK", latency_ms=1.0, summary="", result_preview=""),
            {
                "currency": "USD",
                "net_catchup_invoice": 18804.79,
                "annualized_delta": 21250.0,
                "amendment_effective_date": "2026-03-15",
            },
        ),
        (
            AgentToolTrace(step=3, tool="get_renewal_radar", status="OK", latency_ms=1.0, summary="", result_preview=""),
            {"critical_count": 1, "alerts": [{"deal_id": "globex_conflict", "urgency": "CRITICAL"}]},
        ),
    ]
    pinned = _pin_facts_from_tools(raw_report, "globex_conflict", executed)
    assert pinned.overall_status == "CRITICAL"
    assert pinned.sections[0].severity == "WARNING"
    assert pinned.sections[1].severity == "CRITICAL"
    assert any("18,804.79" in st for st in pinned.next_steps)
    assert any("18,804.79" in m.value for m in pinned.key_metrics)
    assert len(pinned.grounding_checks) >= 3


def test_claim_level_citation_support_catches_ungrounded_numbers():
    chunk = ClauseChunk(
        id="c1",
        deal_id="globex_conflict",
        customer_name="Globex",
        source_doc_id="globex_order.pdf",
        doc_type=DocumentType.ORDER_FORM,
        page_number=1,
        content="Total Contract Value is USD 71,250 with Net 60 payment terms.",
    )
    hits = [RetrievalHit(chunk=chunk, citation_index=1)]
    rate_ok, bad_ok = _verify_claim_support("The contract value is USD 71,250 with Net 60 terms [1].", hits)
    assert rate_ok == 1.0
    assert bad_ok == []

    rate_bad, bad_list = _verify_claim_support("The contract value is USD 99,999 with Net 60 terms [1].", hits)
    assert rate_bad == 0.0
    assert len(bad_list) == 1


def test_semantic_few_shot_selection_and_cv_calibration():
    fb = FeedbackStore()
    fb.record_override("d1", "payment_terms_days", 30, 60, DocumentType.ORDER_FORM, quote_snippet="Net 60 days due", sync_remote=False)
    fb.record_override("d2", "late_fee_percent", 1.0, 1.5, DocumentType.MSA, quote_snippet="Late payment fee penalty", sync_remote=False)
    fb.record_override("d3", "renewal_notice_days", 60, 30, DocumentType.ORDER_FORM, quote_snippet="Auto-renews 30 days notice", sync_remote=False)

    picked = fb.get_examples_for_prompt(doc_type=DocumentType.ORDER_FORM, limit=1, query_text="payment terms net 60 due")
    assert len(picked) == 1
    assert picked[0].field_name == "payment_terms_days"

    grouped = {
        "deal_a": [(0.92, 1), (0.88, 1), (0.95, 0), (0.70, 1), (0.80, 1), (0.90, 0)],
        "deal_b": [(0.91, 1), (0.86, 0), (0.93, 1), (0.75, 0), (0.85, 1), (0.89, 1)],
        "deal_c": [(0.94, 1), (0.82, 1), (0.90, 0), (0.78, 0), (0.87, 1), (0.92, 1)],
    }
    mean_t, held_brier = fit_temperature_cv(grouped)
    assert 0.6 <= mean_t <= 3.5
    assert 0.0 <= held_brier <= 1.0


def test_agent_stream_and_traces_endpoints():
    client = TestClient(app)
    with client.stream(
        "POST",
        "/api/v1/ai/agent/stream",
        json={
            "question": "Check conflicts and pro-rata billing for Globex",
            "deal_id": "globex_conflict",
            "max_steps": 4,
            "use_llm": False,
        },
    ) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        stages = []
        for raw_line in resp.iter_lines():
            if raw_line.startswith("data:"):
                evt = json.loads(raw_line[5:].strip())
                stages.append(evt["stage"])
        assert "tool_result" in stages
        assert "complete" in stages

    traces = client.get("/api/v1/ai/traces?limit=10")
    assert traces.status_code == 200
    body = traces.json()
    assert body["total_calls"] >= 1
    assert "avg_latency_ms" in body
    assert "fallback_rate" in body
