"""Pydantic schemas for Hybrid RAG indexing, retrieval, and cross-contract QA."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from app.schemas.contract import BoundingBox, DocumentType


class ClauseChunk(BaseModel):
    """Single clause-level document chunk stored for BM25 + pgvector retrieval."""

    id: str
    deal_id: str
    customer_name: Optional[str] = None
    source_doc_id: str
    doc_type: DocumentType = DocumentType.UNKNOWN
    page_number: int = Field(default=1, ge=1)
    section_title: Optional[str] = None
    content: str = Field(..., min_length=1)
    bbox_norm: Optional[BoundingBox] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrievalHit(BaseModel):
    """Ranked search hit exposing individual hybrid retrieval scores."""

    chunk: ClauseChunk
    bm25_score: float = 0.0
    vector_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0
    final_score: float = 0.0
    citation_index: int = 1


class RagAskRequest(BaseModel):
    """Natural-language question request across one or all indexed contracts."""

    question: str = Field(..., min_length=3, max_length=600)
    deal_id: Optional[str] = None
    top_k: int = Field(default=6, ge=1, le=15)


class RagAnswerResponse(BaseModel):
    """Grounded answer with verbatim clause citations and retrieval trace."""

    question: str
    answer: str
    model_used: str
    retrieval_mode: str
    embedding_backend: str
    latency_ms: float
    citations: list[RetrievalHit] = Field(default_factory=list)
    deals_searched: int = 0
    chunks_searched: int = 0
    cache_hit: bool = False
    citation_grounded: bool = True
    invalid_citations: list[int] = Field(default_factory=list)
    claim_support_rate: float = 1.0
    unsupported_claims: list[str] = Field(default_factory=list)


class RagIndexStats(BaseModel):
    """Live index telemetry for the Hybrid RAG store."""

    indexed_deals: int
    indexed_chunks: int
    deals: list[str] = Field(default_factory=list)
    embedding_backend: str
    pgvector_configured: bool
    pgvector_available: bool
