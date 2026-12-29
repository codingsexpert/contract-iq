"""Dense embedding service using Gemini `gemini-embedding-001` (768-dim) with local fallback.

Design:
- Caches embeddings by SHA-256(text) so repeated queries/re-indexes take 0ms.
- Falls back cleanly to a deterministic 768-dim signed n-gram hash projection when
  GEMINI_API_KEY is absent, offline, or rate-limited (so CI & local tests always pass).
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
from collections import OrderedDict
from typing import Optional

from app.ai.genai_client import get_genai_client
from app.config import get_settings

logger = logging.getLogger(__name__)

_TOKEN_RE = re.compile(r"[a-z0-9$%]+")


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-12:
        return vec
    return [v / norm for v in vec]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-12 or nb <= 1e-12:
        return 0.0
    return float(dot / (na * nb))


def local_hash_embed(text: str, dim: int = 768) -> list[float]:
    """Deterministic signed hashing projection over unigrams, bigrams, and char trigrams."""
    vec = [0.0] * dim
    tokens = _TOKEN_RE.findall(text.lower())
    features: list[tuple[str, float]] = []
    for tok in tokens:
        features.append((f"w:{tok}", 2.0))
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                features.append((f"c:{tok[i:i+3]}", 0.35))
    for i in range(len(tokens) - 1):
        features.append((f"b:{tokens[i]}_{tokens[i+1]}", 1.5))

    for feat, weight in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * weight
    return _l2_normalize(vec)


class EmbeddingService:
    """Batched embedding wrapper with cache and zero-cost offline fallback."""

    def __init__(self, use_live: bool = True, max_cache_size: int = 512) -> None:
        settings = get_settings()
        self.model = settings.gemini_embedding_model
        self.dim = settings.rag_embedding_dim
        self.api_key = settings.gemini_api_key
        self.use_live = use_live and bool(self.api_key)
        self._client = None
        self._max_cache_size = max_cache_size
        self._cache_lock = threading.Lock()
        self._cache: OrderedDict[tuple[str, str], list[float]] = OrderedDict()
        self.last_backend: str = self.model if self.use_live else f"local-hash-{self.dim}"

    @staticmethod
    def _cache_key(backend: str, text: str) -> tuple[str, str]:
        normalized = " ".join(text.split())
        return (backend, hashlib.sha256(normalized.encode("utf-8")).hexdigest())

    def _cache_get(self, key: tuple[str, str]) -> Optional[list[float]]:
        with self._cache_lock:
            vec = self._cache.get(key)
            if vec is not None:
                self._cache.move_to_end(key)
            return vec

    def _cache_put(self, key: tuple[str, str], vec: list[float]) -> None:
        with self._cache_lock:
            self._cache[key] = vec
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_cache_size:
                self._cache.popitem(last=False)

    def _get_client(self):
        return get_genai_client(api_key=self.api_key, timeout_ms=12000)

    def embed_texts(
        self,
        texts: list[str],
        force_backend: Optional[str] = None,
    ) -> tuple[list[list[float]], str]:
        """Return L2-normalized vectors + backend identifier used."""
        if not texts:
            return [], self.last_backend

        use_local = (
            force_backend is not None and force_backend.startswith("local-hash")
        ) or not self.use_live

        if not use_local:
            backend = self.model
            results: list[Optional[list[float]]] = [None] * len(texts)
            missing_idx: list[int] = []
            missing_texts: list[str] = []
            for idx, txt in enumerate(texts):
                key = self._cache_key(backend, txt)
                cached = self._cache_get(key)
                if cached is not None:
                    results[idx] = cached
                else:
                    missing_idx.append(idx)
                    missing_texts.append(txt[:3000])

            if missing_texts:
                try:
                    from google.genai import types

                    client = self._get_client()
                    # Batch in chunks of 32 to respect Gemini request limits cleanly.
                    batch_size = 32
                    for start in range(0, len(missing_texts), batch_size):
                        batch = missing_texts[start : start + batch_size]
                        resp = client.models.embed_content(
                            model=self.model,
                            contents=batch,
                            config=types.EmbedContentConfig(
                                output_dimensionality=self.dim
                            ),
                        )
                        for offset, emb in enumerate(resp.embeddings):
                            vec = _l2_normalize([float(x) for x in emb.values])
                            orig_i = missing_idx[start + offset]
                            raw_txt = texts[orig_i]
                            self._cache_put(self._cache_key(backend, raw_txt), vec)
                            results[orig_i] = vec
                except Exception as exc:
                    logger.warning(
                        "Gemini embedding failed (%s); falling back to local hash embeddings.",
                        str(exc)[:140],
                    )
                    use_local = True

            if not use_local and all(v is not None for v in results):
                self.last_backend = backend
                return [v for v in results if v is not None], backend

        # Deterministic local fallback
        local_backend = f"local-hash-{self.dim}"
        self.last_backend = local_backend
        vectors: list[list[float]] = []
        for txt in texts:
            key = self._cache_key(local_backend, txt)
            cached = self._cache_get(key)
            if cached is None:
                cached = local_hash_embed(txt, dim=self.dim)
                self._cache_put(key, cached)
            vectors.append(cached)
        return vectors, local_backend
