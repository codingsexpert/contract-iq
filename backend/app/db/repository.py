"""Lightweight Supabase REST persistence helper for ContractIQ.

Uses `httpx` (already installed) so Cloud Run Buildpacks stay small and fast.
All calls are best-effort and fail gracefully when tables aren't migrated yet
or during offline unit tests.
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)
_BG_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="supabase-sync")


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
        if resp.status_code not in (200, 201, 204):
            logger.warning(
                "Supabase audit_logs write failed (HTTP %s): %s",
                resp.status_code,
                resp.text[:200],
            )
            return False
        return True
    except Exception as exc:
        logger.warning("Supabase audit_logs write error: %s", exc)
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
            params={"on_conflict": "deal_id"},
            headers=headers,
            json=payload,
            timeout=5.0,
        )
        if resp.status_code not in (200, 201, 204):
            logger.warning(
                "Supabase billing_configs upsert failed (HTTP %s): %s",
                resp.status_code,
                resp.text[:200],
            )
            return False
        return True
    except Exception as exc:
        logger.warning("Supabase billing_configs upsert error: %s", exc)
        return False


def persist_audit_log_async(**kwargs: Any) -> None:
    """Fire-and-forget audit persistence so HTTP responses never stall on remote DB latency."""
    _BG_POOL.submit(persist_audit_log, **kwargs)


def persist_billing_config_async(config_dump: dict[str, Any]) -> None:
    """Fire-and-forget billing config upsert off the request hot path."""
    _BG_POOL.submit(persist_billing_config, config_dump)


def persist_deal_snapshot(
    deal_id: str,
    documents: list[Any],
    risk_score: float,
    status: str = "NEEDS_REVIEW",
) -> bool:
    """Persist uploaded/analyzed contract metadata & extracted terms to Supabase."""
    cfg = _supabase_headers()
    if cfg is None or not documents:
        return False
    base_url, headers = cfg
    insert_headers = {**headers, "Prefer": "return=representation"}
    ok_any = False

    _term_fields = (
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

    for doc in documents:
        try:
            contract_payload = {
                "deal_id": deal_id,
                "filename": doc.source_doc_id,
                "doc_type": doc.doc_type.value,
                "precedence_rank": doc.doc_type.precedence_rank,
                "status": status,
                "risk_score": round(float(risk_score), 2),
                "page_count": int(doc.page_count or 1),
            }
            resp = httpx.post(
                f"{base_url}/rest/v1/contracts",
                headers=insert_headers,
                json=contract_payload,
                timeout=5.0,
            )
            if resp.status_code not in (200, 201):
                logger.warning(
                    "Supabase contracts insert failed (HTTP %s): %s",
                    resp.status_code,
                    resp.text[:160],
                )
                continue
            rows = resp.json()
            if not rows or not rows[0].get("id"):
                continue
            contract_id = rows[0]["id"]
            ok_any = True

            term_rows = []
            for fname in _term_fields:
                fld = getattr(doc, fname, None)
                if fld is None or fld.effective_value is None:
                    continue
                val = fld.effective_value
                serialized = val.value if hasattr(val, "value") else (
                    val.isoformat() if hasattr(val, "isoformat") else (
                        float(val) if type(val).__name__ == "Decimal" else val
                    )
                )
                ev = fld.evidence
                term_rows.append(
                    {
                        "contract_id": contract_id,
                        "deal_id": deal_id,
                        "field_name": fname,
                        "value_json": serialized,
                        "evidence_quote": ev.verbatim_quote[:400] if ev else None,
                        "page_number": ev.page_number if ev else None,
                        "bbox_norm": ev.bbox_norm.model_dump() if (ev and ev.bbox_norm) else None,
                        "confidence": round(float(ev.confidence), 3) if ev else None,
                        "status": fld.status.value,
                        "conflict_note": fld.conflict_note,
                    }
                )
            if term_rows:
                tr = httpx.post(
                    f"{base_url}/rest/v1/extracted_terms",
                    headers=headers,
                    json=term_rows,
                    timeout=6.0,
                )
                if tr.status_code not in (200, 201, 204):
                    logger.warning(
                        "Supabase extracted_terms insert failed (HTTP %s): %s",
                        tr.status_code,
                        tr.text[:160],
                    )
        except Exception as exc:
            logger.warning("Supabase deal snapshot error for %s: %s", deal_id, exc)
    return ok_any


def persist_deal_snapshot_async(
    deal_id: str,
    documents: list[Any],
    risk_score: float,
    status: str = "NEEDS_REVIEW",
) -> None:
    """Persist contract & term records asynchronously off the request hot path."""
    _BG_POOL.submit(persist_deal_snapshot, deal_id, documents, risk_score, status)


def fetch_audit_logs(deal_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Read durable HITL audit trail from Supabase after cold restarts."""
    cfg = _supabase_headers()
    if cfg is None:
        return []
    base_url, headers = cfg
    try:
        resp = httpx.get(
            f"{base_url}/rest/v1/audit_logs",
            headers=headers,
            params={
                "select": "deal_id,action,actor,field_name,old_value,new_value,note,created_at",
                "deal_id": f"eq.{deal_id}",
                "order": "created_at.asc",
                "limit": str(limit),
            },
            timeout=4.0,
        )
        if resp.status_code == 200:
            rows = resp.json()
            if isinstance(rows, list):
                return rows
    except Exception as exc:
        logger.debug("Supabase audit_logs read skipped: %s", exc)
    return []
