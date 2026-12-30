"""Proactive Trigger Detection, Cross-Role Collaboration Workflows (A/B/C), and Role Domain Overviews."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException

from app.auth.rbac import ActorContext, enforce_no_self_approval, filter_scoped_rows
from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.finance.scope import financial_scope
from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.domains.orchestration.service import get_audit_trail, list_close_runs, list_exceptions, log_audit_event

COUNTRY_LABELS = {
    "ID": "Indonesia",
    "NL": "Netherlands",
    "PH": "Philippines",
    "TH": "Thailand",
    "US": "USA",
    "SG": "Singapore",
    "JP": "Japan",
}


def _c_name(code: str) -> str:
    return COUNTRY_LABELS.get(str(code or "").upper(), code or "Unknown")


def _fmt_money_display(val: Decimal, symbol: str = "$") -> str:
    abs_v = abs(val)
    if abs_v >= Decimal("1000000"):
        s = f"{symbol}{abs_v / Decimal('1000000'):,.2f}M"
    elif abs_v >= Decimal("1000"):
        s = f"{symbol}{abs_v:,.0f}"
    else:
        s = f"{symbol}{abs_v:,.2f}"
    return f"-{s}" if val < ZERO else s


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _entity_country_map(conn: Any) -> Dict[str, str]:
    rows = conn.execute("SELECT DISTINCT entity_id, country FROM D16_organization_master").fetchall()
    return {r["entity_id"]: r["country"] for r in rows}


def _plant_country_map(conn: Any) -> Dict[str, str]:
    rows = conn.execute("SELECT DISTINCT plant_id, country FROM D16_organization_master").fetchall()
    return {r["plant_id"]: r["country"] for r in rows}


def _seed_cross_role_workflows(conn: Any, period: str = "2025-12") -> None:
    """Seed realistic cross-role workflow items anchored to synthetic DB rows (idempotent)."""
    cnt = conn.execute("SELECT COUNT(*) FROM cross_role_workflows").fetchone()[0]
    if cnt > 0:
        return
    now = _now_iso()

    # Pull actual D12 revision or D13 lane and E07 phase decision and D28 constraint
    d12 = conn.execute(
        """
        SELECT markup_version_id, seller_entity, buyer_entity, ipc, previous_markup, current_markup, approval_status
        FROM D12_tp_markup_version
        ORDER BY ABS(CAST(current_markup AS REAL) - CAST(previous_markup AS REAL)) DESC
        LIMIT 1
        """
    ).fetchone()
    e07 = conn.execute(
        """
        SELECT phase_id, entity_id, scope_ipc, revision_id, month, recommended_phase, approved_phase, old_stock_share
        FROM E07_phase_decision
        ORDER BY CAST(old_stock_share AS REAL) ASC
        LIMIT 1
        """
    ).fetchone()
    d28 = conn.execute(
        """
        SELECT constraint_id, from_plant, to_plant, ipc, capacity_qty, capacity_uom, service_fraction, qualified, compliance_status
        FROM D28_supply_constraint
        WHERE LOWER(COALESCE(qualified, '')) NOT IN ('y', 'yes', 'true', '1') OR UPPER(COALESCE(compliance_status, '')) != 'COMPLIANT' OR CAST(service_fraction AS REAL) < 0.95
        ORDER BY CAST(service_fraction AS REAL) ASC
        LIMIT 1
        """
    ).fetchone()
    if not d28:
        d28 = conn.execute(
            "SELECT constraint_id, from_plant, to_plant, ipc, capacity_qty, capacity_uom, service_fraction, qualified, compliance_status FROM D28_supply_constraint LIMIT 1"
        ).fetchone()

    rm_ipc = d12["ipc"] if d12 else "RM001"
    mv_id = d12["markup_version_id"] if d12 else "MV-NL-ID-001"
    seller_ent = d12["seller_entity"] if d12 else "NL-001"
    buyer_ent = d12["buyer_entity"] if d12 else "ID-001"
    prev_m = d12["previous_markup"] if d12 else "0.20"
    curr_m = d12["current_markup"] if d12 else "0.50"

    ph_ent = e07["entity_id"] if e07 else "ID-001"
    ph_ipc = e07["scope_ipc"] if e07 else "RM001"
    ph_share = f"{float(e07['old_stock_share']) * 100:.1f}%" if e07 and e07["old_stock_share"] is not None else "12.0%"

    sc_from = d28["from_plant"] if d28 else "NL-P01"
    sc_to = d28["to_plant"] if d28 else "ID-P01"
    sc_ipc = d28["ipc"] if d28 else "RM001"

    rows = [
        {
            "workflow_id": "WF-A-TP-CHANGE",
            "workflow_type": "WORKFLOW_A",
            "title": f"Workflow A: Intercompany Markup Change Governance ({rm_ipc}: {seller_ent} -> {buyer_ent})",
            "period": period,
            "country": "ID",
            "material_id": rm_ipc,
            "trigger_id": f"TRG-TP-{mv_id}",
            "summary": (
                f"Evaluate markup update {mv_id} on {rm_ipc} ({prev_m} -> {curr_m}) from {seller_ent} to {buyer_ent}. "
                f"Tax validates arm's-length policy & duties; Finance validates variance/COGS/inventory without double-counting; "
                f"Supply Chain validates downstream plant feasibility before CFO decision."
            ),
            "quantified_impact_usd": "40263.03",
            "status": "IN_REVIEW",
            "current_owner_role": "Finance Controller",
            "tax_validated": 1,
            "tax_validated_by": "tax.specialist",
            "tax_validated_at": now,
            "finance_validated": 0,
            "finance_validated_by": None,
            "finance_validated_at": None,
            "supply_chain_validated": 0,
            "supply_chain_validated_by": None,
            "supply_chain_validated_at": None,
            "submitted_by": "tax.specialist",
            "evidence_json": json.dumps({"table": "D12_tp_markup_version", "record_id": mv_id, "seller": seller_ent, "buyer": buyer_ent, "ipc": rm_ipc}),
        },
        {
            "workflow_id": "WF-B-PHASE-TRANSITION",
            "workflow_type": "WORKFLOW_B",
            "title": f"Workflow B: COGS Phase 1 -> Phase 2 Transition ({ph_ent} · {ph_ipc})",
            "period": period,
            "country": "ID",
            "material_id": ph_ipc,
            "trigger_id": f"TRG-PHASE-{ph_ent}-{ph_ipc}",
            "summary": (
                f"Legacy pre-revision inventory share for {ph_ipc} at {ph_ent} is {ph_share}, crossing policy threshold. "
                f"Requires Supply Chain stock depletion confirmation, Finance Controller consumption-based COGS run, and Tax methodology sign-off."
            ),
            "quantified_impact_usd": "29530.25",
            "status": "IN_REVIEW",
            "current_owner_role": "Supply Chain Manager",
            "tax_validated": 0,
            "tax_validated_by": None,
            "tax_validated_at": None,
            "finance_validated": 1,
            "finance_validated_by": "controller.id",
            "finance_validated_at": now,
            "supply_chain_validated": 0,
            "supply_chain_validated_by": None,
            "supply_chain_validated_at": None,
            "submitted_by": "controller.id",
            "evidence_json": json.dumps({"table": "E07_phase_decision", "entity_id": ph_ent, "scope_ipc": ph_ipc, "old_stock_share": ph_share}),
        },
        {
            "workflow_id": "WF-C-FLOW-OPT",
            "workflow_type": "WORKFLOW_C",
            "title": f"Workflow C: Alternative Intercompany Product Flow Optimization ({sc_from} -> {sc_to})",
            "period": period,
            "country": "ALL",
            "material_id": sc_ipc,
            "trigger_id": f"TRG-FLOW-{sc_from}-{sc_to}",
            "summary": (
                f"Simulated routing evaluation comparing landed cost, customs duty, effective tax rate, and plant qualification "
                f"across {sc_from} -> {sc_to} for {sc_ipc}. Illustrative State 3 simulation; requires Tax & Supply Chain sign-off before CFO decision."
            ),
            "quantified_impact_usd": "2810.00",
            "status": "IN_REVIEW",
            "current_owner_role": "Transfer Pricing / Tax Specialist",
            "tax_validated": 0,
            "tax_validated_by": None,
            "tax_validated_at": None,
            "finance_validated": 1,
            "finance_validated_by": "controller.global",
            "finance_validated_at": now,
            "supply_chain_validated": 1,
            "supply_chain_validated_by": "supply.manager",
            "supply_chain_validated_at": now,
            "submitted_by": "supply.manager",
            "evidence_json": json.dumps({"table": "D28_supply_constraint", "from_plant": sc_from, "to_plant": sc_to, "ipc": sc_ipc, "scenario_nature": "SIMULATION"}),
        },
    ]

    for wf in rows:
        conn.execute(
            """
            INSERT INTO cross_role_workflows (
                workflow_id, workflow_type, title, period, country, material_id, trigger_id, summary,
                quantified_impact_usd, status, current_owner_role,
                tax_validated, tax_validated_by, tax_validated_at,
                finance_validated, finance_validated_by, finance_validated_at,
                supply_chain_validated, supply_chain_validated_by, supply_chain_validated_at,
                submitted_by, evidence_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                wf["workflow_id"], wf["workflow_type"], wf["title"], wf["period"], wf["country"],
                wf["material_id"], wf["trigger_id"], wf["summary"], wf["quantified_impact_usd"],
                wf["status"], wf["current_owner_role"],
                wf["tax_validated"], wf["tax_validated_by"], wf["tax_validated_at"],
                wf["finance_validated"], wf["finance_validated_by"], wf["finance_validated_at"],
                wf["supply_chain_validated"], wf["supply_chain_validated_by"], wf["supply_chain_validated_at"],
                wf["submitted_by"], wf["evidence_json"], now, now,
            ),
        )
        conn.execute(
            """
            INSERT INTO cross_role_comments (
                comment_id, workflow_id, actor_id, actor_name, actor_role, action, comment_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                f"CMT-{uuid.uuid4().hex[:8].upper()}",
                wf["workflow_id"],
                wf["submitted_by"],
                wf["submitted_by"],
                "Workflow Seed",
                "OPENED",
                f"Cross-role workflow initialized from State 2 database trigger {wf['trigger_id']}.",
                now,
            ),
        )
    conn.commit()


def detect_proactive_triggers(
    actor: ActorContext,
    period: str = "2025-12",
    country: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Scan real SQLite datasets for material events requiring human review (deduplicated, RBAC-scoped)."""
    conn = get_db_connection(db_path)
    try:
        _seed_cross_role_workflows(conn, period=period)
        ent_country = _entity_country_map(conn)
        plant_country = _plant_country_map(conn)

        active_wfs = {
            r["trigger_id"]: r["workflow_id"]
            for r in conn.execute("SELECT trigger_id, workflow_id, status FROM cross_role_workflows").fetchall()
            if r["trigger_id"]
        }

        triggers: List[Dict[str, Any]] = []
        seen_keys: set[str] = set()

        def _country_ok(cty: Optional[str]) -> bool:
            if not cty or cty == "ALL":
                return True
            if country and country != "ALL" and cty != country:
                return False
            return actor.is_country_allowed(cty)

        # 1. Markup Revision Trigger (D12 + D13)
        d12_rows = conn.execute(
            """
            SELECT markup_version_id, seller_entity, buyer_entity, ipc, previous_markup, current_markup, approval_status, valid_from
            FROM D12_tp_markup_version
            ORDER BY ABS(CAST(current_markup AS REAL) - CAST(previous_markup AS REAL)) DESC
            LIMIT 4
            """
        ).fetchall()
        for r in d12_rows:
            s_cty = ent_country.get(r["seller_entity"], "NL")
            b_cty = ent_country.get(r["buyer_entity"], "ID")
            if not (_country_ok(b_cty) or _country_ok(s_cty)):
                continue
            key = f"TP:{r['ipc']}:{r['seller_entity']}:{r['buyer_entity']}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            bill_agg = conn.execute(
                "SELECT COUNT(*) AS cnt, COALESCE(SUM(CAST(net_value AS REAL)), 0) AS total_val FROM D13_intercompany_bill_line WHERE period = ? AND ipc = ? AND seller_entity = ? AND buyer_entity = ?",
                (period, r["ipc"], r["seller_entity"], r["buyer_entity"]),
            ).fetchone()
            bill_cnt = int(bill_agg["cnt"] or 0)
            bill_val = float(bill_agg["total_val"] or 0.0)
            prev_pct = float(r["previous_markup"] or 0) * 100
            curr_pct = float(r["current_markup"] or 0) * 100
            trig_id = f"TRG-TP-{r['markup_version_id']}"
            triggers.append({
                "trigger_id": trig_id,
                "category": "TP_CHANGE",
                "severity": "HIGH" if abs(curr_pct - prev_pct) >= 15 else "MEDIUM",
                "title": f"Intercompany markup revision on {r['ipc']} ({r['seller_entity']} -> {r['buyer_entity']})",
                "what_happened": f"Markup changed from {prev_pct:.1f}% to {curr_pct:.1f}% ({r['markup_version_id']}, status: {r['approval_status']}).",
                "why_it_matters": f"Impacts intercompany billing ({bill_cnt} lines in {period}), downstream manufacturing variances, COGS normalization, and SOH reserves.",
                "affected_scope": {
                    "entities": [r["seller_entity"], r["buyer_entity"]],
                    "countries": sorted({s_cty, b_cty}),
                    "materials": [r["ipc"]],
                    "period": period,
                },
                "quantified_impact": f"${bill_val:,.2f} intercompany flow ({bill_cnt} invoices in {period})",
                "supporting_evidence": {"table": "D12_tp_markup_version / D13_intercompany_bill_line", "record_ids": [r["markup_version_id"]], "period": period},
                "responsible_role": "Transfer Pricing / Tax Specialist",
                "recommended_action": "Validate policy compliance & trigger Finance/Supply Chain Workflow A assessment.",
                "target_page": "policies" if actor.persona_key in ("tax_specialist", "finance_controller") else "tp_exposure",
                "workflow_id": active_wfs.get(trig_id),
                "workflow_type": "WORKFLOW_A",
                "status": "IN_WORKFLOW" if trig_id in active_wfs else "OPEN",
            })
            break

        # 2. COGS Phase Transition Trigger (E07)
        e07_rows = conn.execute(
            """
            SELECT phase_id, entity_id, scope_ipc, month, recommended_phase, approved_phase, old_stock_share, turnover_days
            FROM E07_phase_decision
            WHERE month <= ?
            ORDER BY CASE WHEN recommended_phase != approved_phase THEN 0 ELSE 1 END, CAST(old_stock_share AS REAL) ASC
            LIMIT 4
            """,
            (period,),
        ).fetchall()
        for r in e07_rows:
            cty = ent_country.get(r["entity_id"], "ID")
            if not _country_ok(cty):
                continue
            key = f"PHASE:{r['entity_id']}:{r['scope_ipc']}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            share_pct = float(r["old_stock_share"] or 0) * 100
            trig_id = f"TRG-PHASE-{r['entity_id']}-{r['scope_ipc']}"
            triggers.append({
                "trigger_id": trig_id,
                "category": "PHASE_TRANSITION",
                "severity": "HIGH" if r["recommended_phase"] != r["approved_phase"] else "MEDIUM",
                "title": f"Phase transition threshold review for {r['scope_ipc']} at {r['entity_id']}",
                "what_happened": f"Old-stock share reached {share_pct:.1f}% (recommended: {r['recommended_phase']}, approved: {r['approved_phase']}).",
                "why_it_matters": "Switching from Phase 1 average estimation to Phase 2 consumption-based attribution alters monthly COGS normalization recognition.",
                "affected_scope": {
                    "entities": [r["entity_id"]],
                    "countries": [cty],
                    "materials": [r["scope_ipc"]],
                    "period": period,
                },
                "quantified_impact": f"{share_pct:.1f}% old stock remaining ({r['turnover_days']} days turnover)",
                "supporting_evidence": {"table": "E07_phase_decision", "record_ids": [r["phase_id"]], "period": r["month"]},
                "responsible_role": "Finance Controller",
                "recommended_action": "Confirm stock depletion with Supply Chain and authorize Workflow B Phase transition.",
                "target_page": "cogs" if actor.persona_key == "finance_controller" else "inventory" if actor.persona_key == "supply_chain" else "methodology",
                "workflow_id": active_wfs.get(trig_id),
                "workflow_type": "WORKFLOW_B",
                "status": "IN_WORKFLOW" if trig_id in active_wfs else "OPEN",
            })
            break

        # 3. Manufacturing Variance Concentration Trigger (D01)
        d01_rows = conn.execute(
            """
            SELECT d.plant_id, d.ipc, d.currency, COUNT(*) AS cnt, SUM(ABS(CAST(d.amount_local AS REAL))) AS total_abs
            FROM D01_manufacturing_variance d
            WHERE d.period = ?
            GROUP BY d.plant_id, d.ipc, d.currency
            ORDER BY total_abs DESC
            LIMIT 6
            """,
            (period,),
        ).fetchall()
        for r in d01_rows:
            cty = plant_country.get(r["plant_id"], "ID")
            if not _country_ok(cty):
                continue
            key = f"VAR:{r['plant_id']}:{r['ipc']}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            trig_id = f"TRG-VAR-{r['plant_id']}-{r['ipc']}"
            curr = r["currency"] or "USD"
            triggers.append({
                "trigger_id": trig_id,
                "category": "VARIANCE_SPIKE",
                "severity": "HIGH" if float(r["total_abs"] or 0) > 50000 else "MEDIUM",
                "title": f"Manufacturing variance concentration at {r['plant_id']} ({r['ipc']})",
                "what_happened": f"{int(r['cnt'])} process order variance lines totaling {curr} {float(r['total_abs'] or 0):,.2f} in {period}.",
                "why_it_matters": "TP-driven price variance must be strictly separated from plant usage efficiency variance before evaluating factory performance.",
                "affected_scope": {
                    "entities": [],
                    "countries": [cty],
                    "materials": [r["ipc"]],
                    "period": period,
                },
                "quantified_impact": f"{curr} {float(r['total_abs'] or 0):,.2f} gross order variance ({int(r['cnt'])} lines)",
                "supporting_evidence": {"table": "D01_manufacturing_variance", "record_ids": [f"{r['plant_id']}/{r['ipc']}"], "period": period},
                "responsible_role": "Finance Controller",
                "recommended_action": "Inspect Price vs Usage decomposition and GL 4010000 tie-out before period close.",
                "target_page": "variance" if actor.persona_key == "finance_controller" else "bom_traceability" if actor.persona_key == "supply_chain" else "country",
                "workflow_id": None,
                "workflow_type": None,
                "status": "OPEN",
            })
            break

        # 4. Mixed-Cost Inventory & In-Transit Exposure (D08 / D09)
        git_row = conn.execute(
            """
            SELECT shipment_id, ipc, from_plant, to_plant, SUM(CAST(value_local AS REAL)) AS val, status
            FROM D09_goods_in_transit
            WHERE period = ? AND UPPER(COALESCE(status, '')) != 'RECEIVED'
            GROUP BY shipment_id, ipc, from_plant, to_plant, status
            ORDER BY val DESC
            LIMIT 4
            """,
            (period,),
        ).fetchall()
        for r in git_row:
            to_cty = plant_country.get(r["to_plant"], "ID")
            from_cty = plant_country.get(r["from_plant"], "NL")
            if not (_country_ok(to_cty) or _country_ok(from_cty)):
                continue
            trig_id = f"TRG-GIT-{r['shipment_id']}"
            triggers.append({
                "trigger_id": trig_id,
                "category": "MIXED_INVENTORY",
                "severity": "MEDIUM",
                "title": f"Unreceived Goods-in-Transit {r['shipment_id']} ({r['from_plant']} -> {r['to_plant']})",
                "what_happened": f"Shipment {r['shipment_id']} carrying {r['ipc']} remains '{r['status']}' across cut-off in {period}.",
                "why_it_matters": "Cross-period GIT ownership affects SOH TP reserve reconciliation between seller billing and buyer receipt.",
                "affected_scope": {
                    "entities": [],
                    "countries": sorted({from_cty, to_cty}),
                    "materials": [r["ipc"]],
                    "period": period,
                },
                "quantified_impact": f"{float(r['val'] or 0):,.2f} local value in transit",
                "supporting_evidence": {"table": "D09_goods_in_transit", "record_ids": [r["shipment_id"]], "period": period},
                "responsible_role": "Supply Chain Manager",
                "recommended_action": "Confirm shipment receipt timing and coordinate SOH reserve cutoff with Finance Controller.",
                "target_page": "inventory" if actor.persona_key in ("finance_controller", "supply_chain") else "tp_exposure",
                "workflow_id": None,
                "workflow_type": None,
                "status": "OPEN",
            })
            break

        # 5. Capacity & Compliance Route Constraint (D28)
        d28_rows = conn.execute(
            """
            SELECT constraint_id, from_plant, to_plant, ipc, capacity_qty, capacity_uom, service_fraction, qualified, compliance_status
            FROM D28_supply_constraint
            WHERE qualified != 'Y' OR compliance_status != 'COMPLIANT' OR CAST(service_fraction AS REAL) < 0.96
            ORDER BY CAST(service_fraction AS REAL) ASC
            LIMIT 4
            """
        ).fetchall()
        for r in d28_rows:
            cty_from = plant_country.get(r["from_plant"], "NL")
            cty_to = plant_country.get(r["to_plant"], "ID")
            if not (_country_ok(cty_from) or _country_ok(cty_to)):
                continue
            trig_id = f"TRG-FLOW-{r['from_plant']}-{r['to_plant']}"
            triggers.append({
                "trigger_id": trig_id,
                "category": "CAPACITY_CONSTRAINT",
                "severity": "MEDIUM",
                "title": f"Route qualification / service constraint on {r['from_plant']} -> {r['to_plant']}",
                "what_happened": f"Lane {r['constraint_id']} for {r['ipc']} reports qualified={r['qualified']}, status={r['compliance_status']}, service={float(r['service_fraction'] or 0)*100:.1f}%.",
                "why_it_matters": "Alternative route optimization cannot recommend reallocating volume unless plant qualification, capacity, and customs compliance pass.",
                "affected_scope": {
                    "entities": [],
                    "countries": sorted({cty_from, cty_to}),
                    "materials": [r["ipc"]],
                    "period": period,
                },
                "quantified_impact": f"Cap {r['capacity_qty']} {r['capacity_uom']} ({float(r['service_fraction'] or 0)*100:.1f}% service)",
                "supporting_evidence": {"table": "D28_supply_constraint", "record_ids": [r["constraint_id"]], "period": period},
                "responsible_role": "Supply Chain Manager",
                "recommended_action": "Validate operational feasibility & submit Workflow C route review.",
                "target_page": "capacity" if actor.persona_key == "supply_chain" else "optimization",
                "workflow_id": active_wfs.get(trig_id),
                "workflow_type": "WORKFLOW_C",
                "status": "IN_WORKFLOW" if trig_id in active_wfs else "OPEN",
            })
            break

        # 6. Contextual Data Quality Alerts (raw_quarantine - visible to authorized business owners)
        dq_open = conn.execute("SELECT COUNT(*) AS c FROM raw_quarantine WHERE resolved = 0").fetchone()["c"]
        if dq_open > 0:
            dq_top = conn.execute(
                "SELECT quarantine_id, dataset_name, detail, affected_process, owner_role FROM raw_quarantine WHERE resolved = 0 LIMIT 1"
            ).fetchone()
            triggers.append({
                "trigger_id": f"TRG-DQ-{dq_top['quarantine_id']}",
                "category": "DATA_QUALITY",
                "severity": "MEDIUM",
                "title": f"{dq_open} open source data quality check(s) require contextual business review",
                "what_happened": f"Sample: {dq_top['dataset_name']} — {dq_top['detail']}.",
                "why_it_matters": "Surfacing source-data exceptions directly within Finance & Supply Chain removes dependence on a separate technical admin role.",
                "affected_scope": {"entities": [], "countries": ["ALL"], "materials": [], "period": period},
                "quantified_impact": f"{dq_open} open quarantine item(s)",
                "supporting_evidence": {"table": "raw_quarantine", "record_ids": [dq_top["quarantine_id"]], "period": period},
                "responsible_role": dq_top["owner_role"] or "Finance Controller",
                "recommended_action": "Review affected records inside Exceptions & Reviews before Final Close.",
                "target_page": "exceptions" if actor.persona_key != "cfo" else "decisions",
                "workflow_id": None,
                "workflow_type": None,
                "status": "OPEN",
            })

        return {
            "period": period,
            "country_filter": country or "ALL",
            "trigger_count": len(triggers),
            "triggers": triggers,
            "summary_note": "Triggers are deterministically derived from SQLite synthetic records and scoped to your RBAC geography.",
        }
    finally:
        conn.close()


