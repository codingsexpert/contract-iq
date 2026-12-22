"""Gemini Context Caching manager for repeated large MSA templates.

Caches large repeated document prefixes (SHA-256 keyed) via `client.caches.create`
when documents exceed Gemini's minimum token threshold (~4096 tokens), while keeping
exact hit/miss/token-savings telemetry and gracefully falling back on short docs.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from typing import Any, Optional

from pydantic import BaseModel

from app.config import get_settings

logger = logging.getLogger(__name__)

_MIN_CHARS_FOR_REMOTE_CACHE = 16000  # ~4000+ tokens (meets Gemini context cache minimum)


class ContextCacheStats(BaseModel):
    hits: int
    misses: int
    skipped_short_docs: int
    local_entries: int
    live_remote_caches: int
    estimated_tokens_saved: int
    min_chars_for_remote_cache: int = _MIN_CHARS_FOR_REMOTE_CACHE


class _CacheRecord:
    def __init__(
        self,
        key: str,
        label: str,
        approx_tokens: int,
        ttl_seconds: int,
        remote_name: Optional[str] = None,
    ) -> None:
        self.key = key
        self.label = label
        self.approx_tokens = approx_tokens
        self.expires_at = time.monotonic() + ttl_seconds
        self.remote_name = remote_name


class GeminiContextCacheManager:
    """Thread-safe content-addressed cache manager for repeated MSA contexts."""

    def __init__(self, ttl_seconds: int = 1800) -> None:
        self._lock = threading.RLock()
        self._ttl_seconds = ttl_seconds
        self._records: dict[str, _CacheRecord] = {}
        self.hits = 0
        self.misses = 0
        self.skipped_short_docs = 0
        self.estimated_tokens_saved = 0

    def _prune(self) -> None:
        now = time.monotonic()
        expired = [k for k, r in self._records.items() if r.expires_at <= now]
        for k in expired:
            self._records.pop(k, None)

    def lookup_or_register(
        self,
        label: str,
        content: str,
        model: str = "gemini-3-flash-preview",
        client: Any = None,
    ) -> tuple[Optional[str], str]:
        """Check cache by content hash; create a Gemini remote cache for large docs."""
        if not content:
            return None, "empty"
        digest = hashlib.sha256(content.encode("utf-8")).hexdigest()[:24]
        approx_tokens = max(1, len(content) // 4)

        with self._lock:
            self._prune()
            existing = self._records.get(digest)
            if existing is not None:
                self.hits += 1
                self.estimated_tokens_saved += existing.approx_tokens
                return existing.remote_name, "cache_hit"

        if len(content) < _MIN_CHARS_FOR_REMOTE_CACHE:
            with self._lock:
                self.skipped_short_docs += 1
                self._records[digest] = _CacheRecord(
                    key=digest,
                    label=label,
                    approx_tokens=approx_tokens,
                    ttl_seconds=self._ttl_seconds,
                    remote_name=None,
                )
            return None, "below_min_tokens"

        remote_name: Optional[str] = None
        settings = get_settings()
        if client is not None and settings.gemini_api_key:
            try:
                from google.genai import types

                created = client.caches.create(
                    model=model,
                    config=types.CreateCachedContentConfig(
                        display_name=f"contractiq-{digest[:10]}",
                        contents=[content],
                        ttl=f"{self._ttl_seconds}s",
                    ),
                )
                remote_name = getattr(created, "name", None)
            except Exception as exc:
                logger.warning("Gemini context cache skipped for %s: %s", label, str(exc)[:120])

        with self._lock:
            self.misses += 1
            self._records[digest] = _CacheRecord(
                key=digest,
                label=label,
                approx_tokens=approx_tokens,
                ttl_seconds=self._ttl_seconds,
                remote_name=remote_name,
            )
        return remote_name, ("remote_created" if remote_name else "local_registered")

    def get_stats(self) -> ContextCacheStats:
        with self._lock:
            self._prune()
            live = sum(1 for r in self._records.values() if r.remote_name)
            return ContextCacheStats(
                hits=self.hits,
                misses=self.misses,
                skipped_short_docs=self.skipped_short_docs,
                local_entries=len(self._records),
                live_remote_caches=live,
                estimated_tokens_saved=self.estimated_tokens_saved,
            )


_CACHE_MANAGER: Optional[GeminiContextCacheManager] = None
_CACHE_LOCK = threading.Lock()


def get_context_cache_manager() -> GeminiContextCacheManager:
    global _CACHE_MANAGER
    with _CACHE_LOCK:
        if _CACHE_MANAGER is None:
            _CACHE_MANAGER = GeminiContextCacheManager()
        return _CACHE_MANAGER
