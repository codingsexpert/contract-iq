"""Phase 3 tests: sample deals API, PDF serving, bbox grounding, HITL decision & audit logs."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app


def test_list_samples_returns_four_deals():
    client = TestClient(app)
    resp = client.get("/api/v1/samples")
    assert resp.status_code == 200
    ids = [d["deal_id"] for d in resp.json()]
    assert ids == [
        "acme_clean",
        "globex_conflict",
        "initech_math_mismatch",
        "soylent_usage_tiers",
    ]


def test_load_globex_conflict_sample_has_grounded_bboxes_and_conflicts():
    client = TestClient(app)
    resp = client.post("/api/v1/samples/globex_conflict/load")
    assert resp.status_code == 200
    body = resp.json()
    assert body["deal_id"] == "globex_conflict"
    assert len(body["validation"]["conflicts"]) == 3
    assert body["validation"]["requires_human_review"] is True

    # Ensure bounding boxes were matched deterministically from the real PDFs
    msa_doc = next(d for d in body["documents"] if d["doc_type"] == "MSA")
    assert msa_doc["payment_terms_days"]["evidence"]["bbox_norm"] is not None


def test_load_initech_sample_detects_math_error():
    client = TestClient(app)
    resp = client.post("/api/v1/samples/initech_math_mismatch/load")
    assert resp.status_code == 200
    rules = {i["rule"] for i in resp.json()["validation"]["issues"]}
    assert "line_items_sum_equals_arr" in rules


def test_sample_pdf_serving_and_traversal_guard():
    client = TestClient(app)
    ok = client.get("/api/v1/samples/acme_clean/pdf/acme_clean_msa.pdf")
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "application/pdf"
    assert ok.content.startswith(b"%PDF")

    bad = client.get("/api/v1/samples/acme_clean/pdf/..%2F..%2FREADME.md")
    assert bad.status_code in (400, 404)


def test_sample_approve_with_override_and_audit_log():
    client = TestClient(app)
    client.post("/api/v1/samples/acme_clean/load")

    approve = client.post(
        "/api/v1/samples/acme_clean/decision",
        json={
            "action": "APPROVE",
            "approved_by": "mukesh",
            "overrides": {"payment_terms_days": 45},
        },
    )
    assert approve.status_code == 200
    body = approve.json()
    assert body["status"] == "APPROVED"
    assert body["billing_config"]["payment_terms_days"] == 45
    assert body["billing_config"]["approved_by"] == "mukesh"

    audit = client.get("/api/v1/deals/acme_clean/audit")
    assert audit.status_code == 200
    actions = [row["action"] for row in audit.json()]
    assert "ANALYZE" in actions
    assert "EDIT" in actions
    assert "APPROVE" in actions
    initial_count = len(actions)

    # Repeating the exact same approval must be idempotent (no duplicate audit rows).
    dup = client.post(
        "/api/v1/samples/acme_clean/decision",
        json={
            "action": "APPROVE",
            "approved_by": "mukesh",
            "overrides": {"payment_terms_days": 45},
        },
    )
    assert dup.status_code == 200
    audit_after = client.get("/api/v1/deals/acme_clean/audit")
    assert len(audit_after.json()) == initial_count
