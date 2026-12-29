"""Demo sample deal routes, PDF serving, HITL approval, and audit log endpoints.

These endpoints let recruiters and finance reviewers explore ContractIQ in 1 click
using the real PyMuPDF parser, real deterministic quote-to-bbox grounding, and real
validation/conflict engine — without requiring live LLM credits on every click.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from functools import lru_cache
import logging
from pathlib import Path
import threading
from typing import Any, Optional

logger = logging.getLogger(__name__)

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from app.ai.feedback import get_feedback_store
from app.config import get_settings
from app.guardrails import (
    enforce_rate_limit,
    redact_pii,
    sanitize_actor,
    sanitize_untrusted_text,
    validate_override_payload,
)
from app.db.repository import (
    fetch_audit_logs,
    persist_audit_log_async,
    persist_billing_config_async,
)
from app.parser.pdf_parser import find_quote_evidence, parse_pdf_bytes, render_page_to_png_bytes
from app.schemas.contract import (
    BillingCycle,
    DocumentType,
    ExtractedContractTerms,
    ExtractedField,
    LineItem,
)
from app.schemas.validation import BillingConfig, DealAnalysisResponse, ValidationReport
from app.security.audit_ledger import stamp_audit_entry
from app.storage.local_store import get_local_store
from app.validators.engine import generate_billing_config, validate_and_reconcile_deal

router = APIRouter(prefix="/api/v1", tags=["deals"])

REPO_ROOT = Path(__file__).resolve().parents[3]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"

# In-memory deal store for fast local/demo HITL state (synced to Supabase in prod when configured)
_STORE_LOCK = threading.RLock()
_DEAL_STORE: dict[str, dict[str, Any]] = {}
_AUDIT_STORE: dict[str, list[dict[str, Any]]] = {}


class SampleDealMeta(BaseModel):
    deal_id: str
    title: str
    customer: str
    summary: str
    tag: str
    documents: list[str]


class SampleApproveRequest(BaseModel):
    action: str = Field(default="APPROVE", pattern="^(APPROVE|REJECT)$")
    approved_by: str = Field(default="finance-reviewer", max_length=120)
    overrides: Optional[dict[str, Any]] = None
    note: Optional[str] = Field(default=None, max_length=500)


class AuditEntry(BaseModel):
    deal_id: str
    action: str
    actor: str
    field_name: Optional[str] = None
    old_value: Optional[Any] = None
    new_value: Optional[Any] = None
    note: Optional[str] = None
    created_at: str
    seq: Optional[int] = None
    prev_hash: Optional[str] = None
    row_hash: Optional[str] = None


_SAMPLE_CATALOG: list[SampleDealMeta] = [
    SampleDealMeta(
        deal_id="acme_clean",
        title="Acme Clean Deal",
        customer="Acme Logistics Corp.",
        summary="Clean MSA + Order Form ($48,000 ARR, Net 30, 60-day auto-renew notice).",
        tag="CLEAN",
        documents=["acme_clean_msa.pdf", "acme_clean_order_form.pdf"],
    ),
    SampleDealMeta(
        deal_id="globex_conflict",
        title="Globex Conflict Deal",
        customer="Globex Manufacturing Ltd.",
        summary="3 cross-doc overrides across MSA, Order Form, and Amendment (Net 30→60, notice 60→30, TCV $50k→$71.25k).",
        tag="CONFLICT",
        documents=[
            "globex_conflict_msa.pdf",
            "globex_conflict_order_form.pdf",
            "globex_conflict_amendment.pdf",
        ],
    ),
    SampleDealMeta(
        deal_id="initech_math_mismatch",
        title="Initech Math Error",
        customer="Initech Solutions",
        summary="Planted math discrepancy: line items sum to $52,000 while stated ARR/TCV says $58,000.",
        tag="MATH_ERROR",
        documents=["initech_math_mismatch_order_form.pdf"],
    ),
    SampleDealMeta(
        deal_id="soylent_usage_tiers",
        title="Soylent Usage Tiers",
        customer="Soylent Digital",
        summary="Usage-based contract with $24,000 minimum annual commitment and tiered API pricing.",
        tag="USAGE_BASED",
        documents=["soylent_usage_tier_contract.pdf"],
    ),
]


def _f(
    parsed_doc,
    doc_type: DocumentType,
    name: str,
    val: Any,
    quote: str,
    conf: float = 0.96,
) -> ExtractedField:
    evidence = _li_ev(parsed_doc, quote, doc_type, conf)
    return ExtractedField(field_name=name, value=val, evidence=evidence)


def _li_ev(parsed_doc, quote: str, doc_type: DocumentType, conf: float = 0.96):
    try:
        _, pdf_bytes = _parse_cached_sample_pdf(parsed_doc.filename)
    except HTTPException:
        pdf_path = SAMPLE_DIR / parsed_doc.filename
        pdf_bytes = pdf_path.read_bytes() if pdf_path.exists() else None
    return find_quote_evidence(
        parsed_doc=parsed_doc,
        verbatim_quote=quote,
        doc_type=doc_type,
        confidence=conf,
        pdf_bytes=pdf_bytes,
    )


def _record_audit(
    deal_id: str,
    action: str,
    actor: str,
    field_name: Optional[str] = None,
    old_value: Any = None,
    new_value: Any = None,
    note: Optional[str] = None,
) -> None:
    raw = {
        "deal_id": deal_id,
        "action": action,
        "actor": actor,
        "field_name": field_name,
        "old_value": old_value,
        "new_value": new_value,
        "note": note,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    with _STORE_LOCK:
        history = _AUDIT_STORE.setdefault(deal_id, [])
        stamped = stamp_audit_entry(raw, history)
        history.append(stamped)
    try:
        get_local_store().save_audit_entry(stamped)
    except Exception as exc:
        logger.debug("Local audit save failed for %s: %s", deal_id, exc)
    persist_audit_log_async(
        deal_id=deal_id,
        action=action,
        actor=actor,
        field_name=field_name,
        old_value=old_value,
        new_value=new_value,
        note=note,
    )


@lru_cache(maxsize=64)
def _parse_cached_sample_pdf(name: str):
    path = SAMPLE_DIR / name
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"Sample PDF missing: {name}")
    pdf_bytes = path.read_bytes()
    return parse_pdf_bytes(pdf_bytes, filename=name), pdf_bytes


@lru_cache(maxsize=16)
def _build_grounded_sample_docs_cached(deal_id: str) -> tuple[ExtractedContractTerms, ...]:
    """Parse & ground sample PDFs once and cache immutable-like copies in memory."""
    return tuple(_build_grounded_sample_docs_uncached(deal_id))


def _build_grounded_sample_docs(deal_id: str) -> list[ExtractedContractTerms]:
    """Return fresh Pydantic copies of grounded sample docs (prevents cross-request mutation)."""
    return [doc.model_copy(deep=True) for doc in _build_grounded_sample_docs_cached(deal_id)]


def _build_grounded_sample_docs_uncached(deal_id: str) -> list[ExtractedContractTerms]:
    """Parse real sample PDFs via PyMuPDF and attach deterministic bbox evidence."""
    def _parse(name: str):
        parsed, _ = _parse_cached_sample_pdf(name)
        return parsed

    if deal_id == "acme_clean":
        msa_p = _parse("acme_clean_msa.pdf")
        ord_p = _parse("acme_clean_order_form.pdf")
        msa = ExtractedContractTerms(
            source_doc_id=msa_p.filename,
            doc_type=DocumentType.MSA,
            page_count=msa_p.page_count,
            vendor_name=_f(msa_p, DocumentType.MSA, "vendor_name", "CloudPulse Inc.", "Vendor: CloudPulse Inc."),
            customer_name=_f(msa_p, DocumentType.MSA, "customer_name", "Acme Logistics Corp.", "Customer: Acme Logistics Corp."),
            effective_date=_f(msa_p, DocumentType.MSA, "effective_date", date(2026, 1, 1), "Effective Date: January 1, 2026"),
            currency=_f(msa_p, DocumentType.MSA, "currency", "USD", "All fees are denominated in USD."),
            payment_terms_days=_f(msa_p, DocumentType.MSA, "payment_terms_days", 30, "within thirty (30) days of invoice date"),
            late_fee_percent=_f(msa_p, DocumentType.MSA, "late_fee_percent", Decimal("1.5"), "late fee of 1.5% per month"),
            auto_renew=_f(msa_p, DocumentType.MSA, "auto_renew", True, "automatically renew for successive 12-month periods"),
            renewal_notice_days=_f(msa_p, DocumentType.MSA, "renewal_notice_days", 60, "at least sixty (60) days prior"),
        )
        order = ExtractedContractTerms(
            source_doc_id=ord_p.filename,
            doc_type=DocumentType.ORDER_FORM,
            page_count=ord_p.page_count,
            effective_date=_f(ord_p, DocumentType.ORDER_FORM, "effective_date", date(2026, 1, 1), "Term: January 1, 2026 to December 31, 2026"),
            end_date=_f(ord_p, DocumentType.ORDER_FORM, "end_date", date(2026, 12, 31), "Term: January 1, 2026 to December 31, 2026"),
            term_months=_f(ord_p, DocumentType.ORDER_FORM, "term_months", 12, "(12 Months)"),
            billing_cycle=_f(ord_p, DocumentType.ORDER_FORM, "billing_cycle", BillingCycle.ANNUAL, "Billing Cycle: Annual upfront"),
            payment_terms_days=_f(ord_p, DocumentType.ORDER_FORM, "payment_terms_days", 30, "Payment Terms: Net 30"),
            currency=_f(ord_p, DocumentType.ORDER_FORM, "currency", "USD", "Currency: USD"),
            total_contract_value=_f(ord_p, DocumentType.ORDER_FORM, "total_contract_value", Decimal("48000.00"), "Total Contract Value (TCV): $48,000.00"),
            annual_recurring_revenue=_f(ord_p, DocumentType.ORDER_FORM, "annual_recurring_revenue", Decimal("48000.00"), "Annual Recurring Revenue (ARR): $48,000.00"),
            auto_renew=_f(ord_p, DocumentType.ORDER_FORM, "auto_renew", True, "Auto-Renew: Yes, with 60 days written notice"),
            renewal_notice_days=_f(ord_p, DocumentType.ORDER_FORM, "renewal_notice_days", 60, "with 60 days written notice"),
            line_items=[
                LineItem(
                    description="CloudPulse Enterprise Platform",
                    quantity=Decimal("40"),
                    unit_price=Decimal("1000.00"),
                    billing_cycle=BillingCycle.ANNUAL,
                    annual_amount=Decimal("40000.00"),
                    evidence=_li_ev(ord_p, "CloudPulse Enterprise Platform", DocumentType.ORDER_FORM, 0.97),
                ),
                LineItem(
                    description="Dedicated Onboarding Package",
                    quantity=Decimal("1"),
                    unit_price=Decimal("8000.00"),
                    billing_cycle=BillingCycle.ANNUAL,
                    annual_amount=Decimal("8000.00"),
                    evidence=_li_ev(ord_p, "Dedicated Onboarding Package", DocumentType.ORDER_FORM, 0.96),
                ),
            ],
        )
        return [msa, order]

    if deal_id == "globex_conflict":
        msa_p = _parse("globex_conflict_msa.pdf")
        ord_p = _parse("globex_conflict_order_form.pdf")
        amd_p = _parse("globex_conflict_amendment.pdf")
        msa = ExtractedContractTerms(
            source_doc_id=msa_p.filename,
            doc_type=DocumentType.MSA,
            page_count=msa_p.page_count,
            vendor_name=_f(msa_p, DocumentType.MSA, "vendor_name", "DataForge Systems", "Vendor: DataForge Systems"),
            customer_name=_f(msa_p, DocumentType.MSA, "customer_name", "Globex Manufacturing Ltd.", "Customer: Globex Manufacturing Ltd."),
            effective_date=_f(msa_p, DocumentType.MSA, "effective_date", date(2026, 2, 1), "Effective Date: February 1, 2026"),
            currency=_f(msa_p, DocumentType.MSA, "currency", "USD", "in USD."),
            payment_terms_days=_f(msa_p, DocumentType.MSA, "payment_terms_days", 30, "due within thirty (30) days of receipt (Net 30)"),
            late_fee_percent=_f(msa_p, DocumentType.MSA, "late_fee_percent", Decimal("1.0"), "1.0% monthly interest charge"),
            auto_renew=_f(msa_p, DocumentType.MSA, "auto_renew", True, "automatically renew annually"),
            renewal_notice_days=_f(msa_p, DocumentType.MSA, "renewal_notice_days", 60, "at least sixty (60) days before expiration"),
        )
        order = ExtractedContractTerms(
            source_doc_id=ord_p.filename,
            doc_type=DocumentType.ORDER_FORM,
            page_count=ord_p.page_count,
            end_date=_f(ord_p, DocumentType.ORDER_FORM, "end_date", date(2027, 1, 31), "February 1, 2026 to January 31, 2027"),
            term_months=_f(ord_p, DocumentType.ORDER_FORM, "term_months", 12, "(12 Months)"),
            billing_cycle=_f(ord_p, DocumentType.ORDER_FORM, "billing_cycle", BillingCycle.ANNUAL, "Billing Cycle: Annual"),
            payment_terms_days=_f(ord_p, DocumentType.ORDER_FORM, "payment_terms_days", 60, "Payment Terms: Net 60"),
            currency=_f(ord_p, DocumentType.ORDER_FORM, "currency", "USD", "Currency: USD"),
            total_contract_value=_f(ord_p, DocumentType.ORDER_FORM, "total_contract_value", Decimal("50000.00"), "Total Contract Value (TCV): $50,000.00"),
            auto_renew=_f(ord_p, DocumentType.ORDER_FORM, "auto_renew", True, "auto-renews with thirty (30) days prior written notice"),
            renewal_notice_days=_f(ord_p, DocumentType.ORDER_FORM, "renewal_notice_days", 30, "thirty (30) days prior written notice"),
            line_items=[
                LineItem(
                    description="DataForge Analytics Seats",
                    quantity=Decimal("50"),
                    unit_price=Decimal("1000.00"),
                    billing_cycle=BillingCycle.ANNUAL,
                    annual_amount=Decimal("50000.00"),
                    evidence=_li_ev(ord_p, "DataForge Analytics Seats", DocumentType.ORDER_FORM, 0.95),
                ),
            ],
        )
        amd = ExtractedContractTerms(
            source_doc_id=amd_p.filename,
            doc_type=DocumentType.AMENDMENT,
            page_count=amd_p.page_count,
            total_contract_value=_f(amd_p, DocumentType.AMENDMENT, "total_contract_value", Decimal("71250.00"), "Revised Total Contract Value (TCV): $71,250.00"),
            line_items=[
                LineItem(
                    description="DataForge Analytics Seats (Amended)",
                    quantity=Decimal("75"),
                    unit_price=Decimal("950.00"),
                    billing_cycle=BillingCycle.ANNUAL,
                    annual_amount=Decimal("71250.00"),
                    evidence=_li_ev(amd_p, "75 seats at a discounted rate of $950.00", DocumentType.AMENDMENT, 0.97),
                ),
            ],
        )
        return [msa, order, amd]

    if deal_id == "initech_math_mismatch":
        ord_p = _parse("initech_math_mismatch_order_form.pdf")
        order = ExtractedContractTerms(
            source_doc_id=ord_p.filename,
            doc_type=DocumentType.ORDER_FORM,
            page_count=ord_p.page_count,
            vendor_name=_f(ord_p, DocumentType.ORDER_FORM, "vendor_name", "NovaBilling AI", "Vendor: NovaBilling AI"),
            customer_name=_f(ord_p, DocumentType.ORDER_FORM, "customer_name", "Initech Solutions", "Customer: Initech Solutions"),
            effective_date=_f(ord_p, DocumentType.ORDER_FORM, "effective_date", date(2026, 4, 1), "April 1, 2026 to March 31, 2027"),
            end_date=_f(ord_p, DocumentType.ORDER_FORM, "end_date", date(2027, 3, 31), "April 1, 2026 to March 31, 2027"),
            term_months=_f(ord_p, DocumentType.ORDER_FORM, "term_months", 12, "(12 Months)"),
            billing_cycle=_f(ord_p, DocumentType.ORDER_FORM, "billing_cycle", BillingCycle.ANNUAL, "Billing Cycle: Annual"),
            payment_terms_days=_f(ord_p, DocumentType.ORDER_FORM, "payment_terms_days", 45, "Payment Terms: Net 45"),
            currency=_f(ord_p, DocumentType.ORDER_FORM, "currency", "USD", "Currency: USD"),
            total_contract_value=_f(ord_p, DocumentType.ORDER_FORM, "total_contract_value", Decimal("58000.00"), "Total Contract Value (TCV): $58,000.00"),
            annual_recurring_revenue=_f(ord_p, DocumentType.ORDER_FORM, "annual_recurring_revenue", Decimal("58000.00"), "Annual Recurring Revenue (ARR): $58,000.00"),
            auto_renew=_f(ord_p, DocumentType.ORDER_FORM, "auto_renew", False, "Auto-Renew: No."),
            line_items=[
                LineItem(
                    description="Core Platform License",
                    quantity=Decimal("1"),
                    unit_price=Decimal("32000.00"),
                    billing_cycle=BillingCycle.ANNUAL,
                    annual_amount=Decimal("32000.00"),
                    evidence=_li_ev(ord_p, "Core Platform License", DocumentType.ORDER_FORM, 0.96),
                ),
                LineItem(
                    description="Premium Support SLA",
                    quantity=Decimal("1"),
                    unit_price=Decimal("12000.00"),
                    billing_cycle=BillingCycle.ANNUAL,
                    annual_amount=Decimal("12000.00"),
                    evidence=_li_ev(ord_p, "Premium Support SLA", DocumentType.ORDER_FORM, 0.96),
                ),
                LineItem(
                    description="API Connector Add-on",
                    quantity=Decimal("2"),
                    unit_price=Decimal("4000.00"),
                    billing_cycle=BillingCycle.ANNUAL,
                    annual_amount=Decimal("8000.00"),
                    evidence=_li_ev(ord_p, "API Connector Add-on", DocumentType.ORDER_FORM, 0.95),
                ),
            ],
        )
        return [order]

    if deal_id == "soylent_usage_tiers":
        p = _parse("soylent_usage_tier_contract.pdf")
        doc = ExtractedContractTerms(
            source_doc_id=p.filename,
            doc_type=DocumentType.ORDER_FORM,
            page_count=p.page_count,
            vendor_name=_f(p, DocumentType.ORDER_FORM, "vendor_name", "VectorStream Inc.", "Vendor: VectorStream Inc."),
            customer_name=_f(p, DocumentType.ORDER_FORM, "customer_name", "Soylent Digital", "Customer: Soylent Digital"),
            effective_date=_f(p, DocumentType.ORDER_FORM, "effective_date", date(2026, 5, 1), "May 1, 2026 to April 30, 2027"),
            end_date=_f(p, DocumentType.ORDER_FORM, "end_date", date(2027, 4, 30), "May 1, 2026 to April 30, 2027"),
            term_months=_f(p, DocumentType.ORDER_FORM, "term_months", 12, "(12 Months)"),
            billing_cycle=_f(p, DocumentType.ORDER_FORM, "billing_cycle", BillingCycle.USAGE_BASED, "Billing Cycle: Monthly in arrears"),
            payment_terms_days=_f(p, DocumentType.ORDER_FORM, "payment_terms_days", 30, "Payment Terms: Net 30"),
            currency=_f(p, DocumentType.ORDER_FORM, "currency", "USD", "Currency: USD"),
            minimum_annual_commitment=_f(p, DocumentType.ORDER_FORM, "minimum_annual_commitment", Decimal("24000.00"), "Minimum Annual Commitment of $24,000.00 USD"),
            auto_renew=_f(p, DocumentType.ORDER_FORM, "auto_renew", True, "Auto-Renew: Yes, with 45 days written notice"),
            renewal_notice_days=_f(p, DocumentType.ORDER_FORM, "renewal_notice_days", 45, "with 45 days written notice"),
        )
        return [doc]

    raise HTTPException(status_code=404, detail=f"Unknown sample deal: {deal_id}")


@router.get("/samples", response_model=list[SampleDealMeta])
def list_samples() -> list[SampleDealMeta]:
    """Return metadata for pre-loaded B2B sample deals."""
    return _SAMPLE_CATALOG


@router.get("/samples/{deal_id}/pdf/{filename}")
def get_sample_pdf(deal_id: str, filename: str) -> FileResponse:
    """Serve a sample contract PDF safely (no path traversal)."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    meta = next((d for d in _SAMPLE_CATALOG if d.deal_id == deal_id), None)
    if meta is None or filename not in meta.documents:
        raise HTTPException(status_code=404, detail="Sample PDF not found for this deal.")
    path = (SAMPLE_DIR / filename).resolve()
    if not path.exists() or path.parent != SAMPLE_DIR.resolve():
        raise HTTPException(status_code=404, detail="PDF file missing on disk.")
    return FileResponse(path, media_type="application/pdf", filename=filename)


