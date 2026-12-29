"""Durable local persistence powered by built-in SQLite + filesystem object storage.

Zero external dependencies! Persists uploaded PDFs, content-hash idempotency hits,
hash-chained audit logs, and async ingestion jobs across local server restarts.
Designed behind a clean interface so AWS S3 + RDS Postgres drop in seamlessly later.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterator, Optional

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA_DIR = REPO_ROOT / "backend" / ".local_data"


class LocalObjectStore:
    """Content-addressed local PDF store (mirrors AWS S3 PutObject/GetObject semantics)."""

    def __init__(self, root: Optional[Path] = None) -> None:
        self.root = (root or DEFAULT_DATA_DIR) / "objects"
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def sha256_hex(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def put_pdf(self, data: bytes, filename: str) -> tuple[str, str]:
        digest = self.sha256_hex(data)
        safe_name = Path(filename).name.replace("..", "_")
        target = self.root / f"{digest[:16]}_{safe_name}"
        if not target.exists():
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(target)
        return digest, str(target)

    def get_bytes(self, storage_path: str) -> Optional[bytes]:
        p = Path(storage_path).resolve()
        if not p.exists() or self.root.resolve() not in p.parents:
            return None
        return p.read_bytes()


class DurableLocalStore:
    """Thread-safe SQLite store for audit ledger, content-hash cache, and job queue."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = data_dir or DEFAULT_DATA_DIR
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "contractiq.db"
        self._lock = threading.RLock()
        self.objects = LocalObjectStore(root=self.data_dir)
        self._init_schema()

    @contextlib.contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                create table if not exists content_cache (
                    sha256 text primary key,
                    deal_id text not null,
                    response_json text not null,
                    created_at text not null default (datetime('now'))
                );
                create table if not exists audit_ledger (
                    id integer primary key autoincrement,
                    deal_id text not null,
                    seq integer not null,
                    prev_hash text not null,
                    row_hash text not null,
                    action text not null,
                    actor text not null,
                    field_name text,
                    old_value_json text,
                    new_value_json text,
                    note text,
                    created_at text not null
                );
                create index if not exists idx_audit_ledger_deal on audit_ledger(deal_id, seq);
                create table if not exists ingestion_jobs (
                    job_id text primary key,
                    deal_id text not null,
                    status text not null,
                    attempts integer not null default 0,
                    max_attempts integer not null default 2,
                    content_sha256 text,
                    error_message text,
                    result_json text,
                    created_at text not null,
                    updated_at text not null
                );
                create table if not exists ai_traces (
                    id integer primary key autoincrement,
                    endpoint text not null,
                    deal_id text,
                    model_used text not null,
                    mode text not null,
                    latency_ms real not null,
                    steps_taken integer not null default 0,
                    est_prompt_tokens integer not null default 0,
                    est_completion_tokens integer not null default 0,
                    fallback_used integer not null default 0,
                    injection_flagged integer not null default 0,
                    created_at text not null default (datetime('now'))
                );
                create index if not exists idx_ai_traces_created on ai_traces(id desc);
                """
            )

    def get_cached_analysis(self, sha256_key: str) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "select response_json from content_cache where sha256 = ?",
                (sha256_key,),
            ).fetchone()
            if row:
                return json.loads(row["response_json"])
        return None

    def put_cached_analysis(self, sha256_key: str, deal_id: str, response_dict: dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "insert or replace into content_cache (sha256, deal_id, response_json) values (?, ?, ?)",
                (sha256_key, deal_id, json.dumps(response_dict, default=str)),
            )

    def save_audit_entry(self, entry: dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                insert into audit_ledger
                    (deal_id, seq, prev_hash, row_hash, action, actor, field_name, old_value_json, new_value_json, note, created_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry["deal_id"],
                    int(entry.get("seq", 1)),
                    str(entry.get("prev_hash", "")),
                    str(entry.get("row_hash", "")),
                    entry["action"],
                    entry["actor"],
                    entry.get("field_name"),
                    json.dumps(entry.get("old_value"), default=str),
                    json.dumps(entry.get("new_value"), default=str),
                    entry.get("note"),
                    entry["created_at"],
                ),
            )

    def load_audit_entries(self, deal_id: str) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select * from audit_ledger where deal_id = ? order by seq asc",
                (deal_id,),
            ).fetchall()
            return [
                {
                    "deal_id": r["deal_id"],
                    "seq": r["seq"],
                    "prev_hash": r["prev_hash"],
                    "row_hash": r["row_hash"],
                    "action": r["action"],
                    "actor": r["actor"],
                    "field_name": r["field_name"],
                    "old_value": json.loads(r["old_value_json"]) if r["old_value_json"] is not None else None,
                    "new_value": json.loads(r["new_value_json"]) if r["new_value_json"] is not None else None,
                    "note": r["note"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def clear_audit_deal(self, deal_id: str) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("delete from audit_ledger where deal_id = ?", (deal_id,))

    def upsert_job(self, job: dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                insert or replace into ingestion_jobs
                    (job_id, deal_id, status, attempts, max_attempts, content_sha256, error_message, result_json, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    job["job_id"],
                    job["deal_id"],
                    job["status"],
                    int(job.get("attempts", 0)),
                    int(job.get("max_attempts", 2)),
                    job.get("content_sha256"),
                    job.get("error_message"),
                    json.dumps(job.get("result"), default=str) if job.get("result") is not None else None,
                    job["created_at"],
                    job["updated_at"],
                ),
            )

    def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            r = conn.execute("select * from ingestion_jobs where job_id = ?", (job_id,)).fetchone()
            if not r:
                return None
            return {
                "job_id": r["job_id"],
                "deal_id": r["deal_id"],
                "status": r["status"],
                "attempts": r["attempts"],
                "max_attempts": r["max_attempts"],
                "content_sha256": r["content_sha256"],
                "error_message": r["error_message"],
                "result": json.loads(r["result_json"]) if r["result_json"] else None,
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }

    def list_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select job_id, deal_id, status, attempts, max_attempts, content_sha256, error_message, created_at, updated_at "
                "from ingestion_jobs order by updated_at desc limit ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_dlq_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select job_id, deal_id, status, attempts, max_attempts, content_sha256, error_message, created_at, updated_at "
                "from ingestion_jobs where status = 'DEAD_LETTER' order by updated_at desc limit ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def log_ai_trace(
        self,
        endpoint: str,
        model_used: str,
        mode: str,
        latency_ms: float,
        deal_id: Optional[str] = None,
        steps_taken: int = 0,
        prompt_chars: int = 0,
        completion_chars: int = 0,
        fallback_used: bool = False,
        injection_flagged: bool = False,
    ) -> None:
        """Persist lightweight AI call observability (latency, est. tokens, fallbacks)."""
        est_in = max(1, prompt_chars // 4) if prompt_chars else 0
        est_out = max(1, completion_chars // 4) if completion_chars else 0
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                insert into ai_traces
                    (endpoint, deal_id, model_used, mode, latency_ms, steps_taken,
                     est_prompt_tokens, est_completion_tokens, fallback_used, injection_flagged)
                values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    endpoint,
                    deal_id,
                    model_used,
                    mode,
                    round(float(latency_ms), 2),
                    int(steps_taken),
                    est_in,
                    est_out,
                    1 if fallback_used else 0,
                    1 if injection_flagged else 0,
                ),
            )

    def get_ai_traces(self, limit: int = 40) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "select * from ai_traces order by id desc limit ?",
                (limit,),
            ).fetchall()
            items = [dict(r) for r in rows]
            total = conn.execute("select count(*) as c from ai_traces").fetchone()["c"]
            agg = conn.execute(
                """
                select
                    coalesce(avg(latency_ms), 0) as avg_latency_ms,
                    coalesce(sum(est_prompt_tokens), 0) as total_prompt_tokens,
                    coalesce(sum(est_completion_tokens), 0) as total_completion_tokens,
                    coalesce(sum(fallback_used), 0) as fallback_count,
                    coalesce(sum(injection_flagged), 0) as injection_count
                from ai_traces
                """
            ).fetchone()
            by_model_rows = conn.execute(
                "select model_used, count(*) as calls, round(avg(latency_ms), 1) as avg_ms "
                "from ai_traces group by model_used order by calls desc"
            ).fetchall()
            return {
                "total_calls": int(total),
                "avg_latency_ms": round(float(agg["avg_latency_ms"] or 0), 1),
                "fallback_rate": round((int(agg["fallback_count"] or 0) / max(1, int(total))), 4),
                "injection_flags": int(agg["injection_count"] or 0),
                "est_prompt_tokens": int(agg["total_prompt_tokens"] or 0),
                "est_completion_tokens": int(agg["total_completion_tokens"] or 0),
                "by_model": [dict(r) for r in by_model_rows],
                "recent": items,
            }


_LOCAL_STORE: Optional[DurableLocalStore] = None
_LOCAL_LOCK = threading.Lock()


def get_local_store() -> DurableLocalStore:
    global _LOCAL_STORE
    with _LOCAL_LOCK:
        if _LOCAL_STORE is None:
            _LOCAL_STORE = DurableLocalStore()
        return _LOCAL_STORE
