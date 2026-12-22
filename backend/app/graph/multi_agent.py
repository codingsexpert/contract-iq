"""Specialized Multi-Agent LangGraph pipeline with parallel fan-out / fan-in.

Graph topology:
    START -> classifier_agent
          -> [pricing_table_agent || legal_risk_agent]   (concurrent fan-out)
          -> critic_verifier_agent                       (fan-in reducer)
          -> END

Each agent emits a structured trace step merged via `operator.add` reducer.
"""

from __future__ import annotations

import operator
import time
from decimal import Decimal
from typing import Annotated, Any, Literal, Optional, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

from app.ai.context_cache import ContextCacheStats, get_context_cache_manager
from app.ai.semantic_diff import load_doc_texts_for_deal, scan_legal_risk_traps
from app.schemas.contract import BillingCycle, ExtractedContractTerms
from app.schemas.validation import ValidationReport, ValidationSeverity
from app.validators.engine import validate_and_reconcile_deal

Verdict = Literal["PASS", "PASS_WITH_WARNINGS", "NEEDS_HUMAN_REVIEW"]


class AgentStepTrace(BaseModel):
    agent: str
    role: str
    status: Literal["OK", "WARNING", "FLAGGED"]
    latency_ms: float
    summary: str
    findings: list[str] = Field(default_factory=list)


class MultiAgentReport(BaseModel):
    deal_id: str
    verdict: Verdict
    faithfulness_score: float = Field(..., ge=0.0, le=1.0)
    total_latency_ms: float
    steps: list[AgentStepTrace] = Field(default_factory=list)
    context_cache: ContextCacheStats


class _MultiAgentState(TypedDict, total=False):
    deal_id: str
    documents: list[ExtractedContractTerms]
    validation: ValidationReport
    raw_pdf_lookup: Optional[dict[str, bytes]]
    traces: Annotated[list[dict[str, Any]], operator.add]
    cache_status: str
    faithfulness_score: float
    verdict: Verdict


_CHECK_FIELDS = (
    "vendor_name",
    "customer_name",
    "effective_date",
    "end_date",
    "term_months",
    "currency",
    "billing_cycle",
    "payment_terms_days",
    "late_fee_percent",
    "total_contract_value",
    "annual_recurring_revenue",
    "minimum_annual_commitment",
    "auto_renew",
    "renewal_notice_days",
)