@lru_cache(maxsize=32)
def _render_cached_sample_png(filename: str, page_number: int) -> bytes:
    path = (SAMPLE_DIR / filename).resolve()
    return render_page_to_png_bytes(path.read_bytes(), page_number=page_number, dpi=150)


@router.get("/samples/{deal_id}/page/{filename}/{page_number}")
def get_sample_pdf_page_image(deal_id: str, filename: str, page_number: int) -> Response:
    """Render a 1-indexed PDF page to PNG (cached in memory + browser) for instant tab switching."""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="Invalid filename.")
    meta = next((d for d in _SAMPLE_CATALOG if d.deal_id == deal_id), None)
    if meta is None or filename not in meta.documents:
        raise HTTPException(status_code=404, detail="Sample PDF not found for this deal.")
    path = (SAMPLE_DIR / filename).resolve()
    if not path.exists() or path.parent != SAMPLE_DIR.resolve():
        raise HTTPException(status_code=404, detail="PDF file missing on disk.")
    try:
        png_bytes = _render_cached_sample_png(filename, page_number)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@router.post("/samples/{deal_id}/load", response_model=DealAnalysisResponse)
def load_sample_deal(deal_id: str) -> DealAnalysisResponse:
    """Run real PyMuPDF grounding + deterministic validation on a sample deal."""
    docs = _build_grounded_sample_docs(deal_id)
    validation = validate_and_reconcile_deal(deal_id=deal_id, documents=docs)

    _DEAL_STORE[deal_id] = {
        "deal_id": deal_id,
        "documents": docs,
        "validation": validation,
        "status": "NEEDS_REVIEW",
        "billing_config": None,
    }
    _AUDIT_STORE[deal_id] = []
    try:
        get_local_store().clear_audit_deal(deal_id)
    except Exception:
        pass
    _record_audit(
        deal_id=deal_id,
        action="ANALYZE",
        actor="contractiq-engine",
        note=f"Parsed {len(docs)} document(s) with PyMuPDF + deterministic validator.",
    )

    return DealAnalysisResponse(
        thread_id=deal_id,
        deal_id=deal_id,
        status="NEEDS_REVIEW",
        retry_count=0,
        models_used=["pymupdf-grounded-demo"],
        documents=docs,
        validation=validation,
        billing_config=None,
    )


