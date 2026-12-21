"""Phase 1 tests: schemas, hybrid PyMuPDF parser, quote grounding, and FastAPI endpoints."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.parser.pdf_parser import (
    find_quote_evidence,
    parse_pdf_bytes,
    render_page_to_png_bytes,
)
from app.schemas.contract import (
    BoundingBox,
    DocumentType,
    ExtractedField,
    FieldStatus,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"


def _make_blank_pdf_bytes() -> bytes:
    with fitz.open() as doc:
        doc.new_page(width=612, height=792)
        return doc.tobytes()


def test_document_precedence_order():
    assert DocumentType.MSA.precedence_rank < DocumentType.ORDER_FORM.precedence_rank
    assert DocumentType.ORDER_FORM.precedence_rank < DocumentType.AMENDMENT.precedence_rank


def test_bounding_box_rejects_inverted_coordinates():
    with pytest.raises(ValueError):
        BoundingBox(x0=0.8, y0=0.2, x1=0.3, y1=0.5)


def test_extracted_field_effective_value_prefers_human_override():
    field = ExtractedField[Decimal](
        field_name="payment_terms_days",
        value=Decimal("30"),
        human_override=Decimal("60"),
        status=FieldStatus.HUMAN_OVERRIDDEN,
    )
    assert field.effective_value == Decimal("60")


def test_parse_acme_order_form_extracts_table_and_normalized_bboxes():
    pdf_path = SAMPLE_DIR / "acme_clean_order_form.pdf"
    assert pdf_path.exists(), "Run generate_synthetic_contracts.py before tests."

    parsed = parse_pdf_bytes(pdf_path.read_bytes(), filename=pdf_path.name)
    assert parsed.page_count == 1
    assert parsed.vision_fallback_pages == []

    page = parsed.pages[0]
    assert len(page.tables) >= 1
    assert "CloudPulse Enterprise Platform" in page.tables[0].markdown
    assert len(page.blocks) > 0

    for block in page.blocks:
        assert 0.0 <= block.bbox_norm.x0 <= block.bbox_norm.x1 <= 1.0
        assert 0.0 <= block.bbox_norm.y0 <= block.bbox_norm.y1 <= 1.0


def test_find_quote_evidence_matches_exact_clause_with_bbox():
    pdf_path = SAMPLE_DIR / "globex_conflict_msa.pdf"
    parsed = parse_pdf_bytes(pdf_path.read_bytes(), filename=pdf_path.name)

    evidence = find_quote_evidence(
        parsed_doc=parsed,
        verbatim_quote="due within thirty (30) days of receipt (Net 30)",
        doc_type=DocumentType.MSA,
        confidence=0.96,
    )
    assert evidence is not None
    assert evidence.page_number == 1
    assert evidence.doc_type == DocumentType.MSA
    assert evidence.bbox_norm is not None
    assert 0.0 <= evidence.bbox_norm.y0 <= evidence.bbox_norm.y1 <= 1.0


def test_blank_pdf_triggers_vision_fallback():
    blank_bytes = _make_blank_pdf_bytes()
    parsed = parse_pdf_bytes(blank_bytes, filename="scanned_mock.pdf")
    assert parsed.vision_fallback_pages == [1]
    assert parsed.pages[0].needs_vision_fallback is True
    assert any("low_text_count" in r for r in parsed.pages[0].fallback_reasons)


def test_render_page_to_png_bytes():
    pdf_path = SAMPLE_DIR / "soylent_usage_tier_contract.pdf"
    png_bytes = render_page_to_png_bytes(pdf_path.read_bytes(), page_number=1, dpi=100)
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")


def test_fastapi_health_and_parse_endpoints():
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    pdf_path = SAMPLE_DIR / "initech_math_mismatch_order_form.pdf"
    resp = client.post(
        "/api/v1/parse",
        files={"file": (pdf_path.name, pdf_path.read_bytes(), "application/pdf")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["filename"] == pdf_path.name
    assert body["page_count"] == 1
    assert body["parser_metadata"]["total_tables"] >= 1

    bad = client.post(
        "/api/v1/parse",
        files={"file": ("notes.txt", b"not a pdf", "text/plain")},
    )
    assert bad.status_code == 400
