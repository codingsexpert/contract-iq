"""Lightweight MCP JSON-RPC 2.0 endpoint hosted directly on FastAPI (/api/v1/mcp).

Exposes ContractIQ tools to any MCP-compatible HTTP client without adding heavy
dependencies to Cloud Run Buildpacks. Local stdio clients can use `backend/mcp_server.py`.
"""

from __future__ import annotations

import json
import time
from typing import Any, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.config import get_settings
from app.guardrails import enforce_rate_limit, redact_secrets
from app.mcp_tools import MCP_TOOL_REGISTRY, dispatch_mcp_tool

router = APIRouter(prefix="/api/v1/mcp", tags=["mcp"])


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Optional[Any] = None
    method: str
    params: Optional[dict[str, Any]] = None


@router.get("/tools")
def list_mcp_tools() -> dict[str, Any]:
    """Convenience REST inspection endpoint listing all exposed ContractIQ MCP tools."""
    return {"server": "contractiq-mcp", "version": "1.0.0", "tools": MCP_TOOL_REGISTRY}


@router.post("")
def mcp_jsonrpc(request: Request, req: JsonRpcRequest) -> dict[str, Any]:
    """Handle MCP JSON-RPC 2.0 methods (`initialize`, `tools/list`, `tools/call`)."""
    settings = get_settings()
    enforce_rate_limit(request, "mcp", max_requests=settings.mcp_rate_limit_per_min)
    if req.method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req.id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "contractiq-mcp", "version": "1.0.0"},
            },
        }
    if req.method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req.id,
            "result": {"tools": MCP_TOOL_REGISTRY},
        }
    if req.method == "tools/call":
        params = req.params or {}
        name = str(params.get("name", ""))[:64]
        arguments = params.get("arguments") or {}
        if not isinstance(arguments, dict) or len(arguments) > 20:
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "error": {"code": -32602, "message": "arguments must be an object with at most 20 keys."},
            }
        if len(json.dumps(arguments, default=str)) > 16384:
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "error": {"code": -32602, "message": "arguments payload exceeds 16 KB limit."},
            }
        if name == "ask_contracts":
            enforce_rate_limit(request, "rag_ask", max_requests=settings.rag_rate_limit_per_min)
        try:
            t0 = time.perf_counter()
            output = dispatch_mcp_tool(name, arguments)
            safe_text = redact_secrets(json.dumps(output, indent=2, default=str))
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "result": {
                    "content": [{"type": "text", "text": safe_text}],
                    "isError": False,
                    "_meta": {"latency_ms": round((time.perf_counter() - t0) * 1000, 2)},
                },
            }
        except KeyError as exc:
            msg = str(exc)
            # Tool exists but required argument is missing -> JSON-RPC -32602 (Invalid params)
            code = -32601 if "Unknown MCP tool" in msg else -32602
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "error": {"code": code, "message": msg},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }
    return {
        "jsonrpc": "2.0",
        "id": req.id,
        "error": {"code": -32601, "message": f"Method not found: {req.method}"},
    }
