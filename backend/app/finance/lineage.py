"""Document Lineage & Effective-Date Conflict Graph.

Builds an explicit parent -> child override hierarchy (MSA -> Order Form -> Amendment(s)),
breaking ties between multiple amendments using `effective_date` and detecting clause
cross-references (e.g., "Order Form #GF-100", "Section 4", "Exhibit A").
"""

from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, Field

from app.ai.semantic_diff import load_doc_texts_for_deal
from app.schemas.contract import DocumentType, ExtractedContractTerms

_CROSS_REF_RE = re.compile(
    r"\b(?:Order\s+Form\s+#?[A-Z0-9-]+|MSA|Master\s+Services\s+Agreement|"
    r"Section\s+\d+(?:\.\d+)*|Exhibit\s+[A-Z]|Schedule\s+[A-Z0-9]+|Amendment\s+(?:No\.?\s*)?\d+)\b",
    re.I,
)


class LineageNode(BaseModel):
    source_doc_id: str
    doc_type: DocumentType
    precedence_rank: int
    effective_date: Optional[str] = None
    overrides_doc_id: Optional[str] = None
    cross_references: list[str] = Field(default_factory=list)
    override_fields: list[str] = Field(default_factory=list)


class LineageEdge(BaseModel):
    from_doc_id: str
    to_doc_id: str
    relation: str
    reason: str


class DealLineageGraph(BaseModel):
    deal_id: str
    nodes: list[LineageNode] = Field(default_factory=list)
    edges: list[LineageEdge] = Field(default_factory=list)
    winning_doc_id: Optional[str] = None
    resolution_rule: str = "Amendment (latest effective date) > Order Form > MSA"


def build_deal_lineage(
    deal_id: str,
    documents: list[ExtractedContractTerms],
    raw_pdf_lookup: Optional[dict[str, bytes]] = None,
) -> DealLineageGraph:
    """Construct the legal precedence lineage graph for a deal's documents."""
    def _sort_key(d: ExtractedContractTerms):
        eff = d.effective_date.effective_value.isoformat() if (d.effective_date and d.effective_date.effective_value) else "0000-00-00"
        return (d.doc_type.precedence_rank, eff, d.source_doc_id)

    ordered = sorted(documents, key=_sort_key)
    loaded = load_doc_texts_for_deal(ordered, raw_pdf_lookup=raw_pdf_lookup)
    text_by_doc = {
        doc_id: "\n".join(t for _, t in pages)
        for doc_id, _, pages in loaded
    }

    _fields = (
        "payment_terms_days",
        "renewal_notice_days",
        "total_contract_value",
        "annual_recurring_revenue",
        "billing_cycle",
        "late_fee_percent",
        "auto_renew",
        "end_date",
    )

    nodes: list[LineageNode] = []
    edges: list[LineageEdge] = []
    seen_values: dict[str, tuple[str, object]] = {}

    for idx, doc in enumerate(ordered):
        raw_text = text_by_doc.get(doc.source_doc_id, "")
        refs = sorted({m.strip() for m in _CROSS_REF_RE.findall(raw_text)})[:8]
        eff_str = (
            doc.effective_date.effective_value.isoformat()
            if (doc.effective_date and doc.effective_date.effective_value)
            else None
        )
        parent = ordered[idx - 1].source_doc_id if idx > 0 else None

        override_fields: list[str] = []
        for fname in _fields:
            fld = getattr(doc, fname, None)
            if fld is None or fld.effective_value is None:
                continue
            val = fld.effective_value
            if fname in seen_values and seen_values[fname][1] != val:
                prev_doc_id = seen_values[fname][0]
                override_fields.append(fname)
                edges.append(
                    LineageEdge(
                        from_doc_id=doc.source_doc_id,
                        to_doc_id=prev_doc_id,
                        relation="OVERRIDES",
                        reason=f"{fname} superseded ({doc.doc_type.value} > prior term)",
                    )
                )
            seen_values[fname] = (doc.source_doc_id, val)

        if parent and not any(e.from_doc_id == doc.source_doc_id and e.to_doc_id == parent for e in edges):
            edges.append(
                LineageEdge(
                    from_doc_id=doc.source_doc_id,
                    to_doc_id=parent,
                    relation="SUPERSEDES_HIERARCHY",
                    reason=f"{doc.doc_type.value} takes precedence over {ordered[idx - 1].doc_type.value}",
                )
            )

        nodes.append(
            LineageNode(
                source_doc_id=doc.source_doc_id,
                doc_type=doc.doc_type,
                precedence_rank=doc.doc_type.precedence_rank,
                effective_date=eff_str,
                overrides_doc_id=parent,
                cross_references=refs,
                override_fields=override_fields,
            )
        )

    winning = ordered[-1].source_doc_id if ordered else None
    return DealLineageGraph(
        deal_id=deal_id,
        nodes=nodes,
        edges=edges,
        winning_doc_id=winning,
    )
