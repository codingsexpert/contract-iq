"""Hybrid lightweight PDF parser powered by PyMuPDF (fitz).

Extracts text blocks, structured tables, and normalized [0..1] bounding boxes,
and flags pages that require Gemini Vision fallback (e.g., scanned pages or
malformed pricing tables). Also provides deterministic quote-to-bbox grounding
so LLMs never have to guess pixel coordinates.
"""

from __future__ import annotations

import logging
import re
from typing import Optional

import pymupdf as fitz  # PyMuPDF

logger = logging.getLogger(__name__)

from app.config import get_settings
from app.schemas.contract import (
    BoundingBox,
    ClauseEvidence,
    DocumentType,
    ParsedBlock,
    ParsedDocument,
    ParsedPage,
    ParsedTable,
)

_PRICING_SIGNAL_RE = re.compile(
    r"(\$\s?\d|\bUSD\b|\bEUR\b|\bINR\b|\bper\s+(seat|user|unit|month)\b|\btier\s+\d\b|\bannual\s+fee\b)",
    re.IGNORECASE,
)


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def _normalize_rect(rect: tuple[float, float, float, float], width: float, height: float) -> BoundingBox:
    """Convert absolute PDF points (x0, y0, x1, y1) to normalized [0..1] coordinates."""
    x0 = _clamp01(rect[0] / width)
    y0 = _clamp01(rect[1] / height)
    x1 = _clamp01(rect[2] / width)
    y1 = _clamp01(rect[3] / height)
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0
    return BoundingBox(
        x0=round(x0, 5),
        y0=round(y0, 5),
        x1=round(x1, 5),
        y1=round(y1, 5),
    )


def _clean_cell(value: Optional[str]) -> str:
    if value is None:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def _table_to_markdown(headers: list[str], rows: list[list[str]]) -> str:
    if not headers and not rows:
        return ""
    cols = max([len(headers)] + [len(r) for r in rows])
    if cols == 0:
        return ""

    norm_headers = headers + [""] * (cols - len(headers))
    lines = [
        "| " + " | ".join(norm_headers) + " |",
        "| " + " | ".join(["---"] * cols) + " |",
    ]
    for row in rows:
        norm_row = row + [""] * (cols - len(row))
        lines.append("| " + " | ".join(norm_row) + " |")
    return "\n".join(lines)


def _evaluate_vision_fallback(
    raw_text: str,
    tables: list[ParsedTable],
    min_chars: int,
    max_empty_ratio: float,
) -> list[str]:
    """Determine whether a page should be routed to Gemini Vision fallback."""
    reasons: list[str] = []
    stripped = raw_text.strip()

    if len(stripped) < min_chars:
        reasons.append(f"low_text_count:{len(stripped)}<{min_chars}")
        return reasons

    for tbl in tables:
        if tbl.empty_cell_ratio > max_empty_ratio:
            reasons.append(
                f"sparse_table_{tbl.table_index}:empty_ratio={tbl.empty_cell_ratio:.2f}"
            )

    # Multiple pricing signals with no detected structured table can indicate
    # borderless or misaligned pricing grids that Vision handles better.
    pricing_hits = _PRICING_SIGNAL_RE.findall(stripped)
    if len(pricing_hits) >= 4 and len(tables) == 0:
        reasons.append(f"unstructured_pricing_signals:{len(pricing_hits)}_hits_no_table")

    return reasons


def parse_pdf_bytes(
    pdf_bytes: bytes,
    filename: str,
    source_doc_id: Optional[str] = None,
) -> ParsedDocument:
    """Parse a PDF in memory with PyMuPDF and flag pages needing Vision fallback."""
    if not pdf_bytes:
        raise ValueError("PDF payload is empty.")

    settings = get_settings()
    doc_id = source_doc_id or filename

    with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf:
        if pdf.page_count == 0:
            raise ValueError("PDF contains zero pages.")

        pages: list[ParsedPage] = []
        fallback_pages: list[int] = []

        for page_idx in range(pdf.page_count):
            page = pdf.load_page(page_idx)
            page_num = page_idx + 1
            width = float(page.rect.width) or 1.0
            height = float(page.rect.height) or 1.0

            raw_text = page.get_text("text") or ""

            # Layout text blocks with normalized coordinates
            blocks: list[ParsedBlock] = []
            for blk_idx, blk in enumerate(page.get_text("blocks")):
                if len(blk) >= 7 and blk[6] != 0:
                    # Skip image blocks
                    continue
                text = (blk[4] or "").strip()
                if not text:
                    continue
                bbox = _normalize_rect((blk[0], blk[1], blk[2], blk[3]), width, height)
                blocks.append(ParsedBlock(block_index=blk_idx, text=text, bbox_norm=bbox))

            # Built-in PyMuPDF table extraction
            tables: list[ParsedTable] = []
            try:
                found = page.find_tables()
                for t_idx, tbl in enumerate(found.tables):
                    extracted = tbl.extract() or []
                    cleaned_rows = [[_clean_cell(c) for c in row] for row in extracted]
                    if not cleaned_rows:
                        continue
                    headers = cleaned_rows[0]
                    data_rows = cleaned_rows[1:]
                    all_cells = [cell for row in cleaned_rows for cell in row]
                    empty_ratio = (
                        sum(1 for c in all_cells if not c) / len(all_cells)
                        if all_cells
                        else 0.0
                    )
                    tables.append(
                        ParsedTable(
                            table_index=t_idx,
                            bbox_norm=_normalize_rect(tbl.bbox, width, height),
                            headers=headers,
                            rows=data_rows,
                            empty_cell_ratio=round(empty_ratio, 3),
                            markdown=_table_to_markdown(headers, data_rows),
                        )
                    )
            except Exception as exc:
                # Never crash document ingestion if table heuristics fail on a weird page.
                logger.debug("Table extraction skipped on %s p.%s: %s", filename, page_num, exc)

            reasons = _evaluate_vision_fallback(
                raw_text=raw_text,
                tables=tables,
                min_chars=settings.min_chars_before_vision_fallback,
                max_empty_ratio=settings.max_empty_table_cell_ratio,
            )
            needs_fallback = len(reasons) > 0
            if needs_fallback:
                fallback_pages.append(page_num)

            pages.append(
                ParsedPage(
                    page_number=page_num,
                    width=round(width, 2),
                    height=round(height, 2),
                    raw_text=raw_text,
                    char_count=len(raw_text.strip()),
                    blocks=blocks,
                    tables=tables,
                    needs_vision_fallback=needs_fallback,
                    fallback_reasons=reasons,
                )
            )

    return ParsedDocument(
        source_doc_id=doc_id,
        filename=filename,
        page_count=len(pages),
        pages=pages,
        vision_fallback_pages=fallback_pages,
        parser_metadata={
            "engine": "pymupdf",
            "version": fitz.VersionBind,
            "total_tables": sum(len(p.tables) for p in pages),
            "fallback_page_count": len(fallback_pages),
        },
    )


