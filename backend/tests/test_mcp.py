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
        "simulate_prorata",
        "simulate_ramp",
        "simulate_usage",
        "get_document_lineage",
        "get_renewal_radar",
        "verify_audit_chain",
    }.issubset(names)

    init = client.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init.status_code == 200
    assert init.json()["result"]["serverInfo"]["name"] == "contractiq-mcp"

    listed = client.post("/api/v1/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert len(listed.json()["result"]["tools"]) == 13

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

    prorata_call = client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {"name": "simulate_prorata", "arguments": {"deal_id": "globex_conflict"}},
        },
    )
    prorata = json.loads(prorata_call.json()["result"]["content"][0]["text"])
    assert prorata["total_term_days"] == 365

    ramp_call = client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {"name": "simulate_ramp", "arguments": {"base_annual_amount": 50000, "years": 3}},
        },
    )
    ramp = json.loads(ramp_call.json()["result"]["content"][0]["text"])
    assert len(ramp["years"]) == 3

    usage_call = client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 9,
            "method": "tools/call",
            "params": {"name": "simulate_usage", "arguments": {"units_consumed": 250000, "model": "GRADUATED"}},
        },
    )
    usage = json.loads(usage_call.json()["result"]["content"][0]["text"])
    assert usage["total_invoice"] > 0

    radar_call = client.post(
        "/api/v1/mcp",
        json={"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "get_renewal_radar", "arguments": {}}},
    )
    radar = json.loads(radar_call.json()["result"]["content"][0]["text"])
    assert radar["total_deals_scanned"] >= 4

    lineage_call = client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "get_document_lineage", "arguments": {"deal_id": "globex_conflict"}},
        },
    )
    lineage = json.loads(lineage_call.json()["result"]["content"][0]["text"])
    assert len(lineage["nodes"]) == 3

    audit_call = client.post(
        "/api/v1/mcp",
        json={
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "verify_audit_chain", "arguments": {"deal_id": "globex_conflict"}},
        },
    )
    audit = json.loads(audit_call.json()["result"]["content"][0]["text"])
    assert audit["valid"] is True
