"""Tests for V3 upgrades: SSE streaming upload, durable repo helpers, and SQL hybrid RPC fallback."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.api.deals import _build_grounded_sample_docs
from app.db.repository import fetch_audit_logs, persist_deal_snapshot
from app.main import app
from app.rag.store import ClauseStore
from app.schemas.contract import DocumentType, ExtractedContractTerms, ExtractedField

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"


def test_sse_analyze_stream_emits_progress_and_complete():
    client = TestClient(app)
    pdf_bytes = (SAMPLE_DIR / "acme_clean_order_form.pdf").read_bytes()

    sample_doc = _build_grounded_sample_docs("acme_clean")[1]
    fake_extract = lambda parsed_doc, pdf_b, force_pro, fb: (sample_doc, "fake-flash")

    from app.graph.workflow import build_contract_workflow

    fake_wf = build_contract_workflow(extractor_fn=fake_extract)
    with (
        patch("app.api.analyze._workflow", fake_wf),
        patch("app.api.analyze.persist_audit_log_async"),
        patch("app.api.analyze.persist_deal_snapshot_async"),
        patch("app.api.analyze.get_clause_store"),
    ):
        resp = client.post(
            "/api/v1/analyze/stream",
            data={"deal_id": "sse-test-deal"},
            files=[("files", ("acme_clean_order_form.pdf", pdf_bytes, "application/pdf"))],
        )
    assert resp.status_code == 200
    assert "text/event-stream" in resp.headers["content-type"]
    events = [
        json.loads(line[5:].strip())
        for line in resp.text.splitlines()
        if line.startswith("data:")
    ]
    stages = [e["stage"] for e in events]
    assert "parsing" in stages
    assert "complete" in stages
    final = events[-1]["result"]
    assert final["deal_id"] == "sse-test-deal"
    assert final["status"] == "NEEDS_REVIEW"


def test_repository_deal_snapshot_and_audit_fetch_graceful_offline(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        dummy_doc = ExtractedContractTerms(
            source_doc_id="x.pdf",
            doc_type=DocumentType.ORDER_FORM,
            customer_name=ExtractedField(field_name="customer_name", value="Test Co"),
        )
        assert persist_deal_snapshot("deal-x", [dummy_doc], 0.1) is False
        assert fetch_audit_logs("deal-x") == []
    finally:
        get_settings.cache_clear()


def test_hybrid_sql_migration_file_and_offline_fallback():
    sql_path = REPO_ROOT / "backend" / "app" / "db" / "schema_v3_hybrid_sql.sql"
    assert sql_path.exists()
    sql = sql_path.read_text(encoding="utf-8")
    assert "match_contract_clauses_hybrid" in sql
    assert "security invoker" in sql.lower()
    assert "rrf_score" in sql

    store = ClauseStore(use_live_embeddings=False)
    assert store._query_hybrid_sql_rpc("net 60", [0.1] * 768, 5) == {}
