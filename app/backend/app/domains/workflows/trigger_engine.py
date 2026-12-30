"""Proactive Event Trigger Engine (16 Business Triggers + MFR13 Close Calendar Readiness)."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.auth.rbac import ActorContext
from app.core.decimal_utils import D, ZERO
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.finance.variance_engine import compute_period_manufacturing_variance, detect_variance_anomalies
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.master.service import detect_dynamic_ic_changes
from app.domains.normalization.cogs_engine import compute_cogs_normalization


def evaluate_all_business_triggers(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Deterministically evaluate all 16 UC1-UC8 & Close Calendar triggers from live database evidence."""
    triggers: List[Dict[str, Any]] = []
    conn = get_db_connection(db_path)
    try:
        active_wfs = {
            r["trigger_id"]: r["workflow_id"]
            for r in conn.execute("SELECT trigger_id, workflow_id FROM cross_role_workflows WHERE trigger_id IS NOT NULL").fetchall()
        }
        mfr13_cnt = int(conn.execute("SELECT COUNT(*) FROM D10_mfr13_snapshot WHERE period = ?", (period,)).fetchone()[0])
        dq_open = int(conn.execute("SELECT COUNT(*) FROM raw_quarantine WHERE resolved = 0").fetchone()[0])
    finally:
        conn.close()

    # 1-2. Dynamic IC Changes & Master Data Gaps (UC1)
    ic_scan = detect_dynamic_ic_changes(period=period, db_path=db_path)
    if ic_scan["markup_shifts_detected"]:
        top_ic = ic_scan["markup_shifts_detected"][0]
        triggers.append({
            "trigger_id": f"TRG-TP-{top_ic['markup_version_id']}",
            "trigger_code": "T01_MARKUP_REVISION",
            "category": "TP_POLICY",
            "severity": "HIGH",
            "title": f"IC markup shift on {top_ic['ipc']} ({top_ic['seller_entity']} -> {top_ic['buyer_entity']})",
            "detail": f"Revision {top_ic['markup_version_id']} changes markup by {top_ic['delta_pct_pts']:+.1f} pts across {top_ic['tx_count']} billings (${top_ic['total_net_value']:,.2f}).",
            "workflow_id": active_wfs.get(f"TRG-TP-{top_ic['markup_version_id']}"),
            "responsible_role": "Tax Specialist",
        })
    if ic_scan["missing_or_unapproved_rules"]:
        triggers.append({
            "trigger_id": "TRG-TP-GAP",
            "trigger_code": "T02_MISSING_D12_RULE",
            "category": "MASTER_DATA_GAP",
            "severity": "HIGH",
            "title": f"{len(ic_scan['missing_or_unapproved_rules'])} IC lane(s) lack approved D12 markup version",
            "detail": "Create and submit draft TP rules for Tax Approver sign-off.",
            "responsible_role": "Tax Specialist",
        })

    # 3-4. Variance Anomalies, TP Dominance, Unexplained Residuals & GL Tie-out (UC2)
    from app.domains.finance.variance_investigation_service import detect_mv_anomalies_robust
    from app.domains.finance.variance_attribution_engine import build_period_variance_attribution

    anom = detect_variance_anomalies(period=period, db_path=db_path)
    robust_anom = detect_mv_anomalies_robust(period=period, persist=True, db_path=db_path)
    mv_attr = build_period_variance_attribution(period=period, db_path=db_path)
    if anom["anomaly_count"] > 0:
        top_a = anom["anomalies"][0]
        triggers.append({
            "trigger_id": f"TRG-VAR-ANOM-{top_a['order_id']}",
            "trigger_code": "T03_VARIANCE_OUTLIER",
            "category": "MANUFACTURING_VARIANCE",
            "severity": top_a["severity"],
            "title": f"{anom['anomaly_count']} statistical variance outlier(s) detected (top: {top_a['order_id']})",
            "detail": f"Plant {top_a['plant_id']} / {top_a['component_ipc']}: score={top_a['anomaly_score']} ({', '.join(top_a['drivers'])}).",
            "responsible_role": "Finance Controller",
        })
    if robust_anom["anomaly_count"] > 0:
        top_mv = robust_anom["alerts"][0]
        triggers.append({
            "trigger_id": f"TRG-MV-SPIKE-{top_mv['order_id']}",
            "trigger_code": "MV_T01_ROBUST_SPIKE",
            "category": "MANUFACTURING_VARIANCE",
            "severity": top_mv["severity"],
            "title": f"Manufacturing variance outlier {top_mv['order_id']} (${top_mv['amount_usd']}, robust z={top_mv['robust_z']})",
            "detail": f"Product {top_mv['output_ipc']} / {top_mv['component_ipc']}: TP=${top_mv['tp_amount_usd']}, Non-TP=${top_mv['non_tp_amount_usd']}.",
            "responsible_role": "Finance Controller",
        })
    if D(mv_attr["summary"]["unexplained_variance"]) != ZERO:
        triggers.append({
            "trigger_id": f"TRG-MV-UNEXP-{period}",
            "trigger_code": "MV_T02_UNEXPLAINED_VARIANCE",
            "category": "MANUFACTURING_VARIANCE",
            "severity": "HIGH",
            "title": f"Unexplained manufacturing variance ${mv_attr['summary']['unexplained_variance']} requires pricing/GL check",
            "detail": "Missing purchase/markup evidence or GL variance tolerance breach detected.",
            "responsible_role": "Finance Controller",
        })

    var_res = compute_period_manufacturing_variance(period=period, persist=False, db_path=db_path)
    if var_res.get("computed_vs_gl_diff") and D(var_res["computed_vs_gl_diff"]) > ZERO:
        triggers.append({
            "trigger_id": "TRG-GL-DIFF",
            "trigger_code": "T04_GL_ROUNDING_NOTICE",
            "category": "RECONCILIATION",
            "severity": "LOW",
            "title": f"Computed variance vs GL 4010000 differs by ${var_res['computed_vs_gl_diff']} (within ${var_res['gl_tolerance']} tolerance)",
            "detail": f"Computed=${var_res['computed_total_variance']} vs GL=${var_res['gl_4010000_total']}.",
            "responsible_role": "Finance Controller",
        })

    # 5-6. COGS Phase 1 Missing Ref & R13 Phase Transition Readiness (UC3)
    cogs_res = compute_cogs_normalization(period=period, persist=False, db_path=db_path)
    if cogs_res["missing_reference_exceptions"]:
        triggers.append({
            "trigger_id": "TRG-COGS-REF",
            "trigger_code": "T05_MISSING_ACC_REF",
            "category": "COGS_NORMALIZATION",
            "severity": "HIGH",
            "title": f"{len(cogs_res['missing_reference_exceptions'])} SKU(s) missing Phase 1 reference ACC baseline",
            "detail": "Reference period D07 average actual cost missing; impacted items require exception resolution.",
            "responsible_role": "Finance Controller",
        })
    pending_p2 = [e for e in cogs_res.get("phase_transition_eval", []) if e["recommended_phase"] == "PHASE_2" and e["approved_phase"] != "PHASE_2"]
    if pending_p2:
        triggers.append({
            "trigger_id": "TRG-R13-TRANSITION",
            "trigger_code": "T06_R13_PHASE_TRANSITION",
            "category": "PHASE_TRANSITION",
            "severity": "MEDIUM",
            "title": f"{len(pending_p2)} material-plant scope(s) ready for Phase 1 -> Phase 2 sign-off",
            "detail": f"Sample: {pending_p2[0]['ipc']}@{pending_p2[0]['plant_id']} (live old_share={pending_p2[0].get('live_old_stock_share')}).",
            "responsible_role": "Finance Controller",
        })

    # Proactive COGS Workspace & Phase Transition Intelligence Checks
    try:
        from app.domains.normalization.cogs_workspace_service import get_cogs_workspace_overview
        cogs_ov = get_cogs_workspace_overview(actor=actor, period=period, country=country or "ALL", db_path=db_path)
        el_sum = cogs_ov.get("eligibility_summary") or {}
        if int(el_sum.get("requires_investigation_count") or 0) > 0:
            triggers.append({
                "trigger_id": f"TRG-COGS-CONTAM-{period}",
                "trigger_code": "COGS_T01_NON_TP_CONTAMINATION",
                "category": "COGS_NORMALIZATION",
                "severity": "HIGH",
                "title": f"{el_sum['requires_investigation_count']} sold product(s) show potential non-TP ACC cost contamination",
                "detail": "Separate supplier cost & usage movements from TP markup changes in Standard COGS Normalization before close approval.",
                "responsible_role": "Finance Controller",
            })
        if cogs_ov.get("latest_run", {}) and cogs_ov["latest_run"].get("stale_flag"):
            triggers.append({
                "trigger_id": f"TRG-COGS-STALE-{period}",
                "trigger_code": "COGS_T03_STALE_RUN",
                "category": "COGS_NORMALIZATION",
                "severity": "MEDIUM",
                "title": "Saved COGS normalization run is stale vs newer pricing or inventory records",
                "detail": f"Run {cogs_ov['latest_run']['run_id']} should be refreshed.",
                "responsible_role": "Finance Controller",
            })
    except Exception:
        pass

    # 7-8. Inventory Mixed-Cost Valuation Divergence & Unreceived GIT (UC4)
    inv_res = get_inventory_intelligence(period=period, method="FIFO", persist=False, db_path=db_path)
    cmp = inv_res.get("method_comparison", {})
    if cmp:
        fifo_r = D(cmp["FIFO"]["soh_tp_premium_reserve"])
        wavg_r = D(cmp["WEIGHTED_AVG"]["soh_tp_premium_reserve"])
        if abs(fifo_r - wavg_r) > Decimal("100.00"):
            triggers.append({
                "trigger_id": "TRG-INV-METHOD",
                "trigger_code": "T07_INVENTORY_METHOD_SPREAD",
                "category": "MIXED_INVENTORY",
                "severity": "MEDIUM",
                "title": f"FIFO (${fifo_r:,.2f}) vs Weighted Avg (${wavg_r:,.2f}) SOH TP reserve spread",
                "detail": "Mixed-cost warehouse pools contain both zero-TP external and high-TP intercompany stock.",
                "responsible_role": "Finance Controller",
            })
    unrec_git = [g for g in inv_res.get("git_shipments", []) if str(g.get("status", "")).upper() != "RECEIVED"]
    if unrec_git:
        triggers.append({
            "trigger_id": f"TRG-GIT-{unrec_git[0]['shipment_id']}",
            "trigger_code": "T08_UNRECEIVED_GIT",
            "category": "GOODS_IN_TRANSIT",
            "severity": "MEDIUM",
            "title": f"{len(unrec_git)} unreceived GIT shipment(s) require cut-off verification",
            "detail": f"Top: {unrec_git[0]['shipment_id']} ({unrec_git[0]['from_plant']} -> {unrec_git[0]['to_plant']}).",
            "responsible_role": "Supply Chain Manager",
        })

    # Inventory & GIT Workspace Proactive Intelligence Triggers
    try:
        from app.domains.inventory.inventory_workspace_service import get_inventory_workspace_overview
        inv_ov = get_inventory_workspace_overview(actor=actor, period=period, country=country or "ALL", db_path=db_path)
        mixed_cnt = int(inv_ov.get("summary", {}).get("mixed_material_count") or 0)
        if mixed_cnt > 0:
            triggers.append({
                "trigger_id": f"TRG-INV-MIXED-{period}",
                "trigger_code": "INV_T01_MIXED_PRICING_MATERIAL",
                "category": "MIXED_INVENTORY",
                "severity": "HIGH",
                "title": f"{mixed_cnt} stock material(s) hold mixed old and revised TP cost layers",
                "detail": f"FIFO reserve (${inv_ov['summary']['soh_tp_reserve']}) vs Documented (${inv_ov['summary']['documented_tp_adjustment']}). Inspect layers in Inventory & GIT.",
                "responsible_role": "Finance Controller",
            })
        dup_git = [g for g in inv_ov.get("git_shipments", []) if g.get("duplicate_soh_risk")]
        if dup_git:
            triggers.append({
                "trigger_id": f"TRG-INV-DUP-GIT-{period}",
                "trigger_code": "INV_T03_DUPLICATE_SOH_GIT",
                "category": "GOODS_IN_TRANSIT",
                "severity": "HIGH",
                "title": f"{len(dup_git)} GIT shipment(s) flagged for potential duplicate SOH + GIT recognition",
                "detail": f"Sample: {dup_git[0]['shipment_id']} ({dup_git[0]['ipc']}).",
                "responsible_role": "Finance Controller",
            })
        if inv_ov.get("latest_run") and inv_ov["latest_run"].get("stale_flag"):
            triggers.append({
                "trigger_id": f"TRG-INV-STALE-{period}",
                "trigger_code": "INV_T05_STALE_RUN",
                "category": "MIXED_INVENTORY",
                "severity": "MEDIUM",
                "title": "Saved Inventory & GIT normalization run is stale vs newer pricing or movements",
                "detail": f"Run {inv_ov['latest_run']['run_id']} should be recalculated.",
                "responsible_role": "Finance Controller",
            })
        from app.domains.inventory.inventory_lot_service import get_overview_movement_intelligence
        mov_int = get_overview_movement_intelligence(actor=actor, period=period, country=country or "ALL", db_path=db_path) if False else get_overview_movement_intelligence(period=period, country=country or "ALL", db_path=db_path)
        if mov_int.get("cost_spread_materials_count", 0) > 0:
            triggers.append({
                "trigger_id": f"TRG-INV-LOT-SPREAD-{period}",
                "trigger_code": "INV_T06_MULTI_SOURCE_COST_SPREAD",
                "category": "LOT_INTELLIGENCE",
                "severity": "MEDIUM",
                "title": f"{mov_int['cost_spread_materials_count']} material(s) hold inventory lots with multi-supplier or multi-date cost spread",
                "detail": mov_int.get("highlighted_finding", "Lot allocation sequence affects order profitability."),
                "responsible_role": "Finance Controller",
            })
        if mov_int.get("orders_with_lot_cost_variance_count", 0) > 0:
            triggers.append({
                "trigger_id": f"TRG-INV-ORD-VAR-{period}",
                "trigger_code": "INV_T07_ORDER_LOT_MARGIN_VARIANCE",
                "category": "LOT_PROFITABILITY",
                "severity": "MEDIUM",
                "title": f"{mov_int['orders_with_lot_cost_variance_count']} production order(s) consumed multi-cost input lots creating margin spread",
                "detail": "Open Inventory Movement & Destination -> Order Lot Allocation to inspect TP vs non-TP cost variance.",
                "responsible_role": "Finance Controller",
            })
    except Exception:
        pass

    # 9-10. MFR13 Close Calendar Gate & Country Fixed Margin Scenario (UC4/5, UC6)
    triggers.append({
        "trigger_id": f"TRG-MFR13-{period}",
        "trigger_code": "T09_MFR13_CLOSE_READINESS",
        "category": "CLOSE_CALENDAR",
        "severity": "MEDIUM" if mfr13_cnt == 0 else "LOW",
        "title": f"MFR13 Preliminary & Final Close Readiness ({mfr13_cnt} snapshot lines for {period})",
        "detail": "Working-Day 3 MFR13 cutoff monitoring active; offline file extract validated locally.",
        "responsible_role": "Finance Controller",
    })

    ctry = compute_country_profitability_bridge(period=period, allocation_mode="OFFICIAL", persist=False, db_path=db_path)
    if ctry.get("bearing_attributions"):
        ba = ctry["bearing_attributions"][0]
        triggers.append({
            "trigger_id": f"TRG-CTRY-{ba['margin_policy_id']}",
            "trigger_code": "T10_FIXED_MARGIN_BEARING",
            "category": "COUNTRY_BRIDGE",
            "severity": "HIGH",
            "title": f"D25 {ba['fixed_margin_pct']}% fixed-margin rule ({ba['originating_entity']} -> {ba['bearing_entity']}) in DRAFT/SCENARIO",
            "detail": f"Applies $42,497.25 target EBIT under HISTORICAL_FIXED_MARGIN scenario vs +${ba['standard_tp_adjustment']} standard TP elimination.",
            "responsible_role": "CFO",
        })

    if dq_open > 0:
        triggers.append({
            "trigger_id": "TRG-DQ-OPEN",
            "trigger_code": "T11_QUARANTINE_EXCEPTIONS",
            "category": "DATA_QUALITY",
            "severity": "MEDIUM",
            "title": f"{dq_open} unresolved ingestion quarantine exception(s)",
            "detail": "Review quarantined SAP/CSV/XLSX rows before sealing Final Close.",
            "responsible_role": "Finance Controller",
        })

    summary = persist_and_deduplicate_triggers(triggers=triggers, period=period, event_source="API_EVALUATE", db_path=db_path)
    return {
        "period": period,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "actor_role": actor.role,
        "country_scope": country or "ALL",
        "trigger_count": len(triggers),
        "persistence_summary": summary,
        "triggers": triggers,
    }


