"""Automated Manufacturing Variance Investigation, Anomaly Detection, Governance & Export Service."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
from statistics import median
from typing import Any, Dict, List, Optional
import uuid

from app.auth.rbac import ActorContext
from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.knowledge_graph import ck13n_cost_component_drilldown, trace_variance_investigation_graph
from app.domains.finance.scope import FinanceScope
from app.domains.finance.variance_attribution_engine import build_period_variance_attribution


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure_mv_tables(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mv_investigations (
            investigation_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            trigger_id TEXT,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            country TEXT NOT NULL DEFAULT 'ALL',
            entity_id TEXT NOT NULL DEFAULT 'ALL',
            plant_id TEXT NOT NULL DEFAULT 'ALL',
            status TEXT NOT NULL,
            confidence_level TEXT NOT NULL,
            summary_json TEXT NOT NULL,
            trace_graph_json TEXT NOT NULL,
            order_evidence_json TEXT NOT NULL,
            attribution_json TEXT NOT NULL,
            pricing_evidence_json TEXT NOT NULL,
            validation_json TEXT NOT NULL,
            recommended_actions_json TEXT NOT NULL,
            agent_trace_json TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            stale_flag INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mv_anomaly_alerts (
            alert_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            order_id TEXT NOT NULL,
            component_ipc TEXT NOT NULL,
            output_ipc TEXT NOT NULL,
            plant_id TEXT NOT NULL,
            country TEXT NOT NULL,
            amount_usd TEXT NOT NULL,
            tp_amount_usd TEXT NOT NULL,
            non_tp_amount_usd TEXT NOT NULL,
            unexplained_usd TEXT NOT NULL,
            robust_z REAL NOT NULL,
            percentile_rank REAL NOT NULL,
            severity TEXT NOT NULL,
            drivers_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            investigation_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS mv_review_decisions (
            decision_id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            period TEXT NOT NULL,
            decision_type TEXT NOT NULL,
            comment TEXT NOT NULL,
            decided_by TEXT NOT NULL,
            decided_at TEXT NOT NULL
        )
        """
    )


