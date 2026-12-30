"""Reports & Submissions Workspace Service (Screen 10).

Provides:
1. Real backend Reporting Checklist (6 prerequisites derived from live validations & controls).
2. Scoped 7-report enterprise catalog with narrative previews and immutable snapshot exports.
3. Versioned Reporting Package Submission & Finance Controller Review workflow
   (DRAFT -> SUBMITTED -> UNDER_REVIEW -> CHANGES_REQUESTED / RESUBMITTED -> APPROVED),
   with strict RBAC, country isolation, segregation of duties, stale-source detection,
   and immutable historical snapshots.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException

from app.auth.rbac import ActorContext, enforce_country_scope, enforce_no_self_approval
from app.core.decimal_utils import D, ZERO, d_str
from app.core.read_cache import invalidate_read_cache
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.scope import FinanceScope, financial_scope, restricted
from app.domains.orchestration.service import log_audit_event
from app.domains.reporting.report_suite import build_seven_reports_payload
from app.domains.reporting.service import generate_export_bytes


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_fetchone(conn: Any, sql: str, params: tuple = ()) -> Any:
    try:
        return conn.execute(sql, params).fetchone()
    except Exception:
        return None


def ensure_reporting_workspace_tables(conn: Any) -> None:
    """Idempotently create submission, component review, and audit history tables."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS reporting_submissions (
            submission_id TEXT PRIMARY KEY,
            reporting_period TEXT NOT NULL,
            country TEXT NOT NULL,
            entity_scope TEXT NOT NULL,
            currency TEXT NOT NULL,
            submitted_by TEXT NOT NULL,
            submitted_by_name TEXT,
            reviewer_id TEXT,
            reviewer_name TEXT,
            submission_version INTEGER NOT NULL DEFAULT 1,
            calculation_snapshot_id TEXT,
            validation_snapshot_id TEXT,
            source_version TEXT,
            status TEXT NOT NULL DEFAULT 'DRAFT',
            is_immutable INTEGER NOT NULL DEFAULT 0,
            submission_note TEXT,
            review_feedback TEXT,
            parent_submission_id TEXT,
            snapshot_payload_json TEXT,
            approved_report_refs TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL,
            submitted_at TEXT,
            reviewed_at TEXT,
            approved_at TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS submission_component_reviews (
            review_item_id TEXT PRIMARY KEY,
            submission_id TEXT NOT NULL,
            component_key TEXT NOT NULL,
            component_label TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            comment_text TEXT,
            target_page TEXT NOT NULL,
            target_tab INTEGER NOT NULL DEFAULT 0,
            updated_by TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS submission_audit_log (
            audit_id TEXT PRIMARY KEY,
            submission_id TEXT NOT NULL,
            action TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            from_status TEXT,
            to_status TEXT,
            note TEXT,
            created_at TEXT NOT NULL
        )
        """
    )


def _compute_source_version(conn: Any, period: str) -> str:
    from app.api.desk import source_version
    try:
        return str(source_version(conn, period))
    except Exception:
        return hashlib.sha1(f"{period}:live".encode()).hexdigest()[:12]


def _resolve_reviewer(conn: Any, *, submitter_id: str, country: str) -> Dict[str, str]:
    """Dynamically resolve an authorized Finance Controller / Reviewer from DB RBAC tables."""
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT u.user_id, u.display_name, sc.countries_json, r.role_id, r.role_name
            FROM auth_users u
            JOIN auth_user_roles ur ON ur.user_id = u.user_id
            JOIN auth_roles r ON r.role_id = ur.role_id
            JOIN auth_role_permissions rp ON rp.role_id = r.role_id
            LEFT JOIN auth_user_scopes sc ON sc.user_id = u.user_id
            WHERE u.is_active = 1
              AND rp.permission_key = 'financial.normalization.approve'
              AND u.user_id != ?
            ORDER BY CASE r.role_id WHEN 'ROLE-REVIEW' THEN 0 WHEN 'ROLE-RFD' THEN 1 WHEN 'ROLE-CFO' THEN 2 ELSE 3 END, u.user_id
            """,
            (submitter_id,),
        ).fetchall()
    except Exception:
        rows = []
    cty = (country or "ALL").upper()
    for row in rows:
        try:
            allowed = [str(c).upper() for c in json.loads(row["countries_json"] or '["*"]')]
        except Exception:
            allowed = ["*"]
        if "*" in allowed or cty == "ALL" or cty in allowed:
            return {
                "reviewer_id": row["user_id"],
                "reviewer_name": row["display_name"] or row["role_name"],
                "reviewer_role": row["role_name"],
            }
    return {
        "reviewer_id": "review.finance",
        "reviewer_name": "Finance Controller",
        "reviewer_role": "Finance Controller",
    }