def render_page_to_png_bytes(pdf_bytes: bytes, page_number: int, dpi: int = 150) -> bytes:
    """Render a single 1-indexed PDF page to PNG bytes for Gemini Vision fallback."""
    if page_number < 1:
        raise ValueError("page_number must be >= 1.")

    with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf:
        if page_number > pdf.page_count:
            raise ValueError(f"page_number {page_number} exceeds page count {pdf.page_count}.")
        page = pdf.load_page(page_number - 1)
        pixmap = page.get_pixmap(dpi=dpi)
        return pixmap.tobytes("png")


def _normalize_whitespace(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _search_open_pdf(
    pdf: fitz.Document,
    parsed_doc: ParsedDocument,
    verbatim_quote: str,
    doc_type: DocumentType,
    confidence: float,
) -> Optional[ClauseEvidence]:
    needle = verbatim_quote.strip()
    for page_idx in range(pdf.page_count):
        page = pdf.load_page(page_idx)
        rects = page.search_for(needle)
        if rects:
            x0 = min(r.x0 for r in rects)
            y0 = min(r.y0 for r in rects)
            x1 = max(r.x1 for r in rects)
            y1 = max(r.y1 for r in rects)
            bbox = _normalize_rect(
                (x0, y0, x1, y1),
                float(page.rect.width) or 1.0,
                float(page.rect.height) or 1.0,
            )
            return ClauseEvidence(
                source_doc_id=parsed_doc.source_doc_id,
                doc_type=doc_type,
                page_number=page_idx + 1,
                bbox_norm=bbox,
                verbatim_quote=needle,
                confidence=confidence,
            )
    return None


def find_quote_evidence(
    parsed_doc: ParsedDocument,
    verbatim_quote: str,
    doc_type: DocumentType = DocumentType.UNKNOWN,
    confidence: float = 1.0,
    pdf_bytes: Optional[bytes] = None,
    pdf_doc: Optional[fitz.Document] = None,
) -> Optional[ClauseEvidence]:
    """Deterministically map a verbatim quote back to page_number + normalized bbox.

    Pass an already-open `pdf_doc` when grounding multiple fields on the same PDF
    to avoid re-parsing the PDF binary on every field.
    """
    target = _normalize_whitespace(verbatim_quote)
    if not target:
        return None

    if pdf_doc is not None:
        try:
            hit = _search_open_pdf(pdf_doc, parsed_doc, verbatim_quote, doc_type, confidence)
            if hit is not None:
                return hit
        except Exception as exc:
            logger.debug("PyMuPDF open-doc phrase search failed for %s: %s", parsed_doc.filename, exc)
    elif pdf_bytes:
        try:
            with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf:
                hit = _search_open_pdf(pdf, parsed_doc, verbatim_quote, doc_type, confidence)
                if hit is not None:
                    return hit
        except Exception as exc:
            logger.debug("PyMuPDF phrase search failed for %s: %s", parsed_doc.filename, exc)

    for page in parsed_doc.pages:
        for block in page.blocks:
            if target in _normalize_whitespace(block.text):
                return ClauseEvidence(
                    source_doc_id=parsed_doc.source_doc_id,
                    doc_type=doc_type,
                    page_number=page.page_number,
                    bbox_norm=block.bbox_norm,
                    verbatim_quote=verbatim_quote.strip(),
                    confidence=confidence,
                )

    for page in parsed_doc.pages:
        if target in _normalize_whitespace(page.raw_text):
            return ClauseEvidence(
                source_doc_id=parsed_doc.source_doc_id,
                doc_type=doc_type,
                page_number=page.page_number,
                bbox_norm=None,
                verbatim_quote=verbatim_quote.strip(),
                confidence=round(min(confidence, 0.85), 3),
            )

    return None
