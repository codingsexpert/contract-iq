"""Core ContractIQ MCP tool implementations shared by stdio FastMCP and HTTP JSON-RPC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Optional

from app.ai.anomaly import detect_deal_anomalies
from app.ai.calibration import calibrate_deal
from app.ai.semantic_diff import compute_semantic_diff
from app.api.deals import _AUDIT_STORE, _DEAL_STORE, _SAMPLE_CATALOG, _build_grounded_sample_docs
from app.finance.lineage import build_deal_lineage
from app.finance.prorata import (
    RampRequest,
    UsageSimulationRequest,
    UsageTierBracket,
    compute_multi_year_ramp,
    default_prorata_for_validation,
    simulate_usage_invoice,
)
from app.finance.renewal_radar import build_renewal_radar
from app.graph.multi_agent import run_multi_agent_review
from app.rag.chat import answer_contract_question
from app.security.audit_ledger import verify_audit_chain as verify_chain_integrity
from app.storage.local_store import get_local_store
from app.validators.engine import validate_and_reconcile_deal


def _get_docs_and_validation(deal_id: str):
    from app.api.ai import _cached_sample_validated

    entry = _DEAL_STORE.get(deal_id)
    if entry is not None:
        return entry["documents"], entry["validation"]
    if any(m.deal_id == deal_id for m in _SAMPLE_CATALOG):
        return _cached_sample_validated(deal_id)
    raise ValueError(f"Unknown deal_id '{deal_id}'. Call list_deals first.")


def list_deals() -> list[dict[str, Any]]:
    """List all pre-loaded and recently analyzed B2B contract deals."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for meta in _SAMPLE_CATALOG:
        out.append(
            {
                "deal_id": meta.deal_id,
                "title": meta.title,
                "customer": meta.customer,
                "tag": meta.tag,
                "documents": meta.documents,
                "summary": meta.summary,
            }
        )
        seen.add(meta.deal_id)
    for deal_id, entry in _DEAL_STORE.items():
        if deal_id not in seen:
            out.append(
                {
                    "deal_id": deal_id,
                    "title": deal_id,
                    "customer": entry["validation"].resolved_terms.get("customer_name"),
                    "tag": entry["status"],
                    "documents": [d.source_doc_id for d in entry["documents"]],
                    "summary": f"Risk score {entry['validation'].risk_score}",
                }
            )
    return out


def get_billing_terms(deal_id: str) -> dict[str, Any]:
    """Return reconciled commercial billing terms, validation issues, and risk score for a deal."""
    docs, val = _get_docs_and_validation(deal_id)
    cal = calibrate_deal(deal_id, docs)
    return {
        "deal_id": deal_id,
        "resolved_terms": val.resolved_terms,
        "risk_score": val.risk_score,
        "requires_human_review": val.requires_human_review,
        "conflict_count": len(val.conflicts),
        "issue_count": len(val.issues),
        "issues": [i.model_dump(mode="json") for i in val.issues],
        "calibration_bands": {
            "auto_pass": cal.auto_pass_count,
            "spot_check": cal.spot_check_count,
            "needs_review": cal.needs_review_count,
            "brier_score": cal.brier_score,
            "ece": cal.ece,
        },
    }


def get_open_conflicts(deal_id: Optional[str] = None) -> list[dict[str, Any]]:
    """List cross-document conflicts across one deal or all deals."""
    target_ids = (
        [deal_id]
        if deal_id
        else [m.deal_id for m in _SAMPLE_CATALOG]
        + [k for k in _DEAL_STORE if all(m.deal_id != k for m in _SAMPLE_CATALOG)]
    )
    results: list[dict[str, Any]] = []
    for tid in target_ids:
        _, val = _get_docs_and_validation(tid)
        for c in val.conflicts:
            results.append({"deal_id": tid, **c.model_dump(mode="json")})
    return results


