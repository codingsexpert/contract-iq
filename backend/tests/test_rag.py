"""Tests for Hybrid RAG (BM25 + Dense Vector + RRF + Reranking) and /api/v1/rag/*."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.parser.pdf_parser import parse_pdf_bytes
from app.rag.chat import answer_contract_question
from app.rag.chunker import chunk_parsed_document
from app.rag.embeddings import EmbeddingService, cosine_similarity, local_hash_embed
from app.rag.hybrid_retriever import bm25_scores, hybrid_rank
from app.rag.store import ClauseStore
from app.schemas.contract import DocumentType

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"


def test_local_embeddings_normalized_and_deterministic():
    v1 = local_hash_embed("Payment terms are Net 60 days.", dim=768)
    v2 = local_hash_embed("Payment terms are Net 60 days.", dim=768)
    v3 = local_hash_embed("Annual subscription auto-renews with 60 days notice.", dim=768)
    assert len(v1) == 768
    assert cosine_similarity(v1, v2) > 0.999
    assert cosine_similarity(v1, v3) < cosine_similarity(v1, v2)


def test_chunker_preserves_provenance_and_tables():
    pdf_bytes = (SAMPLE_DIR / "globex_conflict_order_form.pdf").read_bytes()
    pdoc = parse_pdf_bytes(pdf_bytes, filename="globex_conflict_order_form.pdf")
    chunks = chunk_parsed_document(
        parsed_doc=pdoc,
        deal_id="globex_conflict",
        doc_type=DocumentType.ORDER_FORM,
        customer_name="Globex Manufacturing Ltd.",
    )
    assert len(chunks) >= 2
    assert all(c.deal_id == "globex_conflict" for c in chunks)
    assert all(c.page_number >= 1 for c in chunks)
    assert any(c.metadata.get("kind") == "table" for c in chunks)
    assert any(c.bbox_norm is not None for c in chunks)


def test_bm25_and_hybrid_rank_cross_deal_diversity():
    store = ClauseStore(use_live_embeddings=False)
    store.ensure_samples_indexed(sync_remote=False)

    # BM25 exact term check
    scores = bm25_scores("Net 60 Globex", ["Acme is Net 30", "Globex is Net 60"])
    assert scores[1] > scores[0]

    hits, mode, backend, deals_searched, chunks_searched = store.search(
        query="Compare payment terms Net 30 Net 60 across deals",
        top_k=4,
    )
    assert len(hits) == 4
    assert deals_searched >= 4
    assert chunks_searched >= 8
    assert "rrf" in mode
    assert backend == "local-hash-768"
    assert len({h.chunk.deal_id for h in hits}) >= 3
    assert [h.citation_index for h in hits] == [1, 2, 3, 4]


def test_rag_chat_extractive_fallback_cites_sources():
    store = ClauseStore(use_live_embeddings=False)
    store.ensure_samples_indexed(sync_remote=False)
    resp = answer_contract_question(
        question="Which customers auto-renew and what is their notice window?",
        store=store,
        use_llm=False,
        top_k=5,
    )
    assert resp.model_used == "extractive-fallback"
    assert len(resp.citations) == 5
    assert "[1]" in resp.answer


def test_rag_endpoints_work_offline(monkeypatch):
    # Force offline fallback in unit tests so CI never spends Gemini quota
    monkeypatch.setattr("app.rag.store._STORE_INSTANCE", ClauseStore(use_live_embeddings=False))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        client = TestClient(app)
        stats_res = client.get("/api/v1/rag/stats")
        assert stats_res.status_code == 200
        stats = stats_res.json()
        assert stats["indexed_deals"] >= 4
        assert stats["indexed_chunks"] >= 8

        ask_res = client.post(
            "/api/v1/rag/ask",
            json={"question": "What are Globex payment terms?", "deal_id": "globex_conflict", "top_k": 3},
        )
        assert ask_res.status_code == 200
        data = ask_res.json()
        assert len(data["citations"]) >= 1
        assert all(c["chunk"]["deal_id"] == "globex_conflict" for c in data["citations"])
    finally:
        monkeypatch.setattr("app.rag.store._STORE_INSTANCE", None)
        get_settings.cache_clear()


def test_hybrid_rank_respects_empty_input():
    assert hybrid_rank("anything", [], [], [], top_k=5) == []
    svc = EmbeddingService(use_live=False)
    vecs, backend = svc.embed_texts([])
    assert vecs == []
    assert backend == "local-hash-768"
