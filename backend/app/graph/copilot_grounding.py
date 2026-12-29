"""Structured output parsing, deterministic report building, and fact-pinning guardrails."""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from app.graph.copilot_schemas import (
    AgentMetric,
    AgentSection,
    AgentStatusLevel,
    AgentStructuredReport,
    AgentToolTrace,
    ProposedAction,
    Tone,
)

def _strip_md(text: str) -> str:
    """Remove stray markdown tokens (`**`, `*`, `###`, backticks) for clean card copy."""
    cleaned = re.sub(r"^#{1,6}\s*", "", text.strip())
    cleaned = re.sub(r"\*\*([^*]+)\*\*", r"\1", cleaned)
    cleaned = re.sub(r"\*([^*]+)\*", r"\1", cleaned)
    cleaned = cleaned.replace("`", "")
    return cleaned.strip()


def _parse_structured_report(raw_text: str) -> Optional[AgentStructuredReport]:
    """Parse strict JSON AgentStructuredReport from Gemini output (tolerates code fences)."""
    text = (raw_text or "").strip()
    if not text:
        return None
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    elif "{" in text and "}" in text:
        start = text.find("{")
        end = text.rfind("}")
        if end > start:
            text = text[start : end + 1]
    else:
        return None
    try:
        parsed = json.loads(text)
        report = AgentStructuredReport.model_validate(parsed)
        report.executive_summary = _strip_md(report.executive_summary)
        report.key_metrics = [
            m.model_copy(
                update={
                    "label": _strip_md(m.label),
                    "value": _strip_md(m.value),
                    "sublabel": _strip_md(m.sublabel) if m.sublabel else None,
                }
            )
            for m in report.key_metrics[:4]
        ]
        report.sections = [
            s.model_copy(
                update={
                    "title": _strip_md(s.title),
                    "summary": _strip_md(s.summary),
                    "items": [_strip_md(i) for i in s.items if _strip_md(i)],
                    "recommendation": _strip_md(s.recommendation) if s.recommendation else None,
                }
            )
            for s in report.sections
        ]
        report.next_steps = [_strip_md(st) for st in report.next_steps if _strip_md(st)]
        report.note = _strip_md(report.note) if report.note else None
        return report
    except Exception:
        return None


def _fmt_money(currency: str, amount: Any) -> str:
    try:
        return f"{currency} {float(amount):,.2f}"
    except Exception:
        return f"{currency} {amount}"