def ask_contracts(question: str, deal_id: Optional[str] = None, top_k: int = 5) -> dict[str, Any]:
    """Ask a natural-language question across signed contracts via Hybrid RAG (BM25+Vector+RRF)."""
    resp = answer_contract_question(question=question, deal_id=deal_id, top_k=top_k)
    return {
        "question": resp.question,
        "answer": resp.answer,
        "model_used": resp.model_used,
        "retrieval_mode": resp.retrieval_mode,
        "citations": [
            {
                "index": h.citation_index,
                "deal_id": h.chunk.deal_id,
                "doc": h.chunk.source_doc_id,
                "page": h.chunk.page_number,
                "score": h.final_score,
                "excerpt": h.chunk.content[:260],
            }
            for h in resp.citations
        ],
    }


def get_deal_risks_and_anomalies(deal_id: str) -> dict[str, Any]:
    """Run statistical anomaly detection (MAD) + legal billing-trap risk scan on a deal."""
    from app.api.ai import _build_baseline_deals

    docs, val = _get_docs_and_validation(deal_id)
    anomalies = detect_deal_anomalies(deal_id, val, docs, _build_baseline_deals(deal_id))
    diff = compute_semantic_diff(deal_id, docs, use_live_embeddings=False)
    return {
        "deal_id": deal_id,
        "anomalies": anomalies.model_dump(mode="json"),
        "risk_traps": [t.model_dump(mode="json") for t in diff.risk_traps],
    }


def get_clause_diff(deal_id: str) -> dict[str, Any]:
    """Compare MSA, Order Form, and Amendment clauses semantically for a deal."""
    docs, _ = _get_docs_and_validation(deal_id)
    return compute_semantic_diff(deal_id, docs, use_live_embeddings=False).model_dump(mode="json")


def run_multi_agent_audit(deal_id: str) -> dict[str, Any]:
    """Execute the 4-agent LangGraph audit (Classifier, Pricing, Legal Risk, Critic)."""
    docs, val = _get_docs_and_validation(deal_id)
    return run_multi_agent_review(deal_id, docs, validation=val).model_dump(mode="json")


def simulate_prorata(
    deal_id: str,
    amendment_effective_date: Optional[str] = None,
    old_annual_amount: Optional[float] = None,
    new_annual_amount: Optional[float] = None,
) -> dict[str, Any]:
    """Calculate exact Decimal day-count pro-rata mid-term amendment billing for a deal."""
    _, val = _get_docs_and_validation(deal_id)
    eff_dt = date.fromisoformat(amendment_effective_date) if amendment_effective_date else None
    old_amt = Decimal(str(old_annual_amount)) if old_annual_amount is not None else None
    new_amt = Decimal(str(new_annual_amount)) if new_annual_amount is not None else None
    return default_prorata_for_validation(
        val,
        amendment_effective_date=eff_dt,
        old_annual_amount=old_amt,
        new_annual_amount=new_amt,
    ).model_dump(mode="json")


def simulate_ramp(
    base_annual_amount: float = 50000.0,
    years: int = 3,
    annual_uplift_percent: float = 5.0,
    billing_cycle: str = "ANNUAL",
    currency: str = "USD",
) -> dict[str, Any]:
    """Generate a multi-year SaaS ramp schedule with compounding annual uplift."""
    cycle = billing_cycle.upper() if billing_cycle.upper() in {"ANNUAL", "QUARTERLY", "MONTHLY"} else "ANNUAL"
    req = RampRequest(
        base_annual_amount=Decimal(str(base_annual_amount)),
        years=max(1, min(10, int(years))),
        annual_uplift_percent=Decimal(str(annual_uplift_percent)),
        billing_cycle=cycle,  # type: ignore[arg-type]
        currency=currency.upper(),
    )
    return compute_multi_year_ramp(req).model_dump(mode="json")


