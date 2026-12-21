"""FastAPI entrypoint for ContractIQ."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.parse import router as parse_router
from app.config import get_settings

settings = get_settings()

app = FastAPI(
    title=f"{settings.app_name} API",
    version="0.1.0",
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


@app.get("/health", tags=["system"])
async def health_check() -> dict[str, str]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "env": settings.app_env,
        "version": "0.1.0",
    }
