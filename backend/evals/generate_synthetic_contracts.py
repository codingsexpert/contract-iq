"""Generate realistic synthetic B2B contract PDFs and ground-truth JSON evals.

Run from repo root:
    backend/.venv/bin/python backend/evals/generate_synthetic_contracts.py
"""

from __future__ import annotations

import json
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = REPO_ROOT / "sample_contracts"
GT_DIR = Path(__file__).resolve().parent / "ground_truth"


def _styles():
    base = getSampleStyleSheet()
    title = ParagraphStyle(
        "DocTitle",
        parent=base["Heading1"],
        fontSize=16,
        spaceAfter=10,
        textColor=colors.HexColor("#111827"),
    )
    heading = ParagraphStyle(
        "SectionHeading",
        parent=base["Heading2"],
        fontSize=11.5,
        spaceBefore=12,
        spaceAfter=5,
        textColor=colors.HexColor("#1F2937"),
    )
    body = ParagraphStyle(
        "Body",
        parent=base["BodyText"],
        fontSize=9.5,
        leading=13.5,
        spaceAfter=6,
    )
    return title, heading, body


def _make_table(data: list[list[str]], col_widths=None) -> Table:
    tbl = Table(data, colWidths=col_widths, hAlign="LEFT")
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5E7EB")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#111827")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("GRID", (0, 0), (-1, -1), 0.75, colors.HexColor("#6B7280")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return tbl


def _build_pdf(filename: str, flowables: list) -> Path:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    out = SAMPLE_DIR / filename
    doc = SimpleDocTemplate(
        str(out),
        pagesize=LETTER,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )
    doc.build(flowables)
    return out


def _write_gt(deal_id: str, payload: dict) -> Path:
    GT_DIR.mkdir(parents=True, exist_ok=True)
    out = GT_DIR / f"{deal_id}.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out


def generate_acme_clean() -> None:
    title, h, b = _styles()

    msa = [
        Paragraph("MASTER SERVICES AGREEMENT", title),
        Paragraph("Vendor: CloudPulse Inc. | Customer: Acme Logistics Corp.", b),
        Paragraph("Effective Date: January 1, 2026", b),
        Paragraph("1. Payment Terms", h),
        Paragraph(
            "Customer shall pay all undisputed invoices within thirty (30) days of invoice date "
            "(Net 30). All fees are denominated in USD. Overdue amounts accrue a late fee of "
            "1.5% per month or the maximum rate permitted by law.",
            b,
        ),
        Paragraph("2. Term and Auto-Renewal", h),
        Paragraph(
            "The initial subscription term is twelve (12) months beginning on the Effective Date. "
            "This Agreement shall automatically renew for successive 12-month periods unless either "
            "party provides written notice of non-renewal at least sixty (60) days prior to the "
            "end of the then-current term.",
            b,
        ),
        PageBreak(),
        Paragraph("3. Order Forms and Precedence", h),
        Paragraph(
            "Commercial quantities, pricing, and billing cycles are specified in executed Order Forms. "
            "In the event of a conflict between this MSA and an Order Form, the Order Form controls "
            "solely with respect to the conflicting commercial term.",
            b,
        ),
    ]
    _build_pdf("acme_clean_msa.pdf", msa)

    order = [
        Paragraph("ORDER FORM #OF-2026-001", title),
        Paragraph("Vendor: CloudPulse Inc. | Customer: Acme Logistics Corp.", b),
        Paragraph("Term: January 1, 2026 to December 31, 2026 (12 Months)", b),
        Paragraph("Billing Cycle: Annual upfront | Payment Terms: Net 30 | Currency: USD", b),
        Paragraph("1. Subscription Schedule", h),
        Spacer(1, 4),
        _make_table(
            [
                ["Description", "Qty", "Unit Price (USD)", "Billing Cycle", "Annual Amount (USD)"],
                ["CloudPulse Enterprise Platform", "40", "$1,000.00", "ANNUAL", "$40,000.00"],
                ["Dedicated Onboarding Package", "1", "$8,000.00", "ANNUAL", "$8,000.00"],
            ],
            col_widths=[2.3 * inch, 0.6 * inch, 1.2 * inch, 1.1 * inch, 1.3 * inch],
        ),
        Spacer(1, 10),
        Paragraph("Total Contract Value (TCV): $48,000.00", b),
        Paragraph("Annual Recurring Revenue (ARR): $48,000.00", b),
        Paragraph("Auto-Renew: Yes, with 60 days written notice prior to term end.", b),
    ]
    _build_pdf("acme_clean_order_form.pdf", order)

    _write_gt(
        "acme_clean",
        {
            "deal_id": "acme_clean",
            "expected_conflicts": [],
            "expected_math_errors": [],
            "documents": ["acme_clean_msa.pdf", "acme_clean_order_form.pdf"],
            "effective_terms": {
                "vendor_name": "CloudPulse Inc.",
                "customer_name": "Acme Logistics Corp.",
                "effective_date": "2026-01-01",
                "end_date": "2026-12-31",
                "term_months": 12,
                "currency": "USD",
                "billing_cycle": "ANNUAL",
                "payment_terms_days": 30,
                "late_fee_percent": 1.5,
                "total_contract_value": 48000.0,
                "annual_recurring_revenue": 48000.0,
                "auto_renew": True,
                "renewal_notice_days": 60,
            },
        },
    )


def generate_globex_conflict() -> None:
    title, h, b = _styles()

    msa = [
        Paragraph("MASTER SERVICES AGREEMENT", title),
        Paragraph("Vendor: DataForge Systems | Customer: Globex Manufacturing Ltd.", b),
        Paragraph("Effective Date: February 1, 2026", b),
        Paragraph("1. Invoicing and Payment Terms", h),
        Paragraph(
            "All invoices issued by Vendor are due within thirty (30) days of receipt (Net 30) "
            "in USD. Late payments are subject to a 1.0% monthly interest charge.",
            b,
        ),
        Paragraph("2. Renewal Notice", h),
        Paragraph(
            "Subscriptions automatically renew annually unless Customer delivers written notice "
            "of non-renewal at least sixty (60) days before expiration.",
            b,
        ),
    ]
    _build_pdf("globex_conflict_msa.pdf", msa)

    order = [
        Paragraph("ORDER FORM #GF-100", title),
        Paragraph("Vendor: DataForge Systems | Customer: Globex Manufacturing Ltd.", b),
        Paragraph("Subscription Term: February 1, 2026 to January 31, 2027 (12 Months)", b),
        Paragraph("Billing Cycle: Annual | Payment Terms: Net 60 | Currency: USD", b),
        Paragraph("1. Pricing Table", h),
        Spacer(1, 4),
        _make_table(
            [
                ["Description", "Qty", "Unit Price (USD)", "Billing Cycle", "Annual Amount (USD)"],
                ["DataForge Analytics Seats", "50", "$1,000.00", "ANNUAL", "$50,000.00"],
            ],
            col_widths=[2.3 * inch, 0.55 * inch, 1.15 * inch, 1.05 * inch, 1.55 * inch],
        ),
        Spacer(1, 10),
        Paragraph("Total Contract Value (TCV): $50,000.00", b),
        Paragraph(
            "Special Renewal Term: This Order Form auto-renews with thirty (30) days prior written notice.",
            b,
        ),
    ]
    _build_pdf("globex_conflict_order_form.pdf", order)

    amendment = [
        Paragraph("AMENDMENT NO. 1 TO ORDER FORM #GF-100", title),
        Paragraph("Vendor: DataForge Systems | Customer: Globex Manufacturing Ltd.", b),
        Paragraph("Effective Date: March 15, 2026", b),
        Paragraph("1. Seat Expansion and Revised Pricing", h),
        Paragraph(
            "This Amendment supersedes the seat count and pricing table in Order Form #GF-100. "
            "Effective March 15, 2026, Customer increases Analytics Seats from 50 to 75 seats at "
            "a discounted rate of $950.00 per seat per year.",
            b,
        ),
        Spacer(1, 4),
        _make_table(
            [
                ["Description", "Qty", "Unit Price (USD)", "Billing Cycle", "Annual Amount (USD)"],
                ["DataForge Analytics Seats (Amended)", "75", "$950.00", "ANNUAL", "$71,250.00"],
            ],
            col_widths=[2.3 * inch, 0.55 * inch, 1.15 * inch, 1.05 * inch, 1.55 * inch],
        ),
        Spacer(1, 10),
        Paragraph("Revised Total Contract Value (TCV): $71,250.00", b),
        Paragraph("All other terms of Order Form #GF-100 remain unchanged.", b),
    ]
    _build_pdf("globex_conflict_amendment.pdf", amendment)

    _write_gt(
        "globex_conflict",
        {
            "deal_id": "globex_conflict",
            "expected_conflicts": [
                {
                    "field": "payment_terms_days",
                    "lower_doc": "globex_conflict_msa.pdf",
                    "lower_value": 30,
                    "higher_doc": "globex_conflict_order_form.pdf",
                    "higher_value": 60,
                },
                {
                    "field": "renewal_notice_days",
                    "lower_doc": "globex_conflict_msa.pdf",
                    "lower_value": 60,
                    "higher_doc": "globex_conflict_order_form.pdf",
                    "higher_value": 30,
                },
                {
                    "field": "total_contract_value",
                    "lower_doc": "globex_conflict_order_form.pdf",
                    "lower_value": 50000.0,
                    "higher_doc": "globex_conflict_amendment.pdf",
                    "higher_value": 71250.0,
                },
            ],
            "expected_math_errors": [],
            "documents": [
                "globex_conflict_msa.pdf",
                "globex_conflict_order_form.pdf",
                "globex_conflict_amendment.pdf",
            ],
            "effective_terms": {
                "vendor_name": "DataForge Systems",
                "customer_name": "Globex Manufacturing Ltd.",
                "currency": "USD",
                "billing_cycle": "ANNUAL",
                "payment_terms_days": 60,
                "total_contract_value": 71250.0,
                "auto_renew": True,
                "renewal_notice_days": 30,
            },
        },
    )


def generate_initech_math_mismatch() -> None:
    title, h, b = _styles()

    order = [
        Paragraph("ORDER FORM #IN-404", title),
        Paragraph("Vendor: NovaBilling AI | Customer: Initech Solutions", b),
        Paragraph("Term: April 1, 2026 to March 31, 2027 (12 Months)", b),
        Paragraph("Billing Cycle: Annual | Payment Terms: Net 45 | Currency: USD", b),
        Paragraph("1. Line Items", h),
        Spacer(1, 4),
        _make_table(
            [
                ["Description", "Qty", "Unit Price (USD)", "Billing Cycle", "Annual Amount (USD)"],
                ["Core Platform License", "1", "$32,000.00", "ANNUAL", "$32,000.00"],
                ["Premium Support SLA", "1", "$12,000.00", "ANNUAL", "$12,000.00"],
                ["API Connector Add-on", "2", "$4,000.00", "ANNUAL", "$8,000.00"],
            ],
            col_widths=[2.3 * inch, 0.6 * inch, 1.2 * inch, 1.1 * inch, 1.3 * inch],
        ),
        Spacer(1, 10),
        Paragraph("Total Contract Value (TCV): $58,000.00", b),
        Paragraph("Annual Recurring Revenue (ARR): $58,000.00", b),
        Paragraph("Auto-Renew: No.", b),
    ]
    _build_pdf("initech_math_mismatch_order_form.pdf", order)

    _write_gt(
        "initech_math_mismatch",
        {
            "deal_id": "initech_math_mismatch",
            "expected_conflicts": [],
            "expected_math_errors": [
                {
                    "rule": "line_items_sum_equals_arr",
                    "line_items_sum": 52000.0,
                    "stated_amount": 58000.0,
                    "difference": 6000.0,
                }
            ],
            "documents": ["initech_math_mismatch_order_form.pdf"],
            "effective_terms": {
                "vendor_name": "NovaBilling AI",
                "customer_name": "Initech Solutions",
                "effective_date": "2026-04-01",
                "end_date": "2027-03-31",
                "term_months": 12,
                "currency": "USD",
                "billing_cycle": "ANNUAL",
                "payment_terms_days": 45,
                "total_contract_value": 58000.0,
                "annual_recurring_revenue": 58000.0,
                "auto_renew": False,
            },
        },
    )


def generate_soylent_usage_tiers() -> None:
    title, h, b = _styles()

    contract = [
        Paragraph("ENTERPRISE USAGE ORDER FORM #SY-900", title),
        Paragraph("Vendor: VectorStream Inc. | Customer: Soylent Digital", b),
        Paragraph("Term: May 1, 2026 to April 30, 2027 (12 Months)", b),
        Paragraph("Billing Cycle: Monthly in arrears | Payment Terms: Net 30 | Currency: USD", b),
        Paragraph("1. Minimum Annual Commitment", h),
        Paragraph(
            "Customer commits to a Minimum Annual Commitment of $24,000.00 USD, billed at "
            "$2,000.00 per month against actual API event usage. Unused monthly commitment "
            "does not roll over.",
            b,
        ),
        Paragraph("2. Tiered Usage Pricing Schedule", h),
        Spacer(1, 4),
        _make_table(
            [
                ["Tier", "Monthly Events Range", "Unit Price per 1,000 Events", "Overage Policy"],
                ["Tier 1", "0 - 1,000,000", "$0.10", "Included in tier"],
                ["Tier 2", "1,000,001 - 5,000,000", "$0.08", "Metered monthly"],
                ["Tier 3", "5,000,001+", "$0.06", "Overage rate $0.08 if unapproved"],
            ],
            col_widths=[0.9 * inch, 1.9 * inch, 1.8 * inch, 1.9 * inch],
        ),
        Spacer(1, 10),
        Paragraph("Auto-Renew: Yes, with 45 days written notice prior to expiration.", b),
    ]
    _build_pdf("soylent_usage_tier_contract.pdf", contract)

    _write_gt(
        "soylent_usage_tiers",
        {
            "deal_id": "soylent_usage_tiers",
            "expected_conflicts": [],
            "expected_math_errors": [],
            "documents": ["soylent_usage_tier_contract.pdf"],
            "effective_terms": {
                "vendor_name": "VectorStream Inc.",
                "customer_name": "Soylent Digital",
                "effective_date": "2026-05-01",
                "end_date": "2027-04-30",
                "term_months": 12,
                "currency": "USD",
                "billing_cycle": "USAGE_BASED",
                "payment_terms_days": 30,
                "minimum_annual_commitment": 24000.0,
                "auto_renew": True,
                "renewal_notice_days": 45,
            },
        },
    )


def main() -> None:
    generate_acme_clean()
    generate_globex_conflict()
    generate_initech_math_mismatch()
    generate_soylent_usage_tiers()
    print(f"Generated synthetic PDFs in: {SAMPLE_DIR}")
    print(f"Generated ground-truth JSON in: {GT_DIR}")


if __name__ == "__main__":
    main()