def _record_submission_audit(
    conn: Any,
    *,
    submission_id: str,
    action: str,
    actor: ActorContext,
    from_status: Optional[str],
    to_status: Optional[str],
    note: str,
) -> None:
    conn.execute(
        """
        INSERT INTO submission_audit_log (
            audit_id, submission_id, action, actor_id, actor_role,
            from_status, to_status, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"SUBAUD-{uuid.uuid4().hex[:10].upper()}",
            submission_id,
            action,
            actor.user_id,
            actor.role,
            from_status,
            to_status,
            note,
            _now_iso(),
        ),
    )


def _evaluate_reporting_checklist(
    *,
    conn: Any,
    actor: ActorContext,
    period: str,
    country: str,
    currency: str,
    sc: Optional[FinanceScope],
    db_path: Path,
) -> Dict[str, Any]:
    """Derive 6-point reporting checklist strictly from persisted backend validations and controls."""
    cty = (country or "ALL").upper()

    # 1. Manufacturing variance
    from app.domains.finance.variance_engine import compute_period_manufacturing_variance
    from app.domains.finance.variance_attribution_engine import build_period_variance_attribution

    var_res = compute_period_manufacturing_variance(scope=sc, period=period, persist=False, db_path=db_path)
    mv_attr = build_period_variance_attribution(scope=sc, period=period, db_path=db_path)
    unexplained = D(mv_attr["summary"]["unexplained_variance"])
    mv_validated_rows = conn.execute(
        """
        SELECT investigation_id, status, stale_flag
        FROM mv_investigations
        WHERE period = ? AND (? = 'ALL' OR country = ?)
        ORDER BY created_at DESC LIMIT 10
        """,
        (period, cty, cty),
    ).fetchall()
    mv_has_valid = any(str(r["status"]).upper() in ("VALIDATED", "APPROVED") and not r["stale_flag"] for r in mv_validated_rows)
    mv_gl_ok = bool(var_res.get("gl_reconciled", True))
    mv_ready = mv_gl_ok and unexplained == ZERO and mv_has_valid

    # 2. Standard COGS
    from app.domains.normalization.cogs_workspace_service import get_cogs_workspace_overview
    cogs_ov = get_cogs_workspace_overview(actor=actor, period=period, country=cty, currency=currency, scope=sc, db_path=db_path)
    cogs_run = cogs_ov.get("latest_run") or {}
    cogs_elig = cogs_ov.get("eligibility_summary") or {}
    cogs_missing_ref = int(cogs_elig.get("missing_baseline_count") or 0)
    cogs_ready = (
        str(cogs_run.get("status") or "").upper() in ("VALIDATED", "APPROVED")
        and not bool(cogs_run.get("stale_flag"))
        and cogs_missing_ref == 0
    )

    # 3. Inventory & GIT
    from app.domains.inventory.inventory_workspace_service import get_inventory_workspace_overview
    inv_ov = get_inventory_workspace_overview(actor=actor, period=period, country=cty, currency=currency, scope=sc, db_path=db_path)
    inv_run = inv_ov.get("latest_run") or {}
    mfr13_cnt = int(conn.execute("SELECT COUNT(*) FROM D10_mfr13_snapshot WHERE period = ?", (period,)).fetchone()[0])
    inv_ready = (
        str(inv_run.get("status") or "").upper() in ("VALIDATED", "APPROVED")
        and not bool(inv_run.get("stale_flag"))
        and mfr13_cnt > 0
    )

    # 4. Country profitability
    ctry_val = _safe_fetchone(
        conn,
        """
        SELECT validation_id, status, validated_at
        FROM country_profitability_validations
        WHERE period = ? AND (country = ? OR country = 'ALL')
        ORDER BY validated_at DESC LIMIT 1
        """,
        (period, cty),
    )
    ctry_ready = bool(ctry_val and str(ctry_val["status"]).upper() == "VALIDATED")

    # 5. Financial reconciliation
    recon_val = _safe_fetchone(
        conn,
        """
        SELECT validation_id, status, checks_passed, checks_total, validated_at
        FROM reconciliation_validations
        WHERE period = ? AND (country = ? OR country = 'ALL')
        ORDER BY validated_at DESC LIMIT 1
        """,
        (period, cty),
    )
    recon_ready = bool(recon_val and str(recon_val["status"]).upper() == "VALIDATED") and mv_gl_ok

    # 6. Blocking exceptions
    from app.domains.workflows.exceptions_workspace_service import get_exceptions_workspace
    exc_ws = get_exceptions_workspace(actor=actor, period=period, country=cty, currency=currency, db_path=db_path)
    blocking_cnt = int(exc_ws["summary"].get("blocking_count") or 0)
    open_cnt = int(exc_ws["summary"].get("open_count") or 0)
    exc_ready = blocking_cnt == 0

    def _fmt_ccy(val: Any) -> str:
        try:
            num = D(str(val or "0"))
            sym = "$" if currency == "USD" else f"{currency} "
            return f"-{sym}{abs(num):,.2f}" if num < ZERO else f"{sym}{num:,.2f}"
        except Exception:
            return str(val or "0.00")

    def _nice_word(val: Any, fallback: str) -> str:
        s = str(val or "").strip()
        if not s:
            return fallback
        return s.replace("_", " ").lower().capitalize()

    items = [
        {
            "key": "variance",
            "label": "Manufacturing variance",
            "completed": mv_ready,
            "status_text": "Required checks completed" if mv_ready else (
                "GL reconciliation outside tolerance" if not mv_gl_ok
                else f"Unexplained residual ({_fmt_ccy(unexplained)})" if unexplained != ZERO
                else "Validation pending"
            ),
            "evidence_detail": f"Total variance {_fmt_ccy(var_res['computed_total_variance'])} · GL diff {_fmt_ccy(var_res['computed_vs_gl_diff'])}",
            "target_page": "variance",
            "target_tab": 0 if mv_gl_ok else 1,
            "action_label": "Review variance" if mv_ready else "Complete variance validation",
        },
        {
            "key": "cogs",
            "label": "Standard COGS",
            "completed": cogs_ready,
            "status_text": "Required checks completed" if cogs_ready else (
                f"{cogs_missing_ref} SKU(s) missing ACC baseline" if cogs_missing_ref > 0
                else "Recalculation required (stale)" if cogs_run.get("stale_flag")
                else "Validation pending"
            ),
            "evidence_detail": f"{_nice_word(cogs_run.get('active_phase') or 'PHASE_1', 'Phase 1')} · {_nice_word(cogs_run.get('status'), 'Draft')}",
            "target_page": "cogs",
            "target_tab": 0,
            "action_label": "View COGS" if cogs_ready else "Complete COGS validation",
        },
        {
            "key": "inventory",
            "label": "Inventory & GIT",
            "completed": inv_ready,
            "status_text": "Required checks completed" if inv_ready else (
                "MFR13 snapshot pending" if mfr13_cnt == 0
                else "Recalculation required (stale)" if inv_run.get("stale_flag")
                else "Validation pending"
            ),
            "evidence_detail": f"MFR13 lines: {mfr13_cnt} · {_nice_word(inv_run.get('status'), 'Preliminary')}",
            "target_page": "inventory",
            "target_tab": 0 if mfr13_cnt > 0 else 1,
            "action_label": "View inventory" if inv_ready else "Validate Inventory & GIT",
        },
        {
            "key": "country",
            "label": "Country profitability",
            "completed": ctry_ready,
            "status_text": "Required checks completed" if ctry_ready else "Validation pending",
            "evidence_detail": f"Validation {ctry_val['validation_id']}" if ctry_val else "Attribution awaiting validation",
            "target_page": "country",
            "target_tab": 0,
            "action_label": "View profitability" if ctry_ready else "Validate Country Profitability",
        },
        {
            "key": "reconciliation",
            "label": "Financial reconciliation",
            "completed": recon_ready,
            "status_text": "Required checks completed" if recon_ready else "Validation pending",
            "evidence_detail": (
                f"{recon_val['checks_passed']} of {recon_val['checks_total']} checks validated"
                if recon_val else "Reconciliation sign-off pending"
            ),
            "target_page": "reconciliation",
            "target_tab": 0,
            "action_label": "View reconciliation" if recon_ready else "Complete reconciliation",
        },
        {
            "key": "exceptions",
            "label": "Blocking exceptions",
            "completed": exc_ready,
            "status_text": "Required checks completed" if exc_ready else f"{blocking_cnt} blocking issue(s) open",
            "evidence_detail": f"{open_cnt} total open · {blocking_cnt} blocking submission",
            "target_page": "exceptions",
            "target_tab": 0,
            "action_label": "View exceptions" if exc_ready else "Resolve blocking issue",
        },
    ]

    completed_count = sum(1 for i in items if i["completed"])
    incomplete = [i for i in items if not i["completed"]]
    # Prioritize blocking exceptions first if any
    recommended_next = next((i for i in incomplete if i["key"] == "exceptions"), incomplete[0] if incomplete else None)
    ready_for_submission = completed_count == len(items)

    return {
        "items": items,
        "completed_count": completed_count,
        "total_count": len(items),
        "ready_for_submission": ready_for_submission,
        "blocking_exceptions_count": blocking_cnt,
        "recommended_next": recommended_next,
        "checklist_snapshot_id": f"CHK-{hashlib.sha1(json.dumps([(i['key'], i['completed']) for i in items]).encode()).hexdigest()[:8].upper()}",
    }


def _build_reports_cards(
    *,
    pack: Dict[str, Any],
    checklist: Dict[str, Any],
    latest_sub: Optional[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Build executive narrative cards wrapping the 7 SME reports (no spreadsheet dump on landing)."""
    reps = pack["reports"]
    meta = pack["metadata"]
    ccy = pack["currency"]
    is_approved_pack = bool(latest_sub and str(latest_sub["status"]).upper() == "APPROVED")
    chk_map = {c["key"]: c["completed"] for c in checklist["items"]}

    def _status(ok: bool) -> str:
        if is_approved_pack:
            return "Approved"
        return "Validated" if ok else "Draft"

    var_s = reps["mfg_variance"]["summary"]
    cogs_s = reps["cogs_normalization"]["summary"]
    inv_s = reps["inventory_normalization"]["summary"]
    ctry_s = reps["monthly_gp_bridge"]["summary"]

    def _famt(v: Any) -> str:
        try:
            n = D(str(v or "0"))
            sym = "$" if ccy == "USD" else f"{ccy} "
            return f"-{sym}{abs(n):,.2f}" if n < ZERO else f"{sym}{n:,.2f}"
        except Exception:
            return str(v or "0.00")

    cards = [
        {
            "report_key": "mfg_variance",
            "title": "Manufacturing Variance",
            "official_title": reps["mfg_variance"]["title"],
            "status": _status(chk_map.get("variance", False)),
            "headline_label": "Total manufacturing variance",
            "headline_value": var_s.get("computed_total_variance", "0.00"),
            "currency": ccy,
            "narrative": (
                f"GL 4010000 balance {_famt(var_s.get('gl_4010000_total'))} vs computed attribution "
                f"(difference {_famt(var_s.get('computed_vs_gl_diff'))})."
            ),
            "metrics": [
                {"label": "Computed variance", "value": var_s.get("computed_total_variance")},
                {"label": "GL 4010000 total", "value": var_s.get("gl_4010000_total")},
                {"label": "GL difference", "value": var_s.get("computed_vs_gl_diff")},
            ],
            "row_count": len(reps["mfg_variance"].get("rows") or []),
            "rows": reps["mfg_variance"].get("rows") or [],
            "target_page": "variance",
        },
        {
            "report_key": "cogs_normalization",
            "title": "Standard COGS Normalization",
            "official_title": reps["cogs_normalization"]["title"],
            "status": _status(chk_map.get("cogs", False)),
            "headline_label": "Selected COGS adjustment",
            "headline_value": cogs_s.get("selected_cogs_normalization", "0.00"),
            "currency": ccy,
            "narrative": (
                f"Phase 1 ACC basis {_famt(cogs_s.get('phase1_acc_total'))} vs Phase 2 consumption "
                f"basis {_famt(cogs_s.get('phase2_consumption_total'))}."
            ),
            "metrics": [
                {"label": "Selected normalization", "value": cogs_s.get("selected_cogs_normalization")},
                {"label": "Phase 1 ACC basis", "value": cogs_s.get("phase1_acc_total")},
                {"label": "Phase 2 consumption", "value": cogs_s.get("phase2_consumption_total")},
            ],
            "row_count": len(reps["cogs_normalization"].get("rows") or []),
            "rows": reps["cogs_normalization"].get("rows") or [],
            "target_page": "cogs",
        },
        {
            "report_key": "inventory_normalization",
            "title": "Inventory & GIT",
            "official_title": reps["inventory_normalization"]["title"],
            "status": _status(chk_map.get("inventory", False)),
            "headline_label": "Remaining SOH TP reserve",
            "headline_value": inv_s.get("soh_tp_premium_reserve", "0.00"),
            "currency": ccy,
            "narrative": (
                f"Closing stock-on-hand valuation {_famt(inv_s.get('soh_total_value'))} across FIFO and weighted-average layers."
            ),
            "metrics": [
                {"label": "SOH total value", "value": inv_s.get("soh_total_value")},
                {"label": "SOH TP reserve", "value": inv_s.get("soh_tp_premium_reserve")},
            ],
            "row_count": len(reps["inventory_normalization"].get("rows") or []),
            "rows": reps["inventory_normalization"].get("rows") or [],
            "target_page": "inventory",
        },
        {
            "report_key": "monthly_gp_bridge",
            "title": "Country Profitability",
            "official_title": reps["monthly_gp_bridge"]["title"],
            "status": _status(chk_map.get("country", False)),
            "headline_label": "Normalized gross profit",
            "headline_value": ctry_s.get("total_normalized_profit", "0.00"),
            "currency": ccy,
            "narrative": (
                f"Reported profit {_famt(ctry_s.get('total_reported_profit'))} with net TP adjustment "
                f"{_famt(ctry_s.get('net_tp_adjustment'))} and non-eliminable duties preserved."
            ),
            "metrics": [
                {"label": "Reported profit", "value": ctry_s.get("total_reported_profit")},
                {"label": "Net TP adjustment", "value": ctry_s.get("net_tp_adjustment")},
                {"label": "Normalized profit", "value": ctry_s.get("total_normalized_profit")},
            ],
            "row_count": len(reps["monthly_gp_bridge"].get("rows") or []),
            "rows": reps["monthly_gp_bridge"].get("rows") or [],
            "target_page": "country",
        },
        {
            "report_key": "ic_sales",
            "title": "Transfer Pricing Impact",
            "official_title": reps["ic_sales"]["title"],
            "status": "Approved" if is_approved_pack else "Validated",
            "headline_label": "Intercompany billing lines",
            "headline_value": str(len(reps["ic_sales"].get("rows") or [])),
            "currency": None,
            "narrative": "Affected intercompany markups, billings, materials, and customs duties within authorized entity scope.",
            "metrics": [
                {"label": "Authorized billings", "value": len(reps["ic_sales"].get("rows") or [])},
                {"label": "Currency", "value": ccy},
            ],
            "row_count": len(reps["ic_sales"].get("rows") or []),
            "rows": reps["ic_sales"].get("rows") or [],
            "target_page": "policies",
        },
        {
            "report_key": "rm_to_fg_flow",
            "title": "Product-Flow Traceability Matrix",
            "official_title": reps["rm_to_fg_flow"]["title"],
            "status": "Approved" if is_approved_pack else "Validated",
            "headline_label": "Linked RM-to-FG paths",
            "headline_value": str(len(reps["rm_to_fg_flow"].get("rows") or [])),
            "currency": None,
            "narrative": "End-to-end raw material batch genealogy linking intercompany receipts to semi-finished and finished sales.",
            "metrics": [
                {"label": "Traced lineage paths", "value": len(reps["rm_to_fg_flow"].get("rows") or [])},
            ],
            "row_count": len(reps["rm_to_fg_flow"].get("rows") or []),
            "rows": reps["rm_to_fg_flow"].get("rows") or [],
            "target_page": "impact",
        },
        {
            "report_key": "forecast_optimization",
            "title": "Forecast & Audit Reference",
            "official_title": reps["forecast_optimization"]["title"],
            "status": "Updated",
            "headline_label": "Forecast comparison records",
            "headline_value": str(len(reps["forecast_optimization"].get("rows") or [])),
            "currency": None,
            "narrative": f"Planning comparison, calculation metadata ({meta.get('run_status')}), and exception audit summary.",
            "metrics": [
                {"label": "Forecast comparisons", "value": len(reps["forecast_optimization"].get("rows") or [])},
                {"label": "Methodology", "value": meta.get("methodology_version")},
            ],
            "row_count": len(reps["forecast_optimization"].get("rows") or []),
            "rows": reps["forecast_optimization"].get("rows") or [],
            "target_page": "forecast",
        },
    ]
    return cards


def get_reports_workspace_overview(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    submission_id: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Return full 3-tab Reports & Submissions payload scoped to actor and geography."""
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)

    conn = get_db_connection(db_path)
    try:
        ensure_reporting_workspace_tables(conn)
        checklist = _evaluate_reporting_checklist(
            conn=conn, actor=actor, period=period, country=cty, currency=tc, sc=sc, db_path=db_path
        )
        live_src_ver = _compute_source_version(conn, period)
        reviewer = _resolve_reviewer(conn, submitter_id=actor.user_id, country=cty)

        # Query submissions scoped to period & authorized geography
        sub_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM reporting_submissions
                WHERE reporting_period = ?
                ORDER BY submission_version DESC, created_at DESC
                """,
                (period,),
            ).fetchall()
        ]
        # Scope filter submissions
        scoped_subs: List[Dict[str, Any]] = []
        for s in sub_rows:
            s_cty = (s.get("country") or "ALL").upper()
            if s_cty != "ALL" and not actor.is_country_allowed(s_cty):
                continue
            if cty != "ALL" and s_cty != "ALL" and s_cty != cty:
                continue
            s["is_stale"] = (
                s.get("source_version") not in (None, live_src_ver)
                and str(s["status"]).upper() != "APPROVED"
            )
            s["components"] = [
                dict(cr)
                for cr in conn.execute(
                    "SELECT * FROM submission_component_reviews WHERE submission_id = ? ORDER BY updated_at DESC",
                    (s["submission_id"],),
                ).fetchall()
            ]
            s["audit_log"] = [
                dict(al)
                for al in conn.execute(
                    "SELECT * FROM submission_audit_log WHERE submission_id = ? ORDER BY created_at DESC LIMIT 30",
                    (s["submission_id"],),
                ).fetchall()
            ]
            s.pop("snapshot_payload_json", None)
            scoped_subs.append(s)

        active_sub = None
        if submission_id:
            active_sub = next((x for x in scoped_subs if x["submission_id"] == submission_id), None)
        if not active_sub:
            active_sub = next((x for x in scoped_subs if x["status"] != "SUPERSEDED"), scoped_subs[0] if scoped_subs else None)

        # If viewing an immutable APPROVED or SUBMITTED snapshot, load its frozen report numbers!
        frozen_pack = None
        if active_sub and str(active_sub["status"]).upper() in ("APPROVED", "SUBMITTED", "UNDER_REVIEW", "RESUBMITTED"):
            snap_row = conn.execute(
                "SELECT snapshot_payload_json FROM reporting_submissions WHERE submission_id = ?",
                (active_sub["submission_id"],),
            ).fetchone()
            if snap_row and snap_row["snapshot_payload_json"]:
                try:
                    frozen_pack = json.loads(snap_row["snapshot_payload_json"])
                except Exception:
                    frozen_pack = None

        if frozen_pack:
            pack = frozen_pack
        else:
            run_id = active_sub.get("calculation_snapshot_id") if active_sub else None
            pack = build_seven_reports_payload(period=period, run_id=run_id, scope=sc, currency=tc, db_path=db_path)

        report_cards = _build_reports_cards(pack=pack, checklist=checklist, latest_sub=active_sub)

        # Grounded AI reporting narrative
        ai_summary = {
            "readiness_summary": (
                "All 6 reporting prerequisites are validated and ready for Finance Controller submission."
                if checklist["ready_for_submission"]
                else f"{checklist['completed_count']} of {checklist['total_count']} prerequisites completed. Next: {checklist['recommended_next']['label']} ({checklist['recommended_next']['status_text']})."
            ),
            "submission_guidance": (
                f"Controller requested corrections on {active_sub['submission_version']}: {active_sub.get('review_feedback')}"
                if active_sub and active_sub["status"] == "CHANGES_REQUESTED"
                else "Once submitted, the calculation snapshot is locked for review. Statutory SAP posting remains a separate governed workflow."
            ),
        }

        return {
            "scope": {
                "period": period,
                "country": cty,
                "currency": tc,
                "is_restricted": restricted(actor),
                "source_version": live_src_ver,
            },
            "checklist": checklist,
            "metadata": pack["metadata"],
            "reports": report_cards,
            "assigned_reviewer": reviewer,
            "active_submission": active_sub,
            "submissions": scoped_subs,
            "ai_summary": ai_summary,
        }
    finally:
        conn.close()


