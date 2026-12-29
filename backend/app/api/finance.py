"""FastAPI endpoints for deep finance math, renewal radar, lineage, jobs, LLM router, and Stripe sync."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from app.ai.llm_router import ProviderHealth, get_router_status
from app.ai.semantic_diff import compute_semantic_diff
from app.config import get_settings
from app.exports.memo import generate_approval_memo_pdf
from app.guardrails import enforce_rate_limit, sanitize_filename
from app.finance.lineage import DealLineageGraph, build_deal_lineage
from app.finance.prorata import (
    ProrataBreakdown,
    ProrataRequest,
    RampRequest,
    RampScheduleResponse,
    UsageSimulationRequest,
    UsageSimulationResponse,
    compute_multi_year_ramp,
    compute_prorata_amendment,
    default_prorata_for_validation,
    simulate_usage_invoice,
)
from app.finance.renewal_radar import RenewalRadarReport, build_renewal_radar
from app.ingestion.queue import get_ingestion_queue
from app.integrations.stripe_sandbox import StripeSyncResult, sync_deal_to_stripe
from app.security.audit_ledger import AuditChainVerification, verify_audit_chain
from app.validators.engine import generate_billing_config

router = APIRouter(prefix="/api/v1", tags=["finance-and-ops"])


@router.post("/finance/prorata/simulate", response_model=ProrataBreakdown)
def simulate_prorata(request: Request, payload: ProrataRequest) -> ProrataBreakdown:
    """Compute exact day-count pro-rata mid-term amendment billing."""
    enforce_rate_limit(request, "finance", max_requests=get_settings().finance_rate_limit_per_min)
    try:
        return compute_prorata_amendment(payload)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/finance/prorata/{deal_id}", response_model=ProrataBreakdown)
def get_deal_prorata_default(deal_id: str) -> ProrataBreakdown:
    """Compute default mid-term pro-rata breakdown for a deal (uses Amendment when present)."""
    from app.api.ai import _resolve_deal_docs

    _, val = _resolve_deal_docs(deal_id)
    return default_prorata_for_validation(val)


@router.post("/finance/ramp/simulate", response_model=RampScheduleResponse)
def simulate_ramp(request: Request, payload: RampRequest) -> RampScheduleResponse:
    """Generate a multi-year SaaS ramp schedule with compounding uplift."""
    enforce_rate_limit(request, "finance", max_requests=get_settings().finance_rate_limit_per_min)
    return compute_multi_year_ramp(payload)


@router.post("/finance/usage/simulate", response_model=UsageSimulationResponse)
def simulate_usage(request: Request, payload: UsageSimulationRequest) -> UsageSimulationResponse:
    """Simulate graduated or volume tiered usage billing with minimum commitment true-up."""
    enforce_rate_limit(request, "finance", max_requests=get_settings().finance_rate_limit_per_min)
    return simulate_usage_invoice(payload)


@router.get("/finance/lineage/{deal_id}", response_model=DealLineageGraph)
def get_lineage(deal_id: str) -> DealLineageGraph:
    """Return the document precedence & cross-reference lineage graph for a deal."""
    from app.api.ai import _find_uploaded_pdf_lookup, _resolve_deal_docs

    docs, _ = _resolve_deal_docs(deal_id)
    return build_deal_lineage(
        deal_id=deal_id,
        documents=docs,
        raw_pdf_lookup=_find_uploaded_pdf_lookup(deal_id),
    )


@router.get("/finance/renewals", response_model=RenewalRadarReport)
def get_renewal_radar() -> RenewalRadarReport:
    """Scan all portfolio deals for approaching auto-renewal notice deadlines."""
    from app.api.ai import _cached_sample_validated
    from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG

    portfolio = []
    seen: set[str] = set()
    for meta in _SAMPLE_CATALOG:
        _, val = _cached_sample_validated(meta.deal_id)
        portfolio.append((meta.deal_id, val))
        seen.add(meta.deal_id)
    for other_id, entry in _DEAL_STORE.items():
        if other_id not in seen:
            portfolio.append((other_id, entry["validation"]))
    return build_renewal_radar(portfolio)


@router.get("/deals/{deal_id}/audit/verify", response_model=AuditChainVerification)
def verify_deal_audit_chain(deal_id: str) -> AuditChainVerification:
    """Cryptographically verify SHA-256 hash chain integrity for a deal's audit trail."""
    from app.api.deals import _AUDIT_STORE
    from app.storage.local_store import get_local_store

    entries = _AUDIT_STORE.get(deal_id) or get_local_store().load_audit_entries(deal_id)
    return verify_audit_chain(deal_id, entries)


