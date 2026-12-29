"""FastAPI entrypoint for ContractIQ with security headers, strict CORS, and safe error handling."""

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.ai import router as ai_router
from app.api.analyze import router as analyze_router
from app.api.deals import router as deals_router
from app.api.finance import router as finance_router
from app.api.mcp import router as mcp_router
from app.api.parse import router as parse_router
from app.api.rag import router as rag_router
from app.config import get_settings
from app.guardrails import get_security_stats

logger = logging.getLogger(__name__)
settings = get_settings()

app = FastAPI(
    title=f"{settings.app_name} API",
    version="1.0.0",
    description="AI-Powered Contract-to-Billing Intelligence Platform",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
    expose_headers=["X-Request-ID", "Retry-After"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    req_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
    req_id = "".join(ch for ch in req_id if ch.isalnum() or ch in "-_")[:64] or uuid.uuid4().hex[:12]
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers["X-Request-ID"] = req_id
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error. Please try again."},
    )


app.include_router(parse_router)
app.include_router(analyze_router)
app.include_router(deals_router)
app.include_router(rag_router)
app.include_router(ai_router)
app.include_router(mcp_router)
app.include_router(finance_router)


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "env": settings.app_env,
        "version": "1.0.0",
    }


@app.get("/api/v1/security/status", tags=["system"])
def security_status() -> dict[str, Any]:
    """Non-sensitive summary of active ContractIQ security and AI safety guardrails."""
    cfg = get_settings()
    return {
        "guardrails": {
            "pdf_magic_bytes": True,
            "pdf_executable_action_block": True,
            "max_pdf_size_mb": cfg.max_pdf_size_mb,
            "max_pdf_pages": cfg.max_pdf_pages,
            "prompt_injection_defense": True,
            "pii_redaction": cfg.enable_pii_redaction,
            "secret_leak_redaction": True,
            "override_field_allowlist": True,
            "security_headers": True,
            "strict_cors": True,
            "sha256_audit_chain": True,
        },
        "rate_limits_per_min": {
            "analyze": cfg.analyze_rate_limit_per_min,
            "parse": cfg.parse_rate_limit_per_min,
            "decision": cfg.decision_rate_limit_per_min,
            "rag_ask": cfg.rag_rate_limit_per_min,
            "rag_reindex": cfg.reindex_rate_limit_per_min,
            "ai_agent": cfg.rag_rate_limit_per_min,
            "ai_feedback_and_multi_agent": cfg.ai_rate_limit_per_min,
            "mcp": cfg.mcp_rate_limit_per_min,
            "finance": cfg.finance_rate_limit_per_min,
        },
        "events": get_security_stats(),
    }