def get_submission_snapshot_detail(
    *,
    actor: ActorContext,
    submission_id: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Retrieve a specific historical or approved submission snapshot + comparison against its parent version."""
    conn = get_db_connection(db_path)
    try:
        ensure_reporting_workspace_tables(conn)
        row = conn.execute("SELECT * FROM reporting_submissions WHERE submission_id = ?", (submission_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Submission '{submission_id}' not found.")
        sub = dict(row)
        s_cty = (sub.get("country") or "ALL").upper()
        if s_cty != "ALL":
            enforce_country_scope(actor, s_cty)
        snap = json.loads(sub.pop("snapshot_payload_json") or "{}")
        parent_diff = None
        if sub.get("parent_submission_id"):
            p_row = conn.execute(
                "SELECT submission_id, submission_version, status, snapshot_payload_json FROM reporting_submissions WHERE submission_id = ?",
                (sub["parent_submission_id"],),
            ).fetchone()
            if p_row and p_row["snapshot_payload_json"]:
                p_snap = json.loads(p_row["snapshot_payload_json"])
                cur_reps = snap.get("reports", {})
                par_reps = p_snap.get("reports", {})
                parent_diff = {
                    "parent_version": p_row["submission_version"],
                    "variance_before": par_reps.get("mfg_variance", {}).get("summary", {}).get("computed_total_variance"),
                    "variance_after": cur_reps.get("mfg_variance", {}).get("summary", {}).get("computed_total_variance"),
                    "cogs_before": par_reps.get("cogs_normalization", {}).get("summary", {}).get("selected_cogs_normalization"),
                    "cogs_after": cur_reps.get("cogs_normalization", {}).get("summary", {}).get("selected_cogs_normalization"),
                    "normalized_profit_before": par_reps.get("monthly_gp_bridge", {}).get("summary", {}).get("total_normalized_profit"),
                    "normalized_profit_after": cur_reps.get("monthly_gp_bridge", {}).get("summary", {}).get("total_normalized_profit"),
                }
        return {
            "submission": sub,
            "metadata": snap.get("metadata", {}),
            "reports": snap.get("reports", {}),
            "parent_comparison": parent_diff,
        }
    finally:
        conn.close()


def submit_reporting_package(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    submission_note: str = "",
    parent_submission_id: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Validate prerequisites, lock calculation snapshot, and formally submit package to Finance Controller."""
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)

    conn = get_db_connection(db_path)
    try:
        ensure_reporting_workspace_tables(conn)
        checklist = _evaluate_reporting_checklist(
            conn=conn, actor=actor, period=period, country=cty, currency=tc, sc=sc, db_path=db_path
        )
        if not checklist["ready_for_submission"]:
            incomplete_labels = [i["label"] for i in checklist["items"] if not i["completed"]]
            raise HTTPException(
                status_code=409,
                detail=f"Cannot submit reporting package yet. Complete: {', '.join(incomplete_labels)}.",
            )

        # Prevent duplicate active submission unless resubmitting after CHANGES_REQUESTED
        active = conn.execute(
            """
            SELECT submission_id, status FROM reporting_submissions
            WHERE reporting_period = ? AND country = ? AND status IN ('SUBMITTED', 'UNDER_REVIEW', 'RESUBMITTED')
            ORDER BY submission_version DESC LIMIT 1
            """,
            (period, cty),
        ).fetchone()
        if active:
            raise HTTPException(
                status_code=409,
                detail=f"Submission {active['submission_id']} is already {active['status']} and awaiting Controller review.",
            )

        max_ver_row = conn.execute(
            "SELECT COALESCE(MAX(submission_version), 0) AS mv FROM reporting_submissions WHERE reporting_period = ? AND country = ?",
            (period, cty),
        ).fetchone()
        next_ver = int(max_ver_row["mv"] or 0) + 1
        src_ver = _compute_source_version(conn, period)
        reviewer = _resolve_reviewer(conn, submitter_id=actor.user_id, country=cty)

        # Create/record immutable calculation snapshot in finance_runs + freeze 7 reports payload
        calc_run_id = f"RUN-SUB-{period.replace('-', '')}-V{next_ver}-{uuid.uuid4().hex[:5].upper()}"
        sub_id = f"SUB-{period.replace('-', '')}-{cty}-V{next_ver}-{uuid.uuid4().hex[:4].upper()}"
        is_resubmit = False
        if parent_submission_id:
            prev = conn.execute(
                "SELECT submission_id, status FROM reporting_submissions WHERE submission_id = ?",
                (parent_submission_id,),
            ).fetchone()
            if prev and prev["status"] == "CHANGES_REQUESTED":
                is_resubmit = True
                conn.execute(
                    "UPDATE reporting_submissions SET status = 'SUPERSEDED', is_immutable = 1, updated_at = ? WHERE submission_id = ?",
                    (_now_iso(), parent_submission_id),
                )
        else:
            prev_chg = conn.execute(
                """
                SELECT submission_id FROM reporting_submissions
                WHERE reporting_period = ? AND country = ? AND status = 'CHANGES_REQUESTED'
                ORDER BY submission_version DESC LIMIT 1
                """,
                (period, cty),
            ).fetchone()
            if prev_chg:
                parent_submission_id = prev_chg["submission_id"]
                is_resubmit = True
                conn.execute(
                    "UPDATE reporting_submissions SET status = 'SUPERSEDED', is_immutable = 1, updated_at = ? WHERE submission_id = ?",
                    (_now_iso(), parent_submission_id),
                )

        new_status = "RESUBMITTED" if is_resubmit else "SUBMITTED"
        frozen_pack = build_seven_reports_payload(
            period=period,
            run_id=calc_run_id,
            scope=sc,
            currency=tc,
            watermark=f"SUBMITTED VERSION {next_ver} - PENDING CONTROLLER APPROVAL",
            db_path=db_path,
        )
        frozen_pack["metadata"]["run_status"] = new_status
        frozen_pack["metadata"]["submission_id"] = sub_id
        frozen_pack["metadata"]["submission_version"] = next_ver

        now = _now_iso()
        conn.execute(
            """
            INSERT INTO finance_runs (
                run_id, period, tp_event_id, run_mode, decomposition_mode,
                variance_basis, inventory_method, status, is_immutable,
                policy_version, snapshot_id, submitted_by, manifest_json, created_at
            ) VALUES (?, ?, 'ALL', 'FINAL', 'cost_first', 'actual_qty', 'FIFO', 'SUBMITTED', 1, 'TP-POL-2025.01', 'CANONICAL-V2', ?, ?, ?)
            """,
            (
                calc_run_id,
                period,
                actor.user_id,
                json.dumps({"submission_id": sub_id, "source_version": src_ver, "gl_reconciled": True, "net_to_zero_verified": True, "mfr13_gate": "FINAL_READY"}),
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO reporting_submissions (
                submission_id, reporting_period, country, entity_scope, currency,
                submitted_by, submitted_by_name, reviewer_id, reviewer_name,
                submission_version, calculation_snapshot_id, validation_snapshot_id,
                source_version, status, is_immutable, submission_note,
                parent_submission_id, snapshot_payload_json, approved_report_refs,
                created_at, submitted_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, '[]', ?, ?, ?)
            """,
            (
                sub_id, period, cty, ",".join(sorted(sc.entities)), tc,
                actor.user_id, actor.display_name, reviewer["reviewer_id"], reviewer["reviewer_name"],
                next_ver, calc_run_id, checklist["checklist_snapshot_id"],
                src_ver, new_status, submission_note.strip() or f"Submitted Version {next_ver} for Controller review.",
                parent_submission_id, json.dumps(frozen_pack), now, now, now,
            ),
        )

        # Initialize component review trackers
        for item in checklist["items"]:
            conn.execute(
                """
                INSERT INTO submission_component_reviews (
                    review_item_id, submission_id, component_key, component_label,
                    status, target_page, target_tab, updated_by, updated_at
                ) VALUES (?, ?, ?, ?, 'PENDING', ?, ?, ?, ?)
                """,
                (
                    f"CREV-{uuid.uuid4().hex[:8].upper()}",
                    sub_id,
                    item["key"],
                    item["label"],
                    item["target_page"],
                    item["target_tab"],
                    actor.user_id,
                    now,
                ),
            )

        _record_submission_audit(
            conn,
            submission_id=sub_id,
            action=new_status,
            actor=actor,
            from_status="DRAFT",
            to_status=new_status,
            note=submission_note.strip() or f"Version {next_ver} submitted to {reviewer['reviewer_name']}.",
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=calc_run_id,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="SUBMIT_REPORTING_PACKAGE",
            resource_type="REPORTING_SUBMISSION",
            resource_id=sub_id,
            detail={"version": next_ver, "country": cty, "reviewer_id": reviewer["reviewer_id"]},
        )
        conn.commit()
    finally:
        conn.close()

    invalidate_read_cache()
    return get_reports_workspace_overview(actor=actor, period=period, country=cty, currency=tc, submission_id=sub_id, db_path=db_path)


def review_reporting_submission(
    *,
    actor: ActorContext,
    submission_id: str,
    decision: str,
    feedback: str = "",
    component_decisions: Optional[List[Dict[str, str]]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Finance Controller review workflow: START_REVIEW, REQUEST_CHANGES, or APPROVE (with SoD)."""
    dec = str(decision or "").upper()
    if dec not in ("START_REVIEW", "REQUEST_CHANGES", "APPROVE"):
        raise HTTPException(status_code=422, detail="decision must be START_REVIEW, REQUEST_CHANGES, or APPROVE")

    conn = get_db_connection(db_path)
    try:
        ensure_reporting_workspace_tables(conn)
        row = conn.execute("SELECT * FROM reporting_submissions WHERE submission_id = ?", (submission_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Submission '{submission_id}' not found.")
        sub = dict(row)
        cty = (sub.get("country") or "ALL").upper()
        if cty != "ALL":
            enforce_country_scope(actor, cty)

        # Enforce Segregation of Duties: Analyst cannot approve or formally review own submission!
        enforce_no_self_approval(sub["submitted_by"], actor.user_id, action="reporting package review")

        if sub["status"] == "APPROVED":
            raise HTTPException(status_code=409, detail="Submission is already approved and permanently locked.")
        if sub["status"] == "SUPERSEDED":
            raise HTTPException(status_code=409, detail="Superseded submissions cannot be modified.")

        now = _now_iso()
        prev_status = sub["status"]
        period = sub["reporting_period"]
        tc = sub["currency"]

        if dec == "START_REVIEW":
            new_status = "UNDER_REVIEW"
            conn.execute(
                "UPDATE reporting_submissions SET status = ?, reviewed_at = ?, updated_at = ? WHERE submission_id = ?",
                (new_status, now, now, submission_id),
            )
            _record_submission_audit(
                conn, submission_id=submission_id, action="START_REVIEW", actor=actor,
                from_status=prev_status, to_status=new_status, note="Controller opened reporting package review.",
            )
        elif dec == "REQUEST_CHANGES":
            if not feedback.strip() and not component_decisions:
                raise HTTPException(status_code=422, detail="Provide Controller feedback explaining requested corrections.")
            new_status = "CHANGES_REQUESTED"
            conn.execute(
                "UPDATE reporting_submissions SET status = ?, review_feedback = ?, reviewed_at = ?, updated_at = ? WHERE submission_id = ?",
                (new_status, feedback.strip(), now, now, submission_id),
            )
            # Apply component-level ACCEPTED vs CORRECTION_REQUESTED decisions
            corr_labels: List[str] = []
            for cd in (component_decisions or []):
                ckey = cd.get("component_key")
                cst = str(cd.get("status") or "ACCEPTED").upper()
                ccmt = cd.get("comment_text", "")
                if ckey:
                    conn.execute(
                        """
                        UPDATE submission_component_reviews
                        SET status = ?, comment_text = ?, updated_by = ?, updated_at = ?
                        WHERE submission_id = ? AND component_key = ?
                        """,
                        (cst, ccmt, actor.user_id, now, submission_id, ckey),
                    )
                    if cst == "CORRECTION_REQUESTED":
                        corr_labels.append(ckey)

            # Create actionable blocking exception so Analyst Workspace & Exceptions surface feedback immediately
            exc_id = f"EXC-REV-{uuid.uuid4().hex[:6].upper()}"
            conn.execute(
                """
                INSERT INTO audit_exceptions (
                    exception_id, run_id, period, category, severity, title, detail,
                    owner_role, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'CONTROLLER_REVIEW', 'CRITICAL', ?, ?, 'Finance Analyst', 'OPEN', ?, ?)
                """,
                (
                    exc_id,
                    sub.get("calculation_snapshot_id"),
                    period,
                    f"Controller requested corrections on Version {sub['submission_version']}",
                    feedback.strip() or f"Requested changes on: {', '.join(corr_labels) or 'reporting package'}",
                    now,
                    now,
                ),
            )
            if sub.get("calculation_snapshot_id"):
                conn.execute(
                    "UPDATE finance_runs SET status = 'RETURNED' WHERE run_id = ?",
                    (sub["calculation_snapshot_id"],),
                )
            _record_submission_audit(
                conn, submission_id=submission_id, action="REQUEST_CHANGES", actor=actor,
                from_status=prev_status, to_status=new_status, note=feedback.strip() or "Changes requested.",
            )
        else:  # APPROVE
            sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)
            checklist = _evaluate_reporting_checklist(
                conn=conn, actor=actor, period=period, country=cty, currency=tc, sc=sc, db_path=db_path
            )
            if not checklist["ready_for_submission"]:
                raise HTTPException(status_code=409, detail="All reporting checklist prerequisites and blocking exceptions must pass before approval.")

            new_status = "APPROVED"
            snap = json.loads(sub.get("snapshot_payload_json") or "{}")
            if snap.get("metadata"):
                snap["metadata"]["run_status"] = "APPROVED_FINAL"
                snap["metadata"]["watermark"] = f"APPROVED FINAL RECORD · VERSION {sub['submission_version']}"
            approved_refs = list((snap.get("reports") or {}).keys())

            conn.execute(
                """
                UPDATE reporting_submissions
                SET status = 'APPROVED', is_immutable = 1, review_feedback = ?,
                    approved_at = ?, reviewed_at = ?, approved_report_refs = ?,
                    snapshot_payload_json = ?, updated_at = ?
                WHERE submission_id = ?
                """,
                (
                    feedback.strip() or "Approved by Finance Controller.",
                    now, now, json.dumps(approved_refs),
                    json.dumps(snap), now, submission_id,
                ),
            )
            conn.execute(
                """
                UPDATE submission_component_reviews
                SET status = 'ACCEPTED', updated_by = ?, updated_at = ?
                WHERE submission_id = ? AND status = 'PENDING'
                """,
                (actor.user_id, now, submission_id),
            )
            if sub.get("calculation_snapshot_id"):
                conn.execute(
                    "UPDATE finance_runs SET status = 'APPROVED', is_immutable = 1, approved_by = ?, approved_at = ? WHERE run_id = ?",
                    (actor.user_id, now, sub["calculation_snapshot_id"]),
                )
            # Clear open CONTROLLER_REVIEW exceptions linked to prior versions in this scope
            conn.execute(
                "UPDATE audit_exceptions SET status = 'RESOLVED', resolved_by = ?, resolution_note = ?, updated_at = ? WHERE period = ? AND category = 'CONTROLLER_REVIEW' AND status = 'OPEN'",
                (actor.user_id, f"Approved package {submission_id}", now, period),
            )
            _record_submission_audit(
                conn, submission_id=submission_id, action="APPROVED", actor=actor,
                from_status=prev_status, to_status="APPROVED", note=feedback.strip() or f"Version {sub['submission_version']} approved and locked.",
            )

        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=sub.get("calculation_snapshot_id"),
            actor_id=actor.user_id,
            actor_role=actor.role,
            action=f"SUBMISSION_{dec}",
            resource_type="REPORTING_SUBMISSION",
            resource_id=submission_id,
            detail={"decision": dec, "feedback": feedback.strip()},
        )
        conn.commit()
    finally:
        conn.close()

    invalidate_read_cache()
    return get_reports_workspace_overview(actor=actor, period=period, country=cty, currency=tc, submission_id=submission_id, db_path=db_path)


def export_scoped_report_file(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    fmt: str = "pdf",
    submission_id: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Generate RBAC- and geography-scoped PDF/XLSX_SUITE/CSV export, preserving frozen approved snapshots."""
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)

    run_id = None
    conn = get_db_connection(db_path)
    try:
        ensure_reporting_workspace_tables(conn)
        if submission_id:
            row = conn.execute("SELECT * FROM reporting_submissions WHERE submission_id = ?", (submission_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail=f"Submission '{submission_id}' not found.")
            s_cty = (row["country"] or "ALL").upper()
            if s_cty != "ALL":
                enforce_country_scope(actor, s_cty)
            run_id = row["calculation_snapshot_id"]
            _record_submission_audit(
                conn, submission_id=submission_id, action=f"EXPORT_{fmt.upper()}", actor=actor,
                from_status=row["status"], to_status=row["status"], note=f"Exported {fmt.upper()} in {tc} ({cty}).",
            )
            conn.commit()
    finally:
        conn.close()

    allowed_countries = list(actor.allowed_countries) if cty == "ALL" else [cty]
    return generate_export_bytes(
        period=period,
        run_id=run_id,
        fmt=fmt,
        currency=tc,
        allowed_countries=allowed_countries,
        scope=sc,
        allowed_entities=list(actor.allowed_entities),
        db_path=db_path,
    )