@router.get("/deals/{deal_id}/memo.pdf")
def download_approval_memo_pdf(request: Request, deal_id: str) -> Response:
    """Generate and download an executive Finance Approval Memo PDF with SHA-256 chain hash."""
    enforce_rate_limit(request, "memo_pdf", max_requests=get_settings().ai_rate_limit_per_min)
    from app.api.ai import _find_uploaded_pdf_lookup, _resolve_deal_docs
    from app.api.deals import _AUDIT_STORE, _DEAL_STORE
    from app.storage.local_store import get_local_store

    docs, validation = _resolve_deal_docs(deal_id)
    status = _DEAL_STORE.get(deal_id, {}).get("status", "NEEDS_REVIEW")
    entries = _AUDIT_STORE.get(deal_id) or get_local_store().load_audit_entries(deal_id)
    chain = verify_audit_chain(deal_id, entries)
    diff = compute_semantic_diff(
        deal_id=deal_id,
        documents=docs,
        raw_pdf_lookup=_find_uploaded_pdf_lookup(deal_id),
        use_live_embeddings=False,
    )
    pdf_bytes = generate_approval_memo_pdf(
        deal_id=deal_id,
        status=status,
        documents=docs,
        validation=validation,
        chain_verification=chain,
        risk_traps=[t.model_dump(mode="json") for t in diff.risk_traps],
    )
    safe_dl = sanitize_filename(f"{deal_id}-approval-memo.pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_dl}"',
        },
    )


@router.post("/integrations/stripe/sync/{deal_id}", response_model=StripeSyncResult)
def sync_stripe_sandbox(request: Request, deal_id: str) -> StripeSyncResult:
    """Sync deal billing config to Stripe Sandbox (sk_test_...) or return dry-run API preview."""
    enforce_rate_limit(request, "stripe_sync", max_requests=get_settings().ai_rate_limit_per_min)
    from app.api.ai import _resolve_deal_docs
    from app.api.deals import _DEAL_STORE

    docs, validation = _resolve_deal_docs(deal_id)
    billing_cfg = _DEAL_STORE.get(deal_id, {}).get("billing_config")
    if billing_cfg is None:
        billing_cfg = generate_billing_config(
            deal_id=deal_id,
            documents=docs,
            validation=validation,
            approved_by="preview-sync",
        )
    return sync_deal_to_stripe(deal_id, billing_cfg.stripe_payload)


@router.get("/ai/providers", response_model=list[ProviderHealth])
def get_llm_providers() -> list[ProviderHealth]:
    """Return multi-provider LLM router health (Gemini + optional AWS Bedrock hook)."""
    return get_router_status()


@router.get("/jobs")
def list_ingestion_jobs(limit: int = 30) -> dict[str, Any]:
    """List async PDF ingestion jobs and Dead-Letter Queue (DLQ) entries."""
    bounded = max(1, min(100, limit))
    q = get_ingestion_queue()
    return {"jobs": q.list_jobs(limit=bounded), "dlq": q.list_dlq(limit=bounded)}


@router.get("/jobs/{job_id}")
def get_ingestion_job(job_id: str) -> dict[str, Any]:
    job = get_ingestion_queue().get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")
    return job
