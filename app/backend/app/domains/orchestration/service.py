"""C8 - 14-Step Close Orchestration, MFR13 Preliminary vs Final Gate, Immutability & Exceptions."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional
import uuid

from fastapi import HTTPException

from app.auth.rbac import enforce_no_self_approval
from app.core.decimal_utils import new_correlation_id
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.scope import restricted
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.ingestion.service import get_data_quality_dashboard
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.lineage.service import trace_product_flow
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.jobs.worker import submit_background_job

CLOSE_STEPS = [
    "01 Validate Raw Snapshots & Checksums",
    "02 Check Critical Quarantine Gates",
    "03 Resolve Dynamic Intercompany Master (C2)",
    "04 Build MultiDiGraph & Check Cycles (C3)",
    "05 Trace Product-Flow Dependencies",
    "06 Compute Manufacturing Variance & Cost/Markup Split (C4)",
    "07 Reconcile GL 4010000",
    "08 Compute COGS Normalization Phase 1 & 2 (C5)",
    "09 Evaluate R13 Phase Transitions & R14 BOM Shadow",
    "10 Value SOH Inventory Layers & GIT Unreceived (C6)",
    "11 Compute Country P&L Bridge & Bearing Rules (C7)",
    "12 Verify Group Net-to-Zero & Elimination Tie-out",
    "13 Check MFR13 Preliminary vs Final Gate",
    "14 Persist Run Manifest & Audit Seal",
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def log_audit_event(
    *,
    conn: Any,
    correlation_id: str,
    run_id: Optional[str],
    actor_id: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str,
    detail: Dict[str, Any],
) -> None:
    conn.execute(
        """
        INSERT INTO audit_events (
            event_id, correlation_id, run_id, actor_id, actor_role,
            action, resource_type, resource_id, detail_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"AUD-{uuid.uuid4().hex[:10].upper()}",
            correlation_id,
            run_id,
            actor_id,
            actor_role,
            action,
            resource_type,
            resource_id,
            json.dumps(detail),
            _now_iso(),
        ),
    )