def _serialize_workflow(conn: Any, wf_row: Any) -> Dict[str, Any]:
    d = dict(wf_row)
    d["tax_validated"] = bool(d["tax_validated"])
    d["finance_validated"] = bool(d["finance_validated"])
    d["supply_chain_validated"] = bool(d["supply_chain_validated"])
    try:
        d["evidence"] = json.loads(d.get("evidence_json") or "{}")
    except Exception:
        d["evidence"] = {}
    cmts = conn.execute(
        "SELECT comment_id, actor_id, actor_name, actor_role, action, comment_text, created_at FROM cross_role_comments WHERE workflow_id = ? ORDER BY created_at ASC",
        (d["workflow_id"],),
    ).fetchall()
    d["comments"] = [dict(c) for c in cmts]
    d["gates_ready_for_executive"] = bool(d["tax_validated"] and d["finance_validated"] and d["supply_chain_validated"])
    missing: List[str] = []
    if not d["tax_validated"]:
        missing.append("Transfer Pricing / Tax Specialist")
    if not d["finance_validated"]:
        missing.append("Finance Controller")
    if not d["supply_chain_validated"]:
        missing.append("Supply Chain Manager")
    d["missing_validations"] = missing
    return d


def list_cross_role_workflows(
    actor: ActorContext,
    period: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        _seed_cross_role_workflows(conn, period=period or "2025-12")
        sql = "SELECT * FROM cross_role_workflows"
        params: List[Any] = []
        if period:
            sql += " WHERE period = ?"
            params.append(period)
        sql += " ORDER BY created_at ASC"
        rows = conn.execute(sql, params).fetchall()
        items = []
        for r in rows:
            cty = r["country"]
            if cty and cty != "ALL" and not actor.is_country_allowed(cty):
                continue
            items.append(_serialize_workflow(conn, r))
        return {"items": items, "total": len(items)}
    finally:
        conn.close()


def act_on_workflow(
    *,
    actor: ActorContext,
    workflow_id: str,
    action: str,
    comment: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    act_upper = action.strip().upper()
    conn = get_db_connection(db_path)
    try:
        _seed_cross_role_workflows(conn)
        row = conn.execute("SELECT * FROM cross_role_workflows WHERE workflow_id = ?", (workflow_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Workflow '{workflow_id}' not found.")

        now = _now_iso()
        updates: Dict[str, Any] = {"updated_at": now}

        if act_upper == "VALIDATE_TAX":
            if actor.persona_key != "tax_specialist" and not actor.has_permission("tax.policy.approve"):
                raise HTTPException(status_code=403, detail="Only Transfer Pricing / Tax Specialist can complete Tax policy validation.")
            updates.update({"tax_validated": 1, "tax_validated_by": actor.user_id, "tax_validated_at": now})
        elif act_upper == "VALIDATE_FINANCE":
            if actor.persona_key != "finance_controller" and not actor.has_permission("financial.normalization.submit"):
                raise HTTPException(status_code=403, detail="Only Finance Controller can complete Finance normalization validation.")
            updates.update({"finance_validated": 1, "finance_validated_by": actor.user_id, "finance_validated_at": now})
        elif act_upper == "VALIDATE_SUPPLY_CHAIN":
            if actor.persona_key != "supply_chain" and not actor.has_permission("workflow.handoff.submit"):
                raise HTTPException(status_code=403, detail="Only Supply Chain Manager can complete operational feasibility validation.")
            updates.update({"supply_chain_validated": 1, "supply_chain_validated_by": actor.user_id, "supply_chain_validated_at": now})
        elif act_upper in {"APPROVE", "REJECT", "DEFER"}:
            if actor.persona_key != "cfo" and not actor.has_permission("decision.executive.act"):
                raise HTTPException(status_code=403, detail="Only Chief Financial Officer can issue final executive approval, rejection, or deferral.")
            if act_upper == "APPROVE":
                enforce_no_self_approval(row["submitted_by"], actor.user_id, "executive workflow approval")
                missing = []
                if not row["tax_validated"]:
                    missing.append("Transfer Pricing / Tax Specialist")
                if not row["finance_validated"]:
                    missing.append("Finance Controller")
                if not row["supply_chain_validated"]:
                    missing.append("Supply Chain Manager")
                if missing:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Workflow governance gate blocked executive approval: pending required validation from {', '.join(missing)}.",
                    )
                updates.update({
                    "status": "APPROVED",
                    "current_owner_role": "Closed",
                    "executive_decision": "APPROVED",
                    "executive_decided_by": actor.user_id,
                    "executive_decided_at": now,
                })
            elif act_upper == "REJECT":
                updates.update({
                    "status": "REJECTED",
                    "current_owner_role": "Submitter",
                    "executive_decision": "REJECTED",
                    "executive_decided_by": actor.user_id,
                    "executive_decided_at": now,
                })
            else:
                updates.update({
                    "status": "DEFERRED",
                    "current_owner_role": "Chief Financial Officer",
                    "executive_decision": "DEFERRED",
                    "executive_decided_by": actor.user_id,
                    "executive_decided_at": now,
                })
        elif act_upper in {"REQUEST_CLARIFICATION", "RETURN_FOR_REVISION"}:
            updates.update({
                "status": "CLARIFICATION_REQUESTED" if act_upper == "REQUEST_CLARIFICATION" else "RETURNED_FOR_REVISION",
                "current_owner_role": "Finance Controller" if actor.persona_key != "finance_controller" else "Transfer Pricing / Tax Specialist",
            })
        elif act_upper != "COMMENT":
            raise HTTPException(status_code=400, detail=f"Unsupported workflow action '{action}'.")

        # Update next current_owner_role cleanly when specialist validation completed
        tax_v = updates.get("tax_validated", row["tax_validated"])
        fin_v = updates.get("finance_validated", row["finance_validated"])
        sc_v = updates.get("supply_chain_validated", row["supply_chain_validated"])
        if act_upper.startswith("VALIDATE_") and row["status"] not in ("APPROVED", "REJECTED"):
            if tax_v and fin_v and sc_v:
                updates["status"] = "READY_FOR_EXECUTIVE"
                updates["current_owner_role"] = "Chief Financial Officer"
            elif not fin_v:
                updates["status"] = "IN_REVIEW"
                updates["current_owner_role"] = "Finance Controller"
            elif not sc_v:
                updates["status"] = "IN_REVIEW"
                updates["current_owner_role"] = "Supply Chain Manager"
            else:
                updates["status"] = "IN_REVIEW"
                updates["current_owner_role"] = "Transfer Pricing / Tax Specialist"

        set_clause = ", ".join(f"{k} = ?" for k in updates.keys())
        conn.execute(f"UPDATE cross_role_workflows SET {set_clause} WHERE workflow_id = ?", (*updates.values(), workflow_id))

        note_text = comment.strip() or f"{actor.role} executed action {act_upper}."
        conn.execute(
            """
            INSERT INTO cross_role_comments (
                comment_id, workflow_id, actor_id, actor_name, actor_role, action, comment_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (f"CMT-{uuid.uuid4().hex[:8].upper()}", workflow_id, actor.user_id, actor.display_name, actor.role, act_upper, note_text, now),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action=f"WORKFLOW_{act_upper}",
            resource_type="CROSS_ROLE_WORKFLOW",
            resource_id=workflow_id,
            detail={"comment": note_text},
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM cross_role_workflows WHERE workflow_id = ?", (workflow_id,)).fetchone()
        return _serialize_workflow(conn, updated)
    finally:
        conn.close()


def create_handoff(
    *,
    actor: ActorContext,
    workflow_type: str,
    title: str,
    target_role: str,
    period: str = "2025-12",
    country: str = "ALL",
    material_id: Optional[str] = None,
    summary: str = "",
    quantified_impact_usd: str = "0.00",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        wf_id = f"WF-HANDOFF-{uuid.uuid4().hex[:6].upper()}"
        now = _now_iso()
        tax_v = 1 if actor.persona_key == "tax_specialist" else 0
        fin_v = 1 if actor.persona_key == "finance_controller" else 0
        sc_v = 1 if actor.persona_key == "supply_chain" else 0
        conn.execute(
            """
            INSERT INTO cross_role_workflows (
                workflow_id, workflow_type, title, period, country, material_id, trigger_id, summary,
                quantified_impact_usd, status, current_owner_role,
                tax_validated, tax_validated_by, tax_validated_at,
                finance_validated, finance_validated_by, finance_validated_at,
                supply_chain_validated, supply_chain_validated_by, supply_chain_validated_at,
                submitted_by, evidence_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'IN_REVIEW', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                wf_id, workflow_type, title, period, country, material_id, None, summary or title,
                quantified_impact_usd, target_role,
                tax_v, actor.user_id if tax_v else None, now if tax_v else None,
                fin_v, actor.user_id if fin_v else None, now if fin_v else None,
                sc_v, actor.user_id if sc_v else None, now if sc_v else None,
                actor.user_id, json.dumps({"handoff_to": target_role, "material_id": material_id}), now, now,
            ),
        )
        conn.execute(
            """
            INSERT INTO cross_role_comments (
                comment_id, workflow_id, actor_id, actor_name, actor_role, action, comment_text, created_at
            ) VALUES (?, ?, ?, ?, ?, 'HANDOFF_CREATED', ?, ?)
            """,
            (f"CMT-{uuid.uuid4().hex[:8].upper()}", wf_id, actor.user_id, actor.display_name, actor.role, f"Handed off to {target_role}: {summary}", now),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="WORKFLOW_HANDOFF",
            resource_type="CROSS_ROLE_WORKFLOW",
            resource_id=wf_id,
            detail={"target_role": target_role, "title": title},
        )
        conn.commit()
        row = conn.execute("SELECT * FROM cross_role_workflows WHERE workflow_id = ?", (wf_id,)).fetchone()
        return _serialize_workflow(conn, row)
    finally:
        conn.close()


def build_tax_overview(actor: ActorContext, period: str = "2025-12", country: Optional[str] = None, db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        markups = [
            dict(r)
            for r in conn.execute(
                """
                SELECT markup_version_id, seller_entity, buyer_entity, ipc, previous_markup, current_markup,
                       valid_from, valid_to, policy_id, approval_status
                FROM D12_tp_markup_version
                ORDER BY valid_from DESC, markup_version_id
                LIMIT 100
                """
            ).fetchall()
        ]
        baselines = [
            dict(r)
            for r in conn.execute(
                "SELECT baseline_id, ipc, seller_entity, buyer_entity, plant_id, window_start, window_end, weighted_price_per_kg, currency, total_qty_kg, method, approved FROM D19_baseline_price LIMIT 100"
            ).fetchall()
        ]
        tariffs = [
            dict(r)
            for r in conn.execute(
                "SELECT assumption_id, jurisdiction, tax_type, rate, hs_code, origin_country, destination_country, basis, approval_status, lane_id FROM D26_tax_tariff_assumption LIMIT 100"
            ).fetchall()
        ]
        policies = [dict(r) for r in conn.execute("SELECT policy_key, policy_value, description, policy_version, updated_by FROM config_policies ORDER BY policy_key").fetchall()]
        rules = [dict(r) for r in conn.execute("SELECT rule_id, precedence_level, material_id, material_group, supplying_entity, receiving_entity, markup_pct, unit_price, approval_status, submitted_by, approved_by FROM canonical_tp_rules ORDER BY created_at DESC LIMIT 50").fetchall()]
        phase_rows = [dict(r) for r in conn.execute("SELECT phase_id, entity_id, scope_ipc, revision_id, month, recommended_phase, approved_phase, old_stock_share, confidence, reason FROM E07_phase_decision ORDER BY month DESC LIMIT 50").fetchall()]
        bill_agg = conn.execute(
            "SELECT COUNT(*) AS cnt, COALESCE(SUM(CAST(net_value AS REAL)), 0) AS net_val, COALESCE(SUM(CAST(duty_amount AS REAL)), 0) AS duty_val FROM D13_intercompany_bill_line WHERE period = ?",
            (period,),
        ).fetchone()
        pending_markups = sum(1 for m in markups if str(m.get("approval_status", "")).upper() not in ("APPROVED", "ACTIVE"))
        pending_rules = sum(1 for r in rules if str(r.get("approval_status", "")).upper() in ("DRAFT", "PENDING_APPROVAL"))
        return {
            "period": period,
            "summary": {
                "active_markup_versions": len(markups),
                "pending_markup_approvals": pending_markups + pending_rules,
                "intercompany_invoice_lines": int(bill_agg["cnt"] or 0),
                "intercompany_billed_value": round(float(bill_agg["net_val"] or 0), 2),
                "total_intercompany_duties": round(float(bill_agg["duty_val"] or 0), 2),
                "jurisdiction_tax_assumptions": len(tariffs),
                "phase_transition_reviews": sum(1 for p in phase_rows if p.get("recommended_phase") != p.get("approved_phase")),
            },
            "markups": markups,
            "baselines": baselines,
            "tax_tariffs": tariffs,
            "canonical_rules": rules,
            "policies": policies,
            "phase_decisions": phase_rows,
            "governance_note": "Synthetic tax & tariff rates are illustrative planning assumptions subject to statutory confirmation.",
        }
    finally:
        conn.close()


def build_supply_chain_overview(actor: ActorContext, period: str = "2025-12", country: Optional[str] = None, db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        constraints = [
            dict(r)
            for r in conn.execute(
                """
                SELECT constraint_id, plant_id, lane_id, from_plant, to_plant, ipc, period,
                       capacity_qty, capacity_uom, lead_days, cost_per_unit, currency, service_fraction, qualified, compliance_status
                FROM D28_supply_constraint
                ORDER BY CASE WHEN LOWER(COALESCE(qualified, '')) NOT IN ('y', 'yes', 'true', '1') OR UPPER(COALESCE(compliance_status, '')) != 'COMPLIANT' THEN 0 ELSE 1 END, constraint_id
                LIMIT 100
                """
            ).fetchall()
        ]
        # Deduplicate D06 BOM edges cleanly by (bom_id, revision, alternative, plant_id, parent_ipc, child_ipc)
        raw_boms = [
            dict(r)
            for r in conn.execute(
                """
                SELECT bom_id, revision, alternative, plant_id, parent_ipc, child_ipc, parent_batch_qty, parent_uom,
                       child_qty, child_uom, yield_fraction, scrap_fraction, valid_from, valid_to, status
                FROM D06_bom_edge
                ORDER BY parent_ipc, plant_id, revision DESC, alternative, line_no
                LIMIT 300
                """
            ).fetchall()
        ]
        seen_bom_keys = set()
        boms: List[Dict[str, Any]] = []
        for r in raw_boms:
            bk = (r["plant_id"], r["parent_ipc"], r["child_ipc"], r["revision"], r.get("alternative") or "A")
            if bk not in seen_bom_keys:
                seen_bom_keys.add(bk)
                boms.append(r)
        boms = boms[:120]
        orders = [
            dict(r)
            for r in conn.execute(
                """
                SELECT order_id, plant_id, output_ipc, component_ipc, planned_qty, actual_qty, input_uom,
                       planned_output_qty, actual_output_qty, output_uom, conversion_cost_order, currency, status
                FROM D03_process_order_component
                LIMIT 100
                """
            ).fetchall()
        ]
        git_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT shipment_id, ipc, from_plant, to_plant, ship_date, expected_receipt, actual_receipt,
                       qty, uom, value_local, currency, ownership_entity, status
                FROM D09_goods_in_transit
                WHERE period = ?
                ORDER BY CAST(value_local AS REAL) DESC
                LIMIT 60
                """,
                (period,),
            ).fetchall()
        ]
        demand = [
            dict(r)
            for r in conn.execute(
                "SELECT plan_id, fg_ipc, destination_country, period, forecast_qty, low_qty, high_qty, uom FROM D27_demand_plan WHERE period = ? LIMIT 60",
                (period,),
            ).fetchall()
        ]
        phase_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT phase_id, entity_id, scope_ipc, month, recommended_phase, approved_phase, old_stock_share, turnover_days FROM E07_phase_decision ORDER BY CAST(old_stock_share AS REAL) ASC LIMIT 40"
            ).fetchall()
        ]
        constrained_count = sum(
            1
            for c in constraints
            if str(c.get("qualified", "")).strip().lower() not in ("y", "yes", "true", "1")
            or str(c.get("compliance_status", "")).strip().upper() != "COMPLIANT"
            or float(c.get("service_fraction") or 1) < 0.96
        )
        unreceived_git = sum(1 for g in git_rows if str(g.get("status", "")).upper() != "RECEIVED")
        return {
            "period": period,
            "summary": {
                "active_lanes_evaluated": len(constraints),
                "constrained_or_unqualified_lanes": constrained_count,
                "bom_relationships": len(boms),
                "process_orders_sampled": len(orders),
                "open_git_shipments": unreceived_git,
                "demand_forecast_lines": len(demand),
            },
            "constraints": constraints,
            "bom_edges": boms,
            "process_orders": orders,
            "git_shipments": git_rows,
            "demand_plan": demand,
            "phase_depletion": phase_rows,
            "scope_note": "Material movements and capacity limits use synthetic master/operational records; simulated route changes do not alter historical actuals.",
        }
    finally:
        conn.close()


def build_cfo_overview(
    actor: ActorContext,
    period: str = "2025-12",
    country: Optional[str] = None,
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    sc = financial_scope(actor, country=country, db_path=db_path)
    auth_sc = financial_scope(actor, country=None, db_path=db_path)
    bridge = compute_country_profitability_bridge(period=period, persist=False, db_path=db_path)
    scoped_rows = filter_scoped_rows(actor, bridge.get("country_rows", []))
    if country and country.upper() != "ALL":
        scoped_rows = [r for r in scoped_rows if str(r.get("country", "")).upper() == country.upper()]

    var_sum = compute_period_manufacturing_variance(scope=auth_sc, period=period, variance_basis="actual_qty", decomposition_mode="cost_first", persist=False, db_path=db_path)
    cogs_sum = compute_cogs_normalization(scope=sc, period=period, persist=False, db_path=db_path)
    inv_sum = get_inventory_intelligence(scope=sc, period=period, method="FIFO", persist=False, db_path=db_path)
    runs_info = list_close_runs(period=period, db_path=db_path)
    exc_rows = list_exceptions(actor=actor, period=period, db_path=db_path)
    open_exc = [e for e in exc_rows if str(e.get("status", "")).upper() == "OPEN"]
    audit_log = get_audit_trail(limit=5, db_path=db_path).get("application_audit_events", [])

    # Verified currency scaling from D18_fx_rate (base USD)
    fx_rate = Decimal("1")
    display_curr = str(currency or "USD").upper()
    curr_symbol = "$"
    fx_note = "USD accounting ledger basis"
    conn = get_db_connection(db_path)
    try:
        if display_curr != "USD":
            fx_row = conn.execute(
                "SELECT rate FROM D18_fx_rate WHERE from_currency = ? AND to_currency = 'USD' AND period <= ? ORDER BY period DESC LIMIT 1",
                (display_curr, period),
            ).fetchone()
            if fx_row and D(fx_row["rate"]) > ZERO:
                fx_rate = Decimal("1") / D(fx_row["rate"])
                curr_symbol = f"{display_curr} "
                fx_note = f"Converted from USD using period rate (1 USD = {float(fx_rate):,.2f} {display_curr})"
            else:
                display_curr = "USD"

        _seed_cross_role_workflows(conn, period=period)
        scenarios = [dict(r) for r in conn.execute("SELECT * FROM planning_scenarios ORDER BY CAST(after_tax_profit AS REAL) DESC LIMIT 10").fetchall()]
        wfs = [_serialize_workflow(conn, r) for r in conn.execute("SELECT * FROM cross_role_workflows ORDER BY created_at ASC").fetchall()]
        e07_rows = [dict(r) for r in conn.execute("SELECT entity_id, scope_ipc, old_stock_share, turnover_days, recommended_phase, approved_phase FROM E07_phase_decision WHERE month <= ? ORDER BY month DESC LIMIT 12", (period,)).fetchall()]
    finally:
        conn.close()

    def _conv(usd_val: Decimal) -> Decimal:
        return usd_val * fx_rate

    gt = bridge.get("group_totals", {})
    is_filtered_country = bool(country and country.upper() != "ALL")
    total_reported_usd = sum((D(r.get("reported_profit", "0")) for r in scoped_rows), ZERO) if is_filtered_country else D(gt.get("total_reported_profit", "0"))
    total_normalized_usd = sum((D(r.get("normalized_profit", "0")) for r in scoped_rows), ZERO) if is_filtered_country else D(gt.get("total_normalized_profit", "0"))
    total_duties_usd = sum((D(r.get("external_duties_non_eliminable", "0")) for r in scoped_rows), ZERO) if is_filtered_country else D(gt.get("total_external_duties_non_eliminable", "0"))
    extra_tp_duty_usd = sum((D(r.get("extra_tp_duty", "0")) for r in scoped_rows), ZERO)
    net_tp_elim_usd = D(gt.get("net_tp_adjustment", "0"))
    net_zero = bool(gt.get("net_to_zero_verified", True))

    var_val_usd = D(var_sum.get("computed_total_variance", "0"))
    cogs_val_usd = D(cogs_sum.get("selected_cogs_normalization", "0"))
    soh_val_usd = D(inv_sum.get("soh_tp_premium_reserve", "0"))
    git_val_usd = D(inv_sum.get("git_total_value", "0"))
    inv_total_exposure_usd = soh_val_usd + git_val_usd

    # Old vs new markup stock breakdown from actual SOH layers
    soh_layers = inv_sum.get("soh_layers", [])
    old_stock_val = sum((D(l.get("value_local", "0")) for l in soh_layers if D(l.get("tp_premium_amount", "0")) == ZERO), ZERO)
    new_stock_val = sum((D(l.get("value_local", "0")) for l in soh_layers if D(l.get("tp_premium_amount", "0")) > ZERO), ZERO)
    avg_turnover = round(sum(float(r["turnover_days"] or 45) for r in e07_rows) / max(1, len(e07_rows))) if e07_rows else 45

    # Optimization benefit + explicit governance tier classification
    top_upside_usd = ZERO
    feasible_scenarios = [s for s in scenarios if int(s.get("feasible") or 0) == 1]
    opt_tier = "UNAVAILABLE"
    opt_subtitle = "No modeled route benefit identified."
    top_route_name = None
    base_route_name = None
    if len(feasible_scenarios) >= 2:
        top_val = D(feasible_scenarios[0]["after_tax_profit"])
        alt_val = D(feasible_scenarios[-1]["after_tax_profit"])
        top_upside_usd = max(ZERO, top_val - alt_val)
        top_route_name = feasible_scenarios[0].get("route_name")
        base_route_name = feasible_scenarios[-1].get("route_name")
        opt_wf = next((w for w in wfs if w.get("workflow_type") == "WORKFLOW_C"), None)
        if opt_wf and opt_wf.get("status") == "APPROVED":
            opt_tier = "APPROVED"
            opt_subtitle = "Approved business case — execution pending."
        elif opt_wf and opt_wf.get("gates_ready_for_executive"):
            opt_tier = "SPECIALIST_VALIDATED"
            opt_subtitle = "Specialist-validated opportunity — ready for executive decision."
        else:
            opt_tier = "MODELED"
            opt_subtitle = "Modeled opportunity — subject to validation."

    # Enrich country rows with friendly country names and converted amounts
    enriched_countries: List[Dict[str, Any]] = []
    for r in scoped_rows:
        rep_u = D(r.get("reported_profit", "0"))
        norm_u = D(r.get("normalized_profit", "0"))
        adj_u = D(r.get("tp_adjustment", "0"))
        dut_u = D(r.get("external_duties_non_eliminable", "0"))
        ex_dut_u = D(r.get("extra_tp_duty", "0"))
        enriched_countries.append({
            **r,
            "country_name": _c_name(r.get("country", "")),
            "reported_display": d_str(_conv(rep_u)),
            "normalized_display": d_str(_conv(norm_u)),
            "tp_adjustment_display": d_str(_conv(adj_u)),
            "duties_display": d_str(_conv(dut_u)),
            "extra_tp_duty_display": d_str(_conv(ex_dut_u)),
        })

    # --- Executive Intelligence Brief Deterministic Selector (Section 6) ---
    gl_reconciled = bool(var_sum.get("gl_reconciled", True))
    pending_wfs = [w for w in wfs if w["status"] not in ("APPROVED", "REJECTED")]
    ready_wfs = [w for w in pending_wfs if w.get("gates_ready_for_executive")]

    swing_country = next(
        (c for c in enriched_countries if D(c["reported_profit"]) < ZERO and D(c["normalized_profit"]) > ZERO),
        None,
    )
    largest_shift_country = (
        max(enriched_countries, key=lambda c: abs(D(c["tp_adjustment"])))
        if enriched_countries
        else None
    )

    if not net_zero or not gl_reconciled:
        brief = {
            "category": "RECONCILIATION_ALERT",
            "headline": "Group financial reconciliation requires Finance review before close sign-off.",
            "summary": (
                f"Validation detected a variance ledger or intercompany elimination discrepancy "
                f"(Group adjustment net: {_fmt_money_display(_conv(net_tp_elim_usd), curr_symbol)}). "
                f"Confirm underlying ledger tie-out before relying on normalized country results."
            ),
            "primary_action": {"label": "Review reconciliation status", "target_page": "country", "country_code": None},
            "secondary_action": {"label": "View supporting evidence"},
            "country_code": None,
            "evidence": {
                "source_tables": ["D01 vs D02 GL 4010000", "D13 intercompany billing vs D23 operating profit"],
                "assumptions": [fx_note, "Group intercompany adjustments must net to zero globally."],
                "synthetic_notice": "Based on synthetic pilot data; not confirmed IFF statutory accounts.",
            },
        }
    elif swing_country:
        cn = swing_country["country_name"]
        rep_s = _fmt_money_display(abs(_conv(D(swing_country["reported_profit"]))), curr_symbol)
        norm_s = _fmt_money_display(_conv(D(swing_country["normalized_profit"])), curr_symbol)
        adj_s = _fmt_money_display(abs(_conv(D(swing_country["tp_adjustment"]))), curr_symbol)
        brief = {
            "category": "COUNTRY_PROFIT_MASKED",
            "headline": f"{cn}'s reported loss masks positive normalized performance.",
            "summary": (
                f"{cn} reported an operating loss of {rep_s}. After adjusting for intercompany transfer pricing "
                f"({adj_s}), its normalized profit is {norm_s}—materially changing the assessment of {cn}'s performance."
            ),
            "primary_action": {"label": f"Investigate {cn}'s performance", "target_page": "country", "country_code": swing_country["country"]},
            "secondary_action": {"label": "View supporting evidence"},
            "country_code": swing_country["country"],
            "evidence": {
                "source_tables": [
                    f"Entity {swing_country['entity_id']} operating profit vs intercompany transfer adjustments",
                    f"External customs duties in {cn}: {_fmt_money_display(_conv(D(swing_country['external_duties_non_eliminable'])), curr_symbol)}",
                ],
                "assumptions": [fx_note, "Normalized operating profit removes internal transfer-price markups across intercompany purchases."],
                "synthetic_notice": "Illustrative synthetic pilot data — subject to stakeholder policy validation.",
            },
        }
    elif largest_shift_country and abs(D(largest_shift_country["tp_adjustment"])) >= Decimal("1000"):
        cn = largest_shift_country["country_name"]
        rep_s = _fmt_money_display(_conv(D(largest_shift_country["reported_profit"])), curr_symbol)
        norm_s = _fmt_money_display(_conv(D(largest_shift_country["normalized_profit"])), curr_symbol)
        adj_v = _conv(D(largest_shift_country["tp_adjustment"]))
        direction = "reduces normalized margin by" if adj_v < ZERO else "restores operating margin by"
        cn_poss = f"{cn}'" if cn.endswith("s") else f"{cn}'s"
        brief = {
            "category": "COUNTRY_MARGIN_SHIFT",
            "headline": f"{cn_poss} reported profit is materially shifted by intercompany transfer pricing.",
            "summary": (
                f"{cn} reported operating profit of {rep_s}; adjusting for intercompany pricing {direction} "
                f"{_fmt_money_display(abs(adj_v), curr_symbol)}, placing normalized profitability at {norm_s}."
            ),
            "primary_action": {"label": f"Investigate {cn}'s performance", "target_page": "country", "country_code": largest_shift_country["country"]},
            "secondary_action": {"label": "View supporting evidence"},
            "country_code": largest_shift_country["country"],
            "evidence": {
                "source_tables": [f"Entity {largest_shift_country['entity_id']} operating profit & intercompany billing lines"],
                "assumptions": [fx_note, "Normalized profit reflects underlying operating margin prior to internal markup shifts."],
                "synthetic_notice": "Illustrative synthetic pilot data — subject to stakeholder validation.",
            },
        }
    elif ready_wfs:
        top_ready = ready_wfs[0]
        brief = {
            "category": "DECISION_READY",
            "headline": f"{len(ready_wfs)} specialist-validated recommendation(s) await executive approval.",
            "summary": (
                f"Tax, Finance, and Supply Chain specialists have signed off on '{top_ready['title']}'. "
                f"The item is ready for your formal approval, clarification request, or rejection."
            ),
            "primary_action": {"label": "Review ready decisions", "target_page": "decisions", "country_code": None},
            "secondary_action": {"label": "View supporting evidence"},
            "country_code": None,
            "evidence": {
                "source_tables": ["Cross-role governance approvals (Tax, Finance, Supply Chain)"],
                "assumptions": [fx_note],
                "synthetic_notice": "Illustrative workflow governance state.",
            },
        }
    else:
        brief = {
            "category": "ALIGNED",
            "headline": f"Operating results for {period} align with expected transfer pricing baselines.",
            "summary": (
                f"Group operating profit stands at {_fmt_money_display(_conv(total_reported_usd), curr_symbol)} with verified reconciliation "
                f"and no unexpected country profit inversions inside the selected scope."
            ),
            "primary_action": {"label": "Review country performance", "target_page": "country", "country_code": None},
            "secondary_action": {"label": "View supporting evidence"},
            "country_code": None,
            "evidence": {
                "source_tables": ["Consolidated operating profit and group elimination check"],
                "assumptions": [fx_note],
                "synthetic_notice": "Synthetic pilot data.",
            },
        }

    # --- Prioritized Recommended Actions ("Requires Your Attention", max 3, non-duplicative of brief) ---
    requires_attention: List[Dict[str, Any]] = []
    if top_upside_usd > ZERO:
        opt_wf = next((w for w in wfs if w.get("workflow_type") == "WORKFLOW_C"), None)
        wf_status = (
            "Approved"
            if (opt_wf and opt_wf.get("status") == "APPROVED")
            else "Ready for executive review"
            if (opt_wf and opt_wf.get("gates_ready_for_executive"))
            else "Pending specialist validation"
        )
        requires_attention.append({
            "action_id": "attn-opt",
            "kind": "SCENARIO",
            "priority": "HIGH" if opt_tier == "SPECIALIST_VALIDATED" else "MEDIUM",
            "title": "Evaluate a product-flow opportunity",
            "finding": f"A modeled alternative sourcing route indicates {_fmt_money_display(_conv(top_upside_usd), curr_symbol)} potential after-tax benefit vs. current route.",
            "status_label": wf_status,
            "cta": "Compare alternatives",
            "target_page": "optimization",
        })

    if inv_total_exposure_usd > ZERO:
        requires_attention.append({
            "action_id": "attn-inv",
            "kind": "EXPOSURE",
            "priority": "MEDIUM",
            "title": "Review upcoming inventory exposure",
            "finding": f"{_fmt_money_display(_conv(inv_total_exposure_usd), curr_symbol)} in unrealized transfer pricing exposure sits in stock on hand and goods in transit (~{avg_turnover}-day turnover).",
            "status_label": "Monitoring recognition timing",
            "cta": "View financial outlook",
            "target_page": "forecast",
        })

    if ready_wfs:
        requires_attention.append({
            "action_id": "attn-dec-ready",
            "kind": "APPROVAL",
            "priority": "HIGH",
            "title": f"Act on {len(ready_wfs)} specialist-validated decision(s)",
            "finding": f"{ready_wfs[0]['title']} has passed Tax, Finance, and Supply Chain reviews and requires executive sign-off.",
            "status_label": "Ready for executive approval",
            "cta": "Open Decision Center",
            "target_page": "decisions",
        })
    elif pending_wfs:
        requires_attention.append({
            "action_id": "attn-dec-pending",
            "kind": "REVIEW",
            "priority": "MEDIUM",
            "title": f"Track {len(pending_wfs)} in-progress governance review(s)",
            "finding": f"Transfer pricing, phase transition, and route evaluations are undergoing specialist validation ({len(pending_wfs)} active).",
            "status_label": "In specialist review",
            "cta": "View review status",
            "target_page": "decisions",
        })

    if len(requires_attention) < 3 and enriched_countries:
        alt_cty = next((c for c in enriched_countries if c["country"] != brief.get("country_code")), None)
        if alt_cty:
            requires_attention.append({
                "action_id": f"attn-cty-{alt_cty['country']}",
                "kind": "INVESTIGATION",
                "priority": "LOW",
                "title": f"Inspect {alt_cty['country_name']}'s transfer pricing adjustment",
                "finding": f"Reported profit ({_fmt_money_display(_conv(D(alt_cty['reported_profit'])), curr_symbol)}) shifts to normalized {_fmt_money_display(_conv(D(alt_cty['normalized_profit'])), curr_symbol)}.",
                "status_label": "Informational insight",
                "cta": f"Inspect {alt_cty['country_name']}",
                "target_page": "country",
                "country_code": alt_cty["country"],
            })

    # --- Financial Assurance & Specialist Validation Status (Section 10) ---
    runs_list = runs_info.get("runs", [])
    approved_runs = [r for r in runs_list if r.get("is_immutable")]
    if approved_runs:
        close_status_label = f"Approved close on file ({approved_runs[0]['run_id']})"
    elif runs_list:
        close_status_label = f"Preliminary close ({runs_list[0].get('status', 'DRAFT')})"
    else:
        close_status_label = "No formal close run executed yet"

    ready_text = (
        f"{len(ready_wfs)} recommendation(s) ready for executive approval"
        if ready_wfs
        else "No recommendations are currently ready for executive approval."
    )

    return {
        "period": period,
        "currency": display_curr,
        "fx_rate": float(fx_rate),
        "fx_note": fx_note,
        "executive_brief": brief,
        "kpis": [
            {
                "id": "group_operating_profit",
                "label": "Group Operating Profit",
                "value": d_str(_conv(total_reported_usd)),
                "usd_value": d_str(total_reported_usd),
                "currency": display_curr,
                "subtitle": "Group transfer pricing adjustments reconcile.",
                "detail": {
                    "reported_profit": d_str(_conv(total_reported_usd)),
                    "normalized_profit": d_str(_conv(total_normalized_usd)),
                    "net_tp_elimination": d_str(_conv(net_tp_elim_usd)),
                    "explanation": "Reported and normalized group profit match ($0.00 net adjustment) because internal transfer price markups cancel across supplying and receiving entities.",
                },
            },
            {
                "id": "external_customs_duties",
                "label": "External Customs Duties",
                "value": d_str(_conv(total_duties_usd)),
                "usd_value": d_str(total_duties_usd),
                "currency": display_curr,
                "subtitle": "External cost not eliminated through intercompany reconciliation.",
                "detail": {
                    "external_duties": d_str(_conv(total_duties_usd)),
                    "incremental_tp_duty": d_str(_conv(extra_tp_duty_usd)),
                    "explanation": "Cash customs tariffs paid to tax/customs authorities remain an external cost to the group and are already embedded in operating profit (never deducted twice).",
                },
            },
            {
                "id": "inventory_transit_exposure",
                "label": "Inventory & Transit Exposure",
                "value": d_str(_conv(inv_total_exposure_usd)),
                "usd_value": d_str(inv_total_exposure_usd),
                "currency": display_curr,
                "subtitle": "Unrealized transfer pricing exposure.",
                "detail": {
                    "soh_tp_reserve": d_str(_conv(soh_val_usd)),
                    "git_exposure": d_str(_conv(git_val_usd)),
                    "old_markup_stock_value": d_str(_conv(old_stock_val)),
                    "new_markup_stock_value": d_str(_conv(new_stock_val)),
                    "expected_recognition_days": avg_turnover,
                    "explanation": "Balance-sheet exposure held across closing warehouse stock and in-transit shipments. It transfers to Cost of Goods Sold only as inventory is consumed and sold.",
                },
            },
            {
                "id": "optimization_benefit",
                "label": "Potential Optimization Benefit",
                "value": d_str(_conv(top_upside_usd)),
                "usd_value": d_str(top_upside_usd),
                "currency": display_curr,
                "subtitle": opt_subtitle,
                "tier": opt_tier,
                "detail": {
                    "tier": opt_tier,
                    "top_route": top_route_name or "None",
                    "baseline_route": base_route_name or "None",
                    "explanation": "Compares modeled feasible alternative sourcing arrangements after manufacturing, logistics, customs duties, and tax rates. Subject to specialist validation.",
                },
            },
        ],
        "country_rows": enriched_countries,
        "requires_attention": requires_attention[:3],
        "assurance_summary": {
            "group_reconciliation_verified": net_zero,
            "group_reconciliation_label": "Group reconciliation verified" if net_zero else "Group reconciliation discrepancy",
            "variance_ledger_reconciled": gl_reconciled,
            "variance_reconciliation_label": "Variance ledger reconciled" if gl_reconciled else "Variance ledger discrepancy",
            "close_status_label": close_status_label,
            "pending_specialist_reviews": len([w for w in pending_wfs if not w.get("gates_ready_for_executive")]),
            "ready_for_executive_approval": len(ready_wfs),
            "ready_status_message": ready_text,
            "unresolved_exceptions": len(open_exc),
            "gl_tie_diff": var_sum.get("gl_reconciliation_diff", "0.00"),
            "net_tp_elimination_check": d_str(_conv(net_tp_elim_usd)),
            "cogs_inputs_missing": cogs_sum.get("input_coverage", {}).get("selected_missing", 0),
            "recent_audit_events": audit_log[:5],
        },
        "net_to_zero_verified": net_zero,
        "net_tp_elimination_check": d_str(net_tp_elim_usd),
        "lifecycle_non_double_counting": {
            "manufacturing_variance_usd": d_str(var_val_usd),
            "cogs_normalization_usd": d_str(cogs_val_usd),
            "soh_tp_reserve_usd": d_str(soh_val_usd),
            "statement": "Purchase -> Warehouse Inventory (SOH) -> Consumption Variance -> Standard COGS -> Country Profit represent stages of one lifecycle and are reconciled, never summed.",
        },
        "strategic_scenarios": scenarios,
        "pending_decisions": pending_wfs,
        "all_workflows": wfs,
        "total_tp_adjustment_abs": d_str(sum((abs(D(r.get("tp_adjustment", "0"))) for r in scoped_rows), ZERO)),
    }
