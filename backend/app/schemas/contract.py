"""Canonical Pydantic v2 schemas for ContractIQ.

Design principles:
- Every extracted commercial field carries clause-level evidence.
- All bounding boxes are normalized to [0.0, 1.0] so frontend highlights
  remain accurate across screen sizes and PDF zoom levels.
- Document precedence is encoded explicitly: MSA (1) < ORDER_FORM (2) < AMENDMENT (3).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, Generic, Optional, TypeVar

from pydantic import BaseModel, Field, model_validator

T = TypeVar("T")


class DocumentType(str, Enum):
    """Supported B2B contract document types."""

    MSA = "MSA"
    ORDER_FORM = "ORDER_FORM"
    AMENDMENT = "AMENDMENT"
    UNKNOWN = "UNKNOWN"

    @property
    def precedence_rank(self) -> int:
        """Legal override order (higher overrides lower)."""
        ranks = {
            DocumentType.UNKNOWN: 0,
            DocumentType.MSA: 1,
            DocumentType.ORDER_FORM: 2,
            DocumentType.AMENDMENT: 3,
        }
        return ranks[self]


class BillingCycle(str, Enum):
    MONTHLY = "MONTHLY"
    QUARTERLY = "QUARTERLY"
    SEMI_ANNUAL = "SEMI_ANNUAL"
    ANNUAL = "ANNUAL"
    USAGE_BASED = "USAGE_BASED"
    ONE_TIME = "ONE_TIME"


class FieldStatus(str, Enum):
    VALID = "VALID"
    CONFLICT = "CONFLICT"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    MISSING = "MISSING"
    HUMAN_OVERRIDDEN = "HUMAN_OVERRIDDEN"


class BoundingBox(BaseModel):
    """Normalized rectangle in [0.0, 1.0] relative to PDF page dimensions."""

    x0: float = Field(..., ge=0.0, le=1.0)
    y0: float = Field(..., ge=0.0, le=1.0)
    x1: float = Field(..., ge=0.0, le=1.0)
    y1: float = Field(..., ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_ordering(self) -> "BoundingBox":
        if self.x1 < self.x0 or self.y1 < self.y0:
            raise ValueError("BoundingBox must satisfy x1 >= x0 and y1 >= y0.")
        return self


class ClauseEvidence(BaseModel):
    """Clause-level provenance linking an extracted value back to its PDF source."""

    source_doc_id: str = Field(..., description="Document ID or filename.")
    doc_type: DocumentType = DocumentType.UNKNOWN
    page_number: int = Field(..., ge=1, description="1-indexed PDF page number.")
    bbox_norm: Optional[BoundingBox] = Field(
        default=None,
        description="Normalized bounding box matched deterministically from verbatim_quote.",
    )
    verbatim_quote: str = Field(..., min_length=1)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)


class ExtractedField(BaseModel, Generic[T]):
    """Wrapper giving every commercial term evidence, confidence, and HITL state."""

    field_name: str
    value: Optional[T] = None
    evidence: Optional[ClauseEvidence] = None
    status: FieldStatus = FieldStatus.VALID
    conflict_note: Optional[str] = None
    human_override: Optional[T] = None

    @property
    def effective_value(self) -> Optional[T]:
        return self.human_override if self.human_override is not None else self.value


class UsageTier(BaseModel):
    """Single usage pricing bracket."""

    min_units: int = Field(..., ge=0)
    max_units: Optional[int] = Field(default=None, ge=0)
    unit_price: Decimal = Field(..., ge=0)
    unit_label: str = "unit"


class LineItem(BaseModel):
    """Commercial pricing line item extracted from an Order Form or table."""

    description: str
    quantity: Optional[Decimal] = Field(default=None, ge=0)
    unit_price: Optional[Decimal] = Field(default=None, ge=0)
    billing_cycle: Optional[BillingCycle] = None
    annual_amount: Optional[Decimal] = Field(default=None, ge=0)
    usage_tiers: list[UsageTier] = Field(default_factory=list)
    overage_rate: Optional[Decimal] = Field(default=None, ge=0)
    evidence: Optional[ClauseEvidence] = None


class ExtractedContractTerms(BaseModel):
    """Structured commercial terms extracted from a single contract document."""

    source_doc_id: str
    doc_type: DocumentType = DocumentType.UNKNOWN
    page_count: int = Field(default=1, ge=1)

    vendor_name: Optional[ExtractedField[str]] = None
    customer_name: Optional[ExtractedField[str]] = None
    effective_date: Optional[ExtractedField[date]] = None
    end_date: Optional[ExtractedField[date]] = None
    term_months: Optional[ExtractedField[int]] = None

    currency: Optional[ExtractedField[str]] = None
    billing_cycle: Optional[ExtractedField[BillingCycle]] = None
    payment_terms_days: Optional[ExtractedField[int]] = None
    late_fee_percent: Optional[ExtractedField[Decimal]] = None

    total_contract_value: Optional[ExtractedField[Decimal]] = None
    annual_recurring_revenue: Optional[ExtractedField[Decimal]] = None
    minimum_annual_commitment: Optional[ExtractedField[Decimal]] = None

    auto_renew: Optional[ExtractedField[bool]] = None
    renewal_notice_days: Optional[ExtractedField[int]] = None

    line_items: list[LineItem] = Field(default_factory=list)
    special_clauses: list[ExtractedField[str]] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Hybrid PDF Parser Output Models
# ---------------------------------------------------------------------------


class ParsedBlock(BaseModel):
    """Single layout text block extracted from a PDF page."""

    block_index: int = Field(..., ge=0)
    text: str
    bbox_norm: BoundingBox


class ParsedTable(BaseModel):
    """Structured table extracted from a PDF page."""

    table_index: int = Field(..., ge=0)
    bbox_norm: BoundingBox
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    empty_cell_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    markdown: str = ""


class ParsedPage(BaseModel):
    """Parsed representation of one PDF page with fallback routing metadata."""

    page_number: int = Field(..., ge=1)
    width: float = Field(..., gt=0)
    height: float = Field(..., gt=0)
    raw_text: str = ""
    char_count: int = Field(default=0, ge=0)
    blocks: list[ParsedBlock] = Field(default_factory=list)
    tables: list[ParsedTable] = Field(default_factory=list)
    needs_vision_fallback: bool = False
    fallback_reasons: list[str] = Field(default_factory=list)


class ParsedDocument(BaseModel):
    """Complete output of the hybrid PyMuPDF parser."""

    source_doc_id: str
    filename: str
    page_count: int = Field(..., ge=1)
    pages: list[ParsedPage] = Field(default_factory=list)
    vision_fallback_pages: list[int] = Field(default_factory=list)
    parser_metadata: dict[str, Any] = Field(default_factory=dict)
