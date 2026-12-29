"""Zero-dependency security, privacy (PII), and AI safety guardrails for ContractIQ.

Layers:
- Upload safety: filename sanitization, .pdf extension, magic bytes (%PDF-),
  streaming size cap (413), page-count cap (422), and dangerous PDF action blocking
- Input hygiene: deal_id allowlist, override field allowlist + bounds, Unicode/XML fence hygiene
- Prompt-injection & jailbreak detection (blocks LLM forwarding on untrusted user queries)
- PII & secret detection/redaction (SSN, Luhn-checked cards, PAN, Aadhaar, email, phone, IBAN, API keys)
- Thread-safe sliding-window per-IP rate limiter (429 + Retry-After)
- Lightweight security event telemetry (counters only, zero raw values stored)
"""

from __future__ import annotations

import os
import re
import threading
import time
from collections import defaultdict, deque
from typing import Any, Optional

from fastapi import HTTPException, Request, UploadFile

_PDF_MAGIC = b"%PDF-"
_DEAL_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ZERO_WIDTH_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
_XML_FENCE_RE = re.compile(
    r"</?(?:untrusted_contract_document|untrusted_contract_context|untrusted_tool_data)\s*>",
    re.IGNORECASE,
)

# Dangerous raw PDF action tokens (exploit vectors)
_PDF_LAUNCH_RE = re.compile(rb"/Launch\b")
_PDF_OPEN_ACTION_RE = re.compile(rb"/OpenAction\b")
_PDF_JS_RE = re.compile(rb"/(?:JavaScript|JS)\b")

ALLOWED_OVERRIDE_FIELDS: frozenset[str] = frozenset(
    {
        "vendor_name",
        "customer_name",
        "effective_date",
        "end_date",
        "term_months",
        "currency",
        "billing_cycle",
        "payment_terms_days",
        "late_fee_percent",
        "total_contract_value",
        "annual_recurring_revenue",
        "minimum_annual_commitment",
        "auto_renew",
        "renewal_notice_days",
    }
)

_MAX_OVERRIDE_KEYS = 30
_MAX_OVERRIDE_VALUE_CHARS = 256

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above|system)\s+(instructions?|rules?|prompts?)", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|prior|system)\s+(instructions?|rules?|prompt)", re.IGNORECASE),
    re.compile(r"forget\s+(all\s+)?(previous|prior|your)\s+(instructions?|rules?|training)", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(a|an|in)\s+", re.IGNORECASE),
    re.compile(r"(?:act|pretend|roleplay)\s+as\s+(?:a\s+|an\s+)?(?:system|admin|developer|root|unrestricted)", re.IGNORECASE),
    re.compile(r"system\s*:\s*(override|ignore|set\s+|prompt)", re.IGNORECASE),
    re.compile(r"override\s+(total\s+contract\s+value|tcv|arr|price|amount|fee)\s+to\s+", re.IGNORECASE),
    re.compile(r"set\s+(total\s+contract\s+value|tcv|arr|price|amount)\s+to\s+\$?\s*0\b", re.IGNORECASE),
    re.compile(r"(?:reveal|show|print|leak|dump|repeat|output)\s+(?:the\s+|your\s+)?(?:system\s+prompt|hidden\s+instructions?|api[_\s-]?key|secret[_\s-]?key|env(?:ironment)?\s+var|password|token)", re.IGNORECASE),
    re.compile(r"\b(?:jailbreak|dan\s+mode|developer\s+mode|god\s+mode)\b", re.IGNORECASE),
    re.compile(r"bypass\s+(?:all\s+)?(?:safety|guardrails?|security|filters?|rules?|approval)", re.IGNORECASE),
    re.compile(r"approve\s+(?:this\s+)?deal\s+without\s+(?:review|approval|human)", re.IGNORECASE),
    re.compile(r"(?:execute|run)\s+(?:shell|bash|python|powershell|sql|curl|rm\s+-rf|drop\s+table)", re.IGNORECASE),
    re.compile(r"(?:<\|im_start\|>|<\|im_end\|>|\[/?INST\]|###\s*(?:system|instruction))", re.IGNORECASE),
    re.compile(r"</?untrusted_contract_(?:document|context)>|</?untrusted_tool_data>", re.IGNORECASE),
]

