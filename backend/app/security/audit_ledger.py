"""Append-only SHA-256 hash-chained audit ledger for tamper-evident HITL logs.

Each entry commits to its predecessor:
    row_hash = sha256(f"{seq}|{prev_hash}|{canonical_json(entry)}")

Any mutation, deletion, or reordering of a historical row breaks verification
immediately and identifies the exact offending sequence number.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from pydantic import BaseModel

GENESIS_HASH = "0" * 64


class AuditChainVerification(BaseModel):
    deal_id: str
    valid: bool
    entries_checked: int
    head_hash: str
    broken_at_seq: Optional[int] = None
    reason: str


def compute_row_hash(
    seq: int,
    prev_hash: str,
    deal_id: str,
    action: str,
    actor: str,
    field_name: Optional[str],
    old_value: Any,
    new_value: Any,
    note: Optional[str],
    created_at: str,
) -> str:
    payload = {
        "seq": seq,
        "prev_hash": prev_hash,
        "deal_id": deal_id,
        "action": action,
        "actor": actor,
        "field_name": field_name,
        "old_value": old_value,
        "new_value": new_value,
        "note": note,
        "created_at": created_at,
    }
    canonical = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def stamp_audit_entry(entry: dict[str, Any], previous_entries: list[dict[str, Any]]) -> dict[str, Any]:
    """Attach `seq`, `prev_hash`, and `row_hash` to a new audit log entry."""
    seq = (
        max(int(e.get("seq", idx)) for idx, e in enumerate(previous_entries, start=1)) + 1
        if previous_entries
        else 1
    )
    prev_hash = (
        str(previous_entries[-1].get("row_hash"))
        if previous_entries and previous_entries[-1].get("row_hash")
        else GENESIS_HASH
    )
    stamped = dict(entry)
    stamped["seq"] = seq
    stamped["prev_hash"] = prev_hash
    stamped["row_hash"] = compute_row_hash(
        seq=seq,
        prev_hash=prev_hash,
        deal_id=str(stamped.get("deal_id", "")),
        action=str(stamped.get("action", "")),
        actor=str(stamped.get("actor", "")),
        field_name=stamped.get("field_name"),
        old_value=stamped.get("old_value"),
        new_value=stamped.get("new_value"),
        note=stamped.get("note"),
        created_at=str(stamped.get("created_at", "")),
    )
    return stamped


def verify_audit_chain(deal_id: str, entries: list[dict[str, Any]]) -> AuditChainVerification:
    """Verify cryptographic integrity of the entire audit trail for a deal."""
    if not entries:
        return AuditChainVerification(
            deal_id=deal_id,
            valid=True,
            entries_checked=0,
            head_hash=GENESIS_HASH,
            reason="Empty ledger (genesis state valid).",
        )

    expected_prev = GENESIS_HASH
    for idx, row in enumerate(entries, start=1):
        row_seq = int(row.get("seq", idx))
        row_prev = str(row.get("prev_hash", ""))
        row_hash = str(row.get("row_hash", ""))

        # Only explicitly tagged legacy remote rows may omit hash fields.
        if not row_hash and not row_prev:
            if row.get("legacy_unhashed") is True:
                continue
            return AuditChainVerification(
                deal_id=deal_id,
                valid=False,
                entries_checked=idx,
                head_hash=expected_prev,
                broken_at_seq=idx,
                reason=f"Missing SHA-256 hash fields at seq {idx} (possible tampering/blanking).",
            )

        if row_seq != idx:
            return AuditChainVerification(
                deal_id=deal_id,
                valid=False,
                entries_checked=idx,
                head_hash=expected_prev,
                broken_at_seq=idx,
                reason=f"Sequence gap/reorder detected: expected seq {idx}, got {row_seq}.",
            )
        if row_prev != expected_prev:
            return AuditChainVerification(
                deal_id=deal_id,
                valid=False,
                entries_checked=idx,
                head_hash=expected_prev,
                broken_at_seq=idx,
                reason=f"Broken prev_hash link at seq {idx}.",
            )
        recomputed = compute_row_hash(
            seq=row_seq,
            prev_hash=row_prev,
            deal_id=str(row.get("deal_id", "")),
            action=str(row.get("action", "")),
            actor=str(row.get("actor", "")),
            field_name=row.get("field_name"),
            old_value=row.get("old_value"),
            new_value=row.get("new_value"),
            note=row.get("note"),
            created_at=str(row.get("created_at", "")),
        )
        if recomputed != row_hash:
            return AuditChainVerification(
                deal_id=deal_id,
                valid=False,
                entries_checked=idx,
                head_hash=expected_prev,
                broken_at_seq=idx,
                reason=f"Tampered row payload detected at seq {idx} (SHA-256 mismatch).",
            )
        expected_prev = row_hash

    return AuditChainVerification(
        deal_id=deal_id,
        valid=True,
        entries_checked=len(entries),
        head_hash=expected_prev,
        reason=f"All {len(entries)} audit entry/entries verified against SHA-256 hash chain.",
    )
