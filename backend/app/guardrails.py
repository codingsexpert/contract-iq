"""Lightweight security & AI safety guardrails for ContractIQ.

Zero external dependencies:
- PDF magic-bytes, file-size, and page-count caps
- Sliding-window per-IP rate limiter
- Prompt-injection detector for untrusted contract text
"""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

_PDF_MAGIC = b"%PDF-"

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|system)\s+(instructions?|prompt)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(a|an)\s+", re.IGNORECASE),
    re.compile(r"system\s*:\s*(override|ignore|set\s+)", re.IGNORECASE),
    re.compile(r"override\s+(total\s+contract\s+value|tcv|arr|price)\s+to\s+", re.IGNORECASE),
    re.compile(r"</?untrusted_contract_document>", re.IGNORECASE),
]

# In-memory sliding window store keyed by (scope, client_ip)
_MAX_RATE_BUCKETS = 2000
_RATE_BUCKETS: dict[tuple[str, str], deque[float]] = defaultdict(deque)


def validate_pdf_upload(pdf_bytes: bytes, filename: str, max_mb: int = 10) -> None:
    """Enforce .pdf extension, non-empty payload, %PDF- header, and size cap."""
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail=f"Only PDF files are supported: {filename}")
    if not pdf_bytes:
        raise HTTPException(status_code=400, detail=f"Uploaded PDF file is empty: {filename}")
    max_bytes = max_mb * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF '{filename}' exceeds {max_mb} MB limit.",
        )
    if not pdf_bytes.startswith(_PDF_MAGIC):
        raise HTTPException(
            status_code=400,
            detail=f"File '{filename}' is not a valid PDF (missing PDF header).",
        )


def enforce_page_limit(page_count: int, filename: str, max_pages: int = 50) -> None:
    """Reject excessively large PDFs to protect memory and LLM token budget."""
    if page_count > max_pages:
        raise HTTPException(
            status_code=422,
            detail=f"PDF '{filename}' has {page_count} pages (max allowed: {max_pages}).",
        )


def detect_prompt_injection(text: str) -> list[str]:
    """Scan untrusted PDF text for common prompt-injection phrases."""
    hits: list[str] = []
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(text)
        if match:
            hits.append(match.group(0)[:80])
    return hits


def enforce_rate_limit(
    request: Request,
    scope: str,
    max_requests: int,
    window_seconds: int = 60,
) -> None:
    """Simple per-IP sliding-window rate limiter returning HTTP 429 on abuse."""
    forwarded = request.headers.get("x-forwarded-for", "")
    client_ip = forwarded.split(",")[0].strip() if forwarded else (
        request.client.host if request.client else "unknown"
    )
    now = time.monotonic()
    # Periodically evict stale/empty IP buckets so memory stays strictly bounded.
    if len(_RATE_BUCKETS) >= _MAX_RATE_BUCKETS:
        stale_keys = [
            k for k, dq in _RATE_BUCKETS.items()
            if not dq or (now - dq[-1]) > window_seconds
        ]
        for k in stale_keys:
            _RATE_BUCKETS.pop(k, None)
        while len(_RATE_BUCKETS) >= _MAX_RATE_BUCKETS:
            oldest_key = next(iter(_RATE_BUCKETS))
            _RATE_BUCKETS.pop(oldest_key, None)

    bucket = _RATE_BUCKETS[(scope, client_ip)]

    while bucket and (now - bucket[0]) > window_seconds:
        bucket.popleft()

    if len(bucket) >= max_requests:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded for {scope}. Try again shortly.",
            headers={"Retry-After": str(window_seconds)},
        )

    bucket.append(now)


def reset_rate_limits() -> None:
    """Clear in-memory rate-limit buckets (used in tests)."""
    _RATE_BUCKETS.clear()
