"""ContractIQ stdio MCP Server (FastMCP) for Claude Desktop, Cursor, and Gemini CLI.

Install optional MCP dependency:
    pip install -r backend/requirements-mcp.txt

Run locally (from repo root):
    PYTHONPATH=backend backend/.venv/bin/python backend/mcp_server.py
"""

from __future__ import annotations

from typing import Any, Optional

from app.mcp_tools import (
    ask_contracts as _ask_contracts,
    get_billing_terms as _get_billing_terms,
    get_clause_diff as _get_clause_diff,
    get_deal_risks_and_anomalies as _get_deal_risks_and_anomalies,
    get_open_conflicts as _get_open_conflicts,
    list_deals as _list_deals,
    run_multi_agent_audit as _run_multi_agent_audit,
)


def create_server():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError(
            "Install optional MCP SDK first: pip install -r backend/requirements-mcp.txt"
        ) from exc

    mcp = FastMCP("ContractIQ")

    @mcp.tool()
    def list_deals() -> list[dict[str, Any]]:
        """List all pre-loaded and recently analyzed B2B contract deals."""
        return _list_deals()

    @mcp.tool()
    def get_billing_terms(deal_id: str) -> dict[str, Any]:
        """Get reconciled commercial billing terms, validation issues, and calibration bands."""
        return _get_billing_terms(deal_id)

    @mcp.tool()
    def get_open_conflicts(deal_id: Optional[str] = None) -> list[dict[str, Any]]:
        """List cross-document conflicts (MSA vs Order Form vs Amendment)."""
        return _get_open_conflicts(deal_id)

    @mcp.tool()
    def ask_contracts(question: str, deal_id: Optional[str] = None, top_k: int = 5) -> dict[str, Any]:
        """Query signed contracts via Hybrid RAG (BM25 + Gemini Vector + RRF)."""
        return _ask_contracts(question=question, deal_id=deal_id, top_k=top_k)

    @mcp.tool()
    def get_deal_risks_and_anomalies(deal_id: str) -> dict[str, Any]:
        """Detect statistical billing outliers (MAD) and legal risk traps."""
        return _get_deal_risks_and_anomalies(deal_id)

    @mcp.tool()
    def get_clause_diff(deal_id: str) -> dict[str, Any]:
        """Semantically compare MSA, Order Form, and Amendment clauses."""
        return _get_clause_diff(deal_id)

    @mcp.tool()
    def run_multi_agent_audit(deal_id: str) -> dict[str, Any]:
        """Run the 4-agent LangGraph audit pipeline."""
        return _run_multi_agent_audit(deal_id)

    return mcp


if __name__ == "__main__":
    create_server().run()
