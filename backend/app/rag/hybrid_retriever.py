"""Pure-Python Hybrid Retrieval + Reranking: BM25 (Okapi) + Dense Cosine + RRF.

Implements:
1. Sparse lexical retrieval with Okapi BM25 (exact numbers, Net terms, customer names).
2. Dense semantic retrieval via cosine similarity over 768-dim embeddings.
3. Reciprocal Rank Fusion (RRF, k=60) combining both ranked lists safely.
4. Lightweight cross-signal reranker (phrase hits, numeric overlap, precedence boost).
5. Optional cross-deal diversity pass so global comparison queries cover multiple deals.
"""

from __future__ import annotations

import math
import re
from collections import Counter

from app.rag.embeddings import cosine_similarity
from app.rag.schemas import ClauseChunk, RetrievalHit

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "in",
    "on", "for", "with", "and", "or", "by", "at", "from", "this", "that",
    "it", "as", "all", "any", "what", "which", "who", "how", "do", "does",
    "did", "can", "will", "me", "my", "our", "across", "show", "tell", "about",
}
_RECENCY_HINTS = {"latest", "final", "revised", "current", "override", "overrides", "effective", "actual"}


def tokenize(text: str) -> list[str]:
    low = text.lower()
    # Keep combined Net terms (e.g., "net 60" -> "net60" + "net" + "60") for exact recall.
    tokens = _TOKEN_RE.findall(low)
    extra = []
    for i in range(len(tokens) - 1):
        if tokens[i] == "net" and tokens[i + 1].isdigit():
            extra.append(f"net{tokens[i + 1]}")
        if tokens[i] == "auto" and tokens[i + 1] in {"renew", "renews", "renewal"}:
            extra.append("autorenew")
    return [t for t in tokens + extra if t not in _STOPWORDS and len(t) >= 2 or t.isdigit()]


def bm25_scores(query: str, docs: list[str], k1: float = 1.5, b: float = 0.75) -> list[float]:
    if not docs:
        return []
    q_tokens = tokenize(query)
    if not q_tokens:
        return [0.0] * len(docs)

    doc_tokens = [tokenize(d) for d in docs]
    doc_lens = [len(dt) for dt in doc_tokens]
    avgdl = sum(doc_lens) / max(len(doc_lens), 1)
    if avgdl <= 0:
        return [0.0] * len(docs)

    n_docs = len(docs)
    df: Counter[str] = Counter()
    tfs: list[Counter[str]] = []
    for dt in doc_tokens:
        c = Counter(dt)
        tfs.append(c)
        for tok in c:
            df[tok] += 1

    scores: list[float] = []
    for idx, tf_counter in enumerate(tfs):
        score = 0.0
        dl = doc_lens[idx]
        denom_norm = k1 * (1.0 - b + b * (dl / avgdl))
        for term in q_tokens:
            tf = tf_counter.get(term, 0)
            if tf == 0:
                continue
            doc_freq = df.get(term, 0)
            idf = math.log(1.0 + (n_docs - doc_freq + 0.5) / (doc_freq + 0.5))
            score += idf * ((tf * (k1 + 1.0)) / (tf + denom_norm))
        scores.append(score)
    return scores


def _rerank_signal(query: str, chunk: ClauseChunk, q_tokens: list[str]) -> float:
    q_low = query.lower().strip()
    text_low = f"{chunk.section_title or ''} {chunk.customer_name or ''} {chunk.content}".lower()
    c_tokens = set(tokenize(text_low))

    overlap = len(set(q_tokens) & c_tokens) / max(len(set(q_tokens)), 1)
    bonus = 0.0

    # Exact short phrase / entity match boost
    for phrase in re.findall(r"\b(?:net\s+\d+|auto[\s-]?renew\w*|renewal\s+notice|late\s+fee|minimum\s+(?:annual\s+)?commitment|payment\s+terms|billing\s+cycle|total\s+contract\s+value|overage)\b", q_low):
        if phrase in text_low:
            bonus += 0.22

    # Structured summary chunk gives high precision for comparison & numeric QA
    if chunk.metadata.get("kind") == "structured_summary":
        bonus += 0.14

    # Customer name exact hit
    if chunk.customer_name:
        first_word = chunk.customer_name.lower().split()[0]
        if len(first_word) >= 3 and first_word in q_low:
            bonus += 0.25

    # Precedence boost when query asks for final/latest/override terms
    if set(q_tokens) & _RECENCY_HINTS:
        bonus += 0.06 * int(chunk.metadata.get("precedence_rank", 0))

    return round(min(1.0, 0.55 * overlap + bonus), 4)


def hybrid_rank(
    query: str,
    chunks: list[ClauseChunk],
    embeddings: list[list[float]],
    query_embedding: list[float],
    top_k: int = 6,
    rrf_k: int = 60,
    ensure_deal_diversity: bool = True,
) -> list[RetrievalHit]:
    """Rank chunks using BM25 + Dense Cosine + RRF + Reranker."""
    if not chunks:
        return []

    texts = [
        f"{c.customer_name or ''} {c.deal_id} {c.section_title or ''} {c.content}"
        for c in chunks
    ]
    bm25 = bm25_scores(query, texts)
    vec = [
        cosine_similarity(query_embedding, emb) if emb else 0.0
        for emb in embeddings
    ]

    bm25_order = sorted(range(len(chunks)), key=lambda i: bm25[i], reverse=True)
    vec_order = sorted(range(len(chunks)), key=lambda i: vec[i], reverse=True)

    bm25_rank = {idx: rank + 1 for rank, idx in enumerate(bm25_order)}
    vec_rank = {idx: rank + 1 for rank, idx in enumerate(vec_order)}

    q_tokens = tokenize(query)
    hits: list[RetrievalHit] = []
    for i, chunk in enumerate(chunks):
        rrf = (1.0 / (rrf_k + bm25_rank[i])) + (1.0 / (rrf_k + vec_rank[i]))
        rerank = _rerank_signal(query, chunk, q_tokens)
        # Normalize RRF into ~[0..1] scale (max ≈ 2/(rrf_k+1))
        rrf_norm = rrf / (2.0 / (rrf_k + 1.0))
        final = round(0.55 * rrf_norm + 0.45 * rerank, 4)
        hits.append(
            RetrievalHit(
                chunk=chunk,
                bm25_score=round(bm25[i], 4),
                vector_score=round(vec[i], 4),
                rrf_score=round(rrf, 5),
                rerank_score=rerank,
                final_score=final,
            )
        )

    hits.sort(key=lambda h: h.final_score, reverse=True)

    # Diversity pass for multi-deal comparison queries (pick best chunk per deal first)
    if ensure_deal_diversity and len({h.chunk.deal_id for h in hits}) > 1:
        selected: list[RetrievalHit] = []
        seen_deals: set[str] = set()
        leftovers: list[RetrievalHit] = []
        for h in hits:
            if h.chunk.deal_id not in seen_deals and len(selected) < top_k:
                selected.append(h)
                seen_deals.add(h.chunk.deal_id)
            else:
                leftovers.append(h)
        while len(selected) < top_k and leftovers:
            selected.append(leftovers.pop(0))
        selected.sort(key=lambda h: h.final_score, reverse=True)
        top_hits = selected[:top_k]
    else:
        top_hits = hits[:top_k]

    for idx, hit in enumerate(top_hits, start=1):
        hit.citation_index = idx
    return top_hits
