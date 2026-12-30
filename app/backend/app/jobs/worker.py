"""Background job orchestration worker supporting Redis queue + SQLite durable retry & restart recovery."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
import threading
import traceback
from typing import Any, Callable, Dict, List, Optional
import uuid

from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection

_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="uc02-worker")
_LOCK = threading.Lock()
_CANCEL_FLAGS: Dict[str, bool] = {}
REDIS_QUEUE_KEY = "uc02:job_queue"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_job_columns(conn) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(_bg_jobs)").fetchall()}
    if "attempt_count" not in cols:
        conn.execute("ALTER TABLE _bg_jobs ADD COLUMN attempt_count INTEGER NOT NULL DEFAULT 0")
    if "max_attempts" not in cols:
        conn.execute("ALTER TABLE _bg_jobs ADD COLUMN max_attempts INTEGER NOT NULL DEFAULT 3")


def get_redis_status() -> Dict[str, Any]:
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        return {
            "mode": "in_process_executor_with_sqlite_durability",
            "redis_driver_installed": True,
            "redis_configured": False,
            "connected": False,
        }
    try:
        import redis  # type: ignore

        client = redis.Redis.from_url(redis_url, socket_connect_timeout=1)
        ok = bool(client.ping())
        return {
            "mode": "redis_durable_queue" if ok else "in_process_executor_fallback",
            "redis_driver_installed": True,
            "redis_configured": True,
            "connected": ok,
            "queue_key": REDIS_QUEUE_KEY,
        }
    except Exception as exc:
        return {
            "mode": "in_process_executor_fallback",
            "redis_driver_installed": True,
            "redis_configured": True,
            "connected": False,
            "error": str(exc),
        }


def enqueue_job_to_redis(job_envelope: Dict[str, Any], *, redis_client=None) -> Dict[str, Any]:
    """Push durable job envelope to Redis RPUSH list (supports injected Redis client or live REDIS_URL)."""
    payload_str = json.dumps(job_envelope)
    if redis_client is not None:
        qlen = redis_client.rpush(REDIS_QUEUE_KEY, payload_str)
        return {"enqueued": True, "transport": "redis", "queue_length": int(qlen or 1), "job_id": job_envelope["job_id"]}

    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        return {"enqueued": False, "transport": "sqlite_fallback", "reason": "REDIS_URL not configured"}
    try:
        import redis  # type: ignore
        rc = redis.Redis.from_url(redis_url, socket_connect_timeout=1)
        qlen = rc.rpush(REDIS_QUEUE_KEY, payload_str)
        return {"enqueued": True, "transport": "redis", "queue_length": int(qlen or 1), "job_id": job_envelope["job_id"]}
    except Exception as exc:
        return {"enqueued": False, "transport": "sqlite_fallback", "reason": str(exc)}


def recover_incomplete_jobs(db_path=DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Detect interrupted RUNNING/QUEUED jobs left by worker crashes/restarts and transition cleanly for recovery."""
    conn = get_db_connection(db_path)
    try:
        _ensure_job_columns(conn)
        stale = conn.execute(
            "SELECT job_id, job_type, attempt_count, max_attempts FROM _bg_jobs WHERE status IN ('RUNNING', 'RETRY_SCHEDULED')"
        ).fetchall()
        recovered: List[str] = []
        dead_lettered: List[str] = []
        now = _now_iso()
        for r in stale:
            att = int(r["attempt_count"] or 0)
            max_a = int(r["max_attempts"] or 3)
            if att >= max_a:
                conn.execute(
                    "UPDATE _bg_jobs SET status = 'FAILED_DEAD_LETTER', current_step = 'Dead-lettered on restart', error_text = 'Exceeded max retries before restart', updated_at = ? WHERE job_id = ?",
                    (now, r["job_id"]),
                )
                dead_lettered.append(r["job_id"])
            else:
                conn.execute(
                    "UPDATE _bg_jobs SET status = 'QUEUED', current_step = 'Recovered after restart', updated_at = ? WHERE job_id = ?",
                    (now, r["job_id"]),
                )
                recovered.append(r["job_id"])
        conn.commit()
        return {"recovered_job_ids": recovered, "dead_lettered_job_ids": dead_lettered, "scanned_count": len(stale)}
    finally:
        conn.close()