def _build_structured_report_from_tools(
    deal_id: Optional[str],
    executed: list[tuple[AgentToolTrace, Any]],
    proposed_actions: list[ProposedAction],
) -> AgentStructuredReport:
    """Build a crisp, zero-hallucination structured report directly from executed tool outputs."""
    metrics: list[AgentMetric] = []
    sections: list[AgentSection] = []
    next_steps: list[str] = []
    highest: AgentStatusLevel = "OK"

    def elevate(level: AgentStatusLevel) -> None:
        nonlocal highest
        order = {"OK": 0, "WARNING": 1, "NEEDS_REVIEW": 2, "CRITICAL": 3}
        if order[level] > order[highest]:
            highest = level

    for trace, data in executed:
        if trace.status == "ERROR":
            elevate("WARNING")
            sections.append(
                AgentSection(
                    title=f"{trace.tool} failed",
                    category="SYSTEM",
                    severity="WARNING",
                    summary=trace.summary,
                )
            )
            continue

        if trace.tool == "get_open_conflicts" and isinstance(data, list):
            cnt = len(data)
            if cnt > 0:
                elevate("NEEDS_REVIEW")
                metrics.append(
                    AgentMetric(
                        label="Open Conflicts",
                        value=str(cnt),
                        tone="warning",
                        sublabel="Precedence applies",
                    )
                )
                items = [
                    f"{str(c.get('field_name', '')).replace('_', ' ').title()}: "
                    f"{c.get('higher_value')} ({str(c.get('higher_doc_type', '')).replace('_', ' ')}) "
                    f"overrides {c.get('lower_value')} ({str(c.get('lower_doc_type', '')).replace('_', ' ')})"
                    for c in data[:6]
                ]
                sections.append(
                    AgentSection(
                        title="Contractual Conflicts",
                        category="CONFLICTS",
                        severity="WARNING",
                        summary=f"Found {cnt} cross-document conflict(s) governed by Amendment > Order Form > MSA.",
                        items=items,
                        recommendation="Confirm higher-precedence values before approving final billing.",
                    )
                )
                next_steps.append(f"Resolve {cnt} open conflict(s) under Terms using Amendment > Order Form > MSA.")
            else:
                metrics.append(AgentMetric(label="Open Conflicts", value="0", tone="success", sublabel="All aligned"))
                sections.append(
                    AgentSection(
                        title="Contractual Conflicts",
                        category="CONFLICTS",
                        severity="OK",
                        summary="No cross-document conflicts detected.",
                    )
                )

        elif trace.tool == "simulate_prorata" and isinstance(data, dict):
            curr = str(data.get("currency") or "USD")
            catchup = float(data.get("net_catchup_invoice") or 0)
            tone: Tone = "accent" if catchup > 0 else ("warning" if catchup < 0 else "success")
            metrics.append(
                AgentMetric(
                    label="Catch-Up Invoice" if catchup >= 0 else "Credit Memo",
                    value=_fmt_money(curr, abs(catchup)),
                    tone=tone,
                    sublabel=f"Eff. {data.get('amendment_effective_date')}",
                )
            )
            sections.append(
                AgentSection(
                    title="Pro-Rata Billing Analysis",
                    category="BILLING",
                    severity="INFO",
                    summary=f"Amendment effective {data.get('amendment_effective_date')} splits {data.get('total_term_days')} term days.",
                    items=[
                        f"Blended term total: {_fmt_money(curr, data.get('blended_term_total'))} "
                        f"({data.get('days_at_old_rate')}d old rate + {data.get('days_at_new_rate')}d new rate).",
                        f"Already billed: {_fmt_money(curr, data.get('already_billed'))}.",
                        f"Net {'catch-up invoice' if catchup >= 0 else 'credit memo'}: {_fmt_money(curr, abs(catchup))}.",
                    ],
                    recommendation=(
                        f"Issue a {'catch-up invoice' if catchup >= 0 else 'credit memo'} of {_fmt_money(curr, abs(catchup))} after approval."
                        if catchup != 0
                        else "No adjustment invoice required."
                    ),
                )
            )
            if catchup != 0:
                next_steps.append(f"Prepare {'catch-up invoice' if catchup >= 0 else 'credit memo'} for {_fmt_money(curr, abs(catchup))}.")

        elif trace.tool == "get_renewal_radar" and isinstance(data, dict):
            alerts = data.get("alerts") or []
            target_alert = next((a for a in alerts if deal_id and a.get("deal_id") == deal_id), None)
            crit = int(data.get("critical_count") or 0)
            if target_alert:
                sev = str(target_alert.get("urgency") or "OK").upper()
                days_left = target_alert.get("days_until_deadline")
                if sev == "CRITICAL":
                    elevate("CRITICAL")
                elif sev == "WARNING":
                    elevate("WARNING")
                metrics.append(
                    AgentMetric(
                        label="Renewal Notice",
                        value=f"{days_left}d left" if days_left is not None else str(target_alert.get("notice_deadline_date")),
                        tone="danger" if sev == "CRITICAL" else ("warning" if sev == "WARNING" else "success"),
                        sublabel=str(target_alert.get("notice_deadline_date") or ""),
                    )
                )
                sections.append(
                    AgentSection(
                        title=f"Renewal Risk ({sev})",
                        category="RENEWAL",
                        severity="CRITICAL" if sev == "CRITICAL" else ("WARNING" if sev == "WARNING" else "OK"),
                        summary=f"Auto-renewal deadline is {target_alert.get('notice_deadline_date')} ({days_left} day(s) remaining).",
                        items=[
                            f"Value at risk: {_fmt_money(str(target_alert.get('currency') or 'USD'), target_alert.get('value_at_risk'))}.",
                            f"Notice window: {target_alert.get('renewal_notice_days')} days prior written notice.",
                            f"Portfolio context: {crit} critical renewal(s) across {data.get('total_deals_scanned')} scanned deals.",
                        ],
                        recommendation=f"Send renewal or cancellation decision before {target_alert.get('notice_deadline_date')} to avoid unwanted auto-renewal.",
                    )
                )
                if sev in ("CRITICAL", "WARNING"):
                    next_steps.append(f"Review auto-renewal before {target_alert.get('notice_deadline_date')} ({days_left}d left).")
            else:
                if crit > 0:
                    elevate("CRITICAL")
                metrics.append(
                    AgentMetric(
                        label="Critical Renewals",
                        value=str(crit),
                        tone="danger" if crit > 0 else "success",
                        sublabel=f"of {data.get('total_deals_scanned')} deals",
                    )
                )
                items = [
                    f"{a.get('deal_id')}: {a.get('notice_deadline_date')} ({a.get('days_until_deadline')}d left, "
                    f"{_fmt_money(str(a.get('currency') or 'USD'), a.get('value_at_risk'))})"
                    for a in alerts[:5]
                ]
                sections.append(
                    AgentSection(
                        title="Portfolio Renewal Radar",
                        category="RENEWAL",
                        severity="CRITICAL" if crit > 0 else "OK",
                        summary=f"Scanned {data.get('total_deals_scanned')} deals with {crit} critical deadline(s).",
                        items=items,
                        recommendation="Prioritize critical deals before their notice windows close.",
                    )
                )

        elif trace.tool == "verify_audit_chain" and isinstance(data, dict):
            valid = bool(data.get("valid"))
            if not valid:
                elevate("CRITICAL")
            metrics.append(
                AgentMetric(
                    label="Audit Chain",
                    value="Verified" if valid else "Tampered",
                    tone="success" if valid else "danger",
                    sublabel=f"{data.get('entries_checked')} entries",
                )
            )
            sections.append(
                AgentSection(
                    title="Audit Ledger Integrity",
                    category="AUDIT",
                    severity="OK" if valid else "CRITICAL",
                    summary=str(data.get("reason") or ""),
                    items=[f"Head SHA-256: {str(data.get('head_hash') or '')[:20]}..."],
                )
            )

        elif trace.tool == "get_billing_terms" and isinstance(data, dict):
            t = data.get("resolved_terms") or {}
            curr = str(t.get("currency") or "USD")
            tcv = t.get("total_contract_value")
            if tcv is not None:
                metrics.append(
                    AgentMetric(
                        label="Contract Value",
                        value=_fmt_money(curr, tcv),
                        tone="accent",
                        sublabel=f"Net {t.get('payment_terms_days')}d",
                    )
                )
            sections.append(
                AgentSection(
                    title="Reconciled Billing Terms",
                    category="BILLING",
                    severity="WARNING" if int(data.get("conflict_count") or 0) > 0 else "OK",
                    summary=f"Risk score {data.get('risk_score')} with {data.get('conflict_count')} conflict(s).",
                    items=[
                        f"Customer: {t.get('customer_name')} | Vendor: {t.get('vendor_name')}",
                        f"TCV: {_fmt_money(curr, tcv)} | Billing cycle: {t.get('billing_cycle')} | Net {t.get('payment_terms_days')} days",
                        f"Term: {t.get('effective_date')} to {t.get('end_date')}",
                    ],
                )
            )

        elif trace.tool == "simulate_ramp" and isinstance(data, dict):
            curr = str(data.get("currency") or "USD")
            yrs = data.get("years") or []
            metrics.append(
                AgentMetric(
                    label="Ramp Total",
                    value=_fmt_money(curr, data.get("total_contract_value")),
                    tone="accent",
                    sublabel=f"{len(yrs)} years",
                )
            )
            sections.append(
                AgentSection(
                    title="Multi-Year Ramp Schedule",
                    category="BILLING",
                    severity="INFO",
                    summary=f"{len(yrs)}-year schedule totaling {_fmt_money(curr, data.get('total_contract_value'))}.",
                    items=[
                        f"Year {r.get('year_index')} ({r.get('calendar_year')}): {_fmt_money(curr, r.get('annual_amount'))} "
                        f"(+{r.get('uplift_from_prior_percent')}% uplift)"
                        for r in yrs[:6]
                    ],
                )
            )

        elif trace.tool == "simulate_usage" and isinstance(data, dict):
            curr = str(data.get("currency") or "USD")
            metrics.append(
                AgentMetric(
                    label="Usage Invoice",
                    value=_fmt_money(curr, data.get("total_invoice")),
                    tone="accent",
                    sublabel=str(data.get("model")),
                )
            )
            sections.append(
                AgentSection(
                    title="Usage-Tier Invoice Simulation",
                    category="BILLING",
                    severity="INFO",
                    summary=f"{data.get('units_consumed'):,} units billed under {data.get('model')} pricing.",
                    items=[
                        f"Usage subtotal: {_fmt_money(curr, data.get('usage_subtotal'))}",
                        f"Minimum commitment true-up: {_fmt_money(curr, data.get('true_up_amount'))}",
                        f"Effective unit cost: {curr} {data.get('effective_unit_cost')}",
                    ],
                )
            )

        elif trace.tool == "get_document_lineage" and isinstance(data, dict):
            nodes = data.get("nodes") or []
            edges = data.get("edges") or []
            sections.append(
                AgentSection(
                    title="Document Precedence & Lineage",
                    category="LINEAGE",
                    severity="INFO",
                    summary=f"{len(nodes)} document(s) connected by {len(edges)} precedence/cross-reference edge(s).",
                    items=[
                        f"Rank {n.get('precedence_rank')}: {n.get('doc_type')} — {n.get('source_doc_id')}"
                        for n in nodes[:6]
                    ],
                )
            )

        elif trace.tool == "get_deal_risks_and_anomalies" and isinstance(data, dict):
            anom = (data.get("anomalies") or {}).get("findings") or []
            traps = data.get("risk_traps") or []
            if anom or traps:
                elevate("WARNING")
            sections.append(
                AgentSection(
                    title="Risks & Anomalies",
                    category="RISK",
                    severity="WARNING" if (anom or traps) else "OK",
                    summary=f"{len(anom)} statistical outlier(s) and {len(traps)} legal billing trap(s).",
                    items=[str(t.get("explanation") or t.get("rule")) for t in traps[:4]]
                    + [str(a.get("reason") or a.get("field_name")) for a in anom[:4]],
                )
            )

        elif trace.tool == "run_multi_agent_audit" and isinstance(data, dict):
            verdict = str(data.get("verdict") or "PASS")
            if verdict == "NEEDS_HUMAN_REVIEW":
                elevate("NEEDS_REVIEW")
            sections.append(
                AgentSection(
                    title="4-Agent Verification Audit",
                    category="AUDIT",
                    severity="WARNING" if verdict != "PASS" else "OK",
                    summary=f"Verdict: {verdict.replace('_', ' ')} ({round(float(data.get('faithfulness_score', 0)) * 100)}% faithfulness).",
                )
            )

        elif trace.tool == "ask_contracts" and isinstance(data, dict):
            sections.append(
                AgentSection(
                    title="Contract QA Evidence",
                    category="RAG",
                    severity="INFO",
                    summary=_strip_md(str(data.get("answer") or "")),
                )
            )

        else:
            sections.append(
                AgentSection(
                    title=trace.tool.replace("_", " ").title(),
                    category="GENERAL",
                    severity="INFO",
                    summary=trace.summary,
                )
            )

    if proposed_actions:
        note = "No writes or external syncs were executed automatically. Confirm any action below."
    else:
        note = None

    summary_parts = [f"Checked {len(executed)} tool(s)"]
    if deal_id:
        summary_parts.append(f"for {deal_id}")
    status_line = {
        "CRITICAL": "critical deadline or integrity issue found.",
        "NEEDS_REVIEW": "conflicts require human confirmation before billing.",
        "WARNING": "warnings flagged for review.",
        "OK": "all checks passed cleanly.",
    }[highest]
    exec_summary = " ".join(summary_parts) + f" — {status_line}"

    return AgentStructuredReport(
        overall_status=highest,
        executive_summary=exec_summary,
        key_metrics=metrics[:4],
        sections=sections,
        next_steps=next_steps[:5],
        note=note,
    )