def detect_mv_anomalies_robust(
    *,
    period: str = "2025-12",
    materiality_usd: float = 500.0,
    z_threshold: float = 2.0,
    top_k: int = 15,
    scope: Optional[FinanceScope] = None,
    persist: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Detect material manufacturing variance outliers using Median + MAD robust statistics & classify root drivers."""
    attr = build_period_variance_attribution(period=period, scope=scope, db_path=db_path)
    lines = attr["lines"]
    mags = [abs(float(D(ln["total_variance"]))) for ln in lines]
    alerts: List[Dict[str, Any]] = []

    if mags:
        med = median(mags)
        abs_devs = [abs(x - med) for x in mags]
        mad = median(abs_devs) or 1.0
        scale = 1.4826 * mad
        sorted_mags = sorted(mags)
        n_tot = len(sorted_mags)

        for ln in lines:
            tot = float(D(ln["total_variance"]))
            mag = abs(tot)
            if mag < materiality_usd:
                continue
            robust_z = (mag - med) / scale if scale > 0 else 0.0
            unexp = abs(float(D(ln["unexplained_variance"])))
            tp_v = float(D(ln["tp_markup_variance"]))
            und_v = float(D(ln["underlying_cost_variance"]))
            con_v = float(D(ln["consumption_variance"]))
            is_outlier = robust_z >= z_threshold or unexp > 1.0 or mag >= max(med * 2.5, 4500.0)
            if not is_outlier:
                continue
            drivers: List[str] = []
            if abs(tp_v) > 0:
                drivers.append("TP_MARKUP_SHIFT")
            if abs(und_v) > 0:
                drivers.append("UNDERLYING_COST_MOVEMENT")
            if abs(con_v) > 0:
                drivers.append("CONSUMPTION_VARIANCE")
            if unexp > 0:
                drivers.append("UNATTRIBUTED_VARIANCE")

            rank_idx = sorted_mags.index(mag)
            pct_rank = round(((rank_idx + 1) / n_tot) * 100.0, 1)
            sev = "CRITICAL" if (unexp > 100.0 or robust_z >= 4.0 or mag >= 6000.0) else ("HIGH" if robust_z >= 2.5 or mag >= 4000.0 else "MEDIUM")
            alerts.append({
                "alert_id": f"MVALT-{period}-{ln['order_id']}-{ln['component_ipc']}",
                "period": period,
                "order_id": ln["order_id"],
                "component_ipc": ln["component_ipc"],
                "output_ipc": ln["output_ipc"],
                "plant_id": ln["plant_id"],
                "country": ln["country"],
                "amount_usd": ln["total_variance"],
                "tp_amount_usd": ln["tp_markup_variance"],
                "non_tp_amount_usd": ln["non_tp_variance"],
                "unexplained_usd": ln["unexplained_variance"],
                "robust_z": round(robust_z, 2),
                "percentile_rank": pct_rank,
                "severity": sev,
                "drivers": drivers,
                "status": "OPEN",
            })

    alerts.sort(key=lambda x: (-{"CRITICAL": 3, "HIGH": 2, "MEDIUM": 1}.get(x["severity"], 0), -abs(float(x["amount_usd"]))))
    alerts = alerts[:top_k]

    if persist and alerts:
        now = _now_iso()
        conn = get_db_connection(db_path)
        try:
            _ensure_mv_tables(conn)
            for al in alerts:
                existing = conn.execute("SELECT status, investigation_id FROM mv_anomaly_alerts WHERE alert_id = ?", (al["alert_id"],)).fetchone()
                if existing:
                    al["status"] = existing["status"]
                    al["investigation_id"] = existing["investigation_id"]
                    conn.execute(
                        "UPDATE mv_anomaly_alerts SET amount_usd=?, tp_amount_usd=?, non_tp_amount_usd=?, unexplained_usd=?, robust_z=?, severity=?, drivers_json=?, updated_at=? WHERE alert_id=?",
                        (al["amount_usd"], al["tp_amount_usd"], al["non_tp_amount_usd"], al["unexplained_usd"], al["robust_z"], al["severity"], json.dumps(al["drivers"]), now, al["alert_id"]),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO mv_anomaly_alerts (
                            alert_id, period, order_id, component_ipc, output_ipc, plant_id, country,
                            amount_usd, tp_amount_usd, non_tp_amount_usd, unexplained_usd,
                            robust_z, percentile_rank, severity, drivers_json, status, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?)
                        """,
                        (
                            al["alert_id"], al["period"], al["order_id"], al["component_ipc"], al["output_ipc"],
                            al["plant_id"], al["country"], al["amount_usd"], al["tp_amount_usd"], al["non_tp_amount_usd"],
                            al["unexplained_usd"], al["robust_z"], al["percentile_rank"], al["severity"],
                            json.dumps(al["drivers"]), now, now,
                        ),
                    )
            conn.commit()
        finally:
            conn.close()

    return {
        "period": period,
        "materiality_usd": materiality_usd,
        "z_threshold": z_threshold,
        "anomaly_count": len(alerts),
        "alerts": alerts,
    }


