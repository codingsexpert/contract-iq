"""Real Stripe Sandbox sync using httpx REST API + Idempotency-Key headers.

- When `STRIPE_SECRET_KEY` (sk_test_...) is configured, creates a real Customer +
  InvoiceItem + Draft Invoice inside Stripe Sandbox.
- Otherwise returns an exact dry-run API execution preview with zero errors so
  local/portfolio reviewers see the full integration contract safely.
"""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

import httpx
from pydantic import BaseModel, Field

from app.config import get_settings


class StripeSyncResult(BaseModel):
    deal_id: str
    mode: str  # "LIVE_TEST_MODE" | "DRY_RUN_PREVIEW"
    idempotency_key: str
    customer_id: Optional[str] = None
    invoice_id: Optional[str] = None
    invoice_status: Optional[str] = None
    hosted_invoice_url: Optional[str] = None
    api_steps: list[dict[str, Any]] = Field(default_factory=list)
    message: str


def sync_deal_to_stripe(deal_id: str, stripe_payload: dict[str, Any]) -> StripeSyncResult:
    """Sync a verified billing config to Stripe Sandbox or return a dry-run preview."""
    settings = get_settings()
    customer_name = str(stripe_payload.get("customer_name") or deal_id)
    currency = str(stripe_payload.get("currency") or "usd").lower()
    days_until_due = int(stripe_payload.get("days_until_due") or 30)
    items = stripe_payload.get("items") or []

    # Hash full normalized payload so overridden prices/customer generate a fresh idempotency key
    canonical = json.dumps(
        {
            "deal_id": deal_id,
            "customer_name": customer_name,
            "currency": currency,
            "days_until_due": days_until_due,
            "items": items,
        },
        sort_keys=True,
        default=str,
        separators=(",", ":"),
    )
    idem_key = hashlib.sha256(f"contractiq:{canonical}".encode()).hexdigest()[:24]
    total_cents = int(
        sum(
            (
                (Decimal(str(it.get("unit_amount_cents") or 0)) * Decimal(str(it.get("quantity") or 1)))
                for it in items
            ),
            Decimal("0"),
        ).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )

    preview_steps = [
        {"method": "POST", "endpoint": "/v1/customers", "summary": f"Create customer '{customer_name}'"},
        {
            "method": "POST",
            "endpoint": "/v1/invoiceitems",
            "summary": f"Attach {len(items)} line item(s) totaling {currency.upper()} {total_cents / 100:,.2f}",
        },
        {
            "method": "POST",
            "endpoint": "/v1/invoices",
            "summary": f"Create draft invoice (send_invoice, Net {days_until_due})",
        },
    ]

    key = settings.stripe_secret_key.strip()
    if not key or not key.startswith("sk_test_"):
        return StripeSyncResult(
            deal_id=deal_id,
            mode="DRY_RUN_PREVIEW",
            idempotency_key=idem_key,
            api_steps=preview_steps,
            message=(
                "Dry-run preview (set STRIPE_SECRET_KEY=sk_test_... in backend/.env "
                "to create real Customer & Draft Invoice in Stripe Sandbox)."
            ),
        )

    headers = {
        "Authorization": f"Bearer {key}",
        "Idempotency-Key": idem_key,
    }
    try:
        with httpx.Client(base_url="https://api.stripe.com", timeout=10.0) as client:
            c_res = client.post(
                "/v1/customers",
                headers={**headers, "Idempotency-Key": f"{idem_key}-cust"},
                data={"name": customer_name, "metadata[deal_id]": deal_id},
            )
            c_res.raise_for_status()
            cust_id = c_res.json()["id"]

            for idx, it in enumerate(items):
                unit_cents = it.get("unit_amount_cents")
                if not unit_cents:
                    continue
                qty = max(1, int(round(float(it.get("quantity") or 1))))
                ii_res = client.post(
                    "/v1/invoiceitems",
                    headers={**headers, "Idempotency-Key": f"{idem_key}-item-{idx}"},
                    data={
                        "customer": cust_id,
                        "currency": currency,
                        "unit_amount": str(int(unit_cents)),
                        "quantity": str(qty),
                        "description": str(it.get("description") or "Contract Line Item")[:180],
                    },
                )
                ii_res.raise_for_status()

            inv_res = client.post(
                "/v1/invoices",
                headers={**headers, "Idempotency-Key": f"{idem_key}-inv"},
                data={
                    "customer": cust_id,
                    "collection_method": "send_invoice",
                    "days_until_due": str(days_until_due),
                    "auto_advance": "false",
                    "metadata[deal_id]": deal_id,
                },
            )
            inv_res.raise_for_status()
            inv = inv_res.json()
            return StripeSyncResult(
                deal_id=deal_id,
                mode="LIVE_TEST_MODE",
                idempotency_key=idem_key,
                customer_id=cust_id,
                invoice_id=inv.get("id"),
                invoice_status=inv.get("status"),
                hosted_invoice_url=inv.get("hosted_invoice_url"),
                api_steps=preview_steps,
                message="Created real Customer & Draft Invoice in Stripe Sandbox.",
            )
    except Exception as exc:
        return StripeSyncResult(
            deal_id=deal_id,
            mode="DRY_RUN_PREVIEW",
            idempotency_key=idem_key,
            api_steps=preview_steps,
            message=f"Stripe Sandbox call failed safely ({str(exc)[:140]}); preview returned.",
        )
