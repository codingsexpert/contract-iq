"""Local thread-pool async ingestion queue with SHA-256 idempotency & Dead-Letter Queue (DLQ).

Swaps cleanly to AWS SQS + DLQ later while keeping identical job lifecycle semantics:
    QUEUED -> RUNNING -> SUCCEEDED (or CACHED) | DEAD_LETTER (after max_attempts).
"""

from __future__ import annotations

import hashlib
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from app.storage.local_store import DurableLocalStore, get_local_store


def compute_bundle_sha256(raw_files: list[tuple[str, bytes]]) -> str:
    h = hashlib.sha256()
    for filename, data in sorted(raw_files, key=lambda x: x[0]):
        h.update(filename.encode("utf-8"))
        h.update(b"|")
        h.update(hashlib.sha256(data).digest())
    return h.hexdigest()


class AsyncIngestionQueue:
    """Bounded worker pool persisting job state + DLQ failures to SQLite."""

    def __init__(
        self,
        store: Optional[DurableLocalStore] = None,
        max_workers: int = 2,
    ) -> None:
        self._store = store or get_local_store()
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="ingest-worker")
        self._lock = threading.Lock()

    def submit(
        self,
        deal_id: str,
        raw_files: list[tuple[str, bytes]],
        runner: Callable[[str, list[tuple[str, bytes]]], dict[str, Any]],
        max_attempts: int = 2,
        sync: bool = False,
    ) -> dict[str, Any]:
        content_hash = compute_bundle_sha256(raw_files)
        now = datetime.now(timezone.utc).isoformat()
        job_id = f"job-{uuid.uuid4().hex[:10]}"

        # Instant content-hash idempotency hit — zero redundant LLM tokens!
        cached = self._store.get_cached_analysis(content_hash)
        if cached is not None:
            job = {
                "job_id": job_id,
                "deal_id": deal_id,
                "status": "CACHED",
                "attempts": 0,
                "max_attempts": max_attempts,
                "content_sha256": content_hash,
                "error_message": None,
                "result": cached,
                "created_at": now,
                "updated_at": now,
            }
            self._store.upsert_job(job)
            return job

        job = {
            "job_id": job_id,
            "deal_id": deal_id,
            "status": "QUEUED",
            "attempts": 0,
            "max_attempts": max_attempts,
            "content_sha256": content_hash,
            "error_message": None,
            "result": None,
            "created_at": now,
            "updated_at": now,
        }
        self._store.upsert_job(job)

        def _execute() -> dict[str, Any]:
            # Save raw PDFs in local content-addressed object store (mirrors AWS S3 PutObject)
            for fname, b in raw_files:
                self._store.objects.put_pdf(b, fname)

            last_err: Optional[str] = None
            for attempt in range(1, max_attempts + 1):
                job["status"] = "RUNNING"
                job["attempts"] = attempt
                job["updated_at"] = datetime.now(timezone.utc).isoformat()
                self._store.upsert_job(job)
                try:
                    result = runner(deal_id, raw_files)
                    job["status"] = "SUCCEEDED"
                    job["result"] = result
                    job["error_message"] = None
                    job["updated_at"] = datetime.now(timezone.utc).isoformat()
                    self._store.upsert_job(job)
                    self._store.put_cached_analysis(content_hash, deal_id, result)
                    return job
                except Exception as exc:
                    last_err = str(exc)[:300]
                    if attempt < max_attempts:
                        time.sleep(0.2 * attempt)

            job["status"] = "DEAD_LETTER"
            job["error_message"] = last_err or "Unknown worker error"
            job["updated_at"] = datetime.now(timezone.utc).isoformat()
            self._store.upsert_job(job)
            return job

        if sync:
            return _execute()
        self._pool.submit(_execute)
        return job

    def get_job(self, job_id: str) -> Optional[dict[str, Any]]:
        return self._store.get_job(job_id)

    def list_jobs(self, limit: int = 30) -> list[dict[str, Any]]:
        return self._store.list_jobs(limit=limit)

    def list_dlq(self, limit: int = 30) -> list[dict[str, Any]]:
        return [j for j in self._store.list_jobs(limit=limit * 2) if j["status"] == "DEAD_LETTER"][:limit]


_QUEUE_INSTANCE: Optional[AsyncIngestionQueue] = None
_QUEUE_LOCK = threading.Lock()


def get_ingestion_queue() -> AsyncIngestionQueue:
    global _QUEUE_INSTANCE
    with _QUEUE_LOCK:
        if _QUEUE_INSTANCE is None:
            _QUEUE_INSTANCE = AsyncIngestionQueue()
        return _QUEUE_INSTANCE
