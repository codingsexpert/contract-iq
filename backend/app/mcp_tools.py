"""Core ContractIQ MCP tool implementations shared by stdio FastMCP and HTTP JSON-RPC."""

from __future__ import annotations

from typing import Any, Optional

from app.ai.anomaly import detect_deal_anomalies
from app.ai.calibration import calibrate_deal
from app.ai.semantic_diff import compute_semantic_diff
from app.api.deals import _DEAL_STORE, _SAMPLE_CATALOG, _build_grounded_sample_docs
from app.graph.multi_agent import run_multi_agent_review
from app.rag.chat import answer_contract_question
from app.validators.engine import validate_and_reconcile_deal


def _get_docs_and_validation(deal_id: str):
    entry = _DEAL_STORE.get(deal_id)
    if entry is not None:
        return entry["documents"], entry["validation"]
    if any(m.deal_id == deal_id for m in _SAMPLE_CATALOG):
        docs = _build_grounded_sample_docs(deal_id)
        return docs, validate_and_reconcile_deal(deal_id, docs)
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
    docs, val = _get_docs_and_validation(deal_id)
    baseline = []
    for meta in _SAMPLE_CATALOG:
        if meta.deal_id == deal_id:
            continue
        b_docs = _build_grounded_sample_docs(meta.deal_id)
        baseline.append((meta.deal_id, validate_and_reconcile_deal(meta.deal_id, b_docs), b_docs))
    anomalies = detect_deal_anomalies(deal_id, val, docs, baseline)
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
    raise KeyError(f"Unknown MCP tool: {name}")