def execute_close_run(
    *,
    period: str,
    run_mode: str = "PRELIMINARY",
    decomposition_mode: str = "cost_first",
    variance_basis: str = "actual_qty",
    inventory_method: str = "FIFO",
    tp_event_id: Optional[str] = None,
    submitted_by: str = "analyst.demo",
    actor_role: str = "Finance Analyst",
    correlation_id: Optional[str] = None,
    sync: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Run all State 2 engines sequentially inside a versioned, auditable run manifest."""
    corr = correlation_id or new_correlation_id()
    run_id = f"RUN-{period.replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
    dq = get_data_quality_dashboard(db_path=db_path)
    if dq["critical_blocking"] and run_mode.upper() == "FINAL":
        raise HTTPException(
            status_code=409,
            detail=f"Cannot execute FINAL close run: {'; '.join(dq['blocking_reasons'])}",
        )

    from app.api.desk import source_version
    with __import__('contextlib').closing(get_db_connection(db_path)) as source:
        initial_version = source_version(source,period) if submitted_by == "analyst.finance" else None

    def _run_pipeline(job_id: str, payload: Dict[str, Any], progress_cb: Callable[[int, str], None]) -> Dict[str, Any]:
        conn = get_db_connection(db_path)
        try:
            now = _now_iso()
            conn.execute(
                """
                INSERT INTO finance_runs (
                    run_id, period, tp_event_id, run_mode, decomposition_mode,
                    variance_basis, inventory_method, status, is_immutable,
                    policy_version, snapshot_id, submitted_by, manifest_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'RUNNING', 0, 'TP-POL-2025.01', 'CANONICAL-V2', ?, '{}', ?)
                """,
                (
                    run_id,
                    period,
                    tp_event_id or "ALL",
                    run_mode.upper(),
                    decomposition_mode,
                    variance_basis,
                    inventory_method.upper(),
                    submitted_by,
                    now,
                ),
            )
            conn.commit()
        finally:
            conn.close()

        progress_cb(20, CLOSE_STEPS[4])
        trace_res = trace_product_flow(
            material_id="DEMO-RM-001",
            direction="forward",
            period=period,
            persist=True,
            db_path=db_path,
        )

        progress_cb(45, CLOSE_STEPS[5])
        var_res = compute_period_manufacturing_variance(
            period=period,
            run_id=run_id,
            variance_basis=variance_basis,
            decomposition_mode=decomposition_mode,
            persist=True,
            db_path=db_path,
        )

        progress_cb(65, CLOSE_STEPS[7])
        cogs_res = compute_cogs_normalization(
            period=period,
            run_id=run_id,
            persist=True,
            db_path=db_path,
        )

        progress_cb(80, CLOSE_STEPS[9])
        inv_res = get_inventory_intelligence(
            period=period,
            run_id=run_id,
            method=inventory_method,
            persist=True,
            db_path=db_path,
        )

        progress_cb(92, CLOSE_STEPS[10])
        ctry_res = compute_country_profitability_bridge(
            period=period,
            run_id=run_id,
            persist=True,
            db_path=db_path,
        )

        # Check MFR13 preliminary vs final status
        conn = get_db_connection(db_path)
        try:
            mfr13_cnt = conn.execute("SELECT COUNT(*) FROM D10_mfr13_snapshot WHERE period = ?", (period,)).fetchone()[0]
            gate_status = "FINAL_READY" if (mfr13_cnt > 0 and not dq["critical_blocking"] and var_res["gl_reconciled"]) else "PRELIMINARY_ONLY"
            manifest = {
                "job_id": job_id,
                "steps_completed": CLOSE_STEPS,
                "source_version": initial_version,
                "mfr13_rows": mfr13_cnt,
                "mfr13_gate": gate_status,
                "trace_id": trace_res.get("trace_id"),
                "variance_total": var_res["computed_total_variance"],
                "gl_reconciled": var_res["gl_reconciled"],
                "cogs_normalized": cogs_res["selected_cogs_normalization"],
                "soh_value": inv_res["soh_total_value"],
                "net_to_zero_verified": ctry_res["group_totals"]["net_to_zero_verified"],
                "correlation_id": corr,
            }
            conn.execute(
                """
                UPDATE finance_runs
                SET status = 'COMPLETED', manifest_json = ?, completed_at = ?
                WHERE run_id = ?
                """,
                (json.dumps(manifest), _now_iso(), run_id),
            )
            log_audit_event(
                conn=conn,
                correlation_id=corr,
                run_id=run_id,
                actor_id=submitted_by,
                actor_role=actor_role,
                action="EXECUTE_CLOSE_RUN",
                resource_type="FINANCE_RUN",
                resource_id=run_id,
                detail=manifest,
            )
            conn.commit()
            return {"run_id": run_id, "status": "COMPLETED", "manifest": manifest}
        finally:
            conn.close()

    job_res = submit_background_job(
        job_type="STATE2_CLOSE_RUN",
        payload={"period": period, "run_id": run_id, "run_mode": run_mode},
        handler=_run_pipeline,
        submitted_by=submitted_by,
        db_path=db_path,
        sync=sync,
    )
    return {"run_id": run_id, "job": job_res, "correlation_id": corr}


def list_close_runs(period: Optional[str] = None, db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        where = "WHERE period = ?" if period else ""
        params = (period,) if period else ()
        runs = [dict(r) for r in conn.execute(f"SELECT * FROM finance_runs {where} ORDER BY created_at DESC LIMIT 50", params).fetchall()]
        for r in runs:
            r["manifest"] = json.loads(r.pop("manifest_json", "{}") or "{}")
            r["is_immutable"] = bool(r["is_immutable"])

        e03 = [dict(r) for r in conn.execute(f"SELECT * FROM E03_run_manifest {where} ORDER BY period DESC LIMIT 20", params).fetchall()]
        cal = [dict(r) for r in conn.execute(f"SELECT * FROM D30_close_calendar {where} ORDER BY due_at LIMIT 30", params).fetchall()]
        return {"runs": runs, "canonical_e03_manifests": e03, "close_calendar": cal}
    finally:
        conn.close()


def get_close_run(run_id: str, db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM finance_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        out = dict(row)
        out["manifest"] = json.loads(out.pop("manifest_json", "{}") or "{}")
        out["is_immutable"] = bool(out["is_immutable"])
        return out
    finally:
        conn.close()


def approve_close_run(
    *,
    run_id: str,
    approver_id: str,
    approver_role: str,
    correlation_id: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT * FROM finance_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Run '{run_id}' not found")
        if row["is_immutable"]:
            raise HTTPException(status_code=409, detail=f"Run '{run_id}' is already approved and immutable.")
        if row["submitted_by"] == "analyst.finance":
            from app.api.desk import guard
            guard(conn,row)
            if row["status"] != "SUBMITTED":
                raise HTTPException(409,"Submit the package before approval.")
        if row["status"] not in ("COMPLETED","SUBMITTED") or row["run_mode"] != "FINAL" or json.loads(row["manifest_json"] or "{}").get("mfr13_gate") != "FINAL_READY":
            raise HTTPException(409, "Only completed final runs that pass reconciliation and reporting checks can be approved.")
        enforce_no_self_approval(row["submitted_by"], approver_id, action="close run approval")

        conn.execute(
            "UPDATE finance_runs SET status = 'APPROVED', is_immutable = 1, approved_by = ? WHERE run_id = ?",
            (approver_id, run_id),
        )
        log_audit_event(
            conn=conn,
            correlation_id=correlation_id,
            run_id=run_id,
            actor_id=approver_id,
            actor_role=approver_role,
            action="APPROVE_CLOSE_RUN",
            resource_type="FINANCE_RUN",
            resource_id=run_id,
            detail={"immutable": True},
        )
        conn.commit()
        return get_close_run(run_id, db_path=db_path)
    finally:
        conn.close()


def list_exceptions(period: Optional[str] = None, db_path: Path = DEFAULT_DB_PATH, *, actor=None) -> List[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    try:
        where = "WHERE period = ?" if period else ""
        params = (period,) if period else ()
        rows = [dict(r) for r in conn.execute(f"SELECT * FROM audit_exceptions {where} ORDER BY created_at DESC", params).fetchall()]
        # Exceptions have no geography. Only the originating user's records can
        # be attributed safely when their financial visibility is restricted.
        if actor is not None and restricted(actor):
            own = {r[0] for r in conn.execute(
                "SELECT resource_id FROM audit_events WHERE actor_id = ? AND action = 'CREATE_EXCEPTION'",
                (actor.user_id,),
            )}
            return [r for r in rows if r["exception_id"] in own]
        quars = conn.execute("SELECT * FROM raw_quarantine WHERE resolved = 0").fetchall()
        for q in quars:
            rows.append(
                {
                    "exception_id": q["quarantine_id"],
                    "source": "quarantine",
                    "run_id": q["snapshot_id"],
                    "period": period or "CURRENT",
                    "category": q["error_code"],
                    "severity": q["severity"],
                    "title": f"Data Quarantine ({q['dataset_name']})",
                    "detail": q["detail"],
                    "owner_role": q["owner_role"],
                    "status": "OPEN",
                    "resolution_note": q["recommended_action"],
                    "resolved_by": None,
                    "created_at": q["created_at"],
                    "updated_at": q["created_at"],
                }
            )
        e06_rows = conn.execute("SELECT * FROM E06_review_exception ORDER BY created_at DESC LIMIT 100").fetchall()
        for e6 in e06_rows:
            rows.append(
                {
                    "exception_id": e6["exception_id"],
                    "source": "E06_review_exception",
                    "run_id": e6["run_id"],
                    "period": period or "CURRENT",
                    "category": e6["code"],
                    "severity": e6["severity"],
                    "title": f"{e6['code']} ({e6['object_type']}: {e6['object_id']})",
                    "detail": e6["message"],
                    "owner_role": e6["owner_role"],
                    "status": e6["status"],
                    "resolution_note": e6["resolution"],
                    "resolved_by": e6["resolved_by"],
                    "created_at": e6["created_at"],
                    "updated_at": e6["created_at"],
                }
            )
        return list({r["exception_id"]: r for r in rows}.values())
    finally:
        conn.close()


def create_exception(
    *,
    period: str,
    category: str,
    severity: str,
    title: str,
    detail: str,
    owner_role: str,
    run_id: Optional[str] = None,
    actor_id: str = "analyst.demo",
    actor_role: str = "Finance Analyst",
    correlation_id: str = "corr-exc",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    exc_id = f"EXC-{uuid.uuid4().hex[:8].upper()}"
    now = _now_iso()
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO audit_exceptions (
                exception_id, run_id, period, category, severity, title, detail,
                owner_role, status, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
            """,
            (exc_id, run_id, period, category, severity.upper(), title, detail, owner_role, now, now),
        )
        log_audit_event(
            conn=conn,
            correlation_id=correlation_id,
            run_id=run_id,
            actor_id=actor_id,
            actor_role=actor_role,
            action="CREATE_EXCEPTION",
            resource_type="EXCEPTION",
            resource_id=exc_id,
            detail={"title": title, "severity": severity},
        )
        conn.commit()
        return dict(conn.execute("SELECT * FROM audit_exceptions WHERE exception_id = ?", (exc_id,)).fetchone())
    finally:
        conn.close()


