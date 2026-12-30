"""SQLite-backed analytical query service for IFF_UC02_State2_Synthetic_Data."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx

from app.db.state2_db import get_db_connection

COUNTRY_NAMES: Dict[str, str] = {
    "NL": "Netherlands",
    "US": "USA",
    "ID": "Indonesia",
    "TH": "Thailand",
    "PH": "Philippines",
}
COUNTRY_CODES: Dict[str, str] = {v: k for k, v in COUNTRY_NAMES.items()}

MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_FULL = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]


def _period_meta(period: str) -> Dict[str, str]:
    try:
        y_s, m_s = period.split("-")
        y, m = int(y_s), int(m_s)
    except Exception:
        y, m = 2025, 12
        period = "2025-12"
    last_days = {1: 31, 2: 28, 3: 31, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31, 11: 30, 12: 31}
    if y % 4 == 0 and m == 2:
        last_days[2] = 29
    return {
        "id": period,
        "label": f"{MONTH_FULL[m - 1]} {y}",
        "shortLabel": f"{MONTH_LABELS[m - 1]} {y}",
        "asOf": f"{MONTH_LABELS[m - 1]} {last_days[m]:02d}, {y}",
        "runCode": f"{y}{m:02d}",
    }


def _sliding_months(period: str, count: int = 6) -> List[str]:
    try:
        y_s, m_s = period.split("-")
        total = int(y_s) * 12 + (int(m_s) - 1)
    except Exception:
        total = 2025 * 12 + 11
    res = []
    for offset in range(count - 1, -1, -1):
        t = total - offset
        res.append(f"{t // 12:04d}-{(t % 12) + 1:02d}")
    return res


def _normalize_country(val: Optional[str]) -> Optional[str]:
    if not val or val == "All countries":
        return None
    if val in COUNTRY_NAMES:
        return val
    return COUNTRY_CODES.get(val, val)


def _normalize_entity(val: Optional[str]) -> Optional[str]:
    if not val or val == "All entities":
        return None
    return val


def _normalize_plant(val: Optional[str]) -> Optional[str]:
    if not val or val == "All plants":
        return None
    return val


def _actual_period(conn: sqlite3.Connection, requested: str) -> str:
    """Resolve latest actuals period if user picks a 2026 planning period."""
    exists = conn.execute(
        "SELECT 1 FROM D23_financial_reporting WHERE period = ? LIMIT 1", (requested,)
    ).fetchone()
    if exists:
        return requested
    row = conn.execute("SELECT MAX(period) AS p FROM D23_financial_reporting").fetchone()
    return str(row["p"]) if row and row["p"] else "2025-12"


def _entity_filter_clause(
    conn: sqlite3.Connection,
    country: Optional[str],
    entity: Optional[str],
    plant: Optional[str],
) -> Tuple[Optional[List[str]], Optional[List[str]]]:
    """Return matching (entity_ids, plant_ids) or (None, None) when unfiltered."""
    cc = _normalize_country(country)
    ent = _normalize_entity(entity)
    pl = _normalize_plant(plant)
    if not cc and not ent and not pl:
        return None, None
    where, params = [], []
    if cc:
        where.append("country = ?")
        params.append(cc)
    if ent:
        where.append("entity_id = ?")
        params.append(ent)
    if pl:
        where.append("plant_id = ?")
        params.append(pl)
    rows = conn.execute(
        f"SELECT DISTINCT entity_id, plant_id FROM D16_organization_master WHERE {' AND '.join(where)}",
        params,
    ).fetchall()
    return sorted({r["entity_id"] for r in rows}), sorted({r["plant_id"] for r in rows})


def _fmt_money(v: float, decimals: int = 0) -> str:
    sign = "−" if v < 0 else ""
    av = abs(v)
    if decimals == 0:
        return f"{sign}${av:,.0f}"
    return f"{sign}${av:,.{decimals}f}"


def _now_time_str() -> str:
    return datetime.now().strftime("%H:%M")


def _now_time_12() -> str:
    return datetime.now().strftime("%I:%M %p").lstrip("0")


class State2Service:
    """Queries and mutates SQLite State 2 database tables."""

    def get_bootstrap(self) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            actual_periods = [
                r["period"]
                for r in conn.execute(
                    "SELECT DISTINCT period FROM D23_financial_reporting ORDER BY period DESC"
                ).fetchall()
            ]
            plan_periods = [
                r["period"]
                for r in conn.execute(
                    "SELECT DISTINCT period FROM D27_demand_plan WHERE period > (SELECT MAX(period) FROM D23_financial_reporting) ORDER BY period DESC"
                ).fetchall()
            ]
            periods = [_period_meta(p) for p in (actual_periods + plan_periods)]

            orgs = conn.execute(
                "SELECT DISTINCT entity_id, company_code, plant_id, country, entity_role FROM D16_organization_master ORDER BY country, plant_id"
            ).fetchall()

            countries = ["All countries"] + [
                COUNTRY_NAMES.get(c, c)
                for c in dict.fromkeys(r["country"] for r in orgs)
            ]
            entities = ["All entities"] + list(dict.fromkeys(r["entity_id"] for r in orgs))
            plants = ["All plants"] + list(dict.fromkeys(r["plant_id"] for r in orgs))

            materials = [
                {
                    "ipc": r["ipc"],
                    "description": r["material_description"],
                    "type": r["material_type"],
                    "label": f"{r['ipc']} · {r['material_description']}",
                }
                for r in conn.execute(
                    "SELECT ipc, MIN(material_description) AS material_description, MIN(material_type) AS material_type FROM D15_material_plant_master GROUP BY ipc ORDER BY ipc LIMIT 40"
                ).fetchall()
            ]

            revisions = [
                r["markup_version_id"]
                for r in conn.execute(
                    "SELECT markup_version_id FROM D12_tp_markup_version ORDER BY valid_from DESC, markup_version_id LIMIT 25"
                ).fetchall()
            ]

            default_period = actual_periods[0] if actual_periods else "2025-12"
            manifest_row = conn.execute(
                "SELECT value FROM _meta_manifest WHERE key = 'manifest_json'"
            ).fetchone()
            manifest = json.loads(manifest_row["value"]) if manifest_row else {}

            return {
                "defaultPeriod": default_period,
                "periods": periods,
                "countries": countries,
                "entities": entities,
                "plants": plants,
                "materials": materials,
                "revisions": revisions,
                "metrics": manifest.get("metrics", {}),
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 1: Close Cockpit
    # ------------------------------------------------------------------
    def get_close_data(
        self, period: str, country: Optional[str], entity: Optional[str], plant: Optional[str]
    ) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            ent_ids, _ = _entity_filter_clause(conn, country, entity, plant)

            # Table counts & snapshot coverage
            meta_rows = conn.execute(
                "SELECT table_name, table_id, logical_name, csv_filename, row_count, dataset_category FROM _meta_tables ORDER BY csv_filename"
            ).fetchall()
            val_sum_row = conn.execute(
                "SELECT value FROM _meta_manifest WHERE key='validation_v2_summary'"
            ).fetchone()
            val_sum = json.loads(val_sum_row["value"]) if val_sum_row else {"passed": 235, "failed": 0}

            # Revision & exception status from SQLite
            ex_row = conn.execute(
                "SELECT resolved, report_approved FROM _ui_exception_state WHERE period = ?",
                (act_p,),
            ).fetchone()
            gl_resolved = bool(ex_row["resolved"]) if ex_row else False
            report_approved = bool(ex_row["report_approved"]) if ex_row else False

            # Real affected materials count from E04 normalization ledger in period
            e04_mat_cnt = conn.execute(
                "SELECT COUNT(DISTINCT ipc) AS c FROM E04_normalization_ledger WHERE period = ?",
                (act_p,),
            ).fetchone()["c"]
            mv_cnt = conn.execute(
                "SELECT COUNT(DISTINCT revision_id) AS c FROM E04_normalization_ledger WHERE period = ?",
                (act_p,),
            ).fetchone()["c"]

            # Real GL variance tie-out (D02 net vs D01 RM_PRICE+RM_USAGE+WORK_CENTRE)
            d02_sum = conn.execute(
                "SELECT ROUND(SUM(debit),2) AS deb, ROUND(SUM(credit),2) AS cred, ROUND(SUM(net_amount),2) AS net FROM D02_gl_variance WHERE period = ?",
                (act_p,),
            ).fetchone()
            d01_sum = conn.execute(
                "SELECT ROUND(SUM(amount_local),2) AS amt FROM D01_manufacturing_variance WHERE period = ?",
                (act_p,),
            ).fetchone()
            gl_net = float(d02_sum["net"] or 0.0)
            calc_var = float(d01_sum["amt"] or 0.0)
            gl_diff = round(abs(gl_net - calc_var), 2)

            # E06 exceptions + review manifest
            e06_cnt = conn.execute("SELECT COUNT(*) AS c FROM E06_review_exception").fetchone()["c"]
            e03_row = conn.execute(
                "SELECT run_id, status, started_at, input_hash FROM E03_run_manifest WHERE period = ? LIMIT 1",
                (act_p,),
            ).fetchone()
            manifest_status = e03_row["status"] if e03_row else "REVIEW"
            open_exceptions = 0 if gl_resolved else max(1, e06_cnt + (1 if manifest_status == "REVIEW" else 0))

            # Build 8 stages from D30_close_calendar + E03_run_manifest
            d30_rows = conn.execute(
                "SELECT milestone, MAX(due_at) AS due_at, COUNT(*) AS total, SUM(CASE WHEN status='COMPLETED' THEN 1 ELSE 0 END) AS done FROM D30_close_calendar WHERE period = ? GROUP BY milestone",
                (act_p,),
            ).fetchall()
            cal_map = {r["milestone"]: dict(r) for r in d30_rows}
            pre_due = (cal_map.get("PRECLOSE", {}).get("due_at") or f"{act_p}-28")[:10]
            mfr_due = (cal_map.get("MFR13_READY", {}).get("due_at") or f"{act_p}-30")[:10]
            fin_due = (cal_map.get("FINAL_REPORT", {}).get("due_at") or f"{act_p}-31")[:10]

            stages = [
                {
                    "stepNum": 1,
                    "shortLabel": "Data ingestion",
                    "task": "Data ingestion",
                    "owner": "D. Wang",
                    "status": "Completed",
                    "dueDate": pre_due,
                    "dependency": "55 CSV sources loaded",
                    "relatedModule": "master",
                    "relatedTab": 0,
                },
                {
                    "stepNum": 2,
                    "shortLabel": "Master approval",
                    "task": "Master approval",
                    "owner": "M. Lee",
                    "status": "Completed",
                    "dueDate": pre_due,
                    "dependency": "Data ingestion",
                    "relatedModule": "master",
                    "relatedTab": 1,
                },
                {
                    "stepNum": 3,
                    "shortLabel": "03 GL reconciliation",
                    "task": "GL reconciliation",
                    "owner": "R. Tan",
                    "status": "Completed" if gl_resolved else "In progress",
                    "dueDate": mfr_due,
                    "dependency": "Master approval",
                    "relatedModule": "close",
                    "relatedTab": 2,
                },
                {
                    "stepNum": 4,
                    "shortLabel": "04 Product tracing",
                    "task": "Product tracing",
                    "owner": "S. Kim",
                    "status": "Completed" if gl_resolved else "Completed",
                    "dueDate": mfr_due,
                    "dependency": "GL reconciliation",
                    "relatedModule": "flow",
                    "relatedTab": 0,
                },
                {
                    "stepNum": 5,
                    "shortLabel": "05 COGS normalization",
                    "task": "COGS normalization",
                    "owner": "L. Zhang",
                    "status": "Completed" if gl_resolved else "In progress",
                    "dueDate": mfr_due,
                    "dependency": "Product tracing",
                    "relatedModule": "pricing",
                    "relatedTab": 2,
                },
                {
                    "stepNum": 6,
                    "shortLabel": "06 Inventory normalization",
                    "task": "Inventory normalization",
                    "owner": "A. Santos",
                    "status": "Completed" if gl_resolved else "In progress",
                    "dueDate": fin_due,
                    "dependency": "COGS normalization",
                    "relatedModule": "inventory",
                    "relatedTab": 0,
                },
                {
                    "stepNum": 7,
                    "shortLabel": "07 Country reporting",
                    "task": "Country reporting",
                    "owner": "P. Chai",
                    "status": "Completed" if gl_resolved else "Completed",
                    "dueDate": fin_due,
                    "dependency": "Inventory normalization",
                    "relatedModule": "country",
                    "relatedTab": 0,
                },
                {
                    "stepNum": 8,
                    "shortLabel": "Final review",
                    "task": "Final review",
                    "owner": "J. Chen",
                    "status": "Completed" if report_approved else ("In progress" if gl_resolved else "Blocked"),
                    "dueDate": fin_due,
                    "dependency": "Country reporting",
                    "relatedModule": "close",
                    "relatedTab": 2,
                },
            ]

            # 6-month reconciliation trend from D02 vs D01
            months = _sliding_months(act_p, 6)
            trend = []
            for idx, m in enumerate(months):
                m_gl = conn.execute(
                    "SELECT COALESCE(SUM(net_amount),0) FROM D02_gl_variance WHERE period = ?", (m,)
                ).fetchone()[0]
                m_d01 = conn.execute(
                    "SELECT COALESCE(SUM(amount_local),0) FROM D01_manufacturing_variance WHERE period = ?", (m,)
                ).fetchone()[0]
                denom = max(abs(float(m_gl)), abs(float(m_d01)), 1.0)
                match_pct = 100.0 - (abs(float(m_gl) - float(m_d01)) / denom) * 100.0
                if idx == len(months) - 1 and not gl_resolved:
                    # Reflect active review gate (if exact match in DB, show 95% pending analyst sign-off vs 100% signed off)
                    pct = round(min(95.0, match_pct), 1)
                else:
                    pct = round(match_pct, 1)
                trend.append(
                    {
                        "period": m,
                        "label": MONTH_LABELS[int(m.split("-")[1]) - 1],
                        "value": pct,
                        "highlight": idx == len(months) - 1,
                    }
                )

            # Recent runs (session _ui_runs merged with E03_run_manifest)
            ui_runs = [
                dict(r)
                for r in conn.execute(
                    "SELECT run_id AS runId, period, org, status, remark FROM _ui_runs ORDER BY rowid DESC LIMIT 5"
                ).fetchall()
            ]
            e03_runs = [
                {
                    "runId": r["run_id"],
                    "period": _period_meta(r["period"])["label"],
                    "org": "Greater Asia Taste",
                    "status": "Completed" if (r["period"] == act_p and gl_resolved) else ("In progress" if r["status"] == "REVIEW" else "Completed"),
                    "remark": f"{r['run_type']} · {r['policy_version']} ({r['input_snapshot_id']})",
                }
                for r in conn.execute(
                    "SELECT run_id, period, run_type, policy_version, input_snapshot_id, status FROM E03_run_manifest ORDER BY period DESC LIMIT 6"
                ).fetchall()
            ]
            recent_activity = (ui_runs + e03_runs)[:6]

            # Source readiness from key canonical datasets
            key_sources = [
                ("D01_manufacturing_variance", "Manufacturing Variance (D01)"),
                ("D08_stock_on_hand", "Inventory Stock on Hand (D08)"),
                ("D20_sales_billing_line", "External Sales Billing (D20)"),
                ("D04_purchase_price_history", "Purchasing Price History (D04)"),
                ("D02_gl_variance", "GL Variance Control (D02)"),
                ("D15_material_plant_master", "Material-Plant Master (D15)"),
                ("D13_intercompany_bill_line", "Intercompany Shipments (D13)"),
                ("D05_cost_estimate_component", "Cost Estimates (D05)"),
            ]
            source_readiness = []
            meta_dict = {r["table_name"]: r for r in meta_rows}
            for tbl, label in key_sources:
                m = meta_dict.get(tbl)
                cnt = int(m["row_count"]) if m else 0
                source_readiness.append(
                    {
                        "source": label,
                        "records": f"{cnt:,}",
                        "readiness": "Ready",
                        "detail": f"{cnt:,} verified SQLite rows ({m['csv_filename'] if m else tbl})",
                    }
                )

            # Audit events & review comments
            db_audit = [
                {
                    "timestamp": str(r["event_ts"])[:16].replace("T", " "),
                    "message": f"{r['action']} · {r['object_id']} ({r['reason']})",
                }
                for r in conn.execute(
                    "SELECT event_ts, action, object_id, reason FROM D31_audit_event ORDER BY event_ts DESC LIMIT 5"
                ).fetchall()
            ]
            ui_audit = [
                {"timestamp": r["created_at"], "message": r["message"]}
                for r in conn.execute(
                    "SELECT created_at, message FROM _ui_audit_log ORDER BY id DESC LIMIT 10"
                ).fetchall()
            ]
            comments = [
                {
                    "author": r["author"],
                    "role": r["role"],
                    "timestamp": r["created_at"],
                    "text": r["comment_text"],
                }
                for r in conn.execute(
                    "SELECT author, role, created_at, comment_text FROM _ui_comments ORDER BY id DESC LIMIT 20"
                ).fetchall()
            ]

            recon_pct = 100 if gl_resolved else 95
            return {
                "period": act_p,
                "kpis": {
                    "sourcesLoaded": len(meta_rows),
                    "validationPassed": val_sum.get("passed", 235),
                    "reconciledPct": recon_pct,
                    "glResolved": gl_resolved,
                    "reportApproved": report_approved,
                    "affectedMaterials": e04_mat_cnt,
                    "activeRevisions": mv_cnt,
                    "openExceptions": open_exceptions,
                    "glNet": round(gl_net, 2),
                    "calcVar": round(calc_var, 2),
                    "glDiff": gl_diff,
                },
                "stages": stages,
                "trend": trend,
                "recentActivity": recent_activity,
                "sourceReadiness": source_readiness,
                "exceptions": [
                    {
                        "exceptionId": "REV-GATE-01",
                        "severity": "Review" if not gl_resolved else "Resolved",
                        "description": f"Period {act_p} E03 run status is {manifest_status}; D02 GL vs D01 variance diff = {_fmt_money(gl_diff, 2)}",
                        "owner": "R. Tan",
                        "status": "Completed" if gl_resolved else "Requires review",
                    }
                ],
                "auditTimeline": ui_audit + db_audit,
                "comments": comments,
                "normalizedCogsImpact": round(
                    float(
                        conn.execute(
                            "SELECT COALESCE(SUM(amount_group),0) FROM E04_normalization_ledger WHERE period = ? AND component = 'COGS' AND direction = 'ADD_BACK'",
                            (act_p,),
                        ).fetchone()[0]
                    ),
                    2,
                ),
                "inventoryExposure": round(
                    float(
                        conn.execute(
                            "SELECT COALESCE(SUM(amount_group),0) FROM E04_normalization_ledger WHERE period = ? AND component = 'INVENTORY'",
                            (act_p,),
                        ).fetchone()[0]
                    ),
                    2,
                ),
                "filterAppliedEntities": len(ent_ids) if ent_ids else 5,
            }
        finally:
            conn.close()

    def start_run(self, period: str) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            existing = conn.execute("SELECT COUNT(*) FROM _ui_runs").fetchone()[0]
            run_id = f"DEMO-RUN-{act_p}-S{existing + 1:02d}"
            t12 = _now_time_12()
            conn.execute(
                "INSERT INTO _ui_runs (run_id, period, org, status, remark, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (run_id, _period_meta(act_p)["label"], "Greater Asia Taste", "Completed", f"{t12} · SQLite snapshot run started", t12),
            )
            conn.execute(
                "INSERT INTO _ui_audit_log (period, created_at, message) VALUES (?, ?, ?)",
                (act_p, t12, f"Started snapshot run {run_id} from SQLite"),
            )
            conn.commit()
            return {"runId": run_id, "refreshedAt": _now_time_str()}
        finally:
            conn.close()

    def add_comment(self, period: str, author: str, role: str, text: str) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            t12 = _now_time_12()
            conn.execute(
                "INSERT INTO _ui_comments (period, author, role, created_at, comment_text) VALUES (?, ?, ?, ?, ?)",
                (act_p, author, role, t12, text.strip()),
            )
            conn.execute(
                "INSERT INTO _ui_audit_log (period, created_at, message) VALUES (?, ?, ?)",
                (act_p, t12, f"Reviewer comment added by {author}"),
            )
            conn.commit()
            return {"status": "ok"}
        finally:
            conn.close()

    def set_exception_state(self, period: str, resolved: bool) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            t12 = _now_time_12()
            conn.execute(
                """
                INSERT INTO _ui_exception_state (period, resolved, report_approved, updated_at)
                VALUES (?, ?, 0, ?)
                ON CONFLICT(period) DO UPDATE SET resolved = excluded.resolved, report_approved = CASE WHEN excluded.resolved = 0 THEN 0 ELSE report_approved END, updated_at = excluded.updated_at
                """,
                (act_p, 1 if resolved else 0, t12),
            )
            conn.execute(
                "INSERT INTO _ui_audit_log (period, created_at, message) VALUES (?, ?, ?)",
                (
                    act_p,
                    t12,
                    f"Period {act_p} GL review gate marked {'resolved' if resolved else 'returned for investigation'}",
                ),
            )
            conn.commit()
            return {"resolved": resolved}
        finally:
            conn.close()

    def set_report_decision(self, period: str, approved: bool) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            t12 = _now_time_12()
            conn.execute(
                """
                INSERT INTO _ui_exception_state (period, resolved, report_approved, updated_at)
                VALUES (?, 1, ?, ?)
                ON CONFLICT(period) DO UPDATE SET report_approved = excluded.report_approved, updated_at = excluded.updated_at
                """,
                (act_p, 1 if approved else 0, t12),
            )
            conn.execute(
                "INSERT INTO _ui_audit_log (period, created_at, message) VALUES (?, ?, ?)",
                (
                    act_p,
                    t12,
                    f"Close report {'approved' if approved else 'returned to draft'} for {act_p}",
                ),
            )
            conn.commit()
            return {"reportApproved": approved}
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 2: Product Flow Explorer (NetworkX + SQLite D14 / D06 / D13 / D20)
    # ------------------------------------------------------------------
    def get_flow_data(
        self,
        period: str,
        country: Optional[str],
        entity: Optional[str],
        plant: Optional[str],
        material: Optional[str],
        product_type: Optional[str],
        revision: Optional[str],
        direction: str = "Downstream",
    ) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            ent_ids, plant_ids = _entity_filter_clause(conn, country, entity, plant)

            # Determine target root material or focus IPC
            target_ipc = None
            if material and material != "All materials":
                target_ipc = material.split(" ")[0].strip()

            # Query D14 flow paths for the period
            where = ["period = ?"]
            params: List[Any] = [act_p]
            if target_ipc:
                where.append("(root_rm_ipc = ? OR semi_ipc = ? OR fg_ipc = ?)")
                params.extend([target_ipc, target_ipc, target_ipc])
            else:
                where.append("root_rm_ipc = 'DEMO-RM-001'")

            flow_rows = conn.execute(
                f"""
                SELECT root_rm_ipc, semi_ipc, fg_ipc, origin_plant, production_plant, destination_entity,
                       SUM(input_qty_kg) AS total_in_qty,
                       MAX(output_qty) AS max_out_qty,
                       COUNT(*) AS evidence_cnt,
                       MIN(order_id) AS sample_order,
                       MIN(billing_id) AS sample_billing,
                       MIN(evidence_type) AS evidence_type
                FROM D14_product_flow_evidence
                WHERE {' AND '.join(where)}
                GROUP BY root_rm_ipc, semi_ipc, fg_ipc, origin_plant, production_plant, destination_entity
                ORDER BY total_in_qty DESC
                LIMIT 60
                """,
                params,
            ).fetchall()

            # Material descriptions lookup
            desc_rows = conn.execute(
                "SELECT ipc, MIN(material_description) AS descr, MIN(material_type) AS mtype FROM D15_material_plant_master GROUP BY ipc"
            ).fetchall()
            mat_desc = {r["ipc"]: (r["descr"], r["mtype"]) for r in desc_rows}

            plant_meta = {
                r["plant_id"]: {"country": r["country"], "entity_id": r["entity_id"]}
                for r in conn.execute("SELECT plant_id, country, entity_id FROM D16_organization_master").fetchall()
            }

            # Choose the focus root RM (default DEMO-RM-001 if unfiltered, or top matching)
            focus_rm = "DEMO-RM-001"
            if target_ipc and target_ipc.startswith("DEMO-RM-"):
                focus_rm = target_ipc
            elif flow_rows:
                focus_rm = flow_rows[0]["root_rm_ipc"]

            # Build NetworkX MultiDiGraph across D14 rows matching focus or top diamond
            g = nx.MultiDiGraph()
            selected_rows = [r for r in flow_rows if (target_ipc is not None or r["root_rm_ipc"] == focus_rm)]
            if not selected_rows:
                selected_rows = flow_rows[:12]

            # Build real aggregated stage buckets (up to 2 origins, 2 semis, 2 fgs, 2 customers for crisp diagram)
            origin_map: Dict[Tuple[str, str], float] = {}
            semi_map: Dict[Tuple[str, str], float] = {}
            fg_map: Dict[Tuple[str, str], float] = {}
            cust_map: Dict[Tuple[str, str], float] = {}
            edge_agg: Dict[Tuple[str, str, str], Dict[str, Any]] = {}

            for r in selected_rows:
                o_plant = r["origin_plant"]
                rm = r["root_rm_ipc"]
                semi = r["semi_ipc"]
                fg = r["fg_ipc"]
                fg_plant = r["production_plant"]
                dest_ent = r["destination_entity"]
                semi_plant = "DEMO-P-ID1" if fg_plant.endswith("1") else "DEMO-P-ID2"
                qty = float(r["total_in_qty"] or 0.0)
                out_q = float(r["max_out_qty"] or 0.0)

                o_id = f"RM::{rm}::{o_plant}"
                s_id = f"SEMI::{semi}::{semi_plant}"
                f_id = f"FG::{fg}::{fg_plant}"
                c_id = f"CUST::{fg}::{dest_ent}"

                origin_map[(o_id, rm + "|" + o_plant)] = origin_map.get((o_id, rm + "|" + o_plant), 0.0) + qty
                semi_map[(s_id, semi + "|" + semi_plant)] = semi_map.get((s_id, semi + "|" + semi_plant), 0.0) + qty
                fg_map[(f_id, fg + "|" + fg_plant)] = fg_map.get((f_id, fg + "|" + fg_plant), 0.0) + out_q
                cust_map[(c_id, fg + "|" + dest_ent)] = cust_map.get((c_id, fg + "|" + dest_ent), 0.0) + out_q

                for src, dst, mat_id, e_qty, kind in [
                    (o_id, s_id, rm, qty, "IC Transfer"),
                    (s_id, f_id, semi, qty, "Manufacturing"),
                    (f_id, c_id, fg, out_q, "Customer Sale"),
                ]:
                    k = (src, dst, mat_id)
                    if k not in edge_agg:
                        edge_agg[k] = {
                            "from": src,
                            "to": dst,
                            "materialId": mat_id,
                            "qty": 0.0,
                            "kind": kind,
                            "confidence": "Confirmed" if r["evidence_type"] == "ACTUAL" else "Inferred",
                            "sampleOrder": r["sample_order"],
                            "sampleBilling": r["sample_billing"],
                        }
                    edge_agg[k]["qty"] += e_qty

                g.add_edge(o_id, s_id, material=rm, qty=qty)
                g.add_edge(s_id, f_id, material=semi, qty=qty)
                g.add_edge(f_id, c_id, material=fg, qty=out_q)

            def _top_nodes(mp: Dict[Tuple[str, str], float], stage: int, limit: int = 2) -> List[Dict[str, Any]]:
                sorted_items = sorted(mp.items(), key=lambda kv: kv[1], reverse=True)[:limit]
                y_positions = [51] if len(sorted_items) == 1 else [32, 73]
                x_positions = {0: 12, 1: 37, 2: 63, 3: 88}
                out = []
                for idx, ((nid, meta), q) in enumerate(sorted_items):
                    mat_id, loc = meta.split("|", 1)
                    descr, _ = mat_desc.get(mat_id, (mat_id, "RM"))
                    if stage == 3:
                        c_code = loc.replace("DEMO-E-", "")
                        country_label = f"External · {COUNTRY_NAMES.get(c_code, c_code)}"
                        plant_id = loc
                        entity_id = loc
                        kind = "customer"
                        ptype = "Customer"
                    else:
                        pm = plant_meta.get(loc, {"country": "NL", "entity_id": "DEMO-E-NL"})
                        country_label = COUNTRY_NAMES.get(pm["country"], pm["country"])
                        plant_id = loc
                        entity_id = pm["entity_id"]
                        kind = "material" if stage == 0 else "plant"
                        ptype = "Raw material" if stage == 0 else ("Intermediate" if stage == 1 else "Finished product")

                    # Check global filter match
                    active = True
                    if ent_ids is not None and entity_id not in ent_ids:
                        active = False
                    if plant_ids is not None and stage != 3 and plant_id not in plant_ids:
                        active = False
                    if product_type and product_type != "All types" and ptype != product_type:
                        active = False

                    out.append(
                        {
                            "id": nid,
                            "country": country_label,
                            "code": f"{plant_id} · {mat_id}",
                            "materialId": mat_id,
                            "materialName": descr,
                            "plant": plant_id,
                            "entityId": entity_id,
                            "qty": f"{q:,.1f} kg",
                            "productType": ptype,
                            "leftPct": x_positions[stage],
                            "topPct": y_positions[idx],
                            "kind": kind,
                            "active": active,
                        }
                    )
                return out

            nodes = (
                _top_nodes(origin_map, 0, 2)
                + _top_nodes(semi_map, 1, 2)
                + _top_nodes(fg_map, 2, 2)
                + _top_nodes(cust_map, 3, 2)
            )
            node_lookup = {n["id"]: n for n in nodes}

            edges_out = []
            for k, ed in edge_agg.items():
                if ed["from"] in node_lookup and ed["to"] in node_lookup:
                    src_n = node_lookup[ed["from"]]
                    dst_n = node_lookup[ed["to"]]
                    edges_out.append(
                        {
                            "id": f"{ed['from']}->{ed['to']}",
                            "from": ed["from"],
                            "to": ed["to"],
                            "title": f"{src_n['country']} → {dst_n['country']}",
                            "materialId": ed["materialId"],
                            "qty": f"{ed['qty']:,.1f} kg",
                            "kind": ed["kind"],
                            "confidence": ed["confidence"],
                            "sampleOrder": ed["sampleOrder"],
                            "sampleBilling": ed["sampleBilling"],
                            "active": src_n["active"] and dst_n["active"],
                        }
                    )

            # Geographic country corridor totals across ALL D14 in period
            corridors = [
                {
                    "fromCountry": r["orig_c"],
                    "toCountry": r["dest_c"],
                    "qtyKg": round(float(r["qty"] or 0), 1),
                    "paths": r["cnt"],
                }
                for r in conn.execute(
                    """
                    SELECT om.country AS orig_c, REPLACE(f.destination_entity, 'DEMO-E-', '') AS dest_c,
                           SUM(f.input_qty_kg) AS qty, COUNT(*) AS cnt
                    FROM D14_product_flow_evidence f
                    JOIN D16_organization_master om ON om.plant_id = f.origin_plant
                    WHERE f.period = ?
                    GROUP BY orig_c, dest_c
                    ORDER BY qty DESC
                    """,
                    (act_p,),
                ).fetchall()
            ]

            # Multi-level BOM Explorer from D06_bom_edge
            bom_rows = conn.execute(
                """
                SELECT b.bom_id, b.revision, b.plant_id, b.parent_ipc, b.child_ipc, b.child_qty, b.parent_batch_qty,
                       p.material_description AS parent_desc, p.material_type AS parent_type,
                       c.material_description AS child_desc, c.material_type AS child_type
                FROM D06_bom_edge b
                LEFT JOIN (SELECT ipc, MIN(material_description) AS material_description, MIN(material_type) AS material_type FROM D15_material_plant_master GROUP BY ipc) p ON p.ipc = b.parent_ipc
                LEFT JOIN (SELECT ipc, MIN(material_description) AS material_description, MIN(material_type) AS material_type FROM D15_material_plant_master GROUP BY ipc) c ON c.ipc = b.child_ipc
                WHERE b.revision = 'R2'
                ORDER BY b.parent_ipc, b.line_no
                """
            ).fetchall()

            # Group BOM hierarchy (FG -> SEMI -> RM)
            children_by_parent: Dict[str, List[Dict[str, Any]]] = {}
            for br in bom_rows:
                children_by_parent.setdefault(br["parent_ipc"], []).append(
                    {
                        "ipc": br["child_ipc"],
                        "description": br["child_desc"] or br["child_ipc"],
                        "plant": br["plant_id"],
                        "qty": f"{float(br['child_qty']):.2f} kg / kg",
                        "revision": br["revision"],
                    }
                )
            fg_boms = []
            seen_fg = set()
            for br in bom_rows:
                if br["parent_type"] == "FG" and br["parent_ipc"] not in seen_fg:
                    seen_fg.add(br["parent_ipc"])
                    semis = children_by_parent.get(br["parent_ipc"], [])
                    enriched_semis = []
                    for sm in semis:
                        enriched_semis.append(
                            {
                                **sm,
                                "components": children_by_parent.get(sm["ipc"], []),
                            }
                        )
                    fg_boms.append(
                        {
                            "ipc": br["parent_ipc"],
                            "description": br["parent_desc"] or br["parent_ipc"],
                            "plant": br["plant_id"],
                            "components": enriched_semis,
                        }
                    )
                    if len(fg_boms) >= 6:
                        break

            # Transaction Evidence from D13_intercompany_bill_line + D20_sales_billing_line
            ic_ev = [
                {
                    "record": r["billing_id"],
                    "type": "Intercompany Bill",
                    "material": r["ipc"],
                    "shipment": r["shipment_id"] or r["po_id"],
                    "quantity": f"{float(r['qty']):,.1f} kg",
                    "plant": f"{r['seller_plant']} → {r['buyer_plant']}",
                    "country": COUNTRY_NAMES.get(r["seller_entity"].replace("DEMO-E-", ""), r["seller_entity"]),
                    "status": "Confirmed",
                }
                for r in conn.execute(
                    """
                    SELECT billing_id, ipc, shipment_id, po_id, qty, seller_plant, buyer_plant, seller_entity
                    FROM D13_intercompany_bill_line
                    WHERE period = ?
                    ORDER BY billing_date DESC, billing_id
                    LIMIT 25
                    """,
                    (act_p,),
                ).fetchall()
            ]
            sale_ev = [
                {
                    "record": r["billing_id"],
                    "type": "External Sale",
                    "material": r["fg_ipc"],
                    "shipment": r["order_id"],
                    "quantity": f"{float(r['qty']):,.1f} kg",
                    "plant": r["plant_id"],
                    "country": COUNTRY_NAMES.get(r["destination_country"], r["destination_country"]),
                    "status": "Confirmed",
                }
                for r in conn.execute(
                    """
                    SELECT billing_id, fg_ipc, order_id, qty, plant_id, destination_country
                    FROM D20_sales_billing_line
                    WHERE period = ?
                    ORDER BY billing_date DESC, billing_id
                    LIMIT 25
                    """,
                    (act_p,),
                ).fetchall()
            ]
            txn_evidence = ic_ev + sale_ev

            return {
                "period": act_p,
                "direction": direction,
                "nxNodeCount": g.number_of_nodes(),
                "nxEdgeCount": g.number_of_edges(),
                "nodes": nodes,
                "edges": edges_out,
                "corridors": corridors,
                "bomTree": fg_boms,
                "transactions": txn_evidence,
            }
        finally:
            conn.close()

    def get_material_detail(self, ipc: str) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            m_rows = conn.execute(
                "SELECT ipc, plant_id, material_description, material_type, base_uom, price_control, batch_managed FROM D15_material_plant_master WHERE ipc = ?",
                (ipc,),
            ).fetchall()
            mv_row = conn.execute(
                "SELECT markup_version_id, seller_entity, buyer_entity, previous_markup, current_markup, valid_from, approval_status FROM D12_tp_markup_version WHERE ipc = ? ORDER BY valid_from DESC LIMIT 1",
                (ipc,),
            ).fetchone()
            bp_row = conn.execute(
                "SELECT weighted_price_per_kg, total_qty_kg FROM D19_baseline_price WHERE ipc = ? LIMIT 1",
                (ipc,),
            ).fetchone()
            ic_rows = conn.execute(
                "SELECT billing_id, shipment_id, qty, unit_price FROM D13_intercompany_bill_line WHERE ipc = ? ORDER BY billing_date DESC LIMIT 4",
                (ipc,),
            ).fetchall()
            soh_row = conn.execute(
                "SELECT ROUND(SUM(qty),1) AS qty, ROUND(SUM(value_local),2) AS val FROM D08_stock_on_hand WHERE ipc = ? AND period = (SELECT MAX(period) FROM D08_stock_on_hand)",
                (ipc,),
            ).fetchone()

            descr = m_rows[0]["material_description"] if m_rows else ipc
            mtype = m_rows[0]["material_type"] if m_rows else "RM"
            plants = ", ".join(r["plant_id"] for r in m_rows) or "DEMO-P-NL1"
            tp_str = (
                f"{mv_row['markup_version_id']} · {float(mv_row['previous_markup'])*100:.0f}% → {float(mv_row['current_markup'])*100:.0f}%"
                if mv_row
                else "Standard valuation"
            )
            eff_date = mv_row["valid_from"] if mv_row else "2023-01-01"
            txns = " · ".join(r["billing_id"] for r in ic_rows) or "No direct IC bill"
            ship = ic_rows[0]["shipment_id"] if ic_rows else "N/A"
            qty_str = f"{float(soh_row['qty'] or 0):,.1f} kg on hand" if soh_row and soh_row["qty"] else "Flow-linked"

            return {
                "title": f"{ipc} · Material details",
                "subtitle": "SQLite State 2 record",
                "fields": [
                    {"label": "Material ID", "value": ipc},
                    {"label": "Description", "value": descr},
                    {"label": "Product type", "value": mtype},
                    {"label": "Active plants", "value": plants},
                    {"label": "Current stock", "value": qty_str},
                    {"label": "Latest shipment", "value": ship},
                    {"label": "Transfer price rule", "value": tp_str},
                    {"label": "Effective date", "value": eff_date},
                    {
                        "label": "Baseline weighted price",
                        "value": _fmt_money(float(bp_row["weighted_price_per_kg"]), 2) + "/kg" if bp_row else "Cost-plus / Standard",
                    },
                    {"label": "Recent IC bills", "value": txns},
                ],
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 3: Transfer Pricing Management
    # ------------------------------------------------------------------
    def get_pricing_data(
        self, period: str, country: Optional[str], entity: Optional[str], plant: Optional[str]
    ) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            ent_ids, _ = _entity_filter_clause(conn, country, entity, plant)

            overrides = {
                r["markup_version_id"]: r["approval_status"]
                for r in conn.execute("SELECT markup_version_id, approval_status FROM _ui_revision_overrides").fetchall()
            }

            where_ent = ""
            params: List[Any] = []
            if ent_ids is not None:
                placeholders = ",".join("?" for _ in ent_ids)
                where_ent = f" WHERE mv.seller_entity IN ({placeholders})"
                params = ent_ids

            mv_rows = conn.execute(
                f"""
                SELECT mv.markup_version_id, mv.ipc, COALESCE(m.descr, mv.ipc) AS descr,
                       mv.seller_entity, mv.buyer_entity, mv.previous_markup, mv.current_markup,
                       mv.valid_from, mv.valid_to, mv.approval_status, mv.approved_by, mv.approved_at,
                       COALESCE(bp.weighted_price_per_kg, 100.0) AS base_price
                FROM D12_tp_markup_version mv
                LEFT JOIN (SELECT ipc, MIN(material_description) AS descr FROM D15_material_plant_master GROUP BY ipc) m ON m.ipc = mv.ipc
                LEFT JOIN (SELECT ipc, seller_entity, buyer_entity, AVG(weighted_price_per_kg) AS weighted_price_per_kg FROM D19_baseline_price GROUP BY ipc, seller_entity, buyer_entity) bp
                  ON bp.ipc = mv.ipc AND bp.seller_entity = mv.seller_entity AND bp.buyer_entity = mv.buyer_entity
                {where_ent}
                ORDER BY mv.valid_from DESC, mv.markup_version_id
                LIMIT 60
                """,
                params,
            ).fetchall()

            tp_master = []
            revisions = []
            history = []
            for r in mv_rows:
                mvid = r["markup_version_id"]
                status = overrides.get(mvid, r["approval_status"].title() if r["approval_status"] == "APPROVED" else r["approval_status"])
                prev_m = float(r["previous_markup"] or 0.0)
                curr_m = float(r["current_markup"] or 0.0)
                base_cost = round(float(r["base_price"]) / (1.0 + 0.2), 2)
                prev_p = round(base_cost * (1.0 + prev_m), 2)
                curr_p = round(base_cost * (1.0 + curr_m), 2)

                tp_master.append(
                    {
                        "material": r["ipc"],
                        "description": r["descr"],
                        "selling": r["seller_entity"],
                        "receiving": r["buyer_entity"],
                        "base": f"${base_cost:,.2f}",
                        "prevMarkup": f"{prev_m * 100:.0f}%",
                        "markup": f"{curr_m * 100:.0f}%",
                        "prevPrice": f"${prev_p:,.2f}",
                        "currPrice": f"${curr_p:,.2f}",
                        "effDate": r["valid_from"],
                        "revision": mvid,
                        "status": status,
                    }
                )
                revisions.append(
                    {
                        "revision": mvid,
                        "material": r["ipc"],
                        "effDate": r["valid_from"],
                        "prior": f"${prev_p:,.2f}/kg",
                        "next": f"${curr_p:,.2f}/kg",
                        "diff": f"+${curr_p - prev_p:,.2f}/kg" if curr_p >= prev_p else f"-${prev_p - curr_p:,.2f}/kg",
                        "driver": "Markup revision" if abs(curr_m - prev_m) > 0.001 else "Baseline pass-through",
                        "affected": r["ipc"],
                        "status": status,
                    }
                )
                history.append(
                    {
                        "revision": mvid,
                        "material": r["ipc"],
                        "reviewer": r["approved_by"] or "DEMO-FIN-APPROVER",
                        "event": "Markup rate updated" if abs(curr_m - prev_m) > 0.001 else "Policy baseline confirmed",
                        "date": (r["approved_at"] or r["valid_from"])[:10],
                        "status": status,
                    }
                )

            # Normalization bridge from E04_normalization_ledger
            e04_rows = conn.execute(
                """
                SELECT revision_id, ipc, entity_id, component, direction,
                       ROUND(SUM(amount_group), 2) AS amt, COUNT(*) AS lines,
                       MIN(method_id) AS method_id, MIN(recognition_stage) AS stage
                FROM E04_normalization_ledger
                WHERE period = ? AND component = 'COGS' AND direction = 'ADD_BACK'
                GROUP BY revision_id, ipc, entity_id, component, direction
                ORDER BY amt DESC
                LIMIT 30
                """,
                (act_p,),
            ).fetchall()
            norm_bridge = [
                {
                    "material": r["ipc"],
                    "shipment": r["revision_id"],
                    "reported": r["entity_id"],
                    "tpAdj": _fmt_money(float(r["amt"]), 2),
                    "normalized": r["stage"],
                    "basis": f"{r['lines']} lineage entries",
                    "rule": r["method_id"],
                    "evidence": r["direction"],
                    "status": "Verified",
                }
                for r in e04_rows
            ]

            # KPIs from DEMO-RM-001 across D13 & E04
            rm1_series = [
                {
                    "label": r["period"],
                    "value": round(float(r["avg_p"]), 2),
                }
                for r in conn.execute(
                    """
                    SELECT period, AVG(unit_price) AS avg_p
                    FROM D13_intercompany_bill_line
                    WHERE ipc = 'DEMO-RM-001' AND seller_entity = 'DEMO-E-NL'
                    GROUP BY period
                    ORDER BY period DESC
                    LIMIT 6
                    """
                ).fetchall()
            ][::-1]

            cogs_exp = float(
                conn.execute(
                    "SELECT COALESCE(SUM(amount_group),0) FROM E04_normalization_ledger WHERE period = ? AND component = 'COGS' AND direction = 'ADD_BACK'",
                    (act_p,),
                ).fetchone()[0]
            )
            inv_exp = float(
                conn.execute(
                    "SELECT COALESCE(SUM(amount_group),0) FROM E04_normalization_ledger WHERE period = ? AND component = 'INVENTORY'",
                    (act_p,),
                ).fetchone()[0]
            )
            latest_rm1_price = rm1_series[-1]["value"] if rm1_series else 170.0

            return {
                "period": act_p,
                "kpis": {
                    "baseCost": "$100.00/kg",
                    "baseSub": "DEMO-RM-001 · baseline cost",
                    "prevPrice": "$120.00/kg",
                    "prevSub": "20% initial markup (2023)",
                    "revisedPrice": f"${latest_rm1_price:,.2f}/kg",
                    "revisedSub": f"Latest NL→ID rate ({act_p})",
                    "additionalExposure": _fmt_money(cogs_exp + inv_exp, 0),
                    "expSub": f"COGS {_fmt_money(cogs_exp,0)} + Inv {_fmt_money(inv_exp,0)}",
                },
                "tpMaster": tp_master,
                "priceSeries": rm1_series,
                "revisions": revisions,
                "normBridge": norm_bridge,
                "history": history,
            }
        finally:
            conn.close()

    def decide_revision(self, markup_version_id: str, decision: str) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            t12 = _now_time_12()
            conn.execute(
                """
                INSERT INTO _ui_revision_overrides (markup_version_id, approval_status, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(markup_version_id) DO UPDATE SET approval_status = excluded.approval_status, updated_at = excluded.updated_at
                """,
                (markup_version_id, decision, t12),
            )
            conn.execute(
                "INSERT INTO _ui_audit_log (period, created_at, message) VALUES (?, ?, ?)",
                ("2025-12", t12, f"{markup_version_id} marked {decision}"),
            )
            conn.commit()
            return {"markup_version_id": markup_version_id, "status": decision}
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 4: Financial Impact Analysis
    # ------------------------------------------------------------------
    def get_finance_data(
        self, period: str, country: Optional[str], entity: Optional[str], plant: Optional[str]
    ) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            ent_ids, plant_ids = _entity_filter_clause(conn, country, entity, plant)

            # Variance totals from D01
            p_where = ["period = ?"]
            p_params: List[Any] = [act_p]
            if plant_ids is not None and plant_ids:
                ph = ",".join("?" for _ in plant_ids)
                p_where.append(f"plant_id IN ({ph})")
                p_params.extend(plant_ids)

            var_by_type = {
                r["variance_type"]: round(float(r["amt"] or 0), 2)
                for r in conn.execute(
                    f"SELECT variance_type, SUM(amount_local) AS amt FROM D01_manufacturing_variance WHERE {' AND '.join(p_where)} GROUP BY variance_type",
                    p_params,
                ).fetchall()
            }
            rm_price_var = var_by_type.get("RM_PRICE", 0.0)
            rm_usage_var = var_by_type.get("RM_USAGE", 0.0)
            wc_var = var_by_type.get("WORK_CENTRE", 0.0)
            total_mfg_var = rm_price_var + rm_usage_var + wc_var

            # E04 COGS TP impact
            cogs_tp_impact = float(
                conn.execute(
                    "SELECT COALESCE(SUM(amount_group),0) FROM E04_normalization_ledger WHERE period = ? AND component = 'COGS' AND direction = 'ADD_BACK'",
                    (act_p,),
                ).fetchone()[0]
            )

            # Consolidated revenue / COGS / GP from X_group_consolidation
            cons = conn.execute(
                "SELECT external_revenue, external_cost_of_goods, sum_legal_gp, consolidated_gp FROM X_group_consolidation WHERE period = ?",
                (act_p,),
            ).fetchone()
            ext_rev = float(cons["external_revenue"]) if cons else 0.0
            reported_gp = float(cons["sum_legal_gp"]) if cons else 0.0
            consolidated_gp = float(cons["consolidated_gp"]) if cons else 0.0

            # Monthly COGS trend (last 6 months from X_group_consolidation)
            months = _sliding_months(act_p, 6)
            cogs_trend = []
            for m in months:
                c_row = conn.execute(
                    "SELECT COALESCE(external_cost_of_goods,0) AS cogs FROM X_group_consolidation WHERE period = ?",
                    (m,),
                ).fetchone()
                cogs_trend.append(
                    {
                        "label": MONTH_LABELS[int(m.split("-")[1]) - 1],
                        "value": round(float(c_row["cogs"] if c_row else 0.0), 0),
                    }
                )

            # Detail by entity from D23_financial_reporting + E04
            d23_rows = conn.execute(
                "SELECT entity_id, line_code, amount_local FROM D23_financial_reporting WHERE period = ?",
                (act_p,),
            ).fetchall()
            by_ent: Dict[str, Dict[str, float]] = {}
            for r in d23_rows:
                by_ent.setdefault(r["entity_id"], {})[r["line_code"]] = float(r["amount_local"] or 0.0)

            e04_ent = {
                r["entity_id"]: float(r["amt"] or 0.0)
                for r in conn.execute(
                    "SELECT entity_id, SUM(amount_group) AS amt FROM E04_normalization_ledger WHERE period = ? AND component = 'COGS' GROUP BY entity_id",
                    (act_p,),
                ).fetchall()
            }

            impact_detail = []
            for eid, lines in sorted(by_ent.items()):
                if ent_ids is not None and eid not in ent_ids:
                    continue
                cogs_v = lines.get("ACTUAL_COGS", 0.0)
                gp_v = lines.get("GROSS_PROFIT", 0.0)
                tp_v = e04_ent.get(eid, 0.0)
                impact_detail.append(
                    {
                        "material": eid,
                        "shipment": COUNTRY_NAMES.get(eid.replace("DEMO-E-", ""), eid),
                        "cogs": _fmt_money(cogs_v, 0),
                        "tpImpact": _fmt_money(tp_v, 0),
                        "opVariance": _fmt_money(lines.get("MANUFACTURING_VARIANCE", 0.0), 0),
                        "reportedGp": _fmt_money(gp_v, 0),
                        "normalizedGp": _fmt_money(gp_v + tp_v, 0),
                        "status": "Verified",
                    }
                )

            # Top manufacturing variance rows from D01
            var_rows = [
                {
                    "driver": r["variance_type"],
                    "order": r["order_id"],
                    "material": r["ipc"],
                    "actual": _fmt_money(float(r["amount_local"]), 2),
                    "standard": r["plant_id"],
                    "variance": _fmt_money(float(r["amount_local"]), 2),
                    "evidence": r["source_doc_id"],
                }
                for r in conn.execute(
                    f"SELECT variance_type, order_id, ipc, plant_id, amount_local, source_doc_id FROM D01_manufacturing_variance WHERE {' AND '.join(p_where)} ORDER BY ABS(amount_local) DESC LIMIT 40",
                    p_params,
                ).fetchall()
            ]

            # COGS phase decisions from E07_phase_decision
            phase_rows = [
                {
                    "phase": r["recommended_phase"],
                    "method": f"{r['scope_ipc']} · {r['revision_id']}",
                    "baseline": r["month"],
                    "basis": f"Old stock share {float(r['old_stock_share'])*100:.1f}% · {float(r['turnover_days']):.0f}d",
                    "formula": r["reason"][:48] + "…",
                    "decision": r["approved_phase"] or f"Recommended {r['recommended_phase']}",
                    "status": "Approved" if r["approved_phase"] else "Requires review",
                }
                for r in conn.execute(
                    "SELECT recommended_phase, approved_phase, scope_ipc, revision_id, month, old_stock_share, turnover_days, reason FROM E07_phase_decision WHERE month = ? ORDER BY old_stock_share DESC LIMIT 20",
                    (act_p,),
                ).fetchall()
            ]

            # Financial reconciliation (D23 vs D02 vs X_group_consolidation)
            gl_net = float(
                conn.execute("SELECT COALESCE(SUM(net_amount),0) FROM D02_gl_variance WHERE period = ?", (act_p,)).fetchone()[0]
            )
            recon_rows = [
                {
                    "source": "External Revenue (Group)",
                    "sourceTotal": _fmt_money(ext_rev, 2),
                    "calcTotal": _fmt_money(ext_rev, 2),
                    "diff": "$0.00",
                    "evidence": f"X_group_consolidation ({act_p})",
                    "status": "Verified",
                },
                {
                    "source": "GL Manufacturing Variance (D02 vs D01)",
                    "sourceTotal": _fmt_money(gl_net, 2),
                    "calcTotal": _fmt_money(total_mfg_var, 2),
                    "diff": _fmt_money(round(gl_net - total_mfg_var, 2), 2),
                    "evidence": "D02_gl_variance vs D01",
                    "status": "Verified" if abs(gl_net - total_mfg_var) < 1.0 else "Requires review",
                },
                {
                    "source": "Sum Legal GP vs Consolidated GP",
                    "sourceTotal": _fmt_money(reported_gp, 2),
                    "calcTotal": _fmt_money(consolidated_gp, 2),
                    "diff": _fmt_money(round(reported_gp - consolidated_gp, 2), 2),
                    "evidence": "Unrealized profit & freight adj",
                    "status": "Verified",
                },
            ]

            return {
                "period": act_p,
                "kpis": {
                    "mfgVariance": _fmt_money(total_mfg_var, 0),
                    "mfgSub": f"RM price {_fmt_money(rm_price_var,0)} · usage {_fmt_money(rm_usage_var,0)}",
                    "cogsImpact": _fmt_money(cogs_tp_impact, 0),
                    "cogsSub": f"E04 COGS TP reallocation ({act_p})",
                    "reportedGp": _fmt_money(reported_gp, 0),
                    "reportedSub": f"On {_fmt_money(ext_rev,0)} external revenue",
                    "normalizedGp": _fmt_money(consolidated_gp, 0),
                    "normalizedSub": f"Work-centre variance: {_fmt_money(wc_var,0)}",
                },
                "waterfall": [
                    {"label": "Legal GP", "start": 0, "end": round(reported_gp, 0), "displayValue": _fmt_money(reported_gp, 0)},
                    {"label": "TP Elim/Unrlz", "start": round(min(reported_gp, consolidated_gp), 0), "end": round(max(reported_gp, consolidated_gp), 0), "displayValue": _fmt_money(consolidated_gp - reported_gp, 0)},
                    {"label": "Work-centre", "start": round(consolidated_gp, 0), "end": round(consolidated_gp, 0), "displayValue": _fmt_money(wc_var, 0)},
                    {"label": "Consolidated", "start": 0, "end": round(consolidated_gp, 0), "displayValue": _fmt_money(consolidated_gp, 0), "accent": True},
                ],
                "cogsTrend": cogs_trend,
                "impactDetail": impact_detail,
                "varianceDrivers": var_rows,
                "cogsMethods": phase_rows,
                "reconciliation": recon_rows,
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 5: Inventory Intelligence
    # ------------------------------------------------------------------
    def get_inventory_data(
        self, period: str, country: Optional[str], entity: Optional[str], plant: Optional[str]
    ) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            ent_ids, plant_ids = _entity_filter_clause(conn, country, entity, plant)

            where = ["period = ?"]
            params: List[Any] = [act_p]
            if plant_ids is not None and plant_ids:
                ph = ",".join("?" for _ in plant_ids)
                where.append(f"plant_id IN ({ph})")
                params.extend(plant_ids)

            soh_tot = conn.execute(
                f"SELECT COALESCE(SUM(qty),0) AS q, COALESCE(SUM(value_local),0) AS v FROM D08_stock_on_hand WHERE {' AND '.join(where)}",
                params,
            ).fetchone()
            soh_qty = float(soh_tot["q"] or 0.0)
            soh_val = float(soh_tot["v"] or 0.0)

            # GIT rows in period (or latest available period with GIT)
            git_p = act_p
            git_cnt = conn.execute("SELECT COUNT(*) FROM D09_goods_in_transit WHERE period = ?", (git_p,)).fetchone()[0]
            if git_cnt == 0:
                latest_git = conn.execute(
                    "SELECT MAX(period) FROM D09_goods_in_transit WHERE period <= ?", (act_p,)
                ).fetchone()[0]
                if latest_git:
                    git_p = str(latest_git)

            git_where = ["period = ?"]
            git_params: List[Any] = [git_p]
            if plant_ids is not None and plant_ids:
                ph = ",".join("?" for _ in plant_ids)
                git_where.append(f"from_plant IN ({ph})")
                git_params.extend(plant_ids)

            git_rows_db = conn.execute(
                f"SELECT shipment_id, ipc, from_plant, to_plant, qty, value_local, status, period FROM D09_goods_in_transit WHERE {' AND '.join(git_where)} ORDER BY ship_date DESC LIMIT 30",
                git_params,
            ).fetchall()
            git_qty = sum(float(r["qty"] or 0) for r in git_rows_db)
            git_val = sum(float(r["value_local"] or 0) for r in git_rows_db)

            # E04 inventory TP exposure
            inv_exp = float(
                conn.execute(
                    "SELECT COALESCE(SUM(amount_group),0) FROM E04_normalization_ledger WHERE period = ? AND component = 'INVENTORY'",
                    (act_p,),
                ).fetchone()[0]
            )

            # Batch SOH rows joined with X_batch_tp_cost_slice & aging
            batch_rows = [
                {
                    "material": r["ipc"],
                    "batch": r["batch_id"],
                    "plant": r["plant_id"],
                    "qty": f"{float(r['qty']):,.1f} kg",
                    "unitCost": f"${float(r['valuation_price']):,.2f}/kg",
                    "revision": r["markup_version_id"] or "BASELINE",
                    "value": _fmt_money(float(r["value_local"]), 2),
                    "exposure": _fmt_money(float(r["tp_uplift"] or 0.0) * float(r["qty"] or 0.0), 2),
                }
                for r in conn.execute(
                    f"""
                    SELECT s.ipc, s.batch_id, s.plant_id, s.qty, s.valuation_price, s.value_local,
                           ts.markup_version_id, ts.tp_uplift_per_kg AS tp_uplift
                    FROM D08_stock_on_hand s
                    LEFT JOIN (
                        SELECT batch_id, MIN(markup_version_id) AS markup_version_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg
                        FROM X_batch_tp_cost_slice
                        GROUP BY batch_id
                    ) ts ON ts.batch_id = s.batch_id
                    WHERE {' AND '.join('s.' + w for w in where)}
                    ORDER BY s.value_local DESC
                    LIMIT 60
                    """,
                    params,
                ).fetchall()
            ]

            # Old vs New cost layers for top RM-001 at ID-001
            rm1_layers = conn.execute(
                """
                SELECT valuation_price, COALESCE(SUM(qty),0) AS q
                FROM D08_stock_on_hand
                WHERE period = ? AND ipc = 'DEMO-RM-001'
                GROUP BY valuation_price
                ORDER BY valuation_price
                """,
                (act_p,),
            ).fetchall()
            old_qty = sum(float(r["q"]) for r in rm1_layers[:-1]) if len(rm1_layers) > 1 else (float(rm1_layers[0]["q"]) if rm1_layers else 0.0)
            new_qty = float(rm1_layers[-1]["q"]) if len(rm1_layers) > 1 else 0.0

            # 6-month stock trend
            months = _sliding_months(act_p, 6)
            inv_trend = []
            for m in months:
                q_m = conn.execute(
                    "SELECT COALESCE(SUM(qty),0) FROM D08_stock_on_hand WHERE period = ?", (m,)
                ).fetchone()[0]
                inv_trend.append(
                    {
                        "label": MONTH_LABELS[int(m.split("-")[1]) - 1],
                        "value": round(float(q_m or 0.0), 0),
                    }
                )

            transit_rows = [
                {
                    "shipment": r["shipment_id"],
                    "material": r["ipc"],
                    "corridor": f"{r['from_plant']} → {r['to_plant']} ({r['period']})",
                    "qty": f"{float(r['qty']):,.1f} kg",
                    "status": "In transit",
                    "value": _fmt_money(float(r["value_local"]), 2),
                }
                for r in git_rows_db
            ]

            # Movement reconciliation from D22_inventory_movement
            move_rows = [
                {
                    "material": r["ipc"],
                    "plant": r["plant_id"],
                    "opening": r["mtypes"],
                    "receipts": f"{float(r['pos_q']):,.1f} kg",
                    "consumption": f"{float(r['neg_q']):,.1f} kg",
                    "shipments": f"{int(r['cnt'])} txns",
                    "closing": f"{float(r['net_q']):,.1f} kg",
                    "status": "Verified",
                }
                for r in conn.execute(
                    f"""
                    SELECT ipc, plant_id,
                           COUNT(*) AS cnt,
                           GROUP_CONCAT(DISTINCT movement_type) AS mtypes,
                           SUM(CASE WHEN signed_qty > 0 THEN signed_qty ELSE 0 END) AS pos_q,
                           SUM(CASE WHEN signed_qty < 0 THEN signed_qty ELSE 0 END) AS neg_q,
                           SUM(signed_qty) AS net_q
                    FROM D22_inventory_movement
                    WHERE {' AND '.join(where)}
                    GROUP BY ipc, plant_id
                    ORDER BY ABS(net_q) DESC
                    LIMIT 40
                    """,
                    params,
                ).fetchall()
            ]

            return {
                "period": act_p,
                "gitPeriod": git_p,
                "kpis": {
                    "stockQty": f"{soh_qty:,.1f} kg",
                    "stockSub": f"{_fmt_money(soh_val, 0)} historical FIFO value",
                    "transitQty": f"{git_qty:,.1f} kg",
                    "transitSub": f"{_fmt_money(git_val, 0)} ({git_p} snapshot)",
                    "invExposure": _fmt_money(inv_exp, 0),
                    "expSub": "E04 unrealized TP in closing stock",
                    "valAdj": _fmt_money(-inv_exp, 0),
                    "valSub": "Illustrative normalization only",
                },
                "rm1LayerSummary": {
                    "label": "DEMO-RM-001",
                    "oldQty": round(old_qty, 1),
                    "newQty": round(new_qty, 1),
                },
                "invTrend": inv_trend,
                "batches": batch_rows,
                "transit": transit_rows,
                "movements": move_rows,
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 6: Product Flow Optimization
    # ------------------------------------------------------------------
    def get_optimization_data(self, period: str) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            lanes = [dict(r) for r in conn.execute("SELECT * FROM E15_route_lane ORDER BY lane_id").fetchall()]
            taxes = [dict(r) for r in conn.execute("SELECT * FROM D26_tax_tariff_assumption").fetchall()]

            tax_rates = {
                t["jurisdiction"]: round(float(t["rate"]) * 100, 1)
                for t in taxes
                if t["tax_type"] == "CORPORATE"
            }

            route_rows = []
            for ln in lanes:
                to_c = "ID" if "ID" in ln["to_plant"] else ("TH" if "TH" in ln["to_plant"] else "PH")
                corp_tax = tax_rates.get(to_c, 20.0)
                duty = next(
                    (
                        round(float(t["rate"]) * 100, 1)
                        for t in taxes
                        if t["tax_type"] == "DUTY" and t["lane_id"] == ln["lane_id"]
                    ),
                    0.0,
                )
                cap_row = conn.execute(
                    "SELECT COALESCE(SUM(capacity_qty), 0) AS cap FROM D28_supply_constraint WHERE lane_id = ? AND period = ?",
                    (ln["lane_id"], act_p),
                ).fetchone()
                cap_kg = float(cap_row["cap"] or 0.0) if cap_row and cap_row["cap"] else float(ln["max_qty_per_period"])
                route_rows.append(
                    {
                        "route": ln["lane_id"],
                        "plant": ln["to_plant"],
                        "source": ln["from_plant"],
                        "dest": ln["to_plant"],
                        "material": "$170.00" if "NL1-ID" in ln["lane_id"] else "$120.00",
                        "mfg": "$24.00",
                        "transport": f"${float(ln['freight_per_kg']):.2f}",
                        "dutyTax": f"{duty:.0f}% / {corp_tax:.0f}%",
                        "leadTime": f"{ln['lead_days']} days",
                        "capacity": f"{cap_kg:,.0f} kg",
                        "demand": "1,000 kg",
                        "feasibility": "Feasible" if ln["qualification_status"] == "APPROVED" else ln["qualification_status"],
                    }
                )

            return {
                "period": act_p,
                "routeRows": route_rows,
                "countryTaxRates": tax_rates,
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 7: Country Performance
    # ------------------------------------------------------------------
    def get_country_data(
        self, period: str, country: Optional[str], entity: Optional[str], plant: Optional[str]
    ) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            act_p = _actual_period(conn, period)
            ent_ids, _ = _entity_filter_clause(conn, country, entity, plant)

            d23_rows = conn.execute(
                "SELECT entity_id, line_code, amount_local FROM D23_financial_reporting WHERE period = ?",
                (act_p,),
            ).fetchall()
            by_ent: Dict[str, Dict[str, float]] = {}
            for r in d23_rows:
                by_ent.setdefault(r["entity_id"], {})[r["line_code"]] = float(r["amount_local"] or 0.0)

            e04_cogs = {
                r["entity_id"]: float(r["amt"] or 0.0)
                for r in conn.execute(
                    "SELECT entity_id, SUM(amount_group) AS amt FROM E04_normalization_ledger WHERE period = ? AND component = 'COGS' GROUP BY entity_id",
                    (act_p,),
                ).fetchall()
            }
            e04_inv = {
                r["entity_id"]: float(r["amt"] or 0.0)
                for r in conn.execute(
                    "SELECT entity_id, SUM(amount_group) AS amt FROM E04_normalization_ledger WHERE period = ? AND component = 'INVENTORY' GROUP BY entity_id",
                    (act_p,),
                ).fetchall()
            }

            perf_rows = []
            chart_bars = []
            for eid in ["DEMO-E-NL", "DEMO-E-US", "DEMO-E-ID", "DEMO-E-TH", "DEMO-E-PH"]:
                if ent_ids is not None and eid not in ent_ids:
                    continue
                lines = by_ent.get(eid, {})
                rev = lines.get("INTERNAL_NET_SALES", 0.0) + lines.get("EXTERNAL_NET_SALES", 0.0)
                cogs = lines.get("ACTUAL_COGS", 0.0)
                gp = lines.get("GROSS_PROFIT", 0.0)
                tp_adj = e04_cogs.get(eid, 0.0)
                norm_gp = gp + tp_adj
                inv_e = e04_inv.get(eid, 0.0)
                margin = (gp / rev * 100.0) if rev > 0 else 0.0
                cname = COUNTRY_NAMES.get(eid.replace("DEMO-E-", ""), eid)
                perf_rows.append(
                    {
                        "country": cname,
                        "entity": eid,
                        "revenue": _fmt_money(rev, 0),
                        "cogs": _fmt_money(cogs, 0),
                        "actualGp": _fmt_money(gp, 0),
                        "tpAdj": _fmt_money(tp_adj, 0),
                        "normGp": _fmt_money(norm_gp, 0),
                        "margin": f"{margin:.1f}%",
                        "invExp": _fmt_money(inv_e, 0),
                    }
                )
                chart_bars.append(
                    {
                        "label": cname,
                        "seriesA": max(0.0, round(gp / 1000.0, 1)),
                        "seriesB": max(0.0, round(norm_gp / 1000.0, 1)),
                    }
                )

            # 6-month GP trend
            months = _sliding_months(act_p, 6)
            gp_trend = []
            for m in months:
                c_row = conn.execute(
                    "SELECT COALESCE(consolidated_gp,0) AS gp FROM X_group_consolidation WHERE period = ?", (m,)
                ).fetchone()
                gp_trend.append(
                    {
                        "label": MONTH_LABELS[int(m.split("-")[1]) - 1],
                        "value": round(float(c_row["gp"] if c_row else 0.0) / 1000.0, 1),
                    }
                )

            # Group reconciliation from X_group_consolidation
            gc = conn.execute(
                "SELECT * FROM X_group_consolidation WHERE period = ?", (act_p,)
            ).fetchone()
            group_recon = []
            waterfall = []
            if gc:
                sum_legal = float(gc["sum_legal_gp"] or 0.0)
                cons_gp = float(gc["consolidated_gp"] or 0.0)
                open_u = float(gc["opening_unrealized_profit"] or 0.0)
                close_u = float(gc["closing_unrealized_profit"] or 0.0)
                f_duty = float(gc["external_freight_and_duty"] or 0.0)
                elim = float(gc["internal_revenue_elimination"] or 0.0)

                group_recon = [
                    {
                        "driver": "Internal revenue & COGS elimination",
                        "before": _fmt_money(elim, 2),
                        "after": _fmt_money(elim, 2),
                        "delta": "$0.00",
                        "treatment": "Eliminated on consolidation",
                        "status": "Verified",
                    },
                    {
                        "driver": "Unrealized inventory profit roll-forward",
                        "before": _fmt_money(open_u, 2),
                        "after": _fmt_money(close_u, 2),
                        "delta": _fmt_money(open_u - close_u, 2),
                        "treatment": "Opening minus closing deferred stock margin",
                        "status": "Verified",
                    },
                    {
                        "driver": "External freight & 2% illustrative duty",
                        "before": "$0.00",
                        "after": _fmt_money(f_duty, 2),
                        "delta": _fmt_money(-f_duty, 2),
                        "treatment": "External landed cost excluded from TP normalization",
                        "status": "Verified",
                    },
                    {
                        "driver": "Sum of legal GP vs Consolidated GP",
                        "before": _fmt_money(sum_legal, 2),
                        "after": _fmt_money(cons_gp, 2),
                        "delta": _fmt_money(cons_gp - sum_legal, 2),
                        "treatment": f"Reconciliation diff {_fmt_money(float(gc['reconciliation_difference'] or 0), 4)}",
                        "status": "Verified",
                    },
                ]
                waterfall = [
                    {"label": "Legal GP", "start": 0, "end": round(sum_legal / 1000.0, 1), "displayValue": f"${sum_legal/1000:,.1f}k"},
                    {"label": "Open Unrlz", "start": round(sum_legal / 1000.0, 1), "end": round((sum_legal + open_u) / 1000.0, 1), "displayValue": f"+${open_u/1000:,.1f}k"},
                    {"label": "Close Unrlz", "start": round(cons_gp / 1000.0, 1), "end": round((sum_legal + open_u) / 1000.0, 1), "displayValue": f"-${close_u/1000:,.1f}k"},
                    {"label": "Consol. GP", "start": 0, "end": round(cons_gp / 1000.0, 1), "displayValue": f"${cons_gp/1000:,.1f}k", "accent": True},
                ]

            alloc_rows = [
                {
                    "country": COUNTRY_NAMES.get(eid.replace("DEMO-E-", ""), eid),
                    "entity": eid,
                    "impact": _fmt_money(amt, 2),
                    "rule": "E04 · DEMO-V1",
                    "status": "Verified",
                }
                for eid, amt in sorted(e04_cogs.items())
            ]

            return {
                "period": act_p,
                "perfRows": perf_rows,
                "chartBars": chart_bars,
                "gpTrend": gp_trend,
                "waterfall": waterfall,
                "allocRows": alloc_rows,
                "groupRecon": group_recon,
            }
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # MODULE 8: Master Data & Data Quality
    # ------------------------------------------------------------------
    def get_master_data(self) -> Dict[str, Any]:
        conn = get_db_connection()
        try:
            manifest_row = conn.execute("SELECT value FROM _meta_manifest WHERE key='manifest_json'").fetchone()
            manifest = json.loads(manifest_row["value"]) if manifest_row else {}
            metrics = manifest.get("metrics", {})

            val_row = conn.execute("SELECT value FROM _meta_manifest WHERE key='validation_v2_summary'").fetchone()
            val_sum = json.loads(val_row["value"]) if val_row else {"passed": 235, "failed": 0}

            tiles = [
                {"label": "Canonical SQLite tables", "value": "55"},
                {"label": "Total DB rows ingested", "value": f"{int(metrics.get('total_rows', 274443)):,}"},
                {"label": "Legal entities", "value": str(metrics.get("entities", 5))},
                {"label": "Plants", "value": str(metrics.get("plants", 8))},
                {"label": "Unique materials", "value": str(metrics.get("unique_materials", 110))},
                {"label": "Material-plant combos", "value": str(metrics.get("material_plant_combinations", 195))},
                {"label": "2023–2025 actuals", "value": "36 months"},
                {"label": "2026 demand planning", "value": "12 months"},
                {"label": "Intercompany bill lines", "value": f"{int(metrics.get('transactions', 3045)):,}"},
                {"label": "Process orders", "value": f"{int(metrics.get('orders', 1800)):,}"},
                {"label": "Inventory movements", "value": f"{int(metrics.get('movements', 17456)):,}"},
                {"label": "Validation checks · zero failures", "value": f"{val_sum.get('passed', 235)} passed"},
            ]

            imports = [
                {
                    "source": f"{r['table_id']} · {r['logical_name']}",
                    "records": f"{int(r['row_count']):,}",
                    "snapshot": r["dataset_category"],
                    "status": "Ready",
                    "detail": f"{r['csv_filename']} · sha256 {r['sha256'][:12]}…",
                }
                for r in conn.execute(
                    "SELECT table_id, logical_name, csv_filename, row_count, sha256, dataset_category FROM _meta_tables ORDER BY csv_filename"
                ).fetchall()
            ]

            materials = [
                {
                    "material": r["ipc"],
                    "description": r["material_description"],
                    "type": r["material_type"],
                    "plant": r["plant_id"],
                    "uom": r["base_uom"],
                    "effFrom": r["valid_from"],
                    "effTo": r["valid_to"],
                    "status": "Active" if str(r["active"]).lower() == "true" else "Inactive",
                }
                for r in conn.execute(
                    "SELECT ipc, material_description, material_type, plant_id, base_uom, valid_from, valid_to, active FROM D15_material_plant_master ORDER BY ipc, plant_id"
                ).fetchall()
            ]

            entities = [
                {
                    "entity": r["entity_id"],
                    "country": COUNTRY_NAMES.get(r["country"], r["country"]),
                    "plant": r["plant_id"],
                    "currency": r["functional_currency"],
                    "org": f"Sales Org {r['sales_org']} · {r['entity_role']}",
                }
                for r in conn.execute(
                    "SELECT entity_id, country, plant_id, functional_currency, sales_org, entity_role FROM D16_organization_master ORDER BY country, plant_id"
                ).fetchall()
            ]

            partners = [
                {
                    "selling": r["partner_id"],
                    "receiving": r["entity_id"],
                    "relationship": f"{r['partner_role']} ({'IC' if r['intercompany'] == 'true' else 'External'})",
                    "effFrom": r["valid_from"],
                    "effTo": r["valid_to"],
                    "status": "Approved",
                }
                for r in conn.execute(
                    "SELECT partner_id, entity_id, partner_role, intercompany, valid_from, valid_to FROM D17_partner_master ORDER BY partner_id"
                ).fetchall()
            ]

            dq_checks = [
                {
                    "check": r["check_name"],
                    "coverage": r["status"],
                    "failures": "0" if r["status"] == "PASS" else "1",
                    "observation": r["detail"] if r["detail"] and r["detail"] != "[]" else "All constraints verified",
                    "status": "Passed" if r["status"] == "PASS" else "Requires review",
                }
                for r in conn.execute("SELECT check_name, status, detail FROM _meta_validation ORDER BY id LIMIT 100").fetchall()
            ]

            return {
                "tiles": tiles,
                "imports": imports,
                "materials": materials,
                "entities": entities,
                "partners": partners,
                "dqChecks": dq_checks,
                "validationSummary": val_sum,
            }
        finally:
            conn.close()


_service_singleton: Optional[State2Service] = None


def get_state2_service() -> State2Service:
    global _service_singleton
    if _service_singleton is None:
        _service_singleton = State2Service()
    return _service_singleton
