"""Lightweight Supabase REST persistence helper for ContractIQ.

Uses `httpx` (already installed) so Cloud Run Buildpacks stay small and fast.
All calls are best-effort and fail gracefully when tables aren't migrated yet
or during offline unit tests.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)


def _supabase_headers() -> Optional[tuple[str, dict[str, str]]]:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        return None
    base_url = settings.supabase_url.rstrip("/")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
        "Content-Type": "application/json",
        "Prefer": "return=minimal",
    }
    return base_url, headers


def persist_audit_log(
    deal_id: str,
    action: str,
    actor: str,
    field_name: Optional[str] = None,
    old_value: Any = None,
    new_value: Any = None,
    note: Optional[str] = None,
) -> bool:
    """Persist an immutable HITL audit entry to Supabase `audit_logs` if configured."""
    cfg = _supabase_headers()
    if cfg is None:
        return False
    base_url, headers = cfg
    payload = {
        "deal_id": deal_id,
        "action": action,
        "actor": actor,
        "field_name": field_name,
        "old_value": old_value,
        "new_value": new_value,
        "note": note,
    }
    try:
        resp = httpx.post(
            f"{base_url}/rest/v1/audit_logs",
            headers=headers,
            json=payload,
            timeout=5.0,
        )
        return resp.status_code in (200, 201, 204)
    except Exception as exc:
        logger.debug("Supabase audit persistence skipped: %s", exc)
        return False


def persist_billing_config(config_dump: dict[str, Any]) -> bool:
    """Upsert an approved billing configuration into Supabase `billing_configs`."""
    cfg = _supabase_headers()
    if cfg is None:
        return False
    base_url, headers = cfg
    headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
    payload = {
        "deal_id": config_dump["deal_id"],
        "customer_name": config_dump["customer_name"],
        "currency": config_dump["currency"],
        "billing_cycle": config_dump["billing_cycle"],
        "payment_terms_days": config_dump["payment_terms_days"],
        "total_contract_value": config_dump.get("total_contract_value"),
        "annual_recurring_revenue": config_dump.get("annual_recurring_revenue"),
        "schedule_json": config_dump.get("schedule", []),
        "stripe_payload_json": config_dump.get("stripe_payload", {}),
        "approved_by": config_dump.get("approved_by", "human-reviewer"),
    }
    try:
        resp = httpx.post(
            f"{base_url}/rest/v1/billing_configs",
            headers=headers,
            json=payload,
            timeout=5.0,
        )
        return resp.status_code in (200, 201, 204)
    except Exception as exc:
        logger.debug("Supabase billing config persistence skipped: %s", exc)
        return False
