"""Stage 8 Enterprise Infrastructure Tests: SQLAlchemy 2.0, Alembic PostgreSQL/SQLite Migrations, & Redis Worker Retries/Recovery."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from fastapi.testclient import TestClient

from app.db.state2_db import build_state2_database, get_db_connection
from app.infra.postgres_store import get_database_backend_status, get_sqlalchemy_engine, run_alembic_migrations
from app.jobs.worker import REDIS_QUEUE_KEY, recover_incomplete_jobs, submit_background_job
from app.main import app

client = TestClient(app)


class _InMemoryRedisDouble:
    def __init__(self) -> None:
        self.lists: dict[str, list[str]] = {}

    def rpush(self, key: str, value: str) -> int:
        lst = self.lists.setdefault(key, [])
        lst.append(value)
        return len(lst)


def test_alembic_offline_postgresql_ddl_and_online_sqlite_upgrade(tmp_path: Path) -> None:
    # 1. Generate real offline PostgreSQL 6-schema DDL
    pg_ddl = run_alembic_migrations("postgresql+psycopg://uc02:secret@localhost:5432/uc02_tp", sql_only=True)
    assert pg_ddl["status"] == "GENERATED_OFFLINE_DDL"
    assert "CREATE SCHEMA IF NOT EXISTS raw" in pg_ddl["ddl_preview"] or pg_ddl["ddl_length"] > 1000

    # 2. Execute online Alembic upgrade cleanly against fresh SQLite target + SQLAlchemy query
    db_file = tmp_path / "alembic_online.db"
    up = run_alembic_migrations(f"sqlite:///{db_file.as_posix()}", sql_only=False)
    assert up["status"] == "UPGRADED_TO_HEAD"

    con = sqlite3.connect(db_file)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        con.close()
    assert {"alembic_version", "raw_source_snapshots", "canonical_intercompany_rules", "finance_close_runs_pg", "audit_events_pg"}.issubset(tables)

    # 3. Verify SQLAlchemy engine connects & readiness reports honest runtime status (never fabricates live PG server)
    eng = get_sqlalchemy_engine(f"sqlite:///{db_file.as_posix()}")
    with eng.connect() as sa_conn:
        assert sa_conn.exec_driver_sql("SELECT 1").scalar() == 1
    st = get_database_backend_status()
    assert st["sqlalchemy_available"] is True
    assert st["alembic_contract"] == "alembic_migrations_ready"


def test_durable_worker_redis_enqueue_retries_dead_letter_and_restart_recovery(tmp_path: Path) -> None:
    db_copy = tmp_path / "worker_test.db"
    build_state2_database(db_path=db_copy, force_rebuild=True)
    redis_double = _InMemoryRedisDouble()

    # 1. Transient failure twice -> succeeds on attempt 3
    attempts = {"n": 0}

    def _flaky_handler(job_id: str, payload: dict, progress_cb):
        attempts["n"] += 1
        progress_cb(40, "Working")
        if attempts["n"] < 3:
            raise RuntimeError("Transient SAP RFC timeout")
        return {"ok": True, "attempts": attempts["n"]}

    res = submit_background_job(
        "CLOSE_RUN",
        {"period": "2025-12"},
        _flaky_handler,
        submitted_by="controller.global",
        db_path=db_copy,
        sync=True,
        max_attempts=3,
        redis_client=redis_double,
    )
    assert res["status"] == "COMPLETED"
    assert res["attempt_count"] == 3
    assert res["queue_dispatch"]["enqueued"] is True
    assert len(redis_double.lists[REDIS_QUEUE_KEY]) == 1

    # 2. Exhausting retries transitions cleanly to FAILED_DEAD_LETTER
    def _always_fail(job_id: str, payload: dict, progress_cb):
        raise ValueError("Permanent checksum error")

    try:
        submit_background_job("CLOSE_RUN", {"period": "2025-12"}, _always_fail, submitted_by="controller.global", db_path=db_copy, sync=True, max_attempts=2)
    except ValueError:
        pass

    # Verify latest dead-lettered job state & test restart recovery on synthetic crashed jobs
    conn = get_db_connection(db_copy)
    try:
        dl = conn.execute("SELECT status, attempt_count FROM _bg_jobs ORDER BY created_at DESC LIMIT 1").fetchone()
        assert dl["status"] == "FAILED_DEAD_LETTER"
        assert dl["attempt_count"] == 2

        conn.execute(
            "INSERT INTO _bg_jobs (job_id, job_type, status, progress_pct, current_step, payload_json, result_json, error_text, submitted_by, attempt_count, max_attempts, created_at, updated_at) VALUES (?, 'CLOSE', 'RUNNING', 50, 'Mid-flight', '{}', '{}', '', 'sys', 1, 3, '2026-01-01', '2026-01-01')",
            ("JOB-CRASHED-1",),
        )
        conn.execute(
            "INSERT INTO _bg_jobs (job_id, job_type, status, progress_pct, current_step, payload_json, result_json, error_text, submitted_by, attempt_count, max_attempts, created_at, updated_at) VALUES (?, 'CLOSE', 'RETRY_SCHEDULED', 20, 'Stuck', '{}', '{}', '', 'sys', 3, 3, '2026-01-01', '2026-01-01')",
            ("JOB-CRASHED-EXHAUSTED",),
        )
        conn.commit()
    finally:
        conn.close()

    rec = recover_incomplete_jobs(db_path=db_copy)
    assert "JOB-CRASHED-1" in rec["recovered_job_ids"]
    assert "JOB-CRASHED-EXHAUSTED" in rec["dead_lettered_job_ids"]
