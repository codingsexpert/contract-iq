"""RAG Ablation Benchmark comparing BM25 Only vs Vector Only vs Hybrid RRF vs Hybrid + Rerank.

Computes standard Information Retrieval metrics across the 20-query golden dataset:
- Recall@3
- Recall@5
- MRR (Mean Reciprocal Rank)
- NDCG@5 (Normalized Discounted Cumulative Gain)
- Avg retrieval latency (ms)

Run from repo root:
    PYTHONPATH=backend backend/.venv/bin/python backend/evals/rag_ablation.py
"""

from __future__ import annotations

import argparse
import json
import math
import re
import time
from pathlib import Path
from typing import Any

from app.rag.embeddings import cosine_similarity
from app.rag.hybrid_retriever import _rerank_signal, tokenize
from app.rag.store import ClauseStore

GOLDEN_PATH = Path(__file__).resolve().parent / "rag_golden_qa.json"
OUT_PATH = Path(__file__).resolve().parent / "latest_rag_ablation.json"


def _is_relevant(chunk, expected_deals: list[str], expected_keywords: list[str]) -> bool:
    if chunk.deal_id not in expected_deals:
        return False
    hay = f"{chunk.customer_name or ''} {chunk.section_title or ''} {chunk.content}".lower()
    if not expected_keywords:
        return True
    # Word-boundary match prevents short keywords like "no" from matching "notice" or "novabilling"
    return any(
        re.search(rf"\b{re.escape(kw.lower())}\b", hay) is not None
        for kw in expected_keywords
    )


def _compute_metrics(ranked_rels: list[list[int]]) -> dict[str, float]:
    n = len(ranked_rels)
    if n == 0:
        return {"recall_at_3": 0.0, "recall_at_5": 0.0, "mrr": 0.0, "ndcg_at_5": 0.0}

    r3 = r5 = mrr = ndcg5 = 0.0
    for rels in ranked_rels:
        if any(rels[:3]):
            r3 += 1.0
        if any(rels[:5]):
            r5 += 1.0
        for rank_idx, rel in enumerate(rels, start=1):
            if rel:
                mrr += 1.0 / rank_idx
                break
        dcg = sum((rel / math.log2(rank_idx + 1)) for rank_idx, rel in enumerate(rels[:5], start=1))
        ideal_count = min(5, max(1, sum(rels)))
        idcg = sum((1.0 / math.log2(rank_idx + 1)) for rank_idx in range(1, ideal_count + 1))
        ndcg5 += (dcg / idcg) if idcg > 0 else 0.0

    return {
        "recall_at_3": round(r3 / n, 4),
        "recall_at_5": round(r5 / n, 4),
        "mrr": round(mrr / n, 4),
        "ndcg_at_5": round(ndcg5 / n, 4),
    }


def run_ablation(use_live_embeddings: bool = False) -> dict[str, Any]:
    queries = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    store = ClauseStore(use_live_embeddings=use_live_embeddings)
    store.ensure_samples_indexed(sync_remote=False)

    chunks = list(store._chunks.values())
    vectors = [store._vectors.get(c.id, []) for c in chunks]
    bm25_idx = store._bm25_index
    assert bm25_idx is not None

    # Warm query embeddings once so strategy latency reflects fair retrieval-only speed
    q_vecs_all, _ = store._embedder.embed_texts(
        [q["question"] for q in queries],
        force_backend=store._embedder.last_backend,
    )

    strategies = ("bm25_only", "vector_only", "hybrid_rrf", "hybrid_rrf_rerank")
    results: dict[str, Any] = {}

    for strat in strategies:
        ranked_rels: list[list[int]] = []
        t0 = time.perf_counter()
        for q_idx, q_item in enumerate(queries):
            q = q_item["question"]
            exp_deals = q_item["expected_deal_ids"]
            exp_kws = q_item.get("expected_keywords", [])

            bm25 = bm25_idx.score_subset(q, [c.id for c in chunks])
            q_vec = q_vecs_all[q_idx] if q_idx < len(q_vecs_all) else []
            vec = [cosine_similarity(q_vec, v) if v else 0.0 for v in vectors]

            if strat == "bm25_only":
                order = sorted(range(len(chunks)), key=lambda i: bm25[i], reverse=True)
            elif strat == "vector_only":
                order = sorted(range(len(chunks)), key=lambda i: vec[i], reverse=True)
            else:
                b_ord = sorted(range(len(chunks)), key=lambda i: bm25[i], reverse=True)
                v_ord = sorted(range(len(chunks)), key=lambda i: vec[i], reverse=True)
                b_rank = {i: r + 1 for r, i in enumerate(b_ord)}
                v_rank = {i: r + 1 for r, i in enumerate(v_ord)}
                rrf_k = 60
                q_toks = tokenize(q)
                scored = []
                for i in range(len(chunks)):
                    rrf = (1.0 / (rrf_k + b_rank[i])) + (1.0 / (rrf_k + v_rank[i]))
                    if strat == "hybrid_rrf_rerank":
                        rrf_norm = rrf / (2.0 / (rrf_k + 1.0))
                        rerank = _rerank_signal(q, chunks[i], q_toks)
                        scored.append((i, 0.80 * rrf_norm + 0.20 * rerank))
                    else:
                        scored.append((i, rrf))
                scored.sort(key=lambda x: x[1], reverse=True)
                order = [i for i, _ in scored]

            rels = [
                1 if _is_relevant(chunks[i], exp_deals, exp_kws) else 0
                for i in order[:5]
            ]
            ranked_rels.append(rels)

        avg_ms = round(((time.perf_counter() - t0) * 1000) / max(len(queries), 1), 2)
        metrics = _compute_metrics(ranked_rels)
        metrics["avg_latency_ms"] = avg_ms
        results[strat] = metrics

    report = {
        "queries_evaluated": len(queries),
        "chunks_indexed": len(chunks),
        "embedding_backend": store._embedder.last_backend,
        "strategies": results,
    }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="Use deterministic local-hash embeddings.")
    parser.add_argument("--out", type=str, default="", help="Optional output JSON filename inside evals/.")
    args = parser.parse_args()
    out = run_ablation(use_live_embeddings=not args.offline)
    target = Path(__file__).resolve().parent / args.out if args.out else OUT_PATH
    target.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))
