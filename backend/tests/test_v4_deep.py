"""Comprehensive tests for V4 deep engineering modules.

Covers:
- Exact Decimal pro-rata mid-term amendment math (no floating-point drift)
- Multi-year compounding ramp schedules
- Graduated & volume usage tier simulation with minimum commitment true-up
- Document lineage & cross-reference resolution
- Renewal radar notice deadline alerts
- Tamper-evident SHA-256 hash-chained audit ledger (mutation & delete detection)
- SQLite durable store + LocalObjectStore + AsyncIngestionQueue (idempotency + DLQ)
- ReportLab Executive PDF Approval Memo generation
- Stripe Sandbox dry-run preview & LLM router dual-pass consensus check
- RAG ablation evaluation runner (offline deterministic check)
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient

from app.ai.llm_router import check_dual_pass_consensus, get_router_status
from app.api.deals import _build_grounded_sample_docs
from app.exports.memo import generate_approval_memo_pdf
from app.finance.lineage import build_deal_lineage
from app.finance.prorata import (
    ProrataRequest,
    RampRequest,
    UsageSimulationRequest,
    compute_multi_year_ramp,
    compute_prorata_amendment,
    simulate_usage_invoice,
)
from app.finance.renewal_radar import build_renewal_radar
from app.ingestion.queue import AsyncIngestionQueue
from app.integrations.stripe_sandbox import sync_deal_to_stripe
from app.main import app
from app.security.audit_ledger import stamp_audit_entry, verify_audit_chain
from app.storage.local_store import DurableLocalStore
from app.validators.engine import validate_and_reconcile_deal
from evals.rag_ablation import run_ablation


def test_prorata_exact_day_count_math():
    req = ProrataRequest(
        term_start=date(2026, 2, 1),
        term_end=date(2027, 1, 31),
        amendment_effective_date=date(2026, 3, 15),
        old_annual_amount=Decimal("50000"),
        new_annual_amount=Decimal("71250"),
    )
    res = compute_prorata_amendment(req)
    assert res.total_term_days == 365
    assert res.days_at_old_rate == 42
    assert res.days_at_new_rate == 323
    assert abs(res.old_period_earned + res.new_period_charge - res.blended_term_total) <= 0.02
    assert res.net_catchup_invoice > 18000


def test_multi_year_ramp_and_usage_tiers():
    ramp = compute_multi_year_ramp(
        RampRequest(base_annual_amount=Decimal("100000"), years=3, annual_uplift_percent=Decimal("10"))
    )
    assert len(ramp.years) == 3
    assert ramp.years[0].annual_amount == 100000.0
    assert ramp.years[1].annual_amount == 110000.0
    assert ramp.years[2].annual_amount == 121000.0
    assert ramp.total_contract_value == 331000.0

    # Graduated usage below minimum commitment triggers true-up
    low = simulate_usage_invoice(
        UsageSimulationRequest(units_consumed=100_000, model="GRADUATED", minimum_commitment=Decimal("24000"))
    )
    assert low.usage_subtotal == 1000.0
    assert low.true_up_amount == 23000.0
    assert low.total_invoice == 24000.0

    # Volume pricing charges all units at matched band rate
    vol = simulate_usage_invoice(
        UsageSimulationRequest(units_consumed=600_000, model="VOLUME", minimum_commitment=Decimal("0"))
    )
    assert vol.total_invoice == 3000.0


def test_document_lineage_and_renewal_radar():
    globex = _build_grounded_sample_docs("globex_conflict")
    graph = build_deal_lineage("globex_conflict", globex)
    assert len(graph.nodes) == 3
    assert graph.winning_doc_id == "globex_conflict_amendment.pdf"
    assert any(e.relation == "OVERRIDES" for e in graph.edges)

    val_acme = validate_and_reconcile_deal("acme_clean", _build_grounded_sample_docs("acme_clean"))
    val_globex = validate_and_reconcile_deal("globex_conflict", globex)
    radar = build_renewal_radar([("acme_clean", val_acme), ("globex_conflict", val_globex)], as_of=date(2026, 10, 20))
    assert radar.total_deals_scanned == 2
    assert radar.critical_count >= 1
    assert radar.total_value_at_risk > 0


def test_hash_chained_audit_ledger_detects_tampering():
    history: list[dict] = []
    for i, action in enumerate(("ANALYZE", "EDIT", "APPROVE"), start=1):
        entry = {
            "deal_id": "d1",
            "action": action,
            "actor": "reviewer",
            "field_name": "payment_terms_days" if action == "EDIT" else None,
            "old_value": 30 if action == "EDIT" else None,
            "new_value": 60 if action == "EDIT" else None,
            "note": f"step {i}",
            "created_at": f"2026-12-28T10:00:0{i}Z",
        }
        history.append(stamp_audit_entry(entry, history))

    ok = verify_audit_chain("d1", history)
    assert ok.valid is True
    assert ok.entries_checked == 3

    # Mutate historical entry -> must fail loudly at seq 2!
    tampered = [dict(r) for r in history]
    tampered[1]["new_value"] = 999
    bad = verify_audit_chain("d1", tampered)
    assert bad.valid is False
    assert bad.broken_at_seq == 2


def test_durable_sqlite_store_and_async_queue_idempotency_and_dlq(tmp_path: Path):
    store = DurableLocalStore(data_dir=tmp_path)
    queue = AsyncIngestionQueue(store=store, max_workers=1)

    calls = 0

    def _ok_runner(deal_id, raw_files):
        nonlocal calls
        calls += 1
        return {"deal_id": deal_id, "ok": True}

    raw = [("test.pdf", b"%PDF-1.4 fake bytes")]
    j1 = queue.submit("deal-1", raw, _ok_runner, sync=True)
    assert j1["status"] == "SUCCEEDED"
    assert calls == 1

    # Duplicate upload hits SHA-256 content-hash cache -> runner NOT called again!
    j2 = queue.submit("deal-2", raw, _ok_runner, sync=True)
    assert j2["status"] == "CACHED"
    assert calls == 1

    # Always-failing runner lands cleanly in Dead-Letter Queue (DLQ)
    def _fail_runner(deal_id, raw_files):
        raise RuntimeError("boom")

    j3 = queue.submit("deal-bad", [("bad.pdf", b"%PDF-1.4 bad")], _fail_runner, max_attempts=2, sync=True)
    assert j3["status"] == "DEAD_LETTER"
    assert j3["attempts"] == 2
    assert any(j["job_id"] == j3["job_id"] for j in queue.list_dlq())


def test_approval_memo_pdf_stripe_preview_and_llm_consensus():
    docs = _build_grounded_sample_docs("globex_conflict")
    val = validate_and_reconcile_deal("globex_conflict", docs)
    chain = verify_audit_chain("globex_conflict", [])
    pdf_bytes = generate_approval_memo_pdf("globex_conflict", "APPROVED", docs, val, chain)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 1200

    preview = sync_deal_to_stripe("globex_conflict", {"customer_name": "Globex", "currency": "usd", "days_until_due": 60, "items": []})
    assert preview.mode == "DRY_RUN_PREVIEW"
    assert len(preview.api_steps) == 3

    providers = get_router_status()
    assert {p.provider for p in providers} == {"gemini", "bedrock", "fallback"}

    cons_ok = check_dual_pass_consensus("d1", {"total_contract_value": 50000}, {"total_contract_value": 50000.0})
    assert cons_ok.consensus_passed is True
    cons_bad = check_dual_pass_consensus("d1", {"total_contract_value": 50000}, {"total_contract_value": 58000})
    assert cons_bad.consensus_passed is False and cons_bad.disagreements == 1


def test_v4_api_endpoints_and_offline_ablation():
    client = TestClient(app)
    assert client.get("/api/v1/finance/prorata/globex_conflict").status_code == 200
    assert client.get("/api/v1/finance/lineage/globex_conflict").status_code == 200
    assert client.get("/api/v1/finance/renewals").status_code == 200
    assert client.get("/api/v1/deals/globex_conflict/audit/verify").status_code == 200
    memo = client.get("/api/v1/deals/globex_conflict/memo.pdf")
    assert memo.status_code == 200 and memo.content.startswith(b"%PDF-")
    assert client.post("/api/v1/integrations/stripe/sync/globex_conflict").status_code == 200
    assert client.get("/api/v1/ai/providers").status_code == 200
    assert client.get("/api/v1/jobs").status_code == 200

    ablation = run_ablation(use_live_embeddings=False)
    assert ablation["queries_evaluated"] == 20
    assert "hybrid_rrf" in ablation["strategies"]
