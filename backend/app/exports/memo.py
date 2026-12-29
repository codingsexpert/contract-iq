"""Generates an executive Finance Approval Memo PDF using ReportLab (already installed).

Includes: Final Billing Truth, resolved cross-doc conflicts, pricing line items,
risk traps, and the SHA-256 head hash of the tamper-evident audit ledger.
"""

from __future__ import annotations

import io
from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.contract import ExtractedContractTerms
from app.schemas.validation import ValidationReport
from app.security.audit_ledger import AuditChainVerification


def generate_approval_memo_pdf(
    deal_id: str,
    status: str,
    documents: list[ExtractedContractTerms],
    validation: ValidationReport,
    chain_verification: AuditChainVerification,
    risk_traps: list[dict[str, Any]] | None = None,
) -> bytes:
    """Render an audit-ready PDF memo and return raw PDF bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.6 * inch,
        title=f"ContractIQ Approval Memo - {deal_id}",
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "MemoTitle",
        parent=styles["Heading1"],
        fontSize=17,
        spaceAfter=4,
        textColor=colors.HexColor("#0F172A"),
    )
    sub_style = ParagraphStyle(
        "MemoSub",
        parent=styles["Normal"],
        fontSize=9.5,
        textColor=colors.HexColor("#475569"),
        spaceAfter=12,
    )
    h2_style = ParagraphStyle(
        "MemoH2",
        parent=styles["Heading2"],
        fontSize=11.5,
        spaceBefore=12,
        spaceAfter=6,
        textColor=colors.HexColor("#312E81"),
    )
    body_style = ParagraphStyle(
        "MemoBody",
        parent=styles["Normal"],
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#1E293B"),
    )

    t = validation.resolved_terms
    customer = str(t.get("customer_name") or deal_id)
    vendor = str(t.get("vendor_name") or "—")
    currency = str(t.get("currency") or "USD").upper()
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    e = xml_escape

    story: list[Any] = [
        Paragraph("ContractIQ — Executive Billing Approval Memo", title_style),
        Paragraph(
            f"Deal: <b>{e(customer)}</b> ({e(deal_id)}) &nbsp;|&nbsp; Vendor: {e(vendor)} &nbsp;|&nbsp; "
            f"Status: <b>{e(status)}</b> &nbsp;|&nbsp; Generated: {e(now_str)}",
            sub_style,
        ),
    ]

    # 1. Final Billing Truth
    story.append(Paragraph("1. Reconciled Commercial Terms (Final Billing Truth)", h2_style))
    truth_rows = [
        ["Field", "Verified Value", "Field", "Verified Value"],
        ["Currency", currency, "Billing Cycle", str(t.get("billing_cycle") or "—")],
        ["Payment Terms", f"Net {t.get('payment_terms_days', '—')} days", "Auto-Renew", "Yes" if t.get("auto_renew") else "No"],
        ["Total Contract Value", f"{currency} {t.get('total_contract_value', '—')}", "Renewal Notice", f"{t.get('renewal_notice_days', '—')} days"],
        ["Start Date", str(t.get("effective_date") or "—"), "End Date", str(t.get("end_date") or "—")],
    ]
    tbl = Table(truth_rows, colWidths=[1.5 * inch, 2.0 * inch, 1.5 * inch, 2.1 * inch])
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF2FF")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#312E81")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(tbl)

    # 2. Cross-Document Precedence & Conflicts
    story.append(Paragraph("2. Source Documents & Resolved Conflicts", h2_style))
    doc_names = ", ".join(f"{d.source_doc_id} ({d.doc_type.value})" for d in documents)
    story.append(Paragraph(f"<b>Analyzed Documents:</b> {e(doc_names)}", body_style))
    story.append(Spacer(1, 5))
    if validation.conflicts:
        c_rows = [["Field", "Lower Doc Value", "Winning Higher Value", "Precedence"]]
        for c in validation.conflicts:
            c_rows.append(
                [
                    c.field_name,
                    f"{c.lower_value} ({c.lower_doc_type.value})",
                    f"{c.higher_value} ({c.higher_doc_type.value})",
                    f"{c.higher_doc_type.value} > {c.lower_doc_type.value}",
                ]
            )
        ct = Table(c_rows, colWidths=[1.6 * inch, 1.8 * inch, 1.9 * inch, 1.8 * inch])
        ct.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#FFFBEB")),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#FDE68A")),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(ct)
    else:
        story.append(Paragraph("No cross-document conflicts detected.", body_style))

    # 3. Validation Issues & Risk Traps
    story.append(Paragraph("3. Validation Findings & Billing Risk Traps", h2_style))
    if validation.issues:
        for iss in validation.issues[:6]:
            story.append(Paragraph(f"• <b>[{e(iss.severity.value)}]</b> {e(iss.message)}", body_style))
    else:
        story.append(Paragraph("• All deterministic math, date, and mandatory-field checks passed.", body_style))
    if risk_traps:
        story.append(Spacer(1, 4))
        for trap in risk_traps[:5]:
            story.append(
                Paragraph(
                    f"• <b>[{e(str(trap.get('risk_level', 'LOW')))}] {e(str(trap.get('rule', '')))}</b>: {e(str(trap.get('explanation', '')))}",
                    body_style,
                )
            )

    # 4. Tamper-Evident Audit Chain Integrity
    story.append(Paragraph("4. Audit Ledger Cryptographic Verification", h2_style))
    integrity_label = "VERIFIED" if chain_verification.valid else "TAMPERED"
    story.append(
        Paragraph(
            f"Chain Status: <b>{integrity_label}</b> &nbsp;|&nbsp; Entries Checked: {chain_verification.entries_checked}<br/>"
            f"Head SHA-256: <font face='Courier' size='7.5'>{chain_verification.head_hash}</font><br/>"
            f"Risk Score: {validation.risk_score:.2f} / 1.00",
            body_style,
        )
    )
    story.append(Spacer(1, 14))
    story.append(
        Paragraph(
            "Original signed PDFs were never altered. Approved overrides are recorded separately in the append-only audit ledger.",
            sub_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