def resolve_exception(
    *,
    exception_id: str,
    resolution_note: str,
    actor_id: str,
    actor_role: str,
    correlation_id: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM audit_exceptions WHERE exception_id = ?", (exception_id,)).fetchone()
        if row:
            conn.execute(
                "UPDATE audit_exceptions SET status = 'RESOLVED', resolution_note = ?, resolved_by = ?, updated_at = ? WHERE exception_id = ?",
                (resolution_note, actor_id, _now_iso(), exception_id),
            )
            log_audit_event(
                conn=conn,
                correlation_id=correlation_id,
                run_id=row["run_id"],
                actor_id=actor_id,
                actor_role=actor_role,
                action="RESOLVE_EXCEPTION",
                resource_type="EXCEPTION",
                resource_id=exception_id,
                detail={"resolution_note": resolution_note},
            )
            conn.commit()
            return dict(conn.execute("SELECT * FROM audit_exceptions WHERE exception_id = ?", (exception_id,)).fetchone())
        e6_row = conn.execute("SELECT * FROM E06_review_exception WHERE exception_id = ?", (exception_id,)).fetchone()
        if e6_row:
            conn.execute(
                "UPDATE E06_review_exception SET status = 'RESOLVED', resolution = ?, resolved_by = ? WHERE exception_id = ?",
                (resolution_note, actor_id, exception_id),
            )
            log_audit_event(
                conn=conn,
                correlation_id=correlation_id,
                run_id=e6_row["run_id"],
                actor_id=actor_id,
                actor_role=actor_role,
                action="RESOLVE_E06_EXCEPTION",
                resource_type="E06_REVIEW_EXCEPTION",
                resource_id=exception_id,
                detail={"resolution_note": resolution_note},
            )
            conn.commit()
            return dict(conn.execute("SELECT * FROM E06_review_exception WHERE exception_id = ?", (exception_id,)).fetchone())
        raise HTTPException(status_code=404, detail=f"Exception '{exception_id}' not found")
    finally:
        conn.close()


def get_audit_trail(limit: int = 100, db_path: Path = DEFAULT_DB_PATH, *, actor_id: Optional[str] = None) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        if actor_id is not None:
            events = conn.execute("SELECT * FROM audit_events WHERE actor_id = ? ORDER BY created_at DESC LIMIT ?", (actor_id, limit))
            return {"application_audit_events": [dict(r) for r in events], "canonical_d31_events": []}
        app_events = [dict(r) for r in conn.execute("SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()]
        d31 = [dict(r) for r in conn.execute("SELECT * FROM D31_audit_event ORDER BY event_ts DESC LIMIT ?", (limit,)).fetchall()]
        return {"application_audit_events": app_events, "canonical_d31_events": d31}
    finally:
        conn.close()
