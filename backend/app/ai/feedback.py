"""Active Learning / Human Feedback Flywheel for ContractIQ.

Captures human overrides from HITL review and turns them into dynamic few-shot
correction examples injected into future Gemini extraction prompts.
Optionally persists to Supabase `extraction_feedback` when migrated.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Optional

import httpx
from pydantic import BaseModel, Field

from app.config import get_settings
from app.schemas.contract import DocumentType

logger = logging.getLogger(__name__)
_BG_LOCK = threading.Lock()


class FeedbackExample(BaseModel):
    """Single verified human correction captured from HITL review."""

    deal_id: str
    doc_type: DocumentType = DocumentType.UNKNOWN
    field_name: str
    model_value: Any = None
    corrected_value: Any
    quote_snippet: Optional[str] = None
    model_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    actor: str = "finance-reviewer"
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class FeedbackStats(BaseModel):
    total_examples: int
    by_field: dict[str, int] = Field(default_factory=dict)
    by_doc_type: dict[str, int] = Field(default_factory=dict)
    recent: list[FeedbackExample] = Field(default_factory=list)
    active_few_shot_enabled: bool = False


class FeedbackStore:
    """Thread-safe store backing dynamic few-shot extraction improvement."""

    def __init__(self, max_items: int = 200) -> None:
        self._lock = threading.RLock()
        self._max_items = max_items
        self._items: list[FeedbackExample] = []
        self._remote_available: Optional[bool] = None
        self._hydrated = False

    def _ensure_hydrated(self) -> None:
        """Load recent verified overrides from Supabase once per process (cold-start safe)."""
        with self._lock:
            if self._hydrated:
                return
            self._hydrated = True
        cfg = self._supabase_cfg()
        if cfg is None:
            return
        base_url, headers = cfg
        try:
            resp = httpx.get(
                f"{base_url}/rest/v1/extraction_feedback"
                "?select=deal_id,doc_type,field_name,model_value,corrected_value,"
                "quote_snippet,model_confidence,actor,created_at"
                "&order=created_at.desc&limit=50",
                headers=headers,
                timeout=3.5,
            )
            if resp.status_code in (200, 206):
                self._remote_available = True
                rows = resp.json()
                with self._lock:
                    existing_keys = {
                        (i.deal_id, i.field_name, str(i.corrected_value))
                        for i in self._items
                    }
                    for row in rows:
                        key = (row["deal_id"], row["field_name"], str(row["corrected_value"]))
                        if key in existing_keys:
                            continue
                        try:
                            dt = DocumentType(row.get("doc_type") or "UNKNOWN")
                        except ValueError:
                            dt = DocumentType.UNKNOWN
                        self._items.append(
                            FeedbackExample(
                                deal_id=row["deal_id"],
                                doc_type=dt,
                                field_name=row["field_name"],
                                model_value=row.get("model_value"),
                                corrected_value=row.get("corrected_value"),
                                quote_snippet=row.get("quote_snippet"),
                                model_confidence=row.get("model_confidence"),
                                actor=row.get("actor") or "finance-reviewer",
                                created_at=row.get("created_at") or datetime.now(timezone.utc).isoformat(),
                            )
                        )
                    self._items = self._items[: self._max_items]
            elif resp.status_code == 404:
                self._remote_available = False
        except Exception as exc:
            logger.debug("extraction_feedback hydration skipped: %s", exc)

    def _supabase_cfg(self) -> Optional[tuple[str, dict[str, str]]]:
        s = get_settings()
        if not s.supabase_url or not s.supabase_service_role_key:
            return None
        return (
            s.supabase_url.rstrip("/"),
            {
                "apikey": s.supabase_service_role_key,
                "Authorization": f"Bearer {s.supabase_service_role_key}",
                "Content-Type": "application/json",
            },
        )

    def _sync_remote(self, example: FeedbackExample) -> None:
        cfg = self._supabase_cfg()
        if cfg is None or self._remote_available is False:
            return
        base_url, headers = cfg
        headers = {**headers, "Prefer": "return=minimal"}
        try:
            resp = httpx.post(
                f"{base_url}/rest/v1/extraction_feedback",
                headers=headers,
                json={
                    "deal_id": example.deal_id,
                    "doc_type": example.doc_type.value,
                    "field_name": example.field_name,
                    "model_value": example.model_value,
                    "corrected_value": example.corrected_value,
                    "quote_snippet": example.quote_snippet,
                    "model_confidence": example.model_confidence,
                    "actor": example.actor,
                },
                timeout=4.0,
            )
            if resp.status_code in (200, 201, 204):
                self._remote_available = True
            elif resp.status_code == 404:
                self._remote_available = False
        except Exception as exc:
            logger.debug("extraction_feedback sync skipped: %s", exc)

    def record_override(
        self,
        deal_id: str,
        field_name: str,
        model_value: Any,
        corrected_value: Any,
        doc_type: DocumentType = DocumentType.UNKNOWN,
        quote_snippet: Optional[str] = None,
        model_confidence: Optional[float] = None,
        actor: str = "finance-reviewer",
        sync_remote: bool = True,
    ) -> FeedbackExample:
        """Record a human correction and return the created FeedbackExample."""
        example = FeedbackExample(
            deal_id=deal_id,
            doc_type=doc_type,
            field_name=field_name,
            model_value=model_value,
            corrected_value=corrected_value,
            quote_snippet=quote_snippet[:240] if quote_snippet else None,
            model_confidence=model_confidence,
            actor=actor,
        )
        with self._lock:
            # Deduplicate identical recent corrections for the same deal + field
            self._items = [
                it
                for it in self._items
                if not (
                    it.deal_id == deal_id
                    and it.field_name == field_name
                    and it.corrected_value == corrected_value
                )
            ]
            self._items.insert(0, example)
            if len(self._items) > self._max_items:
                self._items = self._items[: self._max_items]

        if sync_remote:
            threading.Thread(
                target=self._sync_remote,
                args=(example,),
                daemon=True,
                name="feedback-sync",
            ).start()
        return example

    def get_examples_for_prompt(
        self,
        doc_type: DocumentType = DocumentType.UNKNOWN,
        limit: int = 4,
        query_text: Optional[str] = None,
    ) -> list[FeedbackExample]:
        """Rank human corrections by doc_type + lexical/semantic similarity to query_text."""
        self._ensure_hydrated()
        with self._lock:
            items = list(self._items)
        if not items:
            return []
        if not query_text or not query_text.strip():
            exact = [it for it in items if it.doc_type == doc_type]
            others = [it for it in items if it.doc_type != doc_type]
            return (exact + others)[:limit]

        import re

        q_toks = set(re.findall(r"[a-z0-9]+", query_text.lower()))

        def _score(it: FeedbackExample) -> float:
            doc_bonus = 0.25 if it.doc_type == doc_type else 0.0
            hay = f"{it.field_name.replace('_', ' ')} {it.quote_snippet or ''} {it.model_value} {it.corrected_value}".lower()
            h_toks = set(re.findall(r"[a-z0-9]+", hay))
            union = len(q_toks | h_toks) or 1
            jaccard = len(q_toks & h_toks) / union
            return doc_bonus + jaccard

        items.sort(key=_score, reverse=True)
        return items[:limit]

    def get_few_shot_block(
        self,
        doc_type: DocumentType = DocumentType.UNKNOWN,
        limit: int = 4,
        query_text: Optional[str] = None,
    ) -> str:
        """Render most relevant human corrections as dynamic few-shot guidance for Gemini."""
        examples = self.get_examples_for_prompt(
            doc_type=doc_type,
            limit=limit,
            query_text=query_text,
        )
        if not examples:
            return ""
        lines = [
            "\nLEARNED FROM PRIOR HUMAN REVIEWS (avoid repeating these mistakes):"
        ]
        for idx, ex in enumerate(examples, start=1):
            quote_part = f' | quote="{ex.quote_snippet}"' if ex.quote_snippet else ""
            lines.append(
                f"{idx}. [{ex.doc_type.value}] field `{ex.field_name}`: "
                f"model predicted `{ex.model_value}` -> reviewer corrected to `{ex.corrected_value}`{quote_part}"
            )
        return "\n".join(lines)

    def get_field_error_rates(self) -> dict[str, float]:
        """Return empirical correction penalty per field for confidence calibration."""
        self._ensure_hydrated()
        with self._lock:
            counts: dict[str, int] = {}
            for it in self._items:
                counts[it.field_name] = counts.get(it.field_name, 0) + 1
        # Soft capped penalty so repeated human edits lower calibrated confidence for that field.
        return {field: min(0.25, 0.04 * count) for field, count in counts.items()}

    def get_stats(self) -> FeedbackStats:
        self._ensure_hydrated()
        with self._lock:
            by_field: dict[str, int] = {}
            by_doc_type: dict[str, int] = {}
            for it in self._items:
                by_field[it.field_name] = by_field.get(it.field_name, 0) + 1
                by_doc_type[it.doc_type.value] = by_doc_type.get(it.doc_type.value, 0) + 1
            return FeedbackStats(
                total_examples=len(self._items),
                by_field=by_field,
                by_doc_type=by_doc_type,
                recent=list(self._items[:10]),
                active_few_shot_enabled=len(self._items) > 0,
            )


_FEEDBACK_STORE: Optional[FeedbackStore] = None


def get_feedback_store() -> FeedbackStore:
    global _FEEDBACK_STORE
    with _BG_LOCK:
        if _FEEDBACK_STORE is None:
            _FEEDBACK_STORE = FeedbackStore()
        return _FEEDBACK_STORE
