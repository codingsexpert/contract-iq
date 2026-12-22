"""Shared thread-safe singleton Google GenAI client factory.

Reusing a single `genai.Client` avoids repeated TLS handshakes and HTTP pool
creation across extraction, RAG synthesis, embeddings, and LLM-as-a-Judge calls.
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from app.config import get_settings

_LOCK = threading.Lock()
_CLIENTS: dict[tuple[str, int], Any] = {}


def get_genai_client(api_key: Optional[str] = None, timeout_ms: int = 15000) -> Any:
    """Return a cached `genai.Client` keyed by `(api_key, timeout_ms)`."""
    resolved_key = api_key or get_settings().gemini_api_key
    if not resolved_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    cache_key = (resolved_key, timeout_ms)
    client = _CLIENTS.get(cache_key)
    if client is not None:
        return client
    with _LOCK:
        client = _CLIENTS.get(cache_key)
        if client is None:
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=resolved_key,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )
            _CLIENTS[cache_key] = client
        return client


def clear_genai_client_cache() -> None:
    """Clear cached clients (used in unit tests if env keys change)."""
    with _LOCK:
        _CLIENTS.clear()
