"""Optimized ClauseStore: Supabase pgvector hydration + HNSW RPC + cached BM25Index.

Optimizations over V1:
- Hydrates persisted chunks + 768-dim vectors directly from Supabase `contract_clauses`
  on Cloud Run cold start (skips re-parsing 12 PDFs & re-embedding on restart!).
- Incremental reindex: skips embedding chunks that already exist in Supabase.
- Queries Supabase `match_contract_clauses` RPC directly for dense HNSW scores.
- Maintains a precomputed `BM25Index`, rebuilt only when index contents mutate.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Optional

import httpx

from app.config import get_settings
from app.parser.pdf_parser import parse_pdf_bytes
from app.rag.chunker import build_extracted_summary_chunk, chunk_parsed_document
from app.rag.embeddings import EmbeddingService
from app.rag.hybrid_retriever import BM25Index, hybrid_rank
from app.rag.schemas import ClauseChunk, RagIndexStats, RetrievalHit
from app.schemas.contract import BoundingBox, DocumentType, ExtractedContractTerms, ParsedDocument

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"


def _parse_pgvector_literal(raw: object) -> list[float]:
    if isinstance(raw, list):
        return [float(x) for x in raw]
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [float(x) for x in parsed]
        except Exception:
            return []
    return []


def _contextual_chunk_text(chunk: ClauseChunk) -> str:
    """Prepend structured legal provenance header for richer BM25 & dense embeddings."""
    rank = chunk.doc_type.precedence_rank
    section = chunk.section_title or "General"
    header = (
        f"[Deal: {chunk.customer_name or chunk.deal_id} ({chunk.deal_id}) | "
        f"Doc: {chunk.doc_type.value} (rank {rank}) | Page: {chunk.page_number} | Section: {section}]"
    )
    return f"{header}\n{chunk.content}"


class ClauseStore:
    """Thread-safe Hybrid RAG clause index with Supabase pgvector hydration & HNSW RPC."""

    def __init__(self, use_live_embeddings: bool = True) -> None:
        self._lock = threading.RLock()
        self._init_lock = threading.Lock()
        self._embedder = EmbeddingService(use_live=use_live_embeddings)
        self._use_live = use_live_embeddings
        self._chunks: dict[str, ClauseChunk] = {}
        self._vectors: dict[str, list[float]] = {}
        self._vector_backends: dict[str, str] = {}
        self._bm25_index: Optional[BM25Index] = None
        self._samples_indexed = False
        self._index_version = 0
        self._pgvector_available: Optional[bool] = None
        self._hybrid_sql_available: Optional[bool] = None

    def _rebuild_bm25_locked(self) -> None:
        if not self._chunks:
            self._bm25_index = None
            return
        ids = list(self._chunks.keys())
        docs = [_contextual_chunk_text(self._chunks[cid]) for cid in ids]
        self._bm25_index = BM25Index(ids, docs)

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
        if not self._use_live:
            self._pgvector_available = False
            return False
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
            self._pgvector_available = resp.status_code in (200, 206)
        except Exception:
            self._pgvector_available = False
        return bool(self._pgvector_available)

    def _hydrate_from_pgvector(self) -> int:
        """Load persisted chunks & vectors from Supabase to skip cold-start re-embedding."""
        if not self._probe_pgvector():
            return 0
        cfg = self._supabase_cfg()
        if cfg is None:
            return 0
        base_url, headers = cfg
        try:
            resp = httpx.get(
                f"{base_url}/rest/v1/contract_clauses"
                "?select=id,deal_id,customer_name,source_doc_id,doc_type,page_number,"
                "section_title,content,bbox_norm,embedding,metadata&limit=500",
                headers=headers,
                timeout=6.0,
            )
            if resp.status_code not in (200, 206):
                return 0
            rows = resp.json()
            if not rows:
                return 0
            loaded_count = 0
            backend = get_settings().gemini_embedding_model
            with self._lock:
                for row in rows:
                    bbox = None
                    if row.get("bbox_norm"):
                        try:
                            bbox = BoundingBox(**row["bbox_norm"])
                        except Exception:
                            bbox = None
                    try:
                        doc_type = DocumentType(row.get("doc_type") or "UNKNOWN")
                    except ValueError:
                        doc_type = DocumentType.UNKNOWN
                    chunk = ClauseChunk(
                        id=row["id"],
                        deal_id=row["deal_id"],
                        customer_name=row.get("customer_name"),
                        source_doc_id=row["source_doc_id"],
                        doc_type=doc_type,
                        page_number=int(row.get("page_number") or 1),
                        section_title=row.get("section_title"),
                        content=row["content"],
                        bbox_norm=bbox,
                        metadata=row.get("metadata") or {},
                    )
                    vec = _parse_pgvector_literal(row.get("embedding"))
                    self._chunks[chunk.id] = chunk
                    if vec:
                        self._vectors[chunk.id] = vec
                        self._vector_backends[chunk.id] = backend
                    loaded_count += 1
                if loaded_count:
                    self._rebuild_bm25_locked()
            return loaded_count
        except Exception as exc:
            logger.warning("pgvector hydration skipped: %s", exc)
            return 0

    def _fetch_existing_pgvector_ids(self) -> set[str]:
        if not self._probe_pgvector():
            return set()
        cfg = self._supabase_cfg()
        if cfg is None:
            return set()
        base_url, headers = cfg
        try:
            resp = httpx.get(
                f"{base_url}/rest/v1/contract_clauses?select=id&limit=1000",
                headers=headers,
                timeout=4.0,
            )
            if resp.status_code in (200, 206):
                return {row["id"] for row in resp.json()}
        except Exception as exc:
            logger.debug("pgvector existing IDs lookup skipped: %s", exc)
        return set()

    def _query_hybrid_sql_rpc(
        self,
        query_text: str,
        query_vec: list[float],
        match_count: int,
        deal_id: Optional[str] = None,
    ) -> dict[str, float]:
        """Try server-side Postgres Hybrid RRF RPC (schema_v3_hybrid_sql.sql); fallback silently if absent."""
        if (
            self._hybrid_sql_available is False
            or not self._use_live
            or not query_vec
            or not self._probe_pgvector()
        ):
            return {}
        cfg = self._supabase_cfg()
        if cfg is None:
            return {}
        base_url, headers = cfg
        try:
            resp = httpx.post(
                f"{base_url}/rest/v1/rpc/match_contract_clauses_hybrid",
                headers=headers,
                json={
                    "query_text": query_text,
                    "query_embedding": query_vec,
                    "match_count": max(1, min(match_count, 50)),
                    "filter_deal_id": deal_id,
                },
                timeout=4.0,
            )
            if resp.status_code == 404:
                self._hybrid_sql_available = False
                return {}
            if resp.status_code != 200:
                return {}
            self._hybrid_sql_available = True
            return {row["id"]: float(row["similarity"]) for row in resp.json()}
        except Exception as exc:
            logger.debug("Hybrid SQL RPC skipped: %s", exc)
            return {}

    def _query_pgvector_rpc(
        self,
        query_vec: list[float],
        match_count: int,
        deal_id: Optional[str] = None,
    ) -> dict[str, float]:
        if not self._use_live or not query_vec or not self._probe_pgvector():
            return {}
        cfg = self._supabase_cfg()
        if cfg is None:
            return {}
        base_url, headers = cfg
        try:
            resp = httpx.post(
                f"{base_url}/rest/v1/rpc/match_contract_clauses",
                headers=headers,
                json={
                    "query_embedding": query_vec,
                    "match_count": max(1, min(match_count, 50)),
                    "filter_deal_id": deal_id,
                },
                timeout=4.0,
            )
            if resp.status_code != 200:
                return {}
            return {row["id"]: float(row["similarity"]) for row in resp.json()}
        except Exception:
            return {}

    def _upsert_pgvector(self, chunks: list[ClauseChunk], vectors: list[list[float]]) -> None:
        if not chunks or not self._probe_pgvector():
            return
        cfg = self._supabase_cfg()
        if cfg is None:
            return
        base_url, headers = cfg
        headers = {**headers, "Prefer": "resolution=merge-duplicates,return=minimal"}
        rows = [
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
            for chunk, vec in zip(chunks, vectors)
        ]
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

    def index_chunks(
        self,
        chunks: list[ClauseChunk],
        sync_remote: bool = True,
        skip_existing_remote: bool = False,
    ) -> int:
        if not chunks:
            return 0

        existing_remote = self._fetch_existing_pgvector_ids() if (sync_remote and skip_existing_remote) else set()
        # Only call embedding API for chunks not already in memory with the same backend
        target_backend = self._embedder.model if self._embedder.use_live else f"local-hash-{self._embedder.dim}"
        to_embed: list[ClauseChunk] = []
        with self._lock:
            for c in chunks:
                if c.id in self._chunks and self._vector_backends.get(c.id) == target_backend:
                    continue
                to_embed.append(c)

        if to_embed:
            texts = [_contextual_chunk_text(c) for c in to_embed]
            vectors, backend = self._embedder.embed_texts(texts)
            with self._lock:
                for chunk, vec in zip(to_embed, vectors):
                    self._chunks[chunk.id] = chunk
                    self._vectors[chunk.id] = vec
                    self._vector_backends[chunk.id] = backend
                self._rebuild_bm25_locked()
                self._index_version += 1

        if sync_remote:
            upload_pairs: list[tuple[ClauseChunk, list[float]]] = []
            with self._lock:
                for c in chunks:
                    if skip_existing_remote and c.id in existing_remote:
                        continue
                    vec = self._vectors.get(c.id)
                    if vec:
                        upload_pairs.append((c, vec))
            if upload_pairs:
                self._upsert_pgvector([p[0] for p in upload_pairs], [p[1] for p in upload_pairs])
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

        return self.index_chunks(all_chunks, sync_remote=sync_remote, skip_existing_remote=True)

    def reindex_samples(self, sync_remote: bool = True) -> None:
        """Public helper to force sample re-indexing without mutating private flags."""
        with self._lock:
            self._samples_indexed = False
        self.ensure_samples_indexed(sync_remote=sync_remote)

    def ensure_samples_indexed(self, sync_remote: bool = False) -> None:
        """Hydrate from Supabase pgvector on cold start without holding _lock during HTTP I/O."""
        if self._samples_indexed and not sync_remote:
            return
        with self._init_lock:
            if self._samples_indexed and not sync_remote:
                return
            if not self._samples_indexed and self._use_live:
                hydrated = self._hydrate_from_pgvector()
                if hydrated >= 20:
                    with self._lock:
                        self._samples_indexed = True
                    if not sync_remote:
                        return
            self._index_samples_from_disk(sync_remote=sync_remote)
            with self._lock:
                self._samples_indexed = True

    def _index_samples_from_disk(self, sync_remote: bool = False) -> None:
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
            self.index_chunks(all_chunks, sync_remote=sync_remote, skip_existing_remote=True)

    def search(
        self,
        query: str,
        top_k: int = 6,
        deal_id: Optional[str] = None,
    ) -> tuple[list[RetrievalHit], str, str, int, int]:
        """Run Hybrid Search using cached BM25Index + pgvector HNSW RPC (or in-memory cosine) + RRF."""
        self.ensure_samples_indexed(sync_remote=False)

        with self._lock:
            chunks = [
                c
                for c in self._chunks.values()
                if deal_id is None or c.deal_id == deal_id
            ]
            if not chunks:
                return [], "bm25+vector+rrf+rerank", self._embedder.last_backend, 0, 0
            backends = [self._vector_backends.get(c.id, "") for c in chunks]
            dominant_backend = max(set(backends), key=backends.count)
            bm25_idx = self._bm25_index

        q_vecs, q_backend = self._embedder.embed_texts([query], force_backend=dominant_backend)
        query_vec = q_vecs[0] if q_vecs else []

        # True server-side Postgres Hybrid RRF RPC (v3) -> HNSW RPC (v2) -> in-memory cosine
        rpc_scores: dict[str, float] = {}
        used_hybrid_sql = False
        if self._pgvector_available and not q_backend.startswith("local-hash"):
            rpc_scores = self._query_hybrid_sql_rpc(
                query_text=query,
                query_vec=query_vec,
                match_count=max(top_k * 4, 20),
                deal_id=deal_id,
            )
            if rpc_scores:
                used_hybrid_sql = True
            else:
                rpc_scores = self._query_pgvector_rpc(
                    query_vec=query_vec,
                    match_count=max(top_k * 4, 20),
                    deal_id=deal_id,
                )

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
            bm25_index=bm25_idx,
            vector_score_overrides=rpc_scores or None,
        )
        deals_searched = len({c.deal_id for c in chunks})
        mode = (
            "pgvector-hybrid-sql+rrf+rerank"
            if used_hybrid_sql
            else (
                "pgvector-hnsw+bm25+rrf+rerank"
                if rpc_scores
                else ("pgvector+bm25+rrf+rerank" if self._pgvector_available else "bm25+vector+rrf+rerank")
            )
        )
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