def simulate_usage(
    units_consumed: int = 250000,
    model: str = "GRADUATED",
    minimum_commitment: float = 0.0,
    currency: str = "USD",
    tiers: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Simulate graduated or volume tiered usage billing with minimum commitment true-up."""
    mode = "VOLUME" if str(model).upper() == "VOLUME" else "GRADUATED"
    parsed_tiers = [
        UsageTierBracket(
            min_units=int(t.get("min_units", 0)),
            max_units=int(t["max_units"]) if t.get("max_units") is not None else None,
            unit_price=Decimal(str(t.get("unit_price", "0.01"))),
        )
        for t in (tiers or [])
    ]
    req = UsageSimulationRequest(
        units_consumed=max(0, int(units_consumed)),
        model=mode,  # type: ignore[arg-type]
        minimum_commitment=Decimal(str(minimum_commitment)),
        tiers=parsed_tiers,
        currency=currency.upper(),
    )
    return simulate_usage_invoice(req).model_dump(mode="json")


def get_document_lineage(deal_id: str) -> dict[str, Any]:
    """Return document precedence hierarchy and cross-reference lineage graph for a deal."""
    docs, _ = _get_docs_and_validation(deal_id)
    return build_deal_lineage(deal_id=deal_id, documents=docs).model_dump(mode="json")


def get_renewal_radar(as_of_date: Optional[str] = None) -> dict[str, Any]:
    """Scan all portfolio deals for approaching 30/60/90-day auto-renewal notice deadlines."""
    portfolio = []
    seen: set[str] = set()
    for meta in _SAMPLE_CATALOG:
        _, val = _get_docs_and_validation(meta.deal_id)
        portfolio.append((meta.deal_id, val))
        seen.add(meta.deal_id)
    for other_id, entry in _DEAL_STORE.items():
        if other_id not in seen:
            portfolio.append((other_id, entry["validation"]))
    ref_date = date.fromisoformat(as_of_date) if as_of_date else None
    return build_renewal_radar(portfolio, as_of=ref_date).model_dump(mode="json")


def verify_audit_chain(deal_id: str) -> dict[str, Any]:
    """Cryptographically verify the SHA-256 hash-chained audit ledger for a deal."""
    entries = _AUDIT_STORE.get(deal_id) or get_local_store().load_audit_entries(deal_id)
    return verify_chain_integrity(deal_id, entries).model_dump(mode="json")


MCP_TOOL_REGISTRY: list[dict[str, Any]] = [
    {
        "name": "list_deals",
        "description": "List all pre-loaded and recently analyzed B2B contract deals.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_billing_terms",
        "description": "Get reconciled commercial billing truth, validation issues, and calibrated confidence bands for a deal.",
        "inputSchema": {
            "type": "object",
            "properties": {"deal_id": {"type": "string", "description": "Deal ID from list_deals"}},
            "required": ["deal_id"],
        },
    },
    {
        "name": "get_open_conflicts",
        "description": "List cross-document conflicts (MSA vs Order Form vs Amendment) for one or all deals.",
        "inputSchema": {
            "type": "object",
            "properties": {"deal_id": {"type": "string", "description": "Optional deal ID filter"}},
        },
    },
    {
        "name": "ask_contracts",
        "description": "Ask natural-language questions across all contracts using Hybrid RAG (BM25 + Vector + RRF).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "question": {"type": "string"},
                "deal_id": {"type": "string"},
                "top_k": {"type": "integer", "default": 5},
            },
            "required": ["question"],
        },
    },
    {
        "name": "get_deal_risks_and_anomalies",
        "description": "Run MAD statistical outlier detection and legal billing-trap scanning on a deal.",
        "inputSchema": {
            "type": "object",
            "properties": {"deal_id": {"type": "string"}},
            "required": ["deal_id"],
        },
    },
    {
        "name": "get_clause_diff",
        "description": "Compare MSA, Order Form, and Amendment clauses semantically to surface billing drift.",
        "inputSchema": {
            "type": "object",
            "properties": {"deal_id": {"type": "string"}},
            "required": ["deal_id"],
        },
    },
    {
        "name": "run_multi_agent_audit",
        "description": "Run the 4-agent LangGraph audit (Classifier -> Pricing -> Legal Risk -> Critic).",
        "inputSchema": {
            "type": "object",
            "properties": {"deal_id": {"type": "string"}},
            "required": ["deal_id"],
        },
    },
    {
        "name": "simulate_prorata",
        "description": "Compute exact Decimal day-count pro-rata mid-term amendment billing for a deal.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "deal_id": {"type": "string", "description": "Deal ID from list_deals"},
                "amendment_effective_date": {"type": "string", "description": "Optional YYYY-MM-DD effective date"},
                "old_annual_amount": {"type": "number", "description": "Optional previous annual amount"},
                "new_annual_amount": {"type": "number", "description": "Optional amended annual amount"},
            },
            "required": ["deal_id"],
        },
    },
    {
        "name": "simulate_ramp",
        "description": "Generate a multi-year SaaS ramp schedule with compounding annual uplift percentage.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "base_annual_amount": {"type": "number", "default": 50000},
                "years": {"type": "integer", "default": 3},
                "annual_uplift_percent": {"type": "number", "default": 5.0},
                "billing_cycle": {"type": "string", "enum": ["ANNUAL", "QUARTERLY", "MONTHLY"], "default": "ANNUAL"},
                "currency": {"type": "string", "default": "USD"},
            },
        },
    },
    {
        "name": "simulate_usage",
        "description": "Simulate graduated or volume tiered usage billing with minimum commitment true-up.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "units_consumed": {"type": "integer", "default": 250000},
                "model": {"type": "string", "enum": ["GRADUATED", "VOLUME"], "default": "GRADUATED"},
                "minimum_commitment": {"type": "number", "default": 0},
                "currency": {"type": "string", "default": "USD"},
            },
        },
    },
    {
        "name": "get_document_lineage",
        "description": "Return document precedence hierarchy and cross-reference lineage edges for a deal.",
        "inputSchema": {
            "type": "object",
            "properties": {"deal_id": {"type": "string"}},
            "required": ["deal_id"],
        },
    },
    {
        "name": "get_renewal_radar",
        "description": "Scan all portfolio deals for approaching 30/60/90-day auto-renewal notice deadlines.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "as_of_date": {"type": "string", "description": "Optional YYYY-MM-DD reference date"},
            },
        },
    },
    {
        "name": "verify_audit_chain",
        "description": "Cryptographically verify the SHA-256 hash-chained audit ledger integrity for a deal.",
        "inputSchema": {
            "type": "object",
            "properties": {"deal_id": {"type": "string"}},
            "required": ["deal_id"],
        },
    },
]


def dispatch_mcp_tool(name: str, arguments: Optional[dict[str, Any]] = None) -> Any:
    args = arguments or {}
    if name == "list_deals":
        return list_deals()
    if name == "get_billing_terms":
        return get_billing_terms(str(args["deal_id"]))
    if name == "get_open_conflicts":
        return get_open_conflicts(args.get("deal_id"))
    if name == "ask_contracts":
        return ask_contracts(
            question=str(args["question"]),
            deal_id=args.get("deal_id"),
            top_k=int(args.get("top_k", 5)),
        )
    if name == "get_deal_risks_and_anomalies":
        return get_deal_risks_and_anomalies(str(args["deal_id"]))
    if name == "get_clause_diff":
        return get_clause_diff(str(args["deal_id"]))
    if name == "run_multi_agent_audit":
        return run_multi_agent_audit(str(args["deal_id"]))
    if name == "simulate_prorata":
        return simulate_prorata(
            deal_id=str(args["deal_id"]),
            amendment_effective_date=args.get("amendment_effective_date"),
            old_annual_amount=args.get("old_annual_amount"),
            new_annual_amount=args.get("new_annual_amount"),
        )
    if name == "simulate_ramp":
        return simulate_ramp(
            base_annual_amount=float(args.get("base_annual_amount", 50000)),
            years=int(args.get("years", 3)),
            annual_uplift_percent=float(args.get("annual_uplift_percent", 5.0)),
            billing_cycle=str(args.get("billing_cycle", "ANNUAL")),
            currency=str(args.get("currency", "USD")),
        )
    if name == "simulate_usage":
        return simulate_usage(
            units_consumed=int(args.get("units_consumed", 250000)),
            model=str(args.get("model", "GRADUATED")),
            minimum_commitment=float(args.get("minimum_commitment", 0)),
            currency=str(args.get("currency", "USD")),
            tiers=args.get("tiers"),
        )
    if name == "get_document_lineage":
        return get_document_lineage(str(args["deal_id"]))
    if name == "get_renewal_radar":
        return get_renewal_radar(as_of_date=args.get("as_of_date"))
    if name == "verify_audit_chain":
        return verify_audit_chain(str(args["deal_id"]))
    raise KeyError(f"Unknown MCP tool: {name}")
