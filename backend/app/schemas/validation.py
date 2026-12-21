"""Pydantic v2 schemas for deterministic validation, conflicts, and billing configs."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.schemas.contract import (
    BillingCycle,
    DocumentType,
    ExtractedContractTerms,
    LineItem,
)


class ValidationSeverity(str, Enum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class ValidationIssue(BaseModel):
    """Single deterministic check failure (math, date, missing field, or confidence)."""

    rule: str
    severity: ValidationSeverity
    message: str
    source_doc_id: Optional[str] = None
    field_name: Optional[str] = None
    expected: Optional[Any] = None
    actual: Optional[Any] = None


class ConflictIssue(BaseModel):
    """Cross-document contradiction between two contracts in the same deal."""

    field_name: str
    lower_doc_id: str
    lower_doc_type: DocumentType
    lower_value: Any
    lower_page: Optional[int] = None
    higher_doc_id: str
    higher_doc_type: DocumentType
    higher_value: Any
    higher_page: Optional[int] = None
    recommended_value: Any
    note: str


class ValidationReport(BaseModel):
    """Output of the pure Python deterministic validation & conflict engine."""

    deal_id: str
    requires_human_review: bool = False
    should_retry_extraction: bool = False
    risk_score: float = Field(default=0.0, ge=0.0, le=1.0)
    issues: list[ValidationIssue] = Field(default_factory=list)
    conflicts: list[ConflictIssue] = Field(default_factory=list)
    resolved_terms: dict[str, Any] = Field(default_factory=dict)


class BillingScheduleEntry(BaseModel):
    """Single scheduled invoice milestone."""

    period_index: int = Field(..., ge=1)
    label: str
    amount: Decimal = Field(..., ge=0)
    currency: str = "USD"
    payment_terms_days: int = 30


class BillingConfig(BaseModel):
    """Final approved billing configuration + Stripe/ERP-compatible payload."""

    deal_id: str
    customer_name: str
    vendor_name: Optional[str] = None
    currency: str = "USD"
    billing_cycle: BillingCycle = BillingCycle.ANNUAL
    payment_terms_days: int = 30
    effective_date: Optional[str] = None
    end_date: Optional[str] = None
    auto_renew: Optional[bool] = None
    renewal_notice_days: Optional[int] = None
    total_contract_value: Optional[Decimal] = None
    annual_recurring_revenue: Optional[Decimal] = None
    minimum_annual_commitment: Optional[Decimal] = None
    line_items: list[LineItem] = Field(default_factory=list)
    schedule: list[BillingScheduleEntry] = Field(default_factory=list)
    stripe_payload: dict[str, Any] = Field(default_factory=dict)
    approved_by: str = "human-reviewer"
    approved_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class DealAnalysisResponse(BaseModel):
    """API response returned by /api/v1/analyze."""

    thread_id: str
    deal_id: str
    status: str
    retry_count: int = 0
    models_used: list[str] = Field(default_factory=list)
    documents: list[ExtractedContractTerms] = Field(default_factory=list)
    validation: ValidationReport
    billing_config: Optional[BillingConfig] = None
