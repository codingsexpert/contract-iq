"""FastAPI entrypoint for ContractIQ."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.ai import router as ai_router
from app.api.analyze import router as analyze_router
from app.api.deals import router as deals_router
from app.api.finance import router as finance_router
from app.api.mcp import router as mcp_router
from app.api.parse import router as parse_router
from app.api.rag import router as rag_router
from app.config import get_settings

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
    allow_methods=["*"],
    allow_headers=["*"],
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
