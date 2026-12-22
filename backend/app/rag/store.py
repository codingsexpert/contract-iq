"""Clause store supporting Supabase pgvector (when migrated) + fast in-memory index.

Ensures zero crashes before `schema_v2_pgvector.sql` is applied, and automatically
persists/queries pgvector when configured and available.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Optional

import httpx

from app.config import get_settings
from app.parser.pdf_parser import parse_pdf_bytes
from app.rag.chunker import build_extracted_summary_chunk, chunk_parsed_document
from app.rag.embeddings import EmbeddingService
from app.rag.hybrid_retriever import hybrid_rank
from app.rag.schemas import ClauseChunk, RagIndexStats, RetrievalHit
from app.schemas.contract import DocumentType, ExtractedContractTerms, ParsedDocument

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"


class ClauseStore:
    """Thread-safe Hybrid RAG clause index with optional Supabase pgvector sync."""

    def __init__(self, use_live_embeddings: bool = True) -> None:
        self._lock = threading.RLock()
        self._embedder = EmbeddingService(use_live=use_live_embeddings)
        self._chunks: dict[str, ClauseChunk] = {}
        self._vectors: dict[str, list[float]] = {}
        self._vector_backends: dict[str, str] = {}
        self._samples_indexed = False
        self._pgvector_available: Optional[bool] = None

    def _supabase_cfg(self) -> Optional[tuple[str, dict[str, str]]]:
        s = get_settings()
        if not s.supabase_url or not s.supabase_service_role_key:
            return None
        return (
            s.supabase_url.rstrip("/"),
            {
                "apikey": s.supabase_service_role_key,
                "Authorization": f"Bearer {s.supabase_service_role_key}",
                "Content-Type": "application/json",
            },
        )

    def _probe_pgvector(self) -> bool:
        if self._pgvector_available is not None:
            return self._pgvector_available
        cfg = self._supabase_cfg()
        if cfg is None:
            self._pgvector_available = False
            return False
        base_url, headers = cfg
        try:
            resp = httpx.get(
                f"{base_url}/rest/v1/contract_clauses?select=id&limit=1",
                headers=headers,
                timeout=3.0,
            )
            self._pgvector_available = resp.status_code == 200
        except Exception:
            self._pgvector_available = False
        return bool(self._pgvector_available)

    def _upsert_pgvector(self, chunks: list[ClauseChunk], vectors: list[list[float]]) -> None:
        if not self._probe_pgvector():
            return
        cfg = self._supabase_cfg()
        if cfg is None:
            return
        base_url, headers = cfg
        headers = {**headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        rows = []
        for chunk, vec in zip(chunks, vectors):
            rows.append(
                {
                    "id": chunk.id,
                    "deal_id": chunk.deal_id,
                    "customer_name": chunk.customer_name,
                    "source_doc_id": chunk.source_doc_id,
                    "doc_type": chunk.doc_type.value,
                    "page_number": chunk.page_number,
                    "section_title": chunk.section_title,
                    "content": chunk.content,
                    "bbox_norm": chunk.bbox_norm.model_dump() if chunk.bbox_norm else None,
                    "embedding": vec,
                    "metadata": chunk.metadata,
                }
            )
        try:
            resp = httpx.post(
                f"{base_url}/rest/v1/contract_clauses",
                headers=headers,
                json=rows,
                timeout=8.0,
            )
            if resp.status_code not in (200, 201, 204):
                logger.warning(
                    "pgvector upsert failed (HTTP %s): %s",
                    resp.status_code,
                    resp.text[:160],
                )
        except Exception as exc:
            logger.warning("pgvector upsert error: %s", exc)

    def index_chunks(self, chunks: list[ClauseChunk], sync_remote: bool = True) -> int:
        if not chunks:
            return 0
        texts = [
            f"{c.customer_name or ''} | {c.section_title or ''} | {c.content}"
            for c in chunks
        ]
        vectors, backend = self._embedder.embed_texts(texts)
        with self._lock:
            for chunk, vec in zip(chunks, vectors):
                self._chunks[chunk.id] = chunk
                self._vectors[chunk.id] = vec
                self._vector_backends[chunk.id] = backend
        if sync_remote:
            self._upsert_pgvector(chunks, vectors)
        return len(chunks)

    def index_parsed_documents(
        self,
        deal_id: str,
        parsed_docs: list[ParsedDocument],
        extracted_docs: Optional[list[ExtractedContractTerms]] = None,
        customer_name: Optional[str] = None,
        sync_remote: bool = True,
    ) -> int:
        all_chunks: list[ClauseChunk] = []
        ext_map = {e.source_doc_id: e for e in (extracted_docs or [])}

        resolved_customer = customer_name
        if not resolved_customer and extracted_docs:
            for ed in extracted_docs:
                if ed.customer_name and ed.customer_name.effective_value:
                    resolved_customer = str(ed.customer_name.effective_value)
                    break

        for pdoc in parsed_docs:
            ext = ext_map.get(pdoc.source_doc_id)
            doc_type = ext.doc_type if ext else DocumentType.UNKNOWN
            all_chunks.extend(
                chunk_parsed_document(
                    parsed_doc=pdoc,
                    deal_id=deal_id,
                    doc_type=doc_type,
                    customer_name=resolved_customer,
                )
            )
            if ext is not None:
                summary = build_extracted_summary_chunk(deal_id, ext, customer_name=resolved_customer)
                if summary is not None:
                    all_chunks.append(summary)

        return self.index_chunks(all_chunks, sync_remote=sync_remote)

    def ensure_samples_indexed(self, sync_remote: bool = False) -> None:
        """Lazily index pre-loaded sample deals so cross-contract RAG works on first click."""
        with self._lock:
            if self._samples_indexed:
                return
            self._samples_indexed = True

        # Lazy import avoids circular import with deals router at module load time.
        from app.api.deals import _SAMPLE_CATALOG, _build_grounded_sample_docs

        all_chunks: list[ClauseChunk] = []
        for meta in _SAMPLE_CATALOG:
            try:
                ext_docs = _build_grounded_sample_docs(meta.deal_id)
            except Exception as exc:
                logger.warning("Sample RAG extraction skipped for %s: %s", meta.deal_id, exc)
                ext_docs = []
            ext_map = {e.source_doc_id: e for e in ext_docs}
            for filename in meta.documents:
                pdf_path = SAMPLE_DIR / filename
                if not pdf_path.exists():
                    continue
                pdoc = parse_pdf_bytes(pdf_path.read_bytes(), filename=filename)
                ext = ext_map.get(filename)
                doc_type = ext.doc_type if ext else DocumentType.UNKNOWN
                all_chunks.extend(
                    chunk_parsed_document(
                        parsed_doc=pdoc,
                        deal_id=meta.deal_id,
                        doc_type=doc_type,
                        customer_name=meta.customer,
                    )
                )
                if ext is not None:
                    summary = build_extracted_summary_chunk(
                        deal_id=meta.deal_id,
                        extracted_doc=ext,
                        customer_name=meta.customer,
                    )
                    if summary is not None:
                        all_chunks.append(summary)

        # Also index any extra synthetic deals in sample_contracts/ not in the 4-deal UI catalog
        catalog_files = {f for m in _SAMPLE_CATALOG for f in m.documents}
        for pdf_path in sorted(SAMPLE_DIR.glob("*.pdf")):
            if pdf_path.name in catalog_files:
                continue
            try:
                pdoc = parse_pdf_bytes(pdf_path.read_bytes(), filename=pdf_path.name)
                deal_slug = pdf_path.stem.replace("_msa", "").replace("_order_form", "")
                all_chunks.extend(
                    chunk_parsed_document(
                        parsed_doc=pdoc,
                        deal_id=deal_slug,
                        customer_name=deal_slug.replace("_", " ").title(),
                    )
                )
            except Exception:
                continue

        if all_chunks:
            self.index_chunks(all_chunks, sync_remote=sync_remote)

    def search(
        self,
        query: str,
        top_k: int = 6,
        deal_id: Optional[str] = None,
    ) -> tuple[list[RetrievalHit], str, str, int, int]:
        """Run Hybrid BM25 + Vector + RRF + Rerank search.

        Returns `(hits, retrieval_mode, embedding_backend, deals_searched, chunks_searched)`.
        """
        self.ensure_samples_indexed(sync_remote=False)

        with self._lock:
            chunks = [
                c
                for c in self._chunks.values()
                if deal_id is None or c.deal_id == deal_id
            ]
            if not chunks:
                return [], "hybrid-bm25-vector-rrf", self._embedder.last_backend, 0, 0
            # Detect dominant vector backend so query vector matches chunk vector space.
            backends = [self._vector_backends.get(c.id, "") for c in chunks]
            dominant_backend = max(set(backends), key=backends.count)

        q_vecs, q_backend = self._embedder.embed_texts([query], force_backend=dominant_backend)
        query_vec = q_vecs[0] if q_vecs else []

        with self._lock:
            vectors = [
                self._vectors.get(c.id, []) if self._vector_backends.get(c.id) == q_backend else []
                for c in chunks
            ]

        hits = hybrid_rank(
            query=query,
            chunks=chunks,
            embeddings=vectors,
            query_embedding=query_vec,
            top_k=top_k,
            ensure_deal_diversity=(deal_id is None),
        )
        deals_searched = len({c.deal_id for c in chunks})
        mode = "pgvector+bm25+rrf+rerank" if self._pgvector_available else "bm25+vector+rrf+rerank"
        return hits, mode, q_backend, deals_searched, len(chunks)

    def get_stats(self) -> RagIndexStats:
        self.ensure_samples_indexed(sync_remote=False)
        with self._lock:
            deals = sorted({c.deal_id for c in self._chunks.values()})
            n_chunks = len(self._chunks)
        return RagIndexStats(
            indexed_deals=len(deals),
            indexed_chunks=n_chunks,
            deals=deals,
            embedding_backend=self._embedder.last_backend,
            pgvector_configured=self._supabase_cfg() is not None,
            pgvector_available=bool(self._pgvector_available),
        )


_STORE_INSTANCE: Optional[ClauseStore] = None
_STORE_LOCK = threading.Lock()


def get_clause_store() -> ClauseStore:
    global _STORE_INSTANCE
    if _STORE_INSTANCE is None:
        with _STORE_LOCK:
            if _STORE_INSTANCE is None:
                _STORE_INSTANCE = ClauseStore(use_live_embeddings=True)
    return _STORE_INSTANCE