def _format_plain_answer_from_report(report: AgentStructuredReport) -> str:
    """Derive a clean plain-text fallback string from a structured report."""
    lines = [report.executive_summary]
    for sec in report.sections:
        lines.append(f"{sec.title} ({sec.severity}): {sec.summary}")
        for item in sec.items:
            lines.append(f"- {item}")
        if sec.recommendation:
            lines.append(f"Recommendation: {sec.recommendation}")
    if report.note:
        lines.append(report.note)
    return "\n".join(lines)


def _pin_facts_from_tools(
    report: AgentStructuredReport,
    deal_id: Optional[str],
    executed: list[tuple[AgentToolTrace, Any]],
) -> AgentStructuredReport:
    """Deterministic post-generation guardrail: pin severities & exact numbers from Python tool outputs."""
    if not executed:
        return report

    order = {"OK": 0, "WARNING": 1, "NEEDS_REVIEW": 2, "CRITICAL": 3}
    checks: list[str] = []

    def elevate_overall(level: AgentStatusLevel, reason: str) -> None:
        if order[level] > order[report.overall_status]:
            report.overall_status = level
            checks.append(f"Pinned overall_status -> {level} ({reason}).")

    def find_section(category: str, keyword: str) -> Optional[AgentSection]:
        cat_u = category.upper()
        kw_l = keyword.lower()
        return next(
            (s for s in report.sections if s.category.upper() == cat_u or kw_l in s.title.lower()),
            None,
        )

    for trace, data in executed:
        if trace.status == "ERROR":
            continue

        if trace.tool == "get_open_conflicts" and isinstance(data, list) and len(data) > 0:
            elevate_overall("NEEDS_REVIEW", f"{len(data)} open conflict(s)")
            sec = find_section("CONFLICTS", "conflict")
            if sec and sec.severity == "OK":
                sec.severity = "WARNING"
                checks.append(f"Corrected CONFLICTS severity OK -> WARNING ({len(data)} unresolved).")

        elif trace.tool == "verify_audit_chain" and isinstance(data, dict):
            valid = bool(data.get("valid"))
            sec = find_section("AUDIT", "audit")
            if not valid:
                elevate_overall("CRITICAL", "audit hash chain broken")
                if sec and sec.severity != "CRITICAL":
                    sec.severity = "CRITICAL"
                    checks.append("Corrected AUDIT severity -> CRITICAL (chain broken).")
            elif sec and sec.severity == "CRITICAL":
                sec.severity = "OK"
                checks.append("Corrected AUDIT severity -> OK (chain verified).")

        elif trace.tool == "get_renewal_radar" and isinstance(data, dict):
            alerts = data.get("alerts") or []
            target = next((a for a in alerts if deal_id and a.get("deal_id") == deal_id), None)
            crit = int(data.get("critical_count") or 0)
            urgency = str(target.get("urgency") or "").upper() if target else ("CRITICAL" if crit > 0 else "OK")
            if urgency == "CRITICAL":
                elevate_overall("CRITICAL", "critical renewal deadline")
                sec = find_section("RENEWAL", "renewal")
                if sec and sec.severity != "CRITICAL":
                    sec.severity = "CRITICAL"
                    checks.append("Corrected RENEWAL severity -> CRITICAL.")
            elif urgency in {"WARNING", "UPCOMING"}:
                elevate_overall("WARNING", "upcoming renewal deadline")

        elif trace.tool == "simulate_prorata" and isinstance(data, dict):
            curr = str(data.get("currency") or "USD")
            catchup = float(data.get("net_catchup_invoice") or 0)
            annual_delta = float(data.get("annualized_delta") or 0)
            catchup_str = f"{abs(catchup):,.2f}"
            delta_str = f"{abs(annual_delta):,.0f}"
            # Catch annualized delta mistakenly cited instead of actual pro-rata catch-up
            if catchup != 0 and abs(catchup - annual_delta) > 1.0:
                blob = " ".join(report.next_steps + [report.executive_summary])
                if delta_str in blob and catchup_str not in blob:
                    checks.append(
                        f"Pinned pro-rata catch-up: {_fmt_money(curr, abs(catchup))} "
                        f"(differs from annualized delta {_fmt_money(curr, abs(annual_delta))})."
                    )
                    report.next_steps = [
                        (
                            f"Verify pro-rata {'catch-up invoice' if catchup > 0 else 'credit memo'} of "
                            f"{_fmt_money(curr, abs(catchup))} (not annualized delta {_fmt_money(curr, abs(annual_delta))})."
                        )
                        if delta_str in st
                        else st
                        for st in report.next_steps
                    ]
                # Ensure exact catch-up metric is surfaced in key_metrics
                has_catchup_kpi = any(catchup_str in m.value for m in report.key_metrics)
                if not has_catchup_kpi:
                    label = "Catch-Up Invoice" if catchup > 0 else "Credit Memo"
                    kpi = AgentMetric(
                        label=label,
                        value=_fmt_money(curr, abs(catchup)),
                        tone="accent" if catchup > 0 else "warning",
                        sublabel=f"Eff. {data.get('amendment_effective_date')}",
                    )
                    if len(report.key_metrics) >= 4:
                        report.key_metrics[-1] = kpi
                    else:
                        report.key_metrics.append(kpi)
                    checks.append(f"Injected verified KPI {label}: {_fmt_money(curr, abs(catchup))}.")

    if checks:
        report.grounding_checks = checks
    return report

