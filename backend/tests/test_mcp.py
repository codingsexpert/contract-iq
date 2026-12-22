"""Tests for ContractIQ MCP tool registry and JSON-RPC 2.0 HTTP endpoint."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.main import app


def test_mcp_list_and_jsonrpc_lifecycle():
    client = TestClient(app)

    rest = client.get("/api/v1/mcp/tools")
    assert rest.status_code == 200
    names = {t["name"] for t in rest.json()["tools"]}
    assert {
        "list_deals",
        "get_billing_terms",
        "get_open_conflicts",
        "ask_contracts",
        "get_deal_risks_and_anomalies",
        "get_clause_diff",
        "run_multi_agent_audit",
    }.issubset(names)

    init = client.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init.status_code == 200
    assert init.json()["result"]["serverInfo"]["name"] == "contractiq-mcp"

    listed = client.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(listed.json()["result"]["tools"]) == 7

    call_deals = client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_deals", "arguments": {}}},
    )
    deals = json.loads(call_deals.json()["result"]["content"][0]["text"])
    assert len(deals) >= 4

    call_terms = client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "get_billing_terms", "arguments": {"deal_id": "globex_conflict"}},
        },
    )
    terms = json.loads(call_terms.json()["result"]["content"][0]["text"])
    assert terms["conflict_count"] >= 3
    assert "calibration_bands" in terms

    call_conflicts = client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "get_open_conflicts", "arguments": {"deal_id": "globex_conflict"}},
        },
    )
    conflicts = json.loads(call_conflicts.json()["result"]["content"][0]["text"])
    assert len(conflicts) >= 3

    unknown = client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "nope"}},
    )
    assert "error" in unknown.json()
