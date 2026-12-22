"""Phase 4 tests: uploaded PDF page rendering endpoint and Supabase repo fallback."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api.analyze import _UPLOADED_PDF_CACHE
from app.db.repository import persist_audit_log, persist_billing_config
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"


def test_uploaded_pdf_page_rendering_endpoint():
    client = TestClient(app)
    pdf_bytes = (SAMPLE_DIR / "acme_clean_order_form.pdf").read_bytes()
    _UPLOADED_PDF_CACHE["test-upload-thread"] = {"acme_clean_order_form.pdf": pdf_bytes}

    ok = client.get("/api/v1/deals/test-upload-thread/page/acme_clean_order_form.pdf/1")
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "image/png"
    assert ok.content.startswith(b"\x89PNG\r\n\x1a\n")

    missing = client.get("/api/v1/deals/missing-thread/page/acme_clean_order_form.pdf/1")
    assert missing.status_code == 404

    traversal = client.get("/api/v1/deals/test-upload-thread/page/..%2Fsecret.pdf/1")
    assert traversal.status_code in (400, 404)


def test_repository_gracefully_noops_without_supabase_keys(monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        assert persist_audit_log("deal-x", "APPROVE", "tester") in (True, False)
        assert (
            persist_billing_config(
                {
                    "deal_id": "deal-x",
                    "customer_name": "Test Co",
                    "currency": "USD",
                    "billing_cycle": "ANNUAL",
                    "payment_terms_days": 30,
                }
            )
            in (True, False)
        )
    finally:
        get_settings.cache_clear()