def run_automated_variance_investigation(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    product_ipc: Optional[str] = None,
    material_ipc: Optional[str] = None,
    order_id: Optional[str] = None,
    country: Optional[str] = None,
    trigger_id: Optional[str] = None,
    decomposition_mode: Optional[str] = None,
    variance_basis: str = "actual_qty",
    display_currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    persist: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Execute complete multi-source automated investigation (Sections A-H) and persist investigation record."""
    target_type = "ORDER" if order_id else ("PRODUCT" if product_ipc else ("MATERIAL" if material_ipc else "PERIOD"))
    target_id = order_id or product_ipc or material_ipc or period

    attr = build_period_variance_attribution(
        period=period,
        variance_basis=variance_basis,
        decomposition_mode=decomposition_mode,
        country=country,
        product_ipc=product_ipc,
        material_ipc=material_ipc,
        display_currency=display_currency,
        scope=scope,
        db_path=db_path,
    )

    lines = attr["lines"]
    orders = attr["orders"]
    if order_id:
        lines = [ln for ln in lines if ln["order_id"] == order_id]
        orders = [o for o in orders if o["order_id"] == order_id]

    allowed_plants = sorted(scope.plants) if scope is not None else None
    graph_trace = trace_variance_investigation_graph(
        period=period,
        product_ipc=product_ipc,
        material_ipc=material_ipc,
        order_id=order_id,
        allowed_plants=allowed_plants,
        db_path=db_path,
    )

    # Pull SAP Purchase Order, TP Markup Version, Baseline & CK13N Cost Estimate Evidence
    po_ids = sorted({ln["po_id"] for ln in lines if ln.get("po_id")})[:100]
    mv_ids = sorted({mv for ln in lines for mv in (ln.get("markup_version_ids") or [])})[:100]
    batch_ids = sorted({ln["input_batch_id"] for ln in lines if ln.get("input_batch_id")})

    conn = get_db_connection(db_path)
    purchase_orders: List[Dict[str, Any]] = []
    tp_rules: List[Dict[str, Any]] = []
    baselines: List[Dict[str, Any]] = []
    cost_estimates: Dict[str, Any] = {}
    try:
        if po_ids:
            ph = ",".join("?" for _ in po_ids)
            purchase_orders = [
                dict(r)
                for r in conn.execute(
                    f"SELECT po_id, receipt_id, buyer_plant, seller_partner, ipc, order_date, receipt_date, qty, unit_price, underlying_cost_per_kg, markup_version_id, batch_id FROM D04_purchase_price_history WHERE po_id IN ({ph}) ORDER BY receipt_date DESC",
                    po_ids,
                ).fetchall()
            ]
        if mv_ids:
            ph = ",".join("?" for _ in mv_ids)
            tp_rules = [
                dict(r)
                for r in conn.execute(
                    f"SELECT markup_version_id, seller_entity, buyer_entity, ipc, previous_markup, current_markup, valid_from, valid_to, policy_id, approval_status FROM D12_tp_markup_version WHERE markup_version_id IN ({ph})",
                    mv_ids,
                ).fetchall()
            ]
        focus_ipcs = sorted({ln["component_ipc"] for ln in lines[:10]})
        if focus_ipcs:
            ph = ",".join("?" for _ in focus_ipcs)
            baselines = [
                dict(r)
                for r in conn.execute(
                    f"SELECT baseline_id, ipc, seller_entity, buyer_entity, plant_id, window_start, window_end, weighted_price_per_kg, method, approved FROM D19_baseline_price WHERE ipc IN ({ph}) ORDER BY window_end DESC LIMIT 25",
                    focus_ipcs,
                ).fetchall()
            ]
    finally:
        conn.close()

    ck_target = product_ipc or (orders[0]["output_ipc"] if orders else None)
    ck_plant = orders[0]["plant_id"] if orders else None
    if ck_target:
        try:
            cost_estimates = ck13n_cost_component_drilldown(parent_ipc=ck_target, plant_id=ck_plant, period=period, db_path=db_path)
        except Exception:
            cost_estimates = {}

    # Evaluate completeness, confidence & exceptions
    gap_items: List[Dict[str, Any]] = []
    unapproved_rules = [r for r in tp_rules if str(r.get("approval_status") or "").upper() != "APPROVED"]
    missing_ev_lines = [ln for ln in lines if ln.get("evidence_status") in ("MISSING_PRICING_EVIDENCE", "PARTIAL_UPSTREAM_COST_UNVERIFIED", "PARTIAL_PRICE_MISMATCH")]
    if missing_ev_lines:
        gap_items.append({
            "gap_code": "MISSING_OR_PARTIAL_PRICING_EVIDENCE",
            "severity": "HIGH",
            "affected_line_count": len(missing_ev_lines),
            "detail": f"{len(missing_ev_lines)} line(s) lack complete purchase/markup lineage; residuals kept in Unexplained Variance.",
        })
    if unapproved_rules:
        gap_items.append({
            "gap_code": "UNAPPROVED_TP_RULE",
            "severity": "HIGH",
            "affected_rule_count": len(unapproved_rules),
            "detail": f"{len(unapproved_rules)} TP rule version(s) are not APPROVED.",
        })
    rec = attr["reconciliation"]
    if rec["gl_available"] and not rec["gl_reconciled"]:
        gap_items.append({
            "gap_code": "GL_RECONCILIATION_BREACH",
            "severity": "CRITICAL",
            "detail": f"GL 4010000 difference {rec['computed_vs_gl_difference']} exceeds tolerance {rec['gl_tolerance']}.",
        })

    if not lines and not orders:
        status = "PARTIAL"
        confidence = "LOW"
    elif gap_items:
        status = "REVIEW_REQUIRED" if any(g["severity"] in ("HIGH", "CRITICAL") for g in gap_items) else "PARTIAL"
        confidence = "MEDIUM" if not missing_ev_lines else "LOW"
    else:
        status = "COMPLETED"
        confidence = "HIGH"

    summ = attr["summary"]
    bd = attr["breakdown"]
    finding_headline = (
        f"For {target_id} ({period}), {summ['tp_share_pct']}% (${bd['tp_markup_variance']}) of total variance "
        f"(${bd['total_variance']}) is driven by intercompany TP markup changes, while "
        f"${bd['underlying_cost_variance']} reflects supplier cost movement, ${bd['consumption_variance']} reflects material usage, "
        f"and ${bd['unexplained_variance']} remains unexplained."
    )

    checks = [
        {
            "check_id": "CHK-IDENTITY",
            "name": "TP + Non-TP + Unexplained = Total Variance",
            "passed": bool(rec["total_identity_verified"]),
            "detail": f"${bd['tp_markup_variance']} + ${summ['non_tp_variance']} + ${bd['unexplained_variance']} = ${bd['total_variance']}",
        },
        {
            "check_id": "CHK-GL-TIE",
            "name": "SAP GL 4010000 Reconciliation",
            "passed": bool(rec["gl_reconciled"]) if rec["gl_available"] else None,
            "detail": f"Computed ${bd['total_variance']} vs D01 ${rec['d01_recorded_total']} vs GL ${rec['gl_4010000_total']}" if rec["gl_available"] else "Scoped GL comparison requires full company access",
        },
        {
            "check_id": "CHK-NON-DUP",
            "name": "Multi-Level Intermediate Non-Double-Counting",
            "passed": bool(rec["product_tieout_verified"]),
            "detail": f"Product total ${rec['product_allocation_total']} + SEMI stock ${rec['unallocated_semi_stock']} = ${bd['total_variance']}",
        },
        {
            "check_id": "CHK-GOVERNANCE",
            "name": "Official Attribution Convention Enforcement",
            "passed": not attr["governance"]["is_simulation_mode"],
            "detail": f"Active mode: {attr['governance']['active_decomposition_mode']} (official policy: {attr['governance']['official_decomposition_mode']})",
        },
    ]

    actions = [
        {"action_id": "ACT-REVIEW", "label": "Confirm & Sign Off Variance Attribution", "type": "APPROVAL", "enabled": actor.has_permission("manufacturing.variance.read")},
        {"action_id": "ACT-EXCEPTION", "label": "Escalate / Raise Governance Exception", "type": "EXCEPTION", "enabled": actor.has_permission("financial.exception.assign")},
        {"action_id": "ACT-GL", "label": "Verify GL 4010000 Tie-Out", "type": "NAVIGATION", "target_page": "reconciliation"},
        {"action_id": "ACT-EXPLORER", "label": "Open Multi-Level Lineage Graph", "type": "NAVIGATION", "target_page": "impact"},
        {"action_id": "ACT-COGS", "label": "Continue to Standard COGS Normalization", "type": "NAVIGATION", "target_page": "cogs"},
    ]

    inv_id = f"MVINV-{uuid.uuid4().hex[:10].upper()}"
    now = _now_iso()

    agent_trace = [
        {"agent": "Manufacturing Variance Orchestrator", "step": "Plan scoped multi-source investigation", "status": "COMPLETED"},
        {"agent": "Variance Investigation Agent", "step": f"Scanned {len(orders)} process order(s), {len(lines)} component line(s), {len(purchase_orders)} PO receipt(s)", "status": "COMPLETED"},
        {"agent": "Product Traceability Agent", "step": f"Constructed {graph_trace['node_count']}-node lineage graph across {graph_trace['manufacturing_stages']} manufacturing transformation(s)", "status": "COMPLETED"},
        {"agent": "TP Attribution Agent", "step": f"Separated TP markup (${bd['tp_markup_variance']}) from supplier cost (${bd['underlying_cost_variance']}) and consumption (${bd['consumption_variance']}) under {attr['governance']['active_decomposition_mode']}", "status": "COMPLETED"},
        {"agent": "Financial Validation Agent", "step": f"Verified {sum(1 for c in checks if c['passed'])}/{len(checks)} reconciliation & governance gates", "status": "COMPLETED" if status == "COMPLETED" else "FLAGGED"},
    ]

    payload = {
        "investigation_id": inv_id,
        "period": period,
        "trigger_id": trigger_id,
        "target_type": target_type,
        "target_id": target_id,
        "country": country or "ALL",
        "status": status,
        "confidence_level": confidence,
        "created_by": actor.user_id,
        "created_at": now,
        "stale_flag": False,
        "sections": {
            "A_summary": {
                "headline": finding_headline,
                "status": status,
                "confidence_level": confidence,
                "scope": {"period": period, "country": country or "ALL", "currency": attr["currency"]},
                "governance": attr["governance"],
                "metrics": summ,
            },
            "B_lineage_flow": {
                "graph": graph_trace,
                "ck13n_cost_estimate": cost_estimates,
                "affected_products": attr["affected_products"][:15],
            },
            "C_process_order_evidence": {
                "orders": orders[:30],
                "component_lines": lines[:60],
                "total_orders": len(orders),
                "total_lines": len(lines),
            },
            "D_tp_vs_non_tp_decomposition": bd,
            "E_purchase_and_markup_evidence": {
                "purchase_orders": purchase_orders[:40],
                "tp_markup_rules": tp_rules,
                "historical_baselines": baselines,
                "batch_count": len(batch_ids),
            },
            "F_reconciliation_checks": checks,
            "G_confidence_and_gaps": {
                "confidence_level": confidence,
                "gaps": gap_items,
                "methodology_note": "Material usage scales standard qty by actual/planned output where applicable; missing PO or markup history remains in Unexplained Variance.",
            },
            "H_recommended_actions": actions,
        },
        "agent_trace": agent_trace,
    }

    if persist:
        conn = get_db_connection(db_path)
        try:
            _ensure_mv_tables(conn)
            conn.execute(
                """
                INSERT INTO mv_investigations (
                    investigation_id, period, trigger_id, target_type, target_id, country,
                    entity_id, plant_id, status, confidence_level, summary_json, trace_graph_json,
                    order_evidence_json, attribution_json, pricing_evidence_json, validation_json,
                    recommended_actions_json, agent_trace_json, created_by, created_at, updated_at, stale_flag
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                """,
                (
                    inv_id, period, trigger_id, target_type, target_id, country or "ALL",
                    scope.entities[0] if scope and len(scope.entities) == 1 else "ALL",
                    scope.plants[0] if scope and len(scope.plants) == 1 else "ALL",
                    status, confidence,
                    json.dumps(payload["sections"]["A_summary"], default=str),
                    json.dumps(payload["sections"]["B_lineage_flow"], default=str),
                    json.dumps(payload["sections"]["C_process_order_evidence"], default=str),
                    json.dumps(payload["sections"]["D_tp_vs_non_tp_decomposition"], default=str),
                    json.dumps(payload["sections"]["E_purchase_and_markup_evidence"], default=str),
                    json.dumps({"checks": checks, "gaps": payload["sections"]["G_confidence_and_gaps"]}, default=str),
                    json.dumps(actions, default=str),
                    json.dumps(agent_trace, default=str),
                    actor.user_id, now, now,
                ),
            )
            conn.execute(
                "UPDATE mv_anomaly_alerts SET status = 'INVESTIGATED', investigation_id = ?, updated_at = ? WHERE period = ? AND (order_id = ? OR output_ipc = ? OR component_ipc = ?)",
                (inv_id, now, period, target_id, target_id, target_id),
            )
            conn.commit()
        finally:
            conn.close()

    return payload


def list_mv_investigations(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    limit: int = 25,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        _ensure_mv_tables(conn)
        rows = conn.execute(
            "SELECT investigation_id, period, trigger_id, target_type, target_id, country, entity_id, plant_id, status, confidence_level, summary_json, created_by, created_at, updated_at, stale_flag FROM mv_investigations WHERE period = ? ORDER BY created_at DESC LIMIT ?",
            (period, limit),
        ).fetchall()
        out = []
        for r in rows:
            if not actor.is_global_countries() and r["country"] not in ("ALL", "") and not actor.is_country_allowed(r["country"]):
                continue
            if not actor.is_global_entities() and r["entity_id"] not in ("ALL", "") and not actor.is_entity_allowed(r["entity_id"]):
                continue
            d = dict(r)
            d["summary"] = json.loads(d.pop("summary_json", "{}"))
            d["stale_flag"] = bool(d["stale_flag"])
            out.append(d)
        return {"period": period, "count": len(out), "investigations": out}
    finally:
        conn.close()


def get_mv_investigation(
    *,
    actor: ActorContext,
    investigation_id: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Optional[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    try:
        _ensure_mv_tables(conn)
        r = conn.execute("SELECT * FROM mv_investigations WHERE investigation_id = ?", (investigation_id,)).fetchone()
        if not r:
            return None
        if not actor.is_global_countries() and r["country"] not in ("ALL", "") and not actor.is_country_allowed(r["country"]):
            raise PermissionError("Investigation outside actor's authorized country scope.")
        if not actor.is_global_entities() and r["entity_id"] not in ("ALL", "") and not actor.is_entity_allowed(r["entity_id"]):
            raise PermissionError("Investigation outside actor's authorized entity scope.")
        val_blob = json.loads(r["validation_json"] or "{}")
        return {
            "investigation_id": r["investigation_id"],
            "period": r["period"],
            "trigger_id": r["trigger_id"],
            "target_type": r["target_type"],
            "target_id": r["target_id"],
            "country": r["country"],
            "status": r["status"],
            "confidence_level": r["confidence_level"],
            "created_by": r["created_by"],
            "created_at": r["created_at"],
            "stale_flag": bool(r["stale_flag"]),
            "sections": {
                "A_summary": json.loads(r["summary_json"] or "{}"),
                "B_lineage_flow": json.loads(r["trace_graph_json"] or "{}"),
                "C_process_order_evidence": json.loads(r["order_evidence_json"] or "{}"),
                "D_tp_vs_non_tp_decomposition": json.loads(r["attribution_json"] or "{}"),
                "E_purchase_and_markup_evidence": json.loads(r["pricing_evidence_json"] or "{}"),
                "F_reconciliation_checks": val_blob.get("checks", []),
                "G_confidence_and_gaps": val_blob.get("gaps", {}),
                "H_recommended_actions": json.loads(r["recommended_actions_json"] or "[]"),
            },
            "agent_trace": json.loads(r["agent_trace_json"] or "[]"),
        }
    finally:
        conn.close()


def record_mv_review_decision(
    *,
    actor: ActorContext,
    investigation_id: str,
    decision_type: str,
    comment: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Record Finance Controller variance investigation sign-off or escalation decision with audit trail."""
    now = _now_iso()
    dec_id = f"MVDEC-{uuid.uuid4().hex[:8].upper()}"
    conn = get_db_connection(db_path)
    try:
        _ensure_mv_tables(conn)
        row = conn.execute("SELECT period, country, entity_id FROM mv_investigations WHERE investigation_id = ?", (investigation_id,)).fetchone()
        if not row:
            raise KeyError(f"Investigation {investigation_id} not found")
        if not actor.is_global_countries() and row["country"] not in ("ALL", "") and not actor.is_country_allowed(row["country"]):
            raise PermissionError("Investigation outside actor's authorized country scope.")
        new_status = "COMPLETED" if decision_type in ("CONFIRM_ATTRIBUTION", "SIGNOFF") else "REVIEW_REQUIRED"
        conn.execute(
            "INSERT INTO mv_review_decisions (decision_id, investigation_id, period, decision_type, comment, decided_by, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (dec_id, investigation_id, row["period"], decision_type, comment, actor.user_id, now),
        )
        conn.execute("UPDATE mv_investigations SET status = ?, updated_at = ? WHERE investigation_id = ?", (new_status, now, investigation_id))
        conn.commit()
        return {"decision_id": dec_id, "investigation_id": investigation_id, "status": new_status, "decided_by": actor.user_id, "decided_at": now}
    finally:
        conn.close()


def invalidate_stale_mv_investigations(period: str, db_path: Path = DEFAULT_DB_PATH) -> int:
    """Mark existing saved investigations for a period stale when underlying TP rules, ingestion, or close runs change."""
    conn = get_db_connection(db_path)
    try:
        _ensure_mv_tables(conn)
        cur = conn.execute("UPDATE mv_investigations SET stale_flag = 1, updated_at = ? WHERE period = ? AND stale_flag = 0", (_now_iso(), period))
        conn.commit()
        return int(cur.rowcount or 0)
    finally:
        conn.close()


def export_mv_csv(
    *,
    period: str = "2025-12",
    country: Optional[str] = None,
    product_ipc: Optional[str] = None,
    material_ipc: Optional[str] = None,
    display_currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> str:
    """Export scoped Manufacturing Variance breakdown as clean RFC4180 CSV."""
    attr = build_period_variance_attribution(
        period=period, country=country, product_ipc=product_ipc, material_ipc=material_ipc,
        display_currency=display_currency, scope=scope, db_path=db_path,
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Period", "Currency", "OrderID", "PlantID", "Country", "OutputProduct", "ComponentMaterial",
        "InputBatch", "PurchaseOrder", "StdQtyAllowed", "ActualQty", "StdUnitCost", "ActualUnitCost",
        "TPMarkupVariance", "UnderlyingCostVariance", "ConsumptionVariance", "FXVariance",
        "OtherVariance", "UnexplainedVariance", "TotalVariance", "EvidenceStatus",
    ])
    for ln in attr["lines"]:
        writer.writerow([
            period, attr["currency"], ln["order_id"], ln["plant_id"], ln["country"], ln["output_ipc"],
            ln["component_ipc"], ln["input_batch_id"], ln.get("po_id") or "", ln["std_qty_allowed"],
            ln["actual_qty"], ln["std_unit_cost"], ln["actual_unit_cost"], ln["tp_markup_variance"],
            ln["underlying_cost_variance"], ln["consumption_variance"], ln["fx_variance"],
            ln["other_variance"], ln["unexplained_variance"], ln["total_variance"], ln["evidence_status"],
        ])
    return buf.getvalue()