def submit_background_job(
    job_type: str,
    payload: Dict[str, Any],
    handler: Callable[[str, Dict[str, Any], Callable[[int, str], None]], Dict[str, Any]],
    submitted_by: str,
    db_path=DEFAULT_DB_PATH,
    sync: bool = False,
    max_attempts: int = 3,
    redis_client=None,
) -> Dict[str, Any]:
    """Queue or execute a durable background job persisted in _bg_jobs (and pushed to Redis when configured) with bounded retry."""
    job_id = f"JOB-{uuid.uuid4().hex[:10].upper()}"
    conn = get_db_connection(db_path)
    try:
        _ensure_job_columns(conn)
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO _bg_jobs (job_id, job_type, status, progress_pct, current_step, payload_json, result_json, error_text, submitted_by, attempt_count, max_attempts, created_at, updated_at)
            VALUES (?, ?, 'QUEUED', 0, 'Queued', ?, '{}', '', ?, 0, ?, ?, ?)
            """,
            (job_id, job_type, json.dumps(payload), submitted_by, max_attempts, now, now),
        )
        conn.commit()
    finally:
        conn.close()

    redis_meta = enqueue_job_to_redis({"job_id": job_id, "job_type": job_type, "payload": payload}, redis_client=redis_client)

    def _update_progress(pct: int, step_name: str, attempt: int = 1) -> None:
        if _CANCEL_FLAGS.get(job_id):
            raise RuntimeError("Job cancelled by user request")
        c = get_db_connection(db_path)
        try:
            c.execute(
                "UPDATE _bg_jobs SET status = 'RUNNING', progress_pct = ?, current_step = ?, attempt_count = ?, updated_at = ? WHERE job_id = ?",
                (pct, step_name, attempt, _now_iso(), job_id),
            )
            c.commit()
        finally:
            c.close()

    def _runner() -> Dict[str, Any]:
        last_exc: Optional[Exception] = None
        for attempt in range(1, max_attempts + 1):
            _update_progress(5, f"Initializing (attempt {attempt}/{max_attempts})", attempt=attempt)
            try:
                result = handler(job_id, payload, lambda p, s, a=attempt: _update_progress(p, s, a))
                c = get_db_connection(db_path)
                try:
                    c.execute(
                        "UPDATE _bg_jobs SET status = 'COMPLETED', progress_pct = 100, current_step = 'Completed', attempt_count = ?, result_json = ?, updated_at = ? WHERE job_id = ?",
                        (attempt, json.dumps(result), _now_iso(), job_id),
                    )
                    c.commit()
                finally:
                    c.close()
                return result
            except Exception as exc:
                last_exc = exc
                if "cancelled" in str(exc).lower():
                    c = get_db_connection(db_path)
                    try:
                        c.execute(
                            "UPDATE _bg_jobs SET status = 'CANCELLED', current_step = 'Cancelled', attempt_count = ?, error_text = ?, updated_at = ? WHERE job_id = ?",
                            (attempt, str(exc), _now_iso(), job_id),
                        )
                        c.commit()
                    finally:
                        c.close()
                    if sync:
                        raise
                    return {"job_id": job_id, "status": "CANCELLED", "error": str(exc)}
                # Retry while attempts remain
                c = get_db_connection(db_path)
                try:
                    final_try = attempt >= max_attempts
                    new_status = "FAILED_DEAD_LETTER" if final_try else "RETRY_SCHEDULED"
                    c.execute(
                        "UPDATE _bg_jobs SET status = ?, current_step = ?, attempt_count = ?, error_text = ?, updated_at = ? WHERE job_id = ?",
                        (new_status, f"Retry {attempt}/{max_attempts}" if not final_try else "Dead-lettered", attempt, f"{exc}\n{traceback.format_exc(limit=3)}", _now_iso(), job_id),
                    )
                    c.commit()
                finally:
                    c.close()
        if sync and last_exc is not None:
            raise last_exc
        return {"job_id": job_id, "status": "FAILED_DEAD_LETTER", "error": str(last_exc or "Failed")}

    if sync:
        res = _runner()
        return get_job_status(job_id, db_path=db_path) | {"result": res, "queue_dispatch": redis_meta}

    _EXECUTOR.submit(_runner)
    return get_job_status(job_id, db_path=db_path) | {"queue_dispatch": redis_meta}


def cancel_job(job_id: str, db_path=DEFAULT_DB_PATH) -> Dict[str, Any]:
    with _LOCK:
        _CANCEL_FLAGS[job_id] = True
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            "UPDATE _bg_jobs SET status = 'CANCELLED', current_step = 'Cancelled', updated_at = ? WHERE job_id = ? AND status IN ('QUEUED','RUNNING','RETRY_SCHEDULED')",
            (_now_iso(), job_id),
        )
        conn.commit()
    finally:
        conn.close()
    return get_job_status(job_id, db_path=db_path)


def get_job_status(job_id: str, db_path=DEFAULT_DB_PATH) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM _bg_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if not row:
            return {"job_id": job_id, "status": "NOT_FOUND"}
        out = dict(row)
        out["payload"] = json.loads(out.pop("payload_json", "{}") or "{}")
        out["result"] = json.loads(out.pop("result_json", "{}") or "{}")
        return out
    finally:
        conn.close()


if __name__ == "__main__":
    import time

    print("UC02 Worker recovery:", recover_incomplete_jobs())
    print("UC02 Worker running:", get_redis_status())
    while True:
        time.sleep(5)