def run_multi_agent_review(
    deal_id: str,
    documents: list[ExtractedContractTerms],
    validation: Optional[ValidationReport] = None,
    raw_pdf_lookup: Optional[dict[str, bytes]] = None,
) -> MultiAgentReport:
    """Execute the 4-agent LangGraph audit pipeline over an analyzed deal."""
    t_all = time.perf_counter()
    cache_mgr = get_context_cache_manager()

    def classifier_agent(state: _MultiAgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        docs = sorted(state["documents"], key=lambda d: d.doc_type.precedence_rank)
        findings = [
            f"{d.source_doc_id} -> {d.doc_type.value} (rank {d.doc_type.precedence_rank}, {d.page_count}p)"
            for d in docs
        ]
        # Register combined document corpus in context-cache telemetry
        joined = "\n".join(
            f"{d.source_doc_id}:{d.doc_type.value}:{d.page_count}" for d in docs
        )
        _, cache_status = cache_mgr.lookup_or_register(label=state["deal_id"], content=joined)
        ms = round((time.perf_counter() - t0) * 1000, 2)
        step = AgentStepTrace(
            agent="classifier_agent",
            role="Document Hierarchy & Precedence Classifier",
            status="OK",
            latency_ms=ms,
            summary=f"Ordered {len(docs)} document(s) along Amendment > Order Form > MSA hierarchy.",
            findings=findings,
        )
        return {
            "traces": [step.model_dump()],
            "cache_status": cache_status,
        }

    def pricing_table_agent(state: _MultiAgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        docs = state["documents"]
        findings: list[str] = []
        errors = 0
        items_checked = 0
        for doc in docs:
            if not doc.line_items:
                continue
            running = Decimal("0")
            for li in doc.line_items:
                items_checked += 1
                if li.annual_amount is not None:
                    running += li.annual_amount
                if (
                    li.quantity is not None
                    and li.unit_price is not None
                    and li.annual_amount is not None
                    and li.billing_cycle in (None, BillingCycle.ANNUAL)
                ):
                    expected = li.quantity * li.unit_price
                    if abs(expected - li.annual_amount) > Decimal("0.01"):
                        errors += 1
                        findings.append(
                            f"Line mismatch in {doc.source_doc_id}: {li.description} "
                            f"({li.quantity} x {li.unit_price} != {li.annual_amount})."
                        )
            stated_fld = doc.annual_recurring_revenue or doc.total_contract_value
            if stated_fld and stated_fld.effective_value is not None and running > 0:
                stated = Decimal(str(stated_fld.effective_value))
                if abs(running - stated) > Decimal("0.01"):
                    errors += 1
                    findings.append(
                        f"Subtotal mismatch in {doc.source_doc_id}: sum=${running:,.2f} vs stated ${stated:,.2f}."
                    )
                else:
                    findings.append(
                        f"{doc.source_doc_id}: line items reconcile cleanly (${running:,.2f})."
                    )
        if not findings:
            findings.append("No pricing table arithmetic errors detected.")
        ms = round((time.perf_counter() - t0) * 1000, 2)
        step = AgentStepTrace(
            agent="pricing_table_agent",
            role="Pricing Table & Line-Item Arithmetic Specialist",
            status="FLAGGED" if errors > 0 else "OK",
            latency_ms=ms,
            summary=f"Audited {items_checked} line item(s); {errors} arithmetic issue(s).",
            findings=findings,
        )
        return {"traces": [step.model_dump()]}

    def legal_risk_agent(state: _MultiAgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        loaded = load_doc_texts_for_deal(
            state["documents"],
            raw_pdf_lookup=state.get("raw_pdf_lookup"),
        )
        flat = [
            (doc_id, doc_type, pnum, text)
            for doc_id, doc_type, pages in loaded
            for pnum, text in pages
        ]
        traps = scan_legal_risk_traps(flat)
        report = state["validation"]
        findings = [
            f"[{t.risk_level}] {t.rule} ({t.source_doc_id} p.{t.page_number}): {t.explanation}"
            for t in traps[:5]
        ]
        if report.conflicts:
            findings.insert(
                0,
                f"{len(report.conflicts)} cross-document conflict(s) require precedence confirmation.",
            )
        has_high = any(t.risk_level == "HIGH" for t in traps) or bool(report.conflicts)
        status: Literal["OK", "WARNING", "FLAGGED"] = (
            "FLAGGED" if has_high else ("WARNING" if traps else "OK")
        )
        ms = round((time.perf_counter() - t0) * 1000, 2)
        step = AgentStepTrace(
            agent="legal_risk_agent",
            role="Legal Risk, Override & Billing-Trap Scanner",
            status=status,
            latency_ms=ms,
            summary=f"Scanned {len(flat)} page(s); {len(traps)} clause trap(s), {len(report.conflicts)} conflict(s).",
            findings=findings or ["No elevated commercial billing traps detected."],
        )
        return {"traces": [step.model_dump()]}

    def critic_verifier_agent(state: _MultiAgentState) -> dict[str, Any]:
        t0 = time.perf_counter()
        total_fields = 0
        grounded_fields = 0
        ungrounded: list[str] = []
        for doc in state["documents"]:
            for fname in _CHECK_FIELDS:
                fld = getattr(doc, fname, None)
                if fld is None or fld.effective_value is None:
                    continue
                total_fields += 1
                if fld.evidence and fld.evidence.bbox_norm is not None:
                    grounded_fields += 1
                else:
                    ungrounded.append(f"{doc.source_doc_id}:{fname}")

        report = state["validation"]
        grounding_ratio = grounded_fields / max(total_fields, 1)
        error_count = sum(1 for i in report.issues if i.severity == ValidationSeverity.ERROR)
        penalty = min(0.45, error_count * 0.15 + len(report.conflicts) * 0.05)
        faithfulness = round(max(0.0, min(1.0, grounding_ratio - penalty * 0.4)), 3)

        if error_count > 0 or report.conflicts:
            verdict: Verdict = "NEEDS_HUMAN_REVIEW"
            status: Literal["OK", "WARNING", "FLAGGED"] = "FLAGGED"
        elif ungrounded or faithfulness < 0.90:
            verdict = "PASS_WITH_WARNINGS"
            status = "WARNING"
        else:
            verdict = "PASS"
            status = "OK"

        findings = [
            f"Citation grounding: {grounded_fields}/{total_fields} fields mapped to exact PDF bounding boxes ({grounding_ratio:.0%}).",
            f"Deterministic errors: {error_count} | Cross-doc conflicts: {len(report.conflicts)}.",
        ]
        if ungrounded:
            findings.append(f"Ungrounded fields: {', '.join(ungrounded[:5])}")

        ms = round((time.perf_counter() - t0) * 1000, 2)
        step = AgentStepTrace(
            agent="critic_verifier_agent",
            role="Evidence Grounding & Faithfulness Critic",
            status=status,
            latency_ms=ms,
            summary=f"Verdict: {verdict} (faithfulness={faithfulness:.2f}).",
            findings=findings,
        )
        return {
            "traces": [step.model_dump()],
            "faithfulness_score": faithfulness,
            "verdict": verdict,
        }

    graph = StateGraph(_MultiAgentState)
    graph.add_node("classifier_agent", classifier_agent)
    graph.add_node("pricing_table_agent", pricing_table_agent)
    graph.add_node("legal_risk_agent", legal_risk_agent)
    graph.add_node("critic_verifier_agent", critic_verifier_agent)

    # Parallel fan-out from classifier -> pricing & legal risk, fan-in -> critic
    graph.add_edge(START, "classifier_agent")
    graph.add_edge("classifier_agent", "pricing_table_agent")
    graph.add_edge("classifier_agent", "legal_risk_agent")
    graph.add_edge("pricing_table_agent", "critic_verifier_agent")
    graph.add_edge("legal_risk_agent", "critic_verifier_agent")
    graph.add_edge("critic_verifier_agent", END)

    compiled = graph.compile()
    val = validation or validate_and_reconcile_deal(deal_id=deal_id, documents=documents)
    final_state = compiled.invoke(
        {
            "deal_id": deal_id,
            "documents": documents,
            "validation": val,
            "raw_pdf_lookup": raw_pdf_lookup,
            "traces": [],
        }
    )

    # Deterministic step ordering regardless of parallel branch completion order
    _order = {
        "classifier_agent": 0,
        "pricing_table_agent": 1,
        "legal_risk_agent": 2,
        "critic_verifier_agent": 3,
    }
    ordered_traces = sorted(
        final_state.get("traces", []),
        key=lambda t: _order.get(t["agent"], 99),
    )

    total_ms = round((time.perf_counter() - t_all) * 1000, 2)
    return MultiAgentReport(
        deal_id=deal_id,
        verdict=final_state["verdict"],
        faithfulness_score=final_state["faithfulness_score"],
        total_latency_ms=total_ms,
        steps=[AgentStepTrace(**t) for t in ordered_traces],
        context_cache=cache_mgr.get_stats(),
    )