@router.post("/samples/{deal_id}/decision", response_model=DealAnalysisResponse)
def decide_sample_deal(request: Request, deal_id: str, payload: SampleApproveRequest) -> DealAnalysisResponse:
    """Approve (with optional overrides) or reject a loaded sample deal."""
    enforce_rate_limit(request, "decision", max_requests=get_settings().decision_rate_limit_per_min)
    new_overrides = validate_override_payload(payload.overrides)
    actor = sanitize_actor(payload.approved_by)
    safe_note = sanitize_untrusted_text(payload.note or "", max_chars=500).strip() or None
    if safe_note and get_settings().enable_pii_redaction:
        safe_note, _ = redact_pii(safe_note, include_contact=False)
    payload = payload.model_copy(update={"approved_by": actor, "overrides": new_overrides or None, "note": safe_note})
    entry = _DEAL_STORE.get(deal_id)
    if entry is None:
        docs = _build_grounded_sample_docs(deal_id)
        validation = validate_and_reconcile_deal(deal_id=deal_id, documents=docs)
        entry = {
            "deal_id": deal_id,
            "documents": docs,
            "validation": validation,
            "status": "NEEDS_REVIEW",
            "billing_config": None,
        }
        _DEAL_STORE[deal_id] = entry

    validation: ValidationReport = entry["validation"]
    last_overrides = entry.get("last_overrides")

    # Idempotency guard: if the deal is already in the exact same terminal state
    # with identical overrides, return immediately without duplicating audit entries.
    if (
        payload.action == "APPROVE"
        and entry["status"] == "APPROVED"
        and last_overrides == new_overrides
    ):
        return DealAnalysisResponse(
            thread_id=deal_id,
            deal_id=deal_id,
            status=entry["status"],
            retry_count=0,
            models_used=["pymupdf-grounded-demo"],
            documents=entry["documents"],
            validation=validation,
            billing_config=entry["billing_config"],
        )

    if payload.action == "REJECT" and entry["status"] == "REJECTED":
        return DealAnalysisResponse(
            thread_id=deal_id,
            deal_id=deal_id,
            status=entry["status"],
            retry_count=0,
            models_used=["pymupdf-grounded-demo"],
            documents=entry["documents"],
            validation=validation,
            billing_config=entry["billing_config"],
        )

    previous_terms = {**validation.resolved_terms, **(last_overrides or {})}
    if payload.overrides:
        fb_store = get_feedback_store()
        for k, new_val in payload.overrides.items():
            old_val = previous_terms.get(k)
            if old_val != new_val:
                _record_audit(
                    deal_id=deal_id,
                    action="EDIT",
                    actor=payload.approved_by,
                    field_name=k,
                    old_value=old_val,
                    new_value=new_val,
                    note="Manual HITL override before approval.",
                )
                doc_type = DocumentType.UNKNOWN
                quote_snippet = None
                model_conf = None
                for d in reversed(entry["documents"]):
                    fld = getattr(d, k, None)
                    if fld is not None and fld.value is not None:
                        doc_type = d.doc_type
                        quote_snippet = fld.evidence.verbatim_quote if fld.evidence else None
                        model_conf = fld.evidence.confidence if fld.evidence else None
                        break
                fb_store.record_override(
                    deal_id=deal_id,
                    field_name=k,
                    model_value=old_val,
                    corrected_value=new_val,
                    doc_type=doc_type,
                    quote_snippet=quote_snippet,
                    model_confidence=model_conf,
                    actor=payload.approved_by,
                )

    if payload.action == "REJECT":
        entry["status"] = "REJECTED"
        entry["billing_config"] = None
        entry["last_overrides"] = {}
        _record_audit(
            deal_id=deal_id,
            action="REJECT",
            actor=payload.approved_by,
            note=payload.note or "Rejected during HITL review.",
        )
    else:
        try:
            billing_cfg: BillingConfig = generate_billing_config(
                deal_id=deal_id,
                documents=entry["documents"],
                validation=validation,
                human_overrides=payload.overrides,
                approved_by=payload.approved_by,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        entry["status"] = "APPROVED"
        entry["billing_config"] = billing_cfg
        entry["last_overrides"] = dict(new_overrides)
        persist_billing_config_async(billing_cfg.model_dump(mode="json"))
        _record_audit(
            deal_id=deal_id,
            action="APPROVE",
            actor=payload.approved_by,
            note=payload.note or "Approved billing configuration generated.",
        )

    return DealAnalysisResponse(
        thread_id=deal_id,
        deal_id=deal_id,
        status=entry["status"],
        retry_count=0,
        models_used=["pymupdf-grounded-demo"],
        documents=entry["documents"],
        validation=validation,
        billing_config=entry["billing_config"],
    )


@router.get("/deals/{deal_id}/audit", response_model=list[AuditEntry])
def get_deal_audit(deal_id: str) -> list[AuditEntry]:
    """Return immutable hash-chained HITL audit entries (memory -> SQLite -> Supabase fallback)."""
    rows = _AUDIT_STORE.get(deal_id)
    if rows:
        return [AuditEntry(**row) for row in rows]
    local_rows = get_local_store().load_audit_entries(deal_id)
    if local_rows:
        return [AuditEntry(**row) for row in local_rows]
    remote_rows = fetch_audit_logs(deal_id)
    return [AuditEntry(**row) for row in remote_rows]
