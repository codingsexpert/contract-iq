"""Clause-aware PDF chunker preserving page numbers and normalized bboxes."""

from __future__ import annotations

import hashlib
import re
from typing import Optional

from app.schemas.contract import (
    BoundingBox,
    DocumentType,
    ExtractedContractTerms,
    ParsedDocument,
)
from app.rag.schemas import ClauseChunk

_HEADING_RE = re.compile(
    r"^(?:\d+(?:\.\d+)*\.?\s+[A-Z]|(?:ARTICLE|SECTION|EXHIBIT|SCHEDULE|ORDER FORM|AMENDMENT|MASTER SERVICES)\b|[A-Z][A-Za-z\s]{2,36}:)",
)


def _chunk_id(deal_id: str, doc_id: str, page_number: int, idx: int, text: str) -> str:
    raw = f"{deal_id}|{doc_id}|{page_number}|{idx}|{text[:80]}".encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:20]


def _merge_bboxes(boxes: list[BoundingBox]) -> Optional[BoundingBox]:
    if not boxes:
        return None
    return BoundingBox(
        x0=round(min(b.x0 for b in boxes), 5),
        y0=round(min(b.y0 for b in boxes), 5),
        x1=round(max(b.x1 for b in boxes), 5),
        y1=round(max(b.y1 for b in boxes), 5),
    )


def infer_doc_type_from_filename(filename: str) -> DocumentType:
    low = filename.lower()
    if "amendment" in low:
        return DocumentType.AMENDMENT
    if "order_form" in low or "order-form" in low:
        return DocumentType.ORDER_FORM
    if "msa" in low:
        return DocumentType.MSA
    return DocumentType.UNKNOWN


def chunk_parsed_document(
    parsed_doc: ParsedDocument,
    deal_id: str,
    doc_type: Optional[DocumentType] = None,
    customer_name: Optional[str] = None,
    max_chars: int = 650,
) -> list[ClauseChunk]:
    """Split a ParsedDocument into section-aware clause chunks with provenance."""
    resolved_type = (
        doc_type
        if doc_type and doc_type != DocumentType.UNKNOWN
        else infer_doc_type_from_filename(parsed_doc.filename)
    )
    chunks: list[ClauseChunk] = []

    for page in parsed_doc.pages:
        current_section: Optional[str] = None
        buf_texts: list[str] = []
        buf_boxes: list[BoundingBox] = []
        buf_len = 0
        chunk_idx = 0

        def _flush() -> None:
            nonlocal buf_texts, buf_boxes, buf_len, chunk_idx
            combined = "\n".join(buf_texts).strip()
            if not combined:
                buf_texts, buf_boxes, buf_len = [], [], 0
                return
            cid = _chunk_id(deal_id, parsed_doc.source_doc_id, page.page_number, chunk_idx, combined)
            chunks.append(
                ClauseChunk(
                    id=cid,
                    deal_id=deal_id,
                    customer_name=customer_name,
                    source_doc_id=parsed_doc.source_doc_id,
                    doc_type=resolved_type,
                    page_number=page.page_number,
                    section_title=current_section,
                    content=combined,
                    bbox_norm=_merge_bboxes(buf_boxes),
                    metadata={"kind": "clause", "precedence_rank": resolved_type.precedence_rank},
                )
            )
            chunk_idx += 1
            buf_texts, buf_boxes, buf_len = [], [], 0

        for blk in page.blocks:
            text = blk.text.strip()
            if not text:
                continue
            first_line = text.splitlines()[0].strip()
            is_heading = bool(_HEADING_RE.match(first_line)) and len(first_line) <= 80

            if is_heading and buf_texts and buf_len >= 120:
                _flush()
            if is_heading:
                current_section = first_line[:80]

            if buf_texts and (buf_len + len(text) + 1) > max_chars:
                _flush()

            buf_texts.append(text)
            buf_boxes.append(blk.bbox_norm)
            buf_len += len(text) + 1

        _flush()

        for tbl in page.tables:
            if not tbl.markdown.strip():
                continue
            cid = _chunk_id(
                deal_id,
                parsed_doc.source_doc_id,
                page.page_number,
                chunk_idx,
                tbl.markdown,
            )
            chunks.append(
                ClauseChunk(
                    id=cid,
                    deal_id=deal_id,
                    customer_name=customer_name,
                    source_doc_id=parsed_doc.source_doc_id,
                    doc_type=resolved_type,
                    page_number=page.page_number,
                    section_title=f"Pricing Table {tbl.table_index + 1}",
                    content=tbl.markdown.strip(),
                    bbox_norm=tbl.bbox_norm,
                    metadata={"kind": "table", "precedence_rank": resolved_type.precedence_rank},
                )
            )
            chunk_idx += 1

    return chunks


def build_extracted_summary_chunk(
    deal_id: str,
    extracted_doc: ExtractedContractTerms,
    customer_name: Optional[str] = None,
) -> Optional[ClauseChunk]:
    """Build a compact structured-fact chunk so numeric/term queries always ground cleanly."""
    lines: list[str] = [
        f"Deal: {deal_id}",
        f"Document: {extracted_doc.source_doc_id} ({extracted_doc.doc_type.value})",
    ]
    labels = [
        ("vendor_name", "Vendor"),
        ("customer_name", "Customer"),
        ("effective_date", "Effective Date"),
        ("end_date", "End Date"),
        ("term_months", "Term (months)"),
        ("currency", "Currency"),
        ("billing_cycle", "Billing Cycle"),
        ("payment_terms_days", "Payment Terms (Net days)"),
        ("late_fee_percent", "Late Fee (%)"),
        ("total_contract_value", "Total Contract Value"),
        ("annual_recurring_revenue", "Annual Recurring Revenue"),
        ("minimum_annual_commitment", "Minimum Annual Commitment"),
        ("auto_renew", "Auto-Renew"),
        ("renewal_notice_days", "Renewal Notice (days)"),
    ]
    populated = 0
    best_bbox: Optional[BoundingBox] = None
    best_page = 1
    for attr, label in labels:
        fld = getattr(extracted_doc, attr, None)
        if fld is None or fld.effective_value is None:
            continue
        val = fld.effective_value
        val_str = val.value if hasattr(val, "value") else str(val)
        lines.append(f"{label}: {val_str}")
        populated += 1
        if best_bbox is None and fld.evidence and fld.evidence.bbox_norm:
            best_bbox = fld.evidence.bbox_norm
            best_page = fld.evidence.page_number

    if populated == 0:
        return None

    content = "\n".join(lines)
    return ClauseChunk(
        id=_chunk_id(deal_id, extracted_doc.source_doc_id, best_page, 999, content),
        deal_id=deal_id,
        customer_name=customer_name
        or (str(extracted_doc.customer_name.effective_value) if extracted_doc.customer_name and extracted_doc.customer_name.effective_value else None),
        source_doc_id=extracted_doc.source_doc_id,
        doc_type=extracted_doc.doc_type,
        page_number=best_page,
        section_title="Extracted Commercial Terms Summary",
        content=content,
        bbox_norm=best_bbox,
        metadata={"kind": "structured_summary", "precedence_rank": extracted_doc.doc_type.precedence_rank},
    )