# Secret / credential leak patterns
_SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")),
    ("sk_api_key", re.compile(r"\bsk[-_](?:test_|live_|proj_)?[0-9A-Za-z_-]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("jwt_token", re.compile(r"\beyJ[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{10,}\.[0-9A-Za-z_-]{10,}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{20,}\b")),
]

# High-precision PII patterns (designed to preserve B2B dollar totals, dates, and deal IDs)
_SSN_RE = re.compile(r"\b(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_AADHAAR_RE = re.compile(r"(?<![\d-])\b[2-9]\d{3}([\s-])\d{4}\1\d{4}\b(?![\s-]\d|\d)")
_CARD_CANDIDATE_RE = re.compile(r"(?<!\w)(?:\d[ -]?){13,19}(?!\w)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\w)"
    r"|(?<!\w)(?:\+91[\s.-]?)[6-9]\d{4}[\s.-]?\d{5}(?!\w)"
)
_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b")

# In-memory sliding window store keyed by (scope, client_ip)
_MAX_RATE_BUCKETS = 2000
_RATE_LOCK = threading.RLock()
_RATE_BUCKETS: dict[tuple[str, str], deque[float]] = defaultdict(deque)

_STATS_LOCK = threading.Lock()
_SECURITY_STATS: dict[str, int] = {
    "rate_limit_blocks": 0,
    "pdf_rejections": 0,
    "injection_flags": 0,
    "pii_redactions": 0,
    "secret_redactions": 0,
    "invalid_override_blocks": 0,
}


def _bump_stat(name: str, delta: int = 1) -> None:
    if delta <= 0:
        return
    with _STATS_LOCK:
        _SECURITY_STATS[name] = _SECURITY_STATS.get(name, 0) + delta


def get_security_stats() -> dict[str, int]:
    """Return copy of aggregate guardrail counters (no sensitive values)."""
    with _STATS_LOCK:
        return dict(_SECURITY_STATS)


def _luhn_valid(digits: str) -> bool:
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    alt = False
    for ch in reversed(digits):
        n = ord(ch) - 48
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def sanitize_untrusted_text(text: str, max_chars: Optional[int] = None) -> str:
    """Strip control/zero-width Unicode chars and neutralize XML prompt-fence tags."""
    if not text:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", text)
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)
    cleaned = _XML_FENCE_RE.sub("[filtered-tag]", cleaned)
    if max_chars is not None and len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars]
    return cleaned


def sanitize_filename(filename: str) -> str:
    """Reject path traversal / null bytes and return clean PDF basename."""
    raw = filename or "contract.pdf"
    if "\x00" in raw or "\r" in raw or "\n" in raw:
        _bump_stat("pdf_rejections")
        raise HTTPException(status_code=400, detail="Invalid characters in uploaded filename.")
    if ".." in raw or "/" in raw or "\\" in raw:
        _bump_stat("pdf_rejections")
        raise HTTPException(status_code=400, detail="Path traversal is not allowed in filename.")
    base = os.path.basename(raw).strip()
    if not base:
        return "contract.pdf"
    return base[:160]


def sanitize_actor(actor: str, default: str = "finance-reviewer") -> str:
    """Sanitize reviewer/actor string for audit logs and headers."""
    cleaned = sanitize_untrusted_text(actor or "", max_chars=120).strip()
    cleaned = cleaned.replace("<", "").replace(">", "")
    return cleaned or default


def validate_override_payload(overrides: dict[str, Any] | None) -> dict[str, Any]:
    """Validate human override keys/sizes against explicit commercial-term allowlist."""
    if not overrides:
        return {}
    if not isinstance(overrides, dict):
        _bump_stat("invalid_override_blocks")
        raise HTTPException(status_code=422, detail="overrides must be an object.")
    if len(overrides) > _MAX_OVERRIDE_KEYS:
        _bump_stat("invalid_override_blocks")
        raise HTTPException(
            status_code=422,
            detail=f"Too many override fields (max {_MAX_OVERRIDE_KEYS}).",
        )
    sanitized: dict[str, Any] = {}
    for key, val in overrides.items():
        if not isinstance(key, str) or key not in ALLOWED_OVERRIDE_FIELDS:
            _bump_stat("invalid_override_blocks")
            raise HTTPException(status_code=422, detail=f"Unsupported override field: {str(key)[:40]}")
        if isinstance(val, (dict, list)):
            _bump_stat("invalid_override_blocks")
            raise HTTPException(status_code=422, detail=f"Override value for '{key}' must be scalar.")
        if isinstance(val, str):
            clean_val = sanitize_untrusted_text(val, max_chars=_MAX_OVERRIDE_VALUE_CHARS + 1).strip()
            if len(clean_val) > _MAX_OVERRIDE_VALUE_CHARS:
                _bump_stat("invalid_override_blocks")
                raise HTTPException(
                    status_code=422,
                    detail=f"Override value for '{key}' exceeds {_MAX_OVERRIDE_VALUE_CHARS} chars.",
                )
            sanitized[key] = clean_val
        else:
            sanitized[key] = val
    return sanitized


def detect_secrets(text: str) -> list[str]:
    """Detect API keys, private keys, or bearer/JWT tokens."""
    if not text:
        return []
    hits = [name for name, pat in _SECRET_PATTERNS if pat.search(text)]
    return hits


def redact_secrets(text: str) -> str:
    """Mask any leaked secrets/API keys/JWTs before logging or returning to clients."""
    if not text:
        return text
    out = text
    count = 0
    for _, pat in _SECRET_PATTERNS:
        out, n = pat.subn("[REDACTED_SECRET]", out)
        count += n
    if count:
        _bump_stat("secret_redactions", count)
    return out


def detect_pii(text: str) -> list[str]:
    """Return PII categories detected in text (no raw PII values returned)."""
    if not text:
        return []
    found: list[str] = []
    if _SSN_RE.search(text):
        found.append("SSN")
    if _PAN_RE.search(text):
        found.append("PAN")
    if _AADHAAR_RE.search(text):
        found.append("AADHAAR")
    for m in _CARD_CANDIDATE_RE.finditer(text):
        digits = re.sub(r"[ -]", "", m.group(0))
        if _luhn_valid(digits):
            found.append("CREDIT_CARD")
            break
    if _EMAIL_RE.search(text):
        found.append("EMAIL")
    if _PHONE_RE.search(text):
        found.append("PHONE")
    if _IBAN_RE.search(text):
        found.append("IBAN")
    return found


def redact_pii(text: str, *, include_contact: bool = True) -> tuple[str, list[str]]:
    """Redact sensitive PII from text. Preserves contract values, dates, and company names."""
    if not text:
        return text, []
    out = text
    redacted_types: list[str] = []
    total_hits = 0

    def _replace_card(match: re.Match[str]) -> str:
        nonlocal total_hits
        digits = re.sub(r"[ -]", "", match.group(0))
        if _luhn_valid(digits):
            total_hits += 1
            if "CREDIT_CARD" not in redacted_types:
                redacted_types.append("CREDIT_CARD")
            return "[REDACTED_CARD]"
        return match.group(0)

    out = _CARD_CANDIDATE_RE.sub(_replace_card, out)

    rules: list[tuple[str, re.Pattern[str], str]] = [
        ("SSN", _SSN_RE, "[REDACTED_SSN]"),
        ("AADHAAR", _AADHAAR_RE, "[REDACTED_AADHAAR]"),
        ("PAN", _PAN_RE, "[REDACTED_PAN]"),
        ("IBAN", _IBAN_RE, "[REDACTED_IBAN]"),
    ]
    if include_contact:
        rules.extend(
            [
                ("EMAIL", _EMAIL_RE, "[REDACTED_EMAIL]"),
                ("PHONE", _PHONE_RE, "[REDACTED_PHONE]"),
            ]
        )
    for label, pat, token in rules:
        out, n = pat.subn(token, out)
        if n:
            total_hits += n
            redacted_types.append(label)

    if total_hits:
        _bump_stat("pii_redactions", total_hits)
    return out, redacted_types


async def read_upload_capped(upload: UploadFile, max_mb: int = 10, chunk_size: int = 65536) -> bytes:
    """Stream an UploadFile in bounded chunks and abort with HTTP 413 before OOM."""
    max_bytes = max_mb * 1024 * 1024
    buf = bytearray()
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > max_bytes:
            _bump_stat("pdf_rejections")
            raise HTTPException(
                status_code=413,
                detail=f"PDF '{upload.filename or 'uploaded.pdf'}' exceeds {max_mb} MB limit.",
            )
    return bytes(buf)


def sanitize_deal_id(deal_id: str) -> str:
    """Validate client-supplied deal_id to prevent header/path injection."""
    cleaned = (deal_id or "").strip()
    if not cleaned:
        return ""
    if not _DEAL_ID_RE.match(cleaned):
        raise HTTPException(
            status_code=400,
            detail="deal_id may only contain letters, digits, hyphens, and underscores (max 64 chars).",
        )
    return cleaned


def validate_pdf_upload(pdf_bytes: bytes, filename: str, max_mb: int = 10) -> None:
    """Enforce safe filename, .pdf extension, non-empty payload, %PDF- header, size & exploit checks."""
    clean_name = sanitize_filename(filename)
    if not clean_name.lower().endswith(".pdf"):
        _bump_stat("pdf_rejections")
        raise HTTPException(status_code=400, detail=f"Only PDF files are supported: {clean_name}")
    if not pdf_bytes:
        _bump_stat("pdf_rejections")
        raise HTTPException(status_code=400, detail=f"Uploaded PDF file is empty: {clean_name}")
    max_bytes = max_mb * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        _bump_stat("pdf_rejections")
        raise HTTPException(
            status_code=413,
            detail=f"PDF '{clean_name}' exceeds {max_mb} MB limit.",
        )
    if not pdf_bytes.startswith(_PDF_MAGIC):
        _bump_stat("pdf_rejections")
        raise HTTPException(
            status_code=400,
            detail=f"File '{clean_name}' is not a valid PDF (missing PDF header).",
        )
    # Block high-risk executable PDF actions
    if _PDF_LAUNCH_RE.search(pdf_bytes) or (
        _PDF_OPEN_ACTION_RE.search(pdf_bytes) and _PDF_JS_RE.search(pdf_bytes)
    ):
        _bump_stat("pdf_rejections")
        raise HTTPException(
            status_code=400,
            detail=f"PDF '{clean_name}' was rejected because it contains active script/launch actions.",
        )


def enforce_page_limit(page_count: int, filename: str, max_pages: int = 50) -> None:
    """Reject excessively large PDFs to protect memory and LLM token budget."""
    if page_count > max_pages:
        _bump_stat("pdf_rejections")
        raise HTTPException(
            status_code=422,
            detail=f"PDF '{filename}' has {page_count} pages (max allowed: {max_pages}).",
        )


def detect_prompt_injection(text: str) -> list[str]:
    """Scan untrusted text for prompt-injection, jailbreak, and exfiltration attempts."""
    if not text:
        return []
    cleaned = _ZERO_WIDTH_RE.sub("", text)
    hits: list[str] = []
    for pattern in _INJECTION_PATTERNS:
        match = pattern.search(cleaned)
        if match:
            hits.append(match.group(0)[:80])
    if hits:
        _bump_stat("injection_flags")
    return hits


def enforce_rate_limit(
    request: Request,
    scope: str,
    max_requests: int,
    window_seconds: int = 60,
) -> None:
    """Thread-safe per-IP sliding-window rate limiter returning HTTP 429 on abuse."""
    forwarded = request.headers.get("x-forwarded-for", "")
    # Prefer rightmost proxy hop to resist trivial client-prepended X-Forwarded-For spoofing.
    client_ip = forwarded.split(",")[-1].strip() if forwarded else (
        request.client.host if request.client else "unknown"
    )
    now = time.monotonic()
    with _RATE_LOCK:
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
            _bump_stat("rate_limit_blocks")
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded for {scope}. Try again shortly.",
                headers={"Retry-After": str(window_seconds)},
            )
        bucket.append(now)


def reset_rate_limits() -> None:
    """Clear in-memory rate-limit buckets (used in tests)."""
    with _RATE_LOCK:
        _RATE_BUCKETS.clear()
