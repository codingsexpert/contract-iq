"""FastAPI endpoints for Hybrid RAG cross-contract semantic search."""

from __future__ import annotations

from fastapi import APIRouter, Request

from app.guardrails import enforce_rate_limit
from app.rag.chat import answer_contract_question
from app.rag.schemas import RagAnswerResponse, RagAskRequest, RagIndexStats
from app.rag.store import get_clause_store

router = APIRouter(prefix="/api/v1/rag", tags=["rag"])


@router.get("/stats", response_model=RagIndexStats)
async def rag_stats() -> RagIndexStats:
    """Return Hybrid RAG index statistics and pgvector availability."""
    return get_clause_store().get_stats()


@router.post("/reindex", response_model=RagIndexStats)
async def rag_reindex() -> RagIndexStats:
    """Ensure sample deals are indexed (and synced to pgvector if migrated)."""
    store = get_clause_store()
    store._samples_indexed = False
    store.ensure_samples_indexed(sync_remote=True)
    return store.get_stats()


@router.post("/ask", response_model=RagAnswerResponse)
async def rag_ask(request: Request, payload: RagAskRequest) -> RagAnswerResponse:
    """Answer a natural-language question across all contracts using BM25 + Vector + RRF."""
    enforce_rate_limit(request, "rag_ask", max_requests=25)
    return answer_contract_question(
        question=payload.question,
        deal_id=payload.deal_id,
        top_k=payload.top_k,
    )
