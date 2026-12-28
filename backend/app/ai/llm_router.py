"""Multi-provider LLM Router (Gemini primary + optional AWS Bedrock fallback) & Dual-Pass Consensus."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from app.ai.genai_client import get_genai_client
from app.config import get_settings

logger = logging.getLogger(__name__)

ProviderName = Literal["gemini", "bedrock", "fallback"]


class ProviderHealth(BaseModel):
    provider: ProviderName
    configured: bool
    role: str
    note: str


class ConsensusFieldCheck(BaseModel):
    field_name: str
    primary_value: Any
    secondary_value: Any
    agreed: bool
    note: str


class ConsensusReport(BaseModel):
    deal_id: str
    consensus_passed: bool
    fields_checked: int
    disagreements: int
    checks: list[ConsensusFieldCheck] = Field(default_factory=list)


def get_router_status() -> list[ProviderHealth]:
    """Inspect configured LLM providers (Gemini live + AWS Bedrock ready for AWS migration)."""
    s = get_settings()
    has_bedrock = bool(s.aws_region)
    try:
        import boto3  # noqa: F401
        boto_ok = True
    except ImportError:
        boto_ok = False
    return [
        ProviderHealth(
            provider="gemini",
            configured=bool(s.gemini_api_key),
            role="primary",
            note="Chain: gemini-3.1-flash-lite -> gemini-3-flash-preview -> gemini-3.5-flash-lite -> gemini-flash-lite-latest",
        ),
        ProviderHealth(
            provider="bedrock",
            configured=has_bedrock and boto_ok,
            role="aws_failover",
            note=(
                f"Ready in {s.aws_region}"
                if (has_bedrock and boto_ok)
                else "Hook wired; activates automatically once boto3 + AWS_REGION are configured on AWS."
            ),
        ),
        ProviderHealth(
            provider="fallback",
            configured=True,
            role="deterministic_safe_mode",
            note="Extractive grounded summary + pure-Python validator always available offline.",
        ),
    ]


def generate_text_with_failover(prompt: str, max_tokens: int = 512) -> tuple[str, str]:
    """Route generation across Gemini chain -> optional AWS Bedrock -> raise cleanly."""
    s = get_settings()
    if s.gemini_api_key:
        from google.genai import types

        client = get_genai_client(api_key=s.gemini_api_key, timeout_ms=15000)
        for model in (
            "gemini-3.1-flash-lite",
            "gemini-3-flash-preview",
            "gemini-3.5-flash-lite",
            "gemini-flash-lite-latest",
        ):
            try:
                resp = client.models.generate_content(
                    model=model,
                    contents=[prompt],
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        max_output_tokens=max_tokens,
                    ),
                )
                txt = (resp.text or "").strip()
                if txt:
                    return txt, f"gemini:{model}"
            except Exception as exc:
                logger.debug("Router Gemini %s failed: %s", model, str(exc)[:100])
                continue

    if s.aws_region:
        try:
            import json
            import boto3

            bedrock = boto3.client("bedrock-runtime", region_name=s.aws_region)
            body = json.dumps(
                {
                    "anthropic_version": "bedrock-2023-05-31",
                    "max_tokens": max_tokens,
                    "temperature": 0.0,
                    "messages": [{"role": "user", "content": prompt}],
                }
            )
            resp = bedrock.invoke_model(
                modelId="anthropic.claude-3-5-sonnet-20241022-v2:0",
                body=body,
            )
            parsed = json.loads(resp["body"].read().decode("utf-8"))
            text = parsed["content"][0]["text"].strip()
            if text:
                return text, "bedrock:claude-3.5-sonnet"
        except Exception as exc:
            logger.debug("Router Bedrock fallback unavailable: %s", str(exc)[:100])

    raise RuntimeError("No configured LLM provider succeeded.")


def check_dual_pass_consensus(
    deal_id: str,
    primary_terms: dict[str, Any],
    secondary_terms: dict[str, Any],
    critical_fields: tuple[str, ...] = (
        "total_contract_value",
        "annual_recurring_revenue",
        "payment_terms_days",
        "renewal_notice_days",
        "currency",
    ),
) -> ConsensusReport:
    """Compare two independent extraction passes on critical commercial fields."""
    checks: list[ConsensusFieldCheck] = []
    disagreements = 0
    for field in critical_fields:
        if field not in primary_terms and field not in secondary_terms:
            continue
        p_val = primary_terms.get(field)
        s_val = secondary_terms.get(field)
        if p_val is None or s_val is None:
            agreed = p_val == s_val
        elif field in ("total_contract_value", "annual_recurring_revenue", "payment_terms_days", "renewal_notice_days"):
            try:
                agreed = abs(Decimal(str(p_val)) - Decimal(str(s_val))) <= Decimal("0.01")
            except Exception:
                agreed = str(p_val) == str(s_val)
        else:
            agreed = str(p_val).strip().lower() == str(s_val).strip().lower()
        if not agreed:
            disagreements += 1
        checks.append(
            ConsensusFieldCheck(
                field_name=field,
                primary_value=p_val,
                secondary_value=s_val,
                agreed=agreed,
                note="Consensus match" if agreed else "Disagreement flagged for HITL review",
            )
        )
    return ConsensusReport(
        deal_id=deal_id,
        consensus_passed=(disagreements == 0),
        fields_checked=len(checks),
        disagreements=disagreements,
        checks=checks,
    )