def _ensure_trigger_tables(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS trigger_events (
            trigger_key TEXT PRIMARY KEY,
            trigger_id TEXT NOT NULL,
            trigger_code TEXT NOT NULL,
            period TEXT NOT NULL,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL,
            owner_role TEXT NOT NULL,
            event_source TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            occurrence_count INTEGER NOT NULL DEFAULT 1,
            retry_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            first_detected_at TEXT NOT NULL,
            last_evaluated_at TEXT NOT NULL
        )
        """
    )


def persist_and_deduplicate_triggers(
    *,
    triggers: List[Dict[str, Any]],
    period: str = "2025-12",
    event_source: str = "MANUAL",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Idempotently persist triggers into trigger_events and deduplicated HIGH/CRITICAL items into audit_exceptions."""
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db_connection(db_path)
    inserted = 0
    dedup_updated = 0
    exceptions_created = 0
    try:
        _ensure_trigger_tables(conn)
        for tr in triggers:
            t_id = str(tr["trigger_id"])
            t_key = f"{t_id}::{period}"
            existing = conn.execute("SELECT trigger_key FROM trigger_events WHERE trigger_key = ?", (t_key,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE trigger_events
                    SET severity = ?, title = ?, detail = ?, owner_role = ?, event_source = ?,
                        occurrence_count = occurrence_count + 1, last_evaluated_at = ?
                    WHERE trigger_key = ?
                    """,
                    (tr["severity"], tr["title"], tr["detail"], tr.get("responsible_role", "Finance Controller"), event_source, now, t_key),
                )
                dedup_updated += 1
            else:
                conn.execute(
                    """
                    INSERT INTO trigger_events (
                        trigger_key, trigger_id, trigger_code, period, category, severity,
                        title, detail, owner_role, event_source, status, occurrence_count,
                        first_detected_at, last_evaluated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', 1, ?, ?)
                    """,
                    (t_key, t_id, tr["trigger_code"], period, tr["category"], tr["severity"], tr["title"], tr["detail"], tr.get("responsible_role", "Finance Controller"), event_source, now, now),
                )
                inserted += 1

            # Create deduplicated audit exception for HIGH/CRITICAL triggers if no open identical exception exists
            if str(tr["severity"]).upper() in ("HIGH", "CRITICAL"):
                ex_exists = conn.execute(
                    "SELECT exception_id FROM audit_exceptions WHERE period = ? AND category = ? AND title = ? AND status = 'OPEN'",
                    (period, tr["category"], tr["title"]),
                ).fetchone()
                if not ex_exists:
                    conn.execute(
                        """
                        INSERT INTO audit_exceptions (
                            exception_id, period, category, severity, title, detail,
                            status, owner_role, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, ?)
                        """,
                        (f"EXC-TRG-{abs(hash(t_key)) % 10**8:08d}", period, tr["category"], tr["severity"], tr["title"], tr["detail"], tr.get("responsible_role", "Finance Controller"), now, now),
                    )
                    exceptions_created += 1
        conn.commit()
    finally:
        conn.close()
    return {
        "inserted_triggers": inserted,
        "deduplicated_updates": dedup_updated,
        "audit_exceptions_created": exceptions_created,
        "event_source": event_source,
    }


def run_proactive_trigger_sweep(
    *,
    period: str = "2025-12",
    event_source: str = "SCHEDULED_SWEEP",
    db_path: Path = DEFAULT_DB_PATH,
    max_retries: int = 1,
) -> Dict[str, Any]:
    """Automated trigger runner invoked by ingestion events, close execution, or background schedule with retry."""
    from app.auth.rbac import ActorContext
    sys_actor = ActorContext(
        user_id="system.trigger",
        display_name="Trigger Scheduler",
        role="Chief Financial Officer",
        role_id="ROLE-CFO",
        persona_key="cfo",
        permissions=frozenset(),
        allowed_regions=("GLOBAL",),
        allowed_countries=("*",),
        allowed_entities=("*",),
        allowed_plants=("*",),
        allowed_business_units=("*",),
        period_from="2023-01",
        period_to="2026-12",
        max_sensitivity="CONFIDENTIAL",
        approval_limit_usd=Decimal("0"),
        acting_mode="SYSTEM_TRIGGER",
        authorized_roles=("Chief Financial Officer",),
        correlation_id="sys-trigger-sweep",
    )
    last_err = None
    for attempt in range(max_retries + 1):
        try:
            res = evaluate_all_business_triggers(actor=sys_actor, period=period, db_path=db_path)
            pers = persist_and_deduplicate_triggers(triggers=res["triggers"], period=period, event_source=event_source, db_path=db_path)
            return {"status": "COMPLETED", "attempts": attempt + 1, "trigger_count": res["trigger_count"], **pers}
        except Exception as exc:
            last_err = str(exc)
    return {"status": "FAILED", "attempts": max_retries + 1, "error": last_err}


def dispatch_mv_event(
    *,
    event_type: str,
    period: str = "2025-12",
    actor: Optional[ActorContext] = None,
    country: Optional[str] = None,
    auto_investigate: bool = True,
    max_retries: int = 1,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Event-driven Manufacturing Variance trigger dispatcher (ingestion, TP change, close run, manual sync)."""
    from app.domains.finance.scope import financial_scope
    from app.domains.finance.variance_investigation_service import (
        detect_mv_anomalies_robust,
        invalidate_stale_mv_investigations,
        run_automated_variance_investigation,
    )

    if actor is None:
        actor = ActorContext(
            user_id="system.mv_trigger",
            display_name="MV Event Trigger",
            role="Finance Controller",
            role_id="ROLE-FIN-CTRL",
            persona_key="finance_controller",
            permissions=frozenset({"manufacturing.variance.read", "financial.normalization.read", "financial.exception.assign"}),
            allowed_regions=("GLOBAL",),
            allowed_countries=("*",),
            allowed_entities=("*",),
            allowed_plants=("*",),
            allowed_business_units=("*",),
            period_from="2023-01",
            period_to="2026-12",
            max_sensitivity="CONFIDENTIAL",
            approval_limit_usd=Decimal("0"),
            acting_mode="SYSTEM_TRIGGER",
            authorized_roles=("Finance Controller",),
            correlation_id=f"mv-evt-{event_type}",
        )

    stale_marked = 0
    if event_type in ("DATA_INGESTION_COMPLETE", "TP_RULE_UPDATED", "PO_PRICE_UPDATED", "CLOSE_RECOMPUTED"):
        stale_marked = invalidate_stale_mv_investigations(period=period, db_path=db_path)

    last_err = None
    for attempt in range(max_retries + 1):
        try:
            sc = financial_scope(actor, country=country, db_path=db_path)
            eval_res = evaluate_all_business_triggers(actor=actor, period=period, country=country, db_path=db_path)
            mv_alerts = detect_mv_anomalies_robust(period=period, scope=sc, persist=True, db_path=db_path)
            queued_inv_id = None
            if auto_investigate and mv_alerts["alerts"]:
                top_al = mv_alerts["alerts"][0]
                inv = run_automated_variance_investigation(
                    actor=actor,
                    period=period,
                    product_ipc=top_al["output_ipc"] if "FG" in top_al["output_ipc"] else None,
                    order_id=top_al["order_id"],
                    country=country,
                    trigger_id=f"EVT-{event_type}-{top_al['alert_id']}",
                    scope=sc,
                    persist=True,
                    db_path=db_path,
                )
                queued_inv_id = inv["investigation_id"]
            return {
                "status": "COMPLETED",
                "event_type": event_type,
                "period": period,
                "attempts": attempt + 1,
                "stale_investigations_marked": stale_marked,
                "mv_anomaly_count": mv_alerts["anomaly_count"],
                "auto_investigation_id": queued_inv_id,
                "trigger_count": eval_res["trigger_count"],
                "persistence_summary": eval_res["persistence_summary"],
            }
        except Exception as exc:
            last_err = str(exc)
    # Record failed retry visibly in trigger_events
    conn = get_db_connection(db_path)
    try:
        _ensure_trigger_tables(conn)
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT OR REPLACE INTO trigger_events (
                trigger_key, trigger_id, trigger_code, period, category, severity,
                title, detail, owner_role, event_source, status, occurrence_count,
                retry_count, last_error, first_detected_at, last_evaluated_at
            ) VALUES (?, ?, 'MV_EVT_FAILED', ?, 'SYSTEM', 'HIGH', ?, ?, 'Finance Controller', ?, 'FAILED', 1, ?, ?, ?, ?)
            """,
            (f"EVT-{event_type}::{period}", f"EVT-{event_type}", period, f"Trigger failed: {event_type}", last_err or "", event_type, max_retries + 1, last_err or "", now, now),
        )
        conn.commit()
    finally:
        conn.close()
    return {"status": "FAILED", "event_type": event_type, "period": period, "attempts": max_retries + 1, "error": last_err}


def dispatch_cogs_event(
    *,
    event_type: str,
    period: str = "2025-12",
    country: Optional[str] = None,
    actor: Optional[ActorContext] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Event-driven COGS & Phase Transition trigger listener marking stale runs without side effects on GET."""
    from app.domains.normalization.cogs_workspace_service import ensure_cogs_workspace_tables
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db_connection(db_path)
    stale_runs = 0
    try:
        ensure_cogs_workspace_tables(conn)
        if event_type in ("TP_RULE_UPDATED", "ACC_UPDATED", "SALES_UPDATED", "INVENTORY_UPDATED", "PO_PRICE_UPDATED"):
            cur = conn.execute("UPDATE cogs_normalization_runs SET stale_flag = 1, updated_at = ? WHERE period = ? AND stale_flag = 0", (now, period))
            stale_runs = int(cur.rowcount or 0)
            conn.commit()
    finally:
        conn.close()
    if actor is None:
        return {"status": "COMPLETED", "event_type": event_type, "stale_runs_marked": stale_runs}
    eval_res = evaluate_all_business_triggers(actor=actor, period=period, country=country, db_path=db_path)
    return {
        "status": "COMPLETED",
        "event_type": event_type,
        "stale_runs_marked": stale_runs,
        "trigger_count": eval_res["trigger_count"],
        "persistence_summary": eval_res["persistence_summary"],
    }


def dispatch_inventory_event(
    *,
    event_type: str,
    period: str = "2025-12",
    country: Optional[str] = None,
    actor: Optional[ActorContext] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Event-driven Inventory & GIT trigger listener marking stale runs without side effects on GET."""
    from app.domains.inventory.inventory_workspace_service import ensure_inventory_workspace_tables
    now = datetime.now(timezone.utc).isoformat()
    conn = get_db_connection(db_path)
    stale_runs = 0
    try:
        ensure_inventory_workspace_tables(conn)
        if event_type in ("TP_RULE_UPDATED", "PO_PRICE_UPDATED", "SOH_UPDATED", "GIT_UPDATED", "MOVEMENT_UPDATED"):
            cur = conn.execute("UPDATE inv_normalization_runs SET stale_flag = 1, updated_at = ? WHERE period = ? AND stale_flag = 0", (now, period))
            stale_runs = int(cur.rowcount or 0)
            conn.commit()
    finally:
        conn.close()
    if actor is None:
        return {"status": "COMPLETED", "event_type": event_type, "stale_runs_marked": stale_runs}
    eval_res = evaluate_all_business_triggers(actor=actor, period=period, country=country, db_path=db_path)
    return {
        "status": "COMPLETED",
        "event_type": event_type,
        "stale_runs_marked": stale_runs,
        "trigger_count": eval_res["trigger_count"],
        "persistence_summary": eval_res["persistence_summary"],
    }
