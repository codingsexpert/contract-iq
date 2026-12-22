"""Semantic Clause Diffing / Redlining & Billing-Trap Risk Scanner.

Compares MSA -> Order Form -> Amendment clauses using embedding cosine similarity
and token overlap, while detecting hidden commercial billing traps (price uplift caps,
CPI escalators, uncapped overages, unilateral termination, non-refundable fees).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.parser.pdf_parser import parse_pdf_bytes
from app.rag.embeddings import EmbeddingService, cosine_similarity
from app.schemas.contract import DocumentType, ExtractedContractTerms

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"
_DIFF_LOCAL_EMBEDDER = EmbeddingService(use_live=False)
_DIFF_LIVE_EMBEDDER: Optional[EmbeddingService] = None


@lru_cache(maxsize=64)
def _cached_sample_pages(filename: str) -> tuple[tuple[int, str], ...]:
    cand = SAMPLE_DIR / filename
    if not cand.exists():
        return ()
    pdoc = parse_pdf_bytes(cand.read_bytes(), filename=filename)
    return tuple((p.page_number, p.raw_text) for p in pdoc.pages)

DiffStatus = Literal["ADDED", "MODIFIED", "SUPERSEDED", "UNCHANGED"]
RiskLevel = Literal["LOW", "MEDIUM", "HIGH"]

_RISK_PATTERNS: list[tuple[str, RiskLevel, re.Pattern[str], str]] = [
    (
        "auto_price_uplift",
        "HIGH",
        re.compile(r"\b(?:price\s+increase|uplift|escalat\w*|annual\s+increase\s+of\s+\d+%?)\b", re.I),
        "Automatic price uplift / escalator clause may raise renewal invoices without a new Order Form.",
    ),
    (
        "cpi_escalator",
        "HIGH",
        re.compile(r"\b(?:CPI|consumer\s+price\s+index|inflation\s+adjustment)\b", re.I),
        "CPI-linked escalator ties future pricing to inflation indices.",
    ),
    (
        "uncapped_overage",
        "HIGH",
        re.compile(r"\b(?:overage|excess\s+usage|in\s+excess\s+of|beyond\s+the\s+(?:included|committed))\b", re.I),
        "Usage overage pricing detected — confirm whether monthly overages are capped or billed automatically.",
    ),
    (
        "late_interest",
        "LOW",
        re.compile(r"\b(?:late\s+fee|monthly\s+interest|interest\s+charge)\b", re.I),
        "Late payment interest clause present; ensure ERP due-date reminders match Net terms.",
    ),
    (
        "auto_renew_lockin",
        "MEDIUM",
        re.compile(r"\b(?:automatically\s+renew|auto[\s-]?renew\w*)\b", re.I),
        "Auto-renewal lock-in detected; missing the notice deadline triggers a full renewal cycle.",
    ),
    (
        "non_refundable",
        "MEDIUM",
        re.compile(r"\b(?:non[\s-]?refundable|no\s+refunds?|non[\s-]?cancellable|non[\s-]?cancelable)\b", re.I),
        "Non-refundable / non-cancellable commitment limits mid-term downgrades.",
    ),
    (
        "supersedes_clause",
        "MEDIUM",
        re.compile(r"\b(?:supersedes?|replaces?|prevails?\s+over|overrides?|amended|revised)\b", re.I),
        "Explicit override / supersede clause changes prior agreement terms.",
    ),
]


class RiskTrapFinding(BaseModel):
    rule: str
    risk_level: RiskLevel
    source_doc_id: str
    doc_type: DocumentType
    page_number: int = 1
    excerpt: str
    explanation: str


class ClauseDiffItem(BaseModel):
    topic: str
    status: DiffStatus
    risk_level: RiskLevel
    similarity: float = Field(..., ge=0.0, le=1.0)
    lower_doc_id: Optional[str] = None
    lower_doc_type: Optional[DocumentType] = None
    lower_excerpt: Optional[str] = None
    higher_doc_id: str
    higher_doc_type: DocumentType
    higher_excerpt: str
    risk_flags: list[str] = Field(default_factory=list)
    impact_note: str


class SemanticDiffReport(BaseModel):
    deal_id: str
    documents_compared: list[str] = Field(default_factory=list)
    diff_items: list[ClauseDiffItem] = Field(default_factory=list)
    risk_traps: list[RiskTrapFinding] = Field(default_factory=list)
    summary: str


def _split_clauses(text: str) -> list[str]:
    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    clauses: list[str] = []
    buf: list[str] = []
    for ln in raw_lines:
        if len(" ".join(buf)) >= 140 or re.match(r"^(?:\d+\.|[A-Z][A-Za-z\s]{2,28}:)", ln):
            if buf:
                clauses.append(" ".join(buf))
                buf = []
        buf.append(ln)
    if buf:
        clauses.append(" ".join(buf))
    return [c for c in clauses if len(c) >= 24]


def _classify_topic(text: str) -> str:
    low = text.lower()
    if any(k in low for k in ("payment", "net ", "invoice", "due within")):
        return "Payment Terms"
    if any(k in low for k in ("renew", "notice", "expiration")):
        return "Renewal & Notice"
    if any(k in low for k in ("seat", "pricing", "tcv", "arr", "total contract", "unit price", "tier", "overage")):
        return "Pricing & Volume"
    if any(k in low for k in ("term:", "effective date", "subscription term")):
        return "Term & Dates"
    if any(k in low for k in ("late fee", "interest")):
        return "Late Fees"
    return "General Commercial"


def scan_legal_risk_traps(
    doc_texts: list[tuple[str, DocumentType, int, str]],
) -> list[RiskTrapFinding]:
    """Scan contract text pages for hidden commercial billing traps."""
    findings: list[RiskTrapFinding] = []
    seen: set[tuple[str, str]] = set()
    for doc_id, doc_type, page_num, text in doc_texts:
        for rule, level, pattern, explanation in _RISK_PATTERNS:
            m = pattern.search(text)
            if not m:
                continue
            key = (doc_id, rule)
            if key in seen:
                continue
            seen.add(key)
            start = max(0, m.start() - 40)
            end = min(len(text), m.end() + 80)
            excerpt = " ".join(text[start:end].split())
            findings.append(
                RiskTrapFinding(
                    rule=rule,
                    risk_level=level,
                    source_doc_id=doc_id,
                    doc_type=doc_type,
                    page_number=page_num,
                    excerpt=excerpt,
                    explanation=explanation,
                )
            )
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    findings.sort(key=lambda f: order[f.risk_level])
    return findings


def load_doc_texts_for_deal(
    documents: list[ExtractedContractTerms],
    raw_pdf_lookup: Optional[dict[str, bytes]] = None,
) -> list[tuple[str, DocumentType, list[tuple[int, str]]]]:
    """Retrieve per-page raw text for documents from cache or sample_contracts/."""
    out: list[tuple[str, DocumentType, list[tuple[int, str]]]] = []
    for doc in sorted(documents, key=lambda d: d.doc_type.precedence_rank):
        pdf_bytes = raw_pdf_lookup.get(doc.source_doc_id) if raw_pdf_lookup else None
        if pdf_bytes is None:
            cached_pages = _cached_sample_pages(doc.source_doc_id)
            if cached_pages:
                out.append((doc.source_doc_id, doc.doc_type, list(cached_pages)))
                continue
            # Fallback to extracted verbatim quotes when raw PDF is unavailable
            quotes = []
            for fld_name in (
                "vendor_name", "customer_name", "effective_date", "end_date",
                "payment_terms_days", "late_fee_percent", "total_contract_value",
                "annual_recurring_revenue", "minimum_annual_commitment", "auto_renew",
                "renewal_notice_days",
            ):
                fld = getattr(doc, fld_name, None)
                if fld and fld.evidence:
                    quotes.append(fld.evidence.verbatim_quote)
            out.append((doc.source_doc_id, doc.doc_type, [(1, "\n".join(quotes))]))
            continue
        pdoc = parse_pdf_bytes(pdf_bytes, filename=doc.source_doc_id)
        out.append((doc.source_doc_id, doc.doc_type, [(p.page_number, p.raw_text) for p in pdoc.pages]))
    return out


def compute_semantic_diff(
    deal_id: str,
    documents: list[ExtractedContractTerms],
    raw_pdf_lookup: Optional[dict[str, bytes]] = None,
    use_live_embeddings: bool = False,
) -> SemanticDiffReport:
    """Compare higher-precedence clauses against lower-precedence agreements."""
    loaded = load_doc_texts_for_deal(documents, raw_pdf_lookup=raw_pdf_lookup)
    flat_pages: list[tuple[str, DocumentType, int, str]] = [
        (doc_id, doc_type, pnum, text)
        for doc_id, doc_type, pages in loaded
        for pnum, text in pages
    ]
    risk_traps = scan_legal_risk_traps(flat_pages)
    doc_names = [d[0] for d in loaded]

    if len(loaded) < 2:
        return SemanticDiffReport(
            deal_id=deal_id,
            documents_compared=doc_names,
            diff_items=[],
            risk_traps=risk_traps,
            summary=(
                f"Single document analyzed; found {len(risk_traps)} billing risk signal(s)."
            ),
        )

    # Reuse singleton embedder so SHA-256 clause vector cache hits across calls
    global _DIFF_LIVE_EMBEDDER
    if use_live_embeddings:
        if _DIFF_LIVE_EMBEDDER is None:
            _DIFF_LIVE_EMBEDDER = EmbeddingService(use_live=True)
        embedder = _DIFF_LIVE_EMBEDDER
    else:
        embedder = _DIFF_LOCAL_EMBEDDER
    diff_items: list[ClauseDiffItem] = []

    prior_clauses: list[tuple[str, DocumentType, str, list[float]]] = []
    for idx, (doc_id, doc_type, pages) in enumerate(loaded):
        full_text = "\n".join(t for _, t in pages)
        clauses = _split_clauses(full_text)[:20]
        if not clauses:
            continue
        vecs, _ = embedder.embed_texts(clauses)

        if idx == 0:
            for c, v in zip(clauses, vecs):
                prior_clauses.append((doc_id, doc_type, c, v))
            continue

        for c, v in zip(clauses, vecs):
            topic = _classify_topic(c)
            if topic == "General Commercial" and not any(
                k in c.lower() for k in ("override", "supersede", "amend", "discount", "rate")
            ):
                continue

            # Match against best prior clause of the same topic or highest cosine similarity
            best_match = None
            best_sim = -1.0
            for p_doc, p_type, p_text, p_vec in prior_clauses:
                sim = cosine_similarity(v, p_vec)
                if _classify_topic(p_text) == topic:
                    sim = min(1.0, sim + 0.12)
                if sim > best_sim:
                    best_sim = sim
                    best_match = (p_doc, p_type, p_text)

            risk_flags = [
                rule
                for rule, _, pat, _ in _RISK_PATTERNS
                if pat.search(c)
            ]
            has_override_word = bool(
                re.search(r"\b(?:supersedes?|revised|amended|overrides?|replaces?)\b", c, re.I)
            )
            if best_match is None or best_sim < 0.25:
                status: DiffStatus = "ADDED"
                risk: RiskLevel = "MEDIUM" if risk_flags else "LOW"
                note = f"New {topic.lower()} language introduced in {doc_type.value}."
            elif has_override_word:
                status = "SUPERSEDED"
                risk = "HIGH" if topic == "Pricing & Volume" or "uncapped_overage" in risk_flags else "MEDIUM"
                note = f"{doc_type.value} explicitly supersedes prior {best_match[1].value} {topic.lower()} clause."
            elif best_sim >= 0.88:
                status = "UNCHANGED"
                risk = "LOW"
                note = f"Substantially consistent with prior {best_match[1].value}."
            else:
                status = "MODIFIED"
                risk = "HIGH" if topic in ("Pricing & Volume", "Payment Terms") and best_sim < 0.65 else "MEDIUM"
                note = f"Semantic drift detected in {topic.lower()} ({best_sim:.0%} similarity to {best_match[1].value})."

            if status == "UNCHANGED":
                continue

            diff_items.append(
                ClauseDiffItem(
                    topic=topic,
                    status=status,
                    risk_level=risk,
                    similarity=round(max(0.0, best_sim), 3),
                    lower_doc_id=best_match[0] if best_match else None,
                    lower_doc_type=best_match[1] if best_match else None,
                    lower_excerpt=best_match[2][:220] if best_match else None,
                    higher_doc_id=doc_id,
                    higher_doc_type=doc_type,
                    higher_excerpt=c[:240],
                    risk_flags=risk_flags,
                    impact_note=note,
                )
            )

        for c, v in zip(clauses, vecs):
            prior_clauses.append((doc_id, doc_type, c, v))

    # Deduplicate by (topic, higher_excerpt[:50]) keeping highest risk
    risk_rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    diff_items.sort(key=lambda d: (risk_rank[d.risk_level], d.similarity))
    summary = (
        f"Compared {len(doc_names)} documents: {len(diff_items)} clause change(s) "
        f"and {len(risk_traps)} billing risk trap(s) detected."
    )
    return SemanticDiffReport(
        deal_id=deal_id,
        documents_compared=doc_names,
        diff_items=diff_items[:12],
        risk_traps=risk_traps,
        summary=summary,
    )
