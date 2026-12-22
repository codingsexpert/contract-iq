"""Lightweight MCP JSON-RPC 2.0 endpoint hosted directly on FastAPI (/api/v1/mcp).

Exposes ContractIQ tools to any MCP-compatible HTTP client without adding heavy
dependencies to Cloud Run Buildpacks. Local stdio clients can use `backend/mcp_server.py`.
"""

from __future__ import annotations

import json
import time
from typing import Any, Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.mcp_tools import MCP_TOOL_REGISTRY, dispatch_mcp_tool

router = APIRouter(prefix="/api/v1/mcp", tags=["mcp"])


class JsonRpcRequest(BaseModel):
    jsonrpc: str = "2.0"
    id: Optional[Any] = None
    method: str
    params: Optional[dict[str, Any]] = None


@router.get("/tools")
async def list_mcp_tools() -> dict[str, Any]:
    """Convenience REST inspection endpoint listing all exposed ContractIQ MCP tools."""
    return {"server": "contractiq-mcp", "version": "1.0.0", "tools": MCP_TOOL_REGISTRY}


@router.post("")
async def mcp_jsonrpc(req: JsonRpcRequest) -> dict[str, Any]:
    """Handle MCP JSON-RPC 2.0 methods (`initialize`, `tools/list`, `tools/call`)."""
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
        name = str(params.get("name", ""))
        arguments = params.get("arguments") or {}
        try:
            t0 = time.perf_counter()
            output = dispatch_mcp_tool(name, arguments)
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(output, indent=2, default=str)}],
                    "isError": False,
                    "_meta": {"latency_ms": round((time.perf_counter() - t0) * 1000, 2)},
                },
            }
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req.id,
                "error": {"code": -32601, "message": str(exc)},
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
