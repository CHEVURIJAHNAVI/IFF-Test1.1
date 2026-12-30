"""Enterprise Standard COGS Normalization Governance, Eligibility, Run Execution & Product Investigation Service.

Composes deterministic Phase 1 (R10 ACC Proxy) & Phase 2 (R11 Consumption) engines with:
- Effective-dated approved country policies (`cogs_country_phase_policies`)
- Automated product & sold-intermediate eligibility classification
- Calculation readiness checks separating BLOCKING gaps from WARNING items
- Controlled staged calculation runs (`cogs_normalization_runs`)
- TP Attribution separation (reusing `variance_attribution_engine`) isolating non-TP ACC movements
- 6-Section Product/Material Investigation Drawer data & multi-level BOM/actual traceability
- Integrated Exceptions & Dual-Control Review Workflows
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid

from app.auth.rbac import ActorContext, enforce_no_self_approval
from app.core.decimal_utils import D, ONE, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.scope import FinanceScope
from app.domains.finance.variance_attribution_engine import build_period_variance_attribution
from app.domains.normalization.cogs_engine import compute_cogs_normalization, compute_phase1_acc


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_cogs_workspace_tables(conn) -> None:
    """Create COGS workspace governance tables if absent and seed effective-dated defaults idempotently."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS cogs_country_phase_policies (
            policy_id TEXT PRIMARY KEY,
            country TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            active_phase TEXT NOT NULL,
            methodology_code TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            effective_to TEXT NOT NULL DEFAULT '2027-12-31',
            tp_implementation_date TEXT NOT NULL,
            reference_period_start TEXT,
            reference_period_end TEXT,
            include_sold_intermediates INTEGER NOT NULL DEFAULT 0,
            old_stock_threshold_pct TEXT NOT NULL DEFAULT '0.15',
            stabilization_days INTEGER NOT NULL DEFAULT 30,
            policy_version TEXT NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'APPROVED',
            approved_by TEXT NOT NULL,
            approved_at TEXT NOT NULL,
            reason TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cogs_normalization_runs (
            run_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            country TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            active_phase TEXT NOT NULL,
            methodology_code TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            status TEXT NOT NULL,
            progress_pct INTEGER NOT NULL DEFAULT 0,
            current_step TEXT NOT NULL DEFAULT 'Queued',
            stage_log_json TEXT NOT NULL DEFAULT '[]',
            reported_cogs TEXT,
            documented_adjustment TEXT,
            proposed_adjustment TEXT,
            normalized_cogs TEXT,
            unresolved_difference TEXT,
            eligibility_json TEXT NOT NULL DEFAULT '{}',
            readiness_json TEXT NOT NULL DEFAULT '{}',
            products_json TEXT NOT NULL DEFAULT '[]',
            materials_json TEXT NOT NULL DEFAULT '[]',
            exceptions_json TEXT NOT NULL DEFAULT '[]',
            reconciliation_json TEXT NOT NULL DEFAULT '{}',
            ai_findings_json TEXT NOT NULL DEFAULT '[]',
            source_data_timestamp TEXT NOT NULL,
            created_by TEXT NOT NULL,
            submitted_by TEXT,
            approved_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            stale_flag INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS cogs_phase_transition_requests (
            request_id TEXT PRIMARY KEY,
            country TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            current_phase TEXT NOT NULL,
            recommended_phase TEXT NOT NULL,
            proposed_effective_period TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
            evidence_json TEXT NOT NULL DEFAULT '{}',
            reason TEXT NOT NULL,
            submitted_by TEXT NOT NULL,
            submitted_at TEXT NOT NULL,
            reviewed_by TEXT,
            reviewed_at TEXT,
            review_comment TEXT
        );
        """
    )
    cnt = int(conn.execute("SELECT COUNT(*) FROM cogs_country_phase_policies").fetchone()[0])
    if cnt == 0:
        now = _now_iso()
        seed_rows = [
            (
                "COGS-POL-TH-P1", "TH", "DEMO-E-TH", "PHASE_1", "ACC_PROXY_R10",
                "2025-07-01", "2027-12-31", "2025-07-01", "2025-04", "2025-06", 0,
                "0.15", 30, "TP-COGS-TH-2025.07", "APPROVED", "tax.specialist", now,
                "Purchases under revised 2025-07 TP markups have not yet completed Finance-approved Phase 2 transition sign-off.",
            ),
            (
                "COGS-POL-PH-P1", "PH", "DEMO-E-PH", "PHASE_1", "ACC_PROXY_R10",
                "2025-07-01", "2027-12-31", "2025-07-01", "2025-04", "2025-06", 0,
                "0.15", 30, "TP-COGS-PH-2025.07", "APPROVED", "tax.specialist", now,
                "Philippines finished-goods normalization remains in Phase 1 ACC proxy pending stabilization and parallel reconciliation sign-off.",
            ),
            (
                "COGS-POL-ID-P2", "ID", "DEMO-E-ID", "PHASE_2", "CONSUMPTION_R11",
                "2025-04-01", "2027-12-31", "2024-04-01", "2024-01", "2024-03", 1,
                "0.15", 30, "TP-COGS-ID-2025.04", "APPROVED", "tax.specialist", now,
                "Indonesia supplies intercompany intermediates without external D07 FG ACC schedules; approved Phase 2 consumption methodology applies.",
            ),
        ]
        conn.executemany(
            """
            INSERT INTO cogs_country_phase_policies (
                policy_id, country, entity_id, active_phase, methodology_code, effective_from,
                effective_to, tp_implementation_date, reference_period_start, reference_period_end,
                include_sold_intermediates, old_stock_threshold_pct, stabilization_days,
                policy_version, approval_status, approved_by, approved_at, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            seed_rows,
        )
        conn.commit()


def resolve_country_phase_policy(
    *,
    country: str,
    period: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Retrieve effective-dated, approved country normalization phase policy cleanly without inventing rules."""
    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        as_of = f"{period}-15" if len(period) == 7 else period
        ctry = (country or "TH").upper()
        if ctry == "ALL":
            # Aggregate multi-country status cleanly without faking single policy
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM cogs_country_phase_policies
                    WHERE approval_status = 'APPROVED'
                      AND effective_from <= ? AND effective_to >= ?
                    ORDER BY country ASC, effective_from DESC
                    """,
                    (as_of, as_of),
                ).fetchall()
            ]
            # Deduplicate latest effective per country
            by_c: Dict[str, Dict[str, Any]] = {}
            for r in rows:
                if r["country"] not in by_c:
                    by_c[r["country"]] = r
            phases_present = {r["active_phase"] for r in by_c.values()}
            if not by_c:
                return {
                    "configured": False,
                    "country": "ALL",
                    "active_phase": "UNCONFIGURED",
                    "methodology_code": "NONE",
                    "policy_version": "MISSING",
                    "reason": f"No approved country phase policy configured effective {as_of}.",
                    "country_policies": [],
                }
            # Default primary view phase uses FG countries first (TH/PH) or single phase if uniform
            primary = by_c.get("TH") or by_c.get("PH") or next(iter(by_c.values()))
            return {
                "configured": True,
                "country": "ALL",
                "multi_country_mixed": len(phases_present) > 1,
                "phases_present": sorted(phases_present),
                "active_phase": primary["active_phase"] if len(phases_present) == 1 else "MIXED_PHASE_1_AND_2",
                "primary_phase": primary["active_phase"],
                "methodology_code": primary["methodology_code"],
                "effective_from": primary["effective_from"],
                "tp_implementation_date": primary["tp_implementation_date"],
                "reference_period_start": primary["reference_period_start"],
                "reference_period_end": primary["reference_period_end"],
                "include_sold_intermediates": any(bool(r["include_sold_intermediates"]) for r in by_c.values()),
                "old_stock_threshold_pct": primary["old_stock_threshold_pct"],
                "stabilization_days": int(primary["stabilization_days"]),
                "policy_version": primary["policy_version"],
                "approval_status": "APPROVED",
                "approved_by": primary["approved_by"],
                "reason": (
                    "Multi-country scope combines Phase 1 (TH, PH finished-goods ACC) and Phase 2 (ID consumption)."
                    if len(phases_present) > 1
                    else primary["reason"]
                ),
                "country_policies": list(by_c.values()),
            }

        row = conn.execute(
            """
            SELECT * FROM cogs_country_phase_policies
            WHERE country = ? AND approval_status = 'APPROVED'
              AND effective_from <= ? AND effective_to >= ?
            ORDER BY effective_from DESC
            LIMIT 1
            """,
            (ctry, as_of, as_of),
        ).fetchone()
        if not row:
            return {
                "configured": False,
                "country": ctry,
                "active_phase": "UNCONFIGURED",
                "methodology_code": "NONE",
                "policy_version": "MISSING",
                "effective_from": None,
                "tp_implementation_date": None,
                "reference_period_start": None,
                "reference_period_end": None,
                "include_sold_intermediates": False,
                "old_stock_threshold_pct": "0.15",
                "stabilization_days": 30,
                "approval_status": "MISSING",
                "approved_by": None,
                "reason": f"No approved normalization phase policy exists for country {ctry} effective {period}.",
                "country_policies": [],
            }
        d = dict(row)
        d["configured"] = True
        d["multi_country_mixed"] = False
        d["primary_phase"] = d["active_phase"]
        d["include_sold_intermediates"] = bool(d["include_sold_intermediates"])
        d["country_policies"] = [dict(row)]
        return d
    finally:
        conn.close()


def _fx_multiplier(conn, period: str, currency: str) -> Decimal:
    cur = (currency or "USD").upper()
    if cur == "USD":
        return ONE
    row = conn.execute(
        "SELECT rate FROM D18_fx_rate WHERE period = ? AND from_currency = ? AND to_currency = 'USD' LIMIT 1",
        (period, cur),
    ).fetchone()
    if row and D(row["rate"]) > ZERO:
        return ONE / D(row["rate"])
    return ONE


def _build_product_eligibility_and_readiness(
    *,
    conn,
    period: str,
    country: str,
    policy: Dict[str, Any],
    scope: Optional[FinanceScope],
    product_filter: Optional[str] = None,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Evaluate product eligibility (TP_AFFECTED | UNAFFECTED | REQUIRES_INVESTIGATION | INSUFFICIENT_DATA) & 9 readiness checks."""
    org_rows = conn.execute("SELECT DISTINCT entity_id, plant_id, country FROM D16_organization_master").fetchall()
    plant_to_meta = {r["plant_id"]: dict(r) for r in org_rows}
    allowed_plants = set(scope.plants) if scope is not None else set(plant_to_meta.keys())
    if country and country != "ALL":
        allowed_plants = {p for p in allowed_plants if plant_to_meta.get(p, {}).get("country") == country}

    # Material master lookup
    mat_names = {
        r["ipc"]: {"description": r["material_description"], "type": r["material_type"]}
        for r in conn.execute("SELECT DISTINCT ipc, material_description, material_type FROM D15_material_plant_master").fetchall()
    }

    # 1. External D20 sales for current period
    d20_rows = conn.execute(
        """
        SELECT entity_id, plant_id, fg_ipc, SUM(qty) AS sales_qty, SUM(standard_cogs) AS std_cogs,
               SUM(net_revenue) AS revenue, MAX(uom) AS uom, COUNT(*) AS invoice_count
        FROM D20_sales_billing_line
        WHERE period = ? AND LOWER(COALESCE(is_intercompany, 'false')) IN ('false','0','')
        GROUP BY entity_id, plant_id, fg_ipc
        """,
        (period,),
    ).fetchall()

    # Configurable sold intermediates from D13 are queried per D03 plant below when include_sold_intermediates enabled

    # 2. D07 current & reference ACC
    ref_start = policy.get("reference_period_start") or ""
    ref_end = policy.get("reference_period_end") or ""
    d07_curr = {
        (r["ipc"], r["plant_id"]): dict(r)
        for r in conn.execute("SELECT * FROM D07_average_actual_cost WHERE period = ?", (period,)).fetchall()
    }
    ref_acc: Dict[Tuple[str, str], Dict[str, Any]] = {}
    if ref_start and ref_end:
        for r in conn.execute(
            """
            SELECT ipc, plant_id,
                   SUM(acc_per_base_unit * CAST(sales_volume AS REAL)) / NULLIF(SUM(CAST(sales_volume AS REAL)), 0) AS w_acc,
                   AVG(acc_per_base_unit) AS mean_acc,
                   COUNT(*) AS months_cnt
            FROM D07_average_actual_cost
            WHERE period >= ? AND period <= ?
            GROUP BY ipc, plant_id
            """,
            (ref_start, ref_end),
        ).fetchall():
            val = r["w_acc"] if r["w_acc"] is not None else r["mean_acc"]
            ref_acc[(r["ipc"], r["plant_id"])] = {"baseline": D(val), "months": int(r["months_cnt"])}

    # 3. Attribution & traceability from MV attribution engine (shared deterministic source!)
    mv_attr = build_period_variance_attribution(period=period, country=country if country != "ALL" else None, scope=scope, db_path=DEFAULT_DB_PATH) if False else None
    # Note: pass explicit db_path if caller passes non-default; resolved cleanly below in run/overview

    # 4. Upstream D12 TP shift presence per FG from D14 & X_batch_tp_cost_slice & D06 BOM
    d14_fg_rules: Dict[str, int] = {}
    for r in conn.execute(
        """
        SELECT f.fg_ipc, COUNT(DISTINCT m.markup_version_id) AS n
        FROM D14_product_flow_evidence f
        JOIN D12_tp_markup_version m ON m.ipc = f.root_rm_ipc AND m.previous_markup != m.current_markup
        WHERE f.period = ?
        GROUP BY f.fg_ipc
        """,
        (period,),
    ).fetchall():
        d14_fg_rules[r["fg_ipc"]] = int(r["n"])

    d06_counts = {
        r["parent_ipc"]: int(r["n"])
        for r in conn.execute("SELECT parent_ipc, COUNT(*) n FROM D06_bom_edge GROUP BY parent_ipc").fetchall()
    }

    # Candidate sold items within plant/scope
    candidates: List[Dict[str, Any]] = []
    seen_keys = set()
    for r in d20_rows:
        pl = r["plant_id"]
        if pl not in allowed_plants:
            continue
        if product_filter and product_filter != "ALL" and r["fg_ipc"] != product_filter:
            continue
        seen_keys.add((r["fg_ipc"], pl))
        candidates.append(dict(r) | {"is_sold_intermediate": False})

    # Include any D07 rows missing D20 sales or any Phase 2 active entity outputs (e.g., ID SEMI sold IC)
    for (ipc, pl), row7 in d07_curr.items():
        if pl not in allowed_plants:
            continue
        if product_filter and product_filter != "ALL" and ipc != product_filter:
            continue
        if (ipc, pl) not in seen_keys:
            seen_keys.add((ipc, pl))
            candidates.append({
                "entity_id": plant_to_meta.get(pl, {}).get("entity_id", ""),
                "plant_id": pl,
                "fg_ipc": ipc,
                "sales_qty": D(row7.get("sales_volume") or "0"),
                "std_cogs": None,
                "revenue": None,
                "uom": row7.get("base_uom") or "KG",
                "invoice_count": 0,
                "is_sold_intermediate": False,
            })

    if policy.get("include_sold_intermediates"):
        # Add sold intermediates (SEMI only, excluding upstream NL/US RM transfers) from D13 where configured
        for r in conn.execute(
            """
            SELECT b.seller_entity AS entity_id,
                   b.seller_plant AS plant_id,
                   b.ipc AS fg_ipc, SUM(b.qty) AS sales_qty, SUM(b.net_value) AS std_cogs,
                   SUM(b.net_value) AS revenue, MAX(b.uom) AS uom, COUNT(*) AS invoice_count
            FROM D13_intercompany_bill_line b
            JOIN (SELECT DISTINCT ipc, material_type FROM D15_material_plant_master) m ON m.ipc = b.ipc
            WHERE b.period = ? AND UPPER(m.material_type) = 'SEMI'
            GROUP BY b.seller_entity, b.seller_plant, b.ipc
            """,
            (period,),
        ).fetchall():
            pl = r["plant_id"]
            if pl not in allowed_plants:
                continue
            if product_filter and product_filter != "ALL" and r["fg_ipc"] != product_filter:
                continue
            if (r["fg_ipc"], pl) not in seen_keys:
                seen_keys.add((r["fg_ipc"], pl))
                candidates.append(dict(r) | {"is_sold_intermediate": True})

    # Pre-check D03 consumption + X_batch_tp_cost_slice & MV TP-share attribution per output product
    mv_attr_scope = build_period_variance_attribution(
        period=period,
        country=country if country != "ALL" else None,
        scope=scope,
        db_path=DEFAULT_DB_PATH if conn is None else Path(conn.execute("PRAGMA database_list").fetchone()[2]),
    )
    mv_by_fg = {p["product_ipc"]: p for p in mv_attr_scope["affected_products"]}
    d03_by_out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in conn.execute(
        """
        SELECT output_ipc, plant_id, COUNT(DISTINCT order_id) AS orders, COUNT(*) AS lines,
               SUM(COALESCE(t.tp_uplift_per_kg, 0) * actual_qty) AS embedded_tp,
               SUM((actual_unit_cost - standard_unit_cost) * actual_qty) AS pv_tot,
               SUM((actual_qty - planned_qty) * standard_unit_cost) AS uv_tot
        FROM D03_process_order_component c
        LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
          ON t.batch_id = c.input_batch_id
        WHERE substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ?
        GROUP BY output_ipc, plant_id
        """,
        (period,),
    ).fetchall():
        d03_by_out[(r["output_ipc"], r["plant_id"])] = dict(r)

    eligible_items: List[Dict[str, Any]] = []
    counts = {"TP_AFFECTED": 0, "UNAFFECTED": 0, "REQUIRES_INVESTIGATION": 0, "INSUFFICIENT_DATA": 0}

    for cand in candidates:
        ipc = cand["fg_ipc"]
        pl = cand["plant_id"]
        ent = cand["entity_id"] or plant_to_meta.get(pl, {}).get("entity_id", "")
        ctry = plant_to_meta.get(pl, {}).get("country", "")
        ctry_pol = next((cp for cp in policy.get("country_policies", []) if cp["country"] == ctry), policy)
        eff_phase = ctry_pol.get("active_phase", policy.get("active_phase", "PHASE_1"))

        m_info = mat_names.get(ipc, {"description": ipc, "type": "FG"})
        row7_c = d07_curr.get((ipc, pl))
        row7_ref = ref_acc.get((ipc, pl))
        ord_stats = d03_by_out.get((ipc, pl))
        tp_rules_cnt = d14_fg_rules.get(ipc, 0)
        has_bom = d06_counts.get(ipc, 0) > 0

        sales_qty = D(cand["sales_qty"] or "0")
        has_sales = sales_qty > ZERO
        has_curr_acc = row7_c is not None and row7_c.get("acc_per_base_unit") not in (None, "")
        has_ref_acc = row7_ref is not None
        has_order_ev = ord_stats is not None

        if eff_phase == "PHASE_1":
            if not (has_sales and has_curr_acc and has_ref_acc):
                classification = "INSUFFICIENT_DATA"
                reason = "Missing " + ", ".join(
                    [k for k, ok in [("sales qty", has_sales), ("current ACC", has_curr_acc), ("reference ACC", has_ref_acc)] if not ok]
                )
            else:
                acc_diff = D(row7_c["acc_per_base_unit"]) - row7_ref["baseline"]
                emb_tp = D(ord_stats["embedded_tp"]) if ord_stats else ZERO
                if abs(acc_diff) <= Decimal("0.01") and tp_rules_cnt == 0 and emb_tp == ZERO:
                    classification = "UNAFFECTED"
                    reason = "No material ACC deviation or upstream TP markup shift."
                elif tp_rules_cnt > 0 or emb_tp > ZERO:
                    # Check multi-level MV attribution share for potential non-TP cost contamination in ACC
                    fg_mv = mv_by_fg.get(ipc)
                    non_tp_mv = abs(D(fg_mv["non_tp_variance"])) if fg_mv else ZERO
                    tp_pct = float(fg_mv["tp_share_pct"]) if fg_mv else 100.0
                    if non_tp_mv > Decimal("1500.00") or tp_pct < 87.5:
                        classification = "REQUIRES_INVESTIGATION"
                        reason = f"ACC delta includes non-TP cost drivers (TP share {tp_pct:.1f}%, non-TP exposure ${d_str(non_tp_mv, 2)}); review attribution before approval."
                    else:
                        classification = "TP_AFFECTED"
                        reason = f"Upstream TP markup shifts traced ({tp_rules_cnt} rules, {tp_pct:.1f}% TP share); eligible for Phase 1 ACC normalization."
                else:
                    classification = "REQUIRES_INVESTIGATION"
                    reason = f"ACC moved by ${d_str(acc_diff, 2)}/unit without confirmed upstream D12 TP markup change."
        else:
            # Phase 2: requires consumption & pricing/TP trace evidence
            if not has_order_ev and not cand.get("is_sold_intermediate"):
                classification = "INSUFFICIENT_DATA"
                reason = "Missing Phase 2 production/consumption process order records (D03)."
            else:
                emb_tp = D(ord_stats["embedded_tp"]) if ord_stats else ZERO
                if emb_tp > ZERO or tp_rules_cnt > 0:
                    classification = "TP_AFFECTED"
                    reason = f"Eligible Phase 2 consumption records verified with ${d_str(emb_tp, 2)} upstream TP slices."
                else:
                    classification = "UNAFFECTED"
                    reason = "Consumed inputs have unchanged markups in scope."

        counts[classification] += 1
        eligible_items.append({
            "ipc": ipc,
            "product_name": m_info["description"],
            "material_type": m_info["type"],
            "is_sold_intermediate": bool(cand.get("is_sold_intermediate")),
            "entity_id": ent,
            "plant_id": pl,
            "country": ctry,
            "applicable_phase": eff_phase,
            "classification": classification,
            "reason": reason,
            "eligible_sales_qty": d_str(sales_qty, 2),
            "uom": cand["uom"] or "KG",
            "reported_std_cogs_usd": d_str(D(cand["std_cogs"]), 2) if cand["std_cogs"] is not None else None,
            "curr_acc_unit": d_str(D(row7_c["acc_per_base_unit"]), 4) if has_curr_acc else None,
            "ref_acc_unit": d_str(row7_ref["baseline"], 4) if has_ref_acc else None,
            "tp_shift_rules_count": tp_rules_cnt,
            "has_bom_trace": has_bom or tp_rules_cnt > 0,
            "has_order_evidence": has_order_ev,
        })

    # Build 9-item Calculation Readiness Checklist (Blocking vs Warning)
    has_policy = bool(policy.get("configured"))
    has_ref_cfg = bool(policy.get("reference_period_start") and policy.get("reference_period_end"))
    n_tot = len(eligible_items)
    miss_curr_acc = sum(1 for x in eligible_items if x["applicable_phase"] == "PHASE_1" and x["curr_acc_unit"] is None)
    miss_ref_acc = sum(1 for x in eligible_items if x["applicable_phase"] == "PHASE_1" and x["ref_acc_unit"] is None)
    miss_sales = sum(1 for x in eligible_items if D(x["eligible_sales_qty"]) <= ZERO)
    fx_cnt = int(conn.execute("SELECT COUNT(*) FROM D18_fx_rate WHERE period = ? AND is_approved = 'true'", (period,)).fetchone()[0])
    uom_cnt = int(conn.execute("SELECT COUNT(*) FROM E02_uom_conversion").fetchone()[0])
    dq_open = int(conn.execute("SELECT COUNT(*) FROM raw_quarantine WHERE resolved = 0").fetchone()[0])
    po_cnt = int(conn.execute("SELECT COUNT(*) FROM D04_purchase_price_history").fetchone()[0])
    bom_cnt = int(conn.execute("SELECT COUNT(*) FROM D06_bom_edge").fetchone()[0])

    readiness_checks = [
        {
            "check_id": "RDY-POLICY",
            "label": "Approved normalization methodology & effective country policy",
            "status": "READY" if has_policy else "MISSING",
            "blocking": True,
            "detail": f"Active policy {policy.get('policy_version')} ({policy.get('active_phase')})" if has_policy else "No approved country policy effective for period.",
        },
        {
            "check_id": "RDY-REF-PERIOD",
            "label": "Approved historical ACC reference period",
            "status": "READY" if has_ref_cfg else "MISSING",
            "blocking": policy.get("primary_phase") == "PHASE_1",
            "detail": f"{policy.get('reference_period_start')} to {policy.get('reference_period_end')}" if has_ref_cfg else "Reference window not configured.",
        },
        {
            "check_id": "RDY-REF-ACC",
            "label": "Historical ACC baseline records (D07)",
            "status": "READY" if miss_ref_acc == 0 else "MISSING",
            "blocking": miss_ref_acc > 0 and n_tot > 0,
            "detail": f"All Phase 1 SKUs have reference ACC" if miss_ref_acc == 0 else f"{miss_ref_acc} SKU(s) missing reference ACC baseline.",
        },
        {
            "check_id": "RDY-CURR-ACC",
            "label": "Current-period ACC records (D07)",
            "status": "READY" if miss_curr_acc == 0 else "MISSING",
            "blocking": miss_curr_acc > 0 and n_tot > 0,
            "detail": f"Current {period} D07 ACC loaded for all Phase 1 SKUs" if miss_curr_acc == 0 else f"{miss_curr_acc} SKU(s) missing {period} ACC.",
        },
        {
            "check_id": "RDY-SALES",
            "label": "Eligible sales quantities & standard COGS (D20 / D13)",
            "status": "READY" if (n_tot > 0 and miss_sales == 0) else ("WARNING" if miss_sales > 0 else "MISSING"),
            "blocking": n_tot == 0,
            "detail": f"{n_tot} eligible sold product-plant records found ({miss_sales} zero-volume).",
        },
        {
            "check_id": "RDY-PRICING",
            "label": "Purchase price & TP markup rule history (D04 / D12)",
            "status": "READY" if po_cnt > 0 else "MISSING",
            "blocking": False,
            "detail": f"{po_cnt} purchase price history records available for attribution.",
        },
        {
            "check_id": "RDY-FX-UOM",
            "label": "Currency (D18) & UoM (E02) conversions",
            "status": "READY" if (fx_cnt > 0 and uom_cnt > 0) else "WARNING",
            "blocking": False,
            "detail": f"{fx_cnt} approved FX rates and {uom_cnt} E02 conversion pairs.",
        },
        {
            "check_id": "RDY-TRACE",
            "label": "Multi-level material & BOM relationships (D03 / D06 / D14)",
            "status": "READY" if counts["REQUIRES_INVESTIGATION"] == 0 else "REQUIRES_INVESTIGATION",
            "blocking": False,
            "detail": f"{bom_cnt} BOM edges; {counts['REQUIRES_INVESTIGATION']} product(s) flagged for attribution review.",
        },
        {
            "check_id": "RDY-INGEST",
            "label": "Source dataset ingestion integrity",
            "status": "READY" if dq_open == 0 else "WARNING",
            "blocking": False,
            "detail": "Zero unresolved quarantine rows" if dq_open == 0 else f"{dq_open} quarantine warning(s) recorded in ingestion.",
        },
    ]

    summary = {
        "eligible_count": n_tot,
        "tp_affected_count": counts["TP_AFFECTED"],
        "unaffected_count": counts["UNAFFECTED"],
        "requires_investigation_count": counts["REQUIRES_INVESTIGATION"],
        "insufficient_data_count": counts["INSUFFICIENT_DATA"],
        "latest_acc_period": str(conn.execute("SELECT MAX(period) FROM D07_average_actual_cost").fetchone()[0] or period),
        "blocking_count": sum(1 for ch in readiness_checks if ch["blocking"] and ch["status"] != "READY"),
        "warning_count": sum(1 for ch in readiness_checks if not ch["blocking"] and ch["status"] != "READY"),
    }
    return summary, eligible_items, readiness_checks


def get_cogs_workspace_overview(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    product_ipc: Optional[str] = None,
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Return Normalization Overview context: effective policy, eligibility, readiness, latest saved run & AI brief."""
    from app.domains.normalization.phase_transition_service import evaluate_phase_transition_intelligence

    policy = resolve_country_phase_policy(country=country, period=period, db_path=db_path)
    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        elig_summary, elig_items, readiness_checks = _build_product_eligibility_and_readiness(
            conn=conn, period=period, country=country, policy=policy, scope=scope, product_filter=product_ipc,
        )

        # Latest persisted run matching scope
        run_row = conn.execute(
            """
            SELECT * FROM cogs_normalization_runs
            WHERE period = ? AND country = ?
            ORDER BY created_at DESC LIMIT 1
            """,
            (period, (country or "ALL").upper()),
        ).fetchone()
        latest_run = None
        if run_row:
            d = dict(run_row)
            latest_run = {
                "run_id": d["run_id"],
                "period": d["period"],
                "country": d["country"],
                "currency": d["currency"],
                "active_phase": d["active_phase"],
                "status": d["status"],
                "reported_cogs": d["reported_cogs"],
                "documented_adjustment": d["documented_adjustment"],
                "proposed_adjustment": d["proposed_adjustment"],
                "normalized_cogs": d["normalized_cogs"],
                "unresolved_difference": d["unresolved_difference"],
                "products": json.loads(d["products_json"] or "[]"),
                "materials": json.loads(d["materials_json"] or "[]"),
                "exceptions": json.loads(d["exceptions_json"] or "[]"),
                "reconciliation": json.loads(d["reconciliation_json"] or "{}"),
                "ai_findings": json.loads(d["ai_findings_json"] or "[]"),
                "stage_log": json.loads(d["stage_log_json"] or "[]"),
                "policy_version": d["policy_version"],
                "source_data_timestamp": d["source_data_timestamp"],
                "created_by": d["created_by"],
                "created_at": d["created_at"],
                "stale_flag": bool(d["stale_flag"]),
            }

        open_exc_cnt = int(
            conn.execute("SELECT COUNT(*) FROM audit_exceptions WHERE period = ? AND status = 'OPEN' AND category LIKE '%COGS%'", (period,)).fetchone()[0]
        )
        hist_rows = conn.execute(
            """
            SELECT run_id, period, country, currency, active_phase, methodology_code, policy_version,
                   status, reported_cogs, documented_adjustment, proposed_adjustment, normalized_cogs,
                   unresolved_difference, reconciliation_json, source_data_timestamp,
                   created_by, submitted_by, approved_by, created_at, updated_at, stale_flag
            FROM cogs_normalization_runs
            WHERE (? = 'ALL' OR country = ? OR country = 'ALL')
            ORDER BY created_at DESC LIMIT 25
            """,
            ((country or "ALL").upper(), (country or "ALL").upper()),
        ).fetchall()
        run_history = []
        for hr in hist_rows:
            hd = dict(hr)
            hd["reconciliation"] = json.loads(hd.pop("reconciliation_json", "{}") or "{}")
            hd["stale_flag"] = bool(hd.get("stale_flag"))
            run_history.append(hd)

        phase_req_rows = conn.execute(
            """
            SELECT request_id, country, entity_id, current_phase, recommended_phase,
                   proposed_effective_period, status, reason,
                   submitted_by AS requested_by, reviewed_by,
                   review_comment, submitted_at AS created_at, reviewed_at
            FROM cogs_phase_transition_requests
            WHERE (? = 'ALL' OR country = ?)
            ORDER BY submitted_at DESC LIMIT 20
            """,
            ((country or "ALL").upper(), (country or "ALL").upper()),
        ).fetchall()
        phase_decisions = [dict(pr) for pr in phase_req_rows]

        # Filter options strictly within authorized scope
        org_ctrys = sorted({
            r["country"]
            for r in conn.execute("SELECT DISTINCT country, plant_id FROM D16_organization_master").fetchall()
            if (scope is None or r["plant_id"] in scope.plants) and r["country"] in ("TH", "PH", "ID")
        })
    finally:
        conn.close()

    transition_intel = evaluate_phase_transition_intelligence(
        period=period, country=country, scope=scope, db_path=db_path,
    )

    can_run = policy.get("configured", False) and elig_summary["blocking_count"] == 0 and elig_summary["eligible_count"] > 0
    primary_phase = policy.get("primary_phase") or policy.get("active_phase")
    if not policy.get("configured"):
        ai_rec = f"Cannot execute normalization: no approved COGS phase policy found for {country} in {period}."
    elif elig_summary["blocking_count"] > 0:
        ai_rec = f"Blocking readiness issue detected ({elig_summary['blocking_count']} check failed). Resolve missing ACC/policy inputs before running normalization."
    else:
        ai_rec = (
            f"Required ACC, consumption, and sales records are verified for {primary_phase}. "
            f"{elig_summary['tp_affected_count']} product(s) carry traced TP exposure and "
            f"{elig_summary['requires_investigation_count']} product(s) show potential non-TP cost contamination requiring review."
        )

    return {
        "period": period,
        "country": (country or "ALL").upper(),
        "currency": (currency or "USD").upper(),
        "policy": policy,
        "eligibility_summary": elig_summary | {
            "open_cogs_exceptions": open_exc_cnt,
            "last_run_at": latest_run["created_at"] if latest_run else None,
            "last_run_status": latest_run["status"] if latest_run else "NOT_RUN",
        },
        "eligible_products": elig_items,
        "readiness_checks": readiness_checks,
        "can_run": can_run,
        "ai_recommendation": {
            "headline": ai_rec,
            "primary_action": (
                "Refresh Normalization"
                if latest_run
                else ("Run Phase 2 Normalization" if primary_phase == "PHASE_2" else "Run Phase 1 Normalization")
            ),
            "secondary_action": "Review Phase 2 Readiness",
            "estimated_phase2_window": transition_intel["summary"].get("estimated_window"),
        },
        "latest_run": latest_run,
        "run_history": run_history,
        "phase_decisions": phase_decisions,
        "phase_transition_preview": transition_intel["summary"],
        "filter_options": {
            "countries": org_ctrys,
            "products": [{"ipc": x["ipc"], "name": x["product_name"], "country": x["country"], "plant_id": x["plant_id"]} for x in elig_items],
        },
    }


def execute_cogs_normalization_run(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Execute controlled 8-stage deterministic normalization run, reconcile & persist run evidence."""
    stages: List[Dict[str, Any]] = []
    now = _now_iso()
    run_id = f"RUN-COGS-{period}-{(country or 'ALL').upper()}-{uuid.uuid4().hex[:6].upper()}"

    def _log(stage_no: int, title: str, detail: str, status: str = "COMPLETED") -> None:
        stages.append({"stage": stage_no, "title": title, "detail": detail, "status": status, "timestamp": _now_iso()})

    # Stage 1: Resolve policy
    policy = resolve_country_phase_policy(country=country, period=period, db_path=db_path)
    if not policy.get("configured"):
        raise ValueError(f"Blocked: {policy.get('reason')}")
    _log(1, "Resolving applicable normalization policy", f"{policy['policy_version']} ({policy['active_phase']})")

    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        fx = _fx_multiplier(conn, period, currency)
        def _conv(val: Decimal) -> str:
            return d_str((val * fx).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), 2)

        # Stage 2 & 3: Historical baseline & Product eligibility
        elig_summary, elig_items, readiness_checks = _build_product_eligibility_and_readiness(
            conn=conn, period=period, country=country, policy=policy, scope=scope,
        )
        _log(2, "Validating historical ACC & consumption baselines", f"Readiness blockers={elig_summary['blocking_count']}, warnings={elig_summary['warning_count']}")
        _log(3, "Evaluating product eligibility", f"{elig_summary['eligible_count']} items ({elig_summary['tp_affected_count']} TP-affected, {elig_summary['requires_investigation_count']} investigate)")

        # Stage 4 & 5: Calculate documented Phase 1 / Phase 2 + Attribution separation
        ref_start = policy.get("reference_period_start") or None
        ref_end = policy.get("reference_period_end") or None
        # Compute scoped engine baseline & shared variance attribution
        engine_res = compute_cogs_normalization(
            period=period,
            ref_start=ref_start,
            ref_end=ref_end,
            phase_override=policy["primary_phase"] if not policy.get("multi_country_mixed") else None,
            entity_id=None,
            plant_id=None,
            enable_bom_shadow=False,
            persist=False,
            db_path=db_path,
            scope=scope,
        )
        mv_attr = build_period_variance_attribution(
            period=period,
            country=country if country != "ALL" else None,
            scope=scope,
            db_path=db_path,
        )
        fg_attr_map = {p["product_ipc"]: p for p in mv_attr["affected_products"]}

        # Precompute Phase 1 D07 reference averages & current period D07
        ref_map: Dict[Tuple[str, str], Decimal] = {}
        if ref_start and ref_end:
            for rr in conn.execute(
                """
                SELECT ipc, plant_id,
                       SUM(acc_per_base_unit * CAST(sales_volume AS REAL)) / NULLIF(SUM(CAST(sales_volume AS REAL)), 0) AS w_acc,
                       AVG(acc_per_base_unit) AS m_acc
                FROM D07_average_actual_cost WHERE period >= ? AND period <= ?
                GROUP BY ipc, plant_id
                """,
                (ref_start, ref_end),
            ).fetchall():
                ref_map[(rr["ipc"], rr["plant_id"])] = D(rr["w_acc"] if rr["w_acc"] is not None else rr["m_acc"])

        # D03 consumption by output_ipc for Phase 2 material/product attribution
        eng_lines_by_key = {(r["ipc"], r["plant_id"]): r for r in engine_res["lines"]}

        reported_cogs_tot = ZERO
        doc_adj_tot = ZERO
        prop_adj_tot = ZERO
        unresolved_tot = ZERO
        product_rows: List[Dict[str, Any]] = []
        material_rows: List[Dict[str, Any]] = []
        exceptions_list: List[Dict[str, Any]] = []

        for item in elig_items:
            ipc = item["ipc"]
            pl = item["plant_id"]
            ctry = item["country"]
            eff_phase = item["applicable_phase"]
            sales_qty = D(item["eligible_sales_qty"])
            rep_cogs = D(item["reported_std_cogs_usd"]) if item["reported_std_cogs_usd"] is not None else ZERO
            reported_cogs_tot += rep_cogs

            eng_ln = eng_lines_by_key.get((ipc, pl))
            fg_attr = fg_attr_map.get(ipc)
            tp_share_ratio = Decimal(str(fg_attr["tp_share_pct"])) / Decimal("100") if fg_attr and fg_attr.get("tp_share_pct") is not None else Decimal("1")

            if eff_phase == "PHASE_1":
                if item["curr_acc_unit"] is None or item["ref_acc_unit"] is None or sales_qty <= ZERO:
                    doc_amt = None
                    prop_amt = None
                    acc_diff_unit = None
                    val_status = "MISSING_BASELINE"
                    exceptions_list.append({
                        "exception_type": "MISSING_ACC_INPUT",
                        "severity": "HIGH",
                        "product_ipc": ipc,
                        "country": ctry,
                        "plant_id": pl,
                        "financial_exposure": None,
                        "explanation": item["reason"],
                        "recommended_action": "Verify D07 ACC baseline and current-period extract.",
                        "owner": "Finance Controller",
                        "status": "OPEN",
                    })
                else:
                    p1_calc = compute_phase1_acc(
                        acc_post=item["curr_acc_unit"],
                        acc_pre=item["ref_acc_unit"],
                        sales_volume=sales_qty,
                        acc_uom=item["uom"],
                        sales_uom=item["uom"],
                    )
                    doc_amt = D(p1_calc["adjustment_amount"])
                    acc_diff_unit = D(p1_calc["unit_diff"])
                    if item["classification"] == "UNAFFECTED":
                        prop_amt = ZERO
                        val_status = "VALIDATED"
                    elif item["tp_shift_rules_count"] > 0:
                        # Isolate TP portion vs non-TP ACC drift using shared TP attribution share when contaminated
                        if item["classification"] == "REQUIRES_INVESTIGATION" and fg_attr:
                            prop_amt = (doc_amt * tp_share_ratio).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                            val_status = "REQUIRES_REVIEW"
                            gap_val = doc_amt - prop_amt
                            if abs(gap_val) > ZERO:
                                exceptions_list.append({
                                    "exception_type": "NON_TP_ACC_CONTAMINATION",
                                    "severity": "MEDIUM" if abs(gap_val) < Decimal("500.00") else "HIGH",
                                    "product_ipc": ipc,
                                    "country": ctry,
                                    "plant_id": pl,
                                    "financial_exposure": _conv(gap_val),
                                    "explanation": f"{ipc} documented Phase 1 ACC change (${_conv(doc_amt)}) includes non-TP supplier/usage cost variance; TP-attributed share is ${_conv(prop_amt)}.",
                                    "recommended_action": "Inspect supplier cost vs TP markup split before approving adjustment.",
                                    "owner": "Finance Controller",
                                    "status": "OPEN",
                                })
                        else:
                            prop_amt = doc_amt
                            val_status = "VALIDATED"
                    else:
                        prop_amt = None
                        val_status = "PENDING_ATTRIBUTION"
                        exceptions_list.append({
                            "exception_type": "UNATTRIBUTED_ACC_MOVEMENT",
                            "severity": "HIGH",
                            "product_ipc": ipc,
                            "country": ctry,
                            "plant_id": pl,
                            "financial_exposure": _conv(doc_amt),
                            "explanation": f"{ipc} has ACC delta ${_conv(doc_amt)} without verified upstream D12 TP markup change.",
                            "recommended_action": "Investigate underlying supplier cost or manufacturing variance.",
                            "owner": "Finance Controller",
                            "status": "OPEN",
                        })
            else:
                # Phase 2 consumption-based adjustment
                doc_amt = D(eng_ln["phase2_consumption_amount"]) if eng_ln and eng_ln.get("phase2_consumption_amount") is not None else ZERO
                prop_amt = doc_amt if item["tp_shift_rules_count"] > 0 or doc_amt != ZERO else ZERO
                acc_diff_unit = (doc_amt / sales_qty) if sales_qty > ZERO else ZERO
                val_status = "VALIDATED" if item["has_order_evidence"] else "REQUIRES_REVIEW"

            if doc_amt is not None:
                doc_adj_tot += doc_amt
            if prop_amt is not None:
                prop_adj_tot += prop_amt
            if doc_amt is not None and prop_amt is not None:
                unres_line = doc_amt - prop_amt
            elif doc_amt is not None and prop_amt is None:
                unres_line = doc_amt
            else:
                unres_line = ZERO
            unresolved_tot += unres_line

            eff_adj = prop_amt if prop_amt is not None else (doc_amt if doc_amt is not None else ZERO)
            norm_cogs_line = rep_cogs - eff_adj

            product_rows.append({
                "ipc": ipc,
                "product_name": item["product_name"],
                "product_type": item["material_type"],
                "is_sold_intermediate": item["is_sold_intermediate"],
                "plant_id": pl,
                "country": ctry,
                "applicable_phase": eff_phase,
                "classification": item["classification"],
                "reference_acc_unit": _conv(D(item["ref_acc_unit"])) if item["ref_acc_unit"] is not None else None,
                "current_acc_unit": _conv(D(item["curr_acc_unit"])) if item["curr_acc_unit"] is not None else None,
                "acc_diff_unit": _conv(acc_diff_unit) if acc_diff_unit is not None else None,
                "eligible_sales_qty": item["eligible_sales_qty"],
                "uom": item["uom"],
                "reported_cogs": _conv(rep_cogs),
                "documented_adjustment": _conv(doc_amt) if doc_amt is not None else None,
                "proposed_tp_adjustment": _conv(prop_amt) if prop_amt is not None else None,
                "unresolved_difference": _conv(unres_line),
                "normalized_cogs": _conv(norm_cogs_line),
                "validation_status": val_status,
                "order_count": len(eng_ln.get("consumption_orders", [])) if eng_ln else 0,
            })

        # Build material-level schedule (supporting Phase 2 detailed table & cross-phase contributors)
        for m in mv_attr["affected_materials"]:
            material_rows.append({
                "material_ipc": m["material_ipc"],
                "material_name": m["material_name"],
                "tp_markup_variance": _conv(D(m["tp_markup_variance"])),
                "underlying_cost_variance": _conv(D(m["underlying_cost_variance"])),
                "consumption_variance": _conv(D(m["consumption_variance"])),
                "total_variance": _conv(D(m["total_variance"])),
                "order_count": m["order_count"],
                "plants": m["plants"],
                "markup_versions": m["markup_versions"],
            })

        _log(4, "Calculating deterministic normalization adjustments", f"Documented={_conv(doc_adj_tot)} vs Attribution-Reviewed={_conv(prop_adj_tot)}")
        _log(5, "Investigating TP vs Non-TP cost attribution", f"Separated {len(exceptions_list)} contamination/missing-baseline exception(s)")

        # Stage 6: Financial validation & E04 reconciliation
        e04_ref = D(engine_res["oracle_e04_buyer_cogs_reference"]) if engine_res.get("oracle_e04_buyer_cogs_reference") else None
        norm_cogs_tot = reported_cogs_tot - prop_adj_tot
        recon_blob = {
            "reported_cogs": _conv(reported_cogs_tot),
            "documented_adjustment": _conv(doc_adj_tot),
            "proposed_tp_adjustment": _conv(prop_adj_tot),
            "normalized_cogs": _conv(norm_cogs_tot),
            "unresolved_difference": _conv(unresolved_tot),
            "e04_buyer_cogs_reference": _conv(e04_ref) if e04_ref is not None else None,
            "e04_net_elimination": engine_res.get("oracle_e04_cogs_reference"),
            "phase2_consumption_baseline": _conv(D(engine_res["phase2_consumption_total"])),
            "r12_protected_old_stock_excluded": _conv(D(engine_res["r12_old_price_excluded_amount"])),
            "waterfall_reconciled": ((reported_cogs_tot - prop_adj_tot) == norm_cogs_tot) and ((doc_adj_tot - prop_adj_tot) == unresolved_tot),
        }
        _log(6, "Validating financial reconciliation & lifecycle checks", f"Waterfall reconciled={recon_blob['waterfall_reconciled']}, E04 Buyer Ref={recon_blob['e04_buyer_cogs_reference']}")

        # Stage 7: Refresh phase transition intelligence
        from app.domains.normalization.phase_transition_service import evaluate_phase_transition_intelligence
        tr_res = evaluate_phase_transition_intelligence(period=period, country=country, scope=scope, db_path=db_path)
        _log(7, "Refreshing Phase 2 transition assessment", f"Recommendation: {tr_res['summary']['recommended_action']} ({tr_res['summary']['estimated_window']})")

        # Stage 8: Generate concise evidence-grounded AI findings & persist
        sorted_pos = sorted([p for p in product_rows if p["proposed_tp_adjustment"] and D(p["proposed_tp_adjustment"]) > ZERO], key=lambda x: -float(x["proposed_tp_adjustment"]))
        sorted_fav = sorted([p for p in product_rows if p["proposed_tp_adjustment"] and D(p["proposed_tp_adjustment"]) < ZERO], key=lambda x: float(x["proposed_tp_adjustment"]))
        ai_findings: List[Dict[str, Any]] = []
        if sorted_pos:
            top_p = sorted_pos[0]
            ai_findings.append({
                "finding_type": "LARGEST_TP_ADJUSTMENT",
                "product_ipc": top_p["ipc"],
                "message": f"{top_p['ipc']} ({top_p['product_name']}) has the largest proposed TP adjustment of ${top_p['proposed_tp_adjustment']} ({top_p['applicable_phase']}).",
            })
        if sorted_fav:
            fav_p = sorted_fav[0]
            ai_findings.append({
                "finding_type": "FAVOURABLE_TP_MOVEMENT",
                "product_ipc": fav_p["ipc"],
                "message": f"{fav_p['ipc']} shows a favourable movement of ${fav_p['proposed_tp_adjustment']}.",
            })
        if abs(unresolved_tot) > ZERO:
            ai_findings.append({
                "finding_type": "ACC_ATTRIBUTION_GAP",
                "product_ipc": product_rows[0]["ipc"] if product_rows else None,
                "message": f"Unresolved difference of ${_conv(unresolved_tot)} between documented methodology (${_conv(doc_adj_tot)}) and TP-attributed amount (${_conv(prop_adj_tot)}); inspect flagged exceptions before approval.",
            })
        if exceptions_list:
            ai_findings.append({
                "finding_type": "EXCEPTION_ATTENTION",
                "product_ipc": exceptions_list[0].get("product_ipc"),
                "message": exceptions_list[0]["explanation"],
            })

        run_status = "PARTIAL" if any(p["validation_status"] in ("MISSING_BASELINE", "PENDING_ATTRIBUTION") for p in product_rows) else (
            "REVIEW_REQUIRED" if exceptions_list else "DRAFT"
        )
        _log(8, "Preparing governed normalization package", f"Status={run_status} with {len(product_rows)} product schedules")

        conn.execute(
            """
            INSERT INTO cogs_normalization_runs (
                run_id, period, country, currency, active_phase, methodology_code, policy_version,
                status, progress_pct, current_step, stage_log_json, reported_cogs, documented_adjustment,
                proposed_adjustment, normalized_cogs, unresolved_difference, eligibility_json, readiness_json,
                products_json, materials_json, exceptions_json, reconciliation_json, ai_findings_json,
                source_data_timestamp, created_by, created_at, updated_at, stale_flag
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 100, 'Completed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                run_id, period, (country or "ALL").upper(), (currency or "USD").upper(),
                policy["primary_phase"], policy["methodology_code"], policy["policy_version"],
                run_status, json.dumps(stages),
                recon_blob["reported_cogs"], recon_blob["documented_adjustment"], recon_blob["proposed_tp_adjustment"],
                recon_blob["normalized_cogs"], recon_blob["unresolved_difference"],
                json.dumps(elig_summary), json.dumps(readiness_checks),
                json.dumps(product_rows), json.dumps(material_rows),
                json.dumps(exceptions_list), json.dumps(recon_blob), json.dumps(ai_findings),
                now, actor.user_id, now, now,
            ),
        )
        conn.commit()
        return {
            "run_id": run_id,
            "period": period,
            "country": (country or "ALL").upper(),
            "currency": (currency or "USD").upper(),
            "active_phase": policy["primary_phase"],
            "policy_version": policy["policy_version"],
            "status": run_status,
            "stage_log": stages,
            "reported_cogs": recon_blob["reported_cogs"],
            "documented_adjustment": recon_blob["documented_adjustment"],
            "proposed_adjustment": recon_blob["proposed_tp_adjustment"],
            "normalized_cogs": recon_blob["normalized_cogs"],
            "unresolved_difference": recon_blob["unresolved_difference"],
            "products": product_rows,
            "materials": material_rows,
            "exceptions": exceptions_list,
            "reconciliation": recon_blob,
            "ai_findings": ai_findings,
            "phase_transition_preview": tr_res["summary"],
            "source_data_timestamp": now,
            "created_by": actor.user_id,
            "created_at": now,
            "stale_flag": False,
        }
    finally:
        conn.close()


def get_cogs_product_investigation(
    *,
    actor: ActorContext,
    ipc: str,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Return 6-section A-F investigation detail for a finished product or sold intermediate."""
    policy = resolve_country_phase_policy(country=country, period=period, db_path=db_path)
    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        fx = _fx_multiplier(conn, period, currency)
        def _conv(v: Decimal) -> str:
            return d_str((v * fx).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), 2)

        # Retrieve latest run row for product if present, else compute fresh summary row
        _, elig_items, _ = _build_product_eligibility_and_readiness(
            conn=conn, period=period, country=country, policy=policy, scope=scope, product_filter=ipc,
        )
        if not elig_items:
            raise KeyError(f"Product {ipc} not found within authorized scope for {period}")
        elig = elig_items[0]
        pl = elig["plant_id"]

        # Section B: Historical monthly D07 trend (last 12 months) + reference baseline
        hist_d07 = [
            {
                "period": r["period"],
                "acc_unit": _conv(D(r["acc_per_base_unit"])),
                "sales_volume": str(r["sales_volume"]),
                "uom": r["base_uom"],
            }
            for r in conn.execute(
                "SELECT period, acc_per_base_unit, sales_volume, base_uom FROM D07_average_actual_cost WHERE ipc = ? AND plant_id = ? AND period <= ? ORDER BY period DESC LIMIT 12",
                (ipc, pl, period),
            ).fetchall()
        ][::-1]

        # Section C: TP vs Non-TP attribution reusing variance_attribution_engine
        mv_attr = build_period_variance_attribution(period=period, product_ipc=ipc if "FG" in ipc else None, material_ipc=ipc if "RM" in ipc or "SEMI" in ipc else None, display_currency=currency, scope=scope, db_path=db_path)

        # Section D: Multi-level material traceability (actual D03/X_batch_lineage vs D06 planned BOM fallback)
        trace_nodes: List[Dict[str, Any]] = []
        trace_edges: List[Dict[str, Any]] = []
        # Traverse direct & upstream D03 orders consuming into this output_ipc
        seen_orders = set()
        queue_ipcs = [(ipc, 0, True)]
        mat_desc = {r["ipc"]: r["material_description"] for r in conn.execute("SELECT DISTINCT ipc, material_description FROM D15_material_plant_master").fetchall()}
        trace_is_planned = False

        while queue_ipcs:
            cur_out, lvl, is_act = queue_ipcs.pop(0)
            if lvl > 3:
                continue
            d3_rows = conn.execute(
                """
                SELECT c.order_id, c.plant_id, c.output_ipc, c.component_ipc, c.input_batch_id,
                       c.actual_qty, c.input_uom, c.standard_unit_cost, c.actual_unit_cost,
                       COALESCE(t.tp_uplift_per_kg, 0) AS tp_per_kg,
                       p.po_id, p.receipt_date, p.seller_partner, p.unit_price, p.markup_version_id,
                       m.seller_entity, m.buyer_entity, m.previous_markup, m.current_markup, m.valid_from
                FROM D03_process_order_component c
                LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
                  ON t.batch_id = c.input_batch_id
                LEFT JOIN D04_purchase_price_history p ON p.batch_id = c.input_batch_id
                LEFT JOIN D12_tp_markup_version m ON m.markup_version_id = p.markup_version_id
                WHERE c.output_ipc = ? AND substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ?
                LIMIT 25
                """,
                (cur_out, period),
            ).fetchall()
            if d3_rows:
                for dr in d3_rows:
                    comp = dr["component_ipc"]
                    key = (dr["order_id"], comp, dr["input_batch_id"])
                    if key in seen_orders:
                        continue
                    seen_orders.add(key)
                    # Determine previous purchase price deterministically if D04 exists
                    prev_p = None
                    if dr["po_id"]:
                        pr_row = conn.execute(
                            "SELECT unit_price FROM D04_purchase_price_history WHERE ipc=? AND buyer_plant=? AND receipt_date < ? ORDER BY receipt_date DESC LIMIT 1",
                            (comp, dr["plant_id"], dr["receipt_date"]),
                        ).fetchone()
                        if pr_row:
                            prev_p = _conv(D(pr_row["unit_price"]))
                    emb = D(dr["actual_qty"]) * D(dr["tp_per_kg"])
                    trace_nodes.append({
                        "level": lvl + 1,
                        "ipc": comp,
                        "name": mat_desc.get(comp, comp),
                        "plant_id": dr["plant_id"],
                        "supplier": dr["seller_partner"] or dr["seller_entity"] or "Internal",
                        "sending_entity": dr["seller_entity"],
                        "receiving_entity": dr["buyer_entity"],
                        "previous_markup": str(dr["previous_markup"]) if dr["previous_markup"] is not None else None,
                        "current_markup": str(dr["current_markup"]) if dr["current_markup"] is not None else None,
                        "effective_date": dr["valid_from"],
                        "previous_price": prev_p,
                        "current_price": _conv(D(dr["actual_unit_cost"])),
                        "consumed_qty": d_str(D(dr["actual_qty"]), 2),
                        "uom": dr["input_uom"],
                        "order_id": dr["order_id"],
                        "embedded_tp_cost": _conv(emb) if emb > ZERO else "0.00",
                        "is_tp_affected": emb > ZERO or (dr["current_markup"] != dr["previous_markup"] and dr["current_markup"] is not None),
                        "relationship_basis": "ACTUAL_GENEALOGY",
                        "source_ref": dr["po_id"] or dr["order_id"],
                    })
                    trace_edges.append({"source": comp, "target": cur_out, "order_id": dr["order_id"], "qty": d_str(D(dr["actual_qty"]), 2), "is_actual": True})
                    if "SEMI" in comp or "IM" in comp:
                        queue_ipcs.append((comp, lvl + 1, True))
            elif lvl == 0:
                # Fallback to planned BOM D06 explicitly marked IS_PLANNED_ESTIMATE
                bom_rows = conn.execute(
                    "SELECT component_ipc, qty_per, uom, bom_version FROM D06_bom_edge WHERE parent_ipc = ? LIMIT 15",
                    (cur_out,),
                ).fetchall()
                for br in bom_rows:
                    trace_is_planned = True
                    trace_nodes.append({
                        "level": 1, "ipc": br["component_ipc"], "name": mat_desc.get(br["component_ipc"], br["component_ipc"]),
                        "plant_id": pl, "consumed_qty": str(br["qty_per"]), "uom": br["uom"],
                        "is_tp_affected": False, "relationship_basis": "PLANNED_BOM_ESTIMATE", "source_ref": br["bom_version"],
                    })
                    trace_edges.append({"source": br["component_ipc"], "target": cur_out, "qty": str(br["qty_per"]), "is_actual": False})

        # Section E: 6-Stage Financial Lifecycle (non-additive!)
        purchased_tp = D(conn.execute(
            """
            SELECT COALESCE(SUM(p.qty * t.tp), 0)
            FROM D04_purchase_price_history p
            JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp FROM X_batch_tp_cost_slice GROUP BY batch_id) t ON t.batch_id = p.batch_id
            WHERE substr(p.receipt_date, 1, 7) = ? AND p.buyer_plant = ?
            """,
            (period, pl),
        ).fetchone()[0])
        consumed_tp = D(mv_attr["summary"]["tp_related_variance"])
        remaining_inv_tp = D(conn.execute(
            """
            SELECT COALESCE(SUM(s.qty * t.tp), 0)
            FROM D08_stock_on_hand s
            JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp FROM X_batch_tp_cost_slice GROUP BY batch_id) t ON t.batch_id = s.batch_id
            WHERE s.period = ? AND s.ipc = ?
            """,
            (period, ipc),
        ).fetchone()[0])
        recognized_sold_tp = D(conn.execute(
            """
            SELECT COALESCE(SUM(b.qty * t.tp), 0)
            FROM D20_sales_billing_line b
            JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp FROM X_batch_tp_cost_slice GROUP BY batch_id) t ON t.batch_id = b.batch_id
            WHERE b.period = ? AND b.fg_ipc = ? AND LOWER(COALESCE(b.is_intercompany,'false')) IN ('false','0','')
            """,
            (period, ipc),
        ).fetchone()[0])

        # Section F: SAP Supporting Evidence Records
        d20_ev = [dict(r) for r in conn.execute("SELECT billing_id, plant_id, fg_ipc, qty, standard_cogs, net_revenue, billing_date FROM D20_sales_billing_line WHERE period = ? AND fg_ipc = ? LIMIT 15", (period, ipc)).fetchall()]
        d05_ev = [dict(r) for r in conn.execute("SELECT estimate_id, plant_id, component_ipc, qty_per_output, unit_cost, amount FROM D05_cost_estimate_component WHERE parent_ipc = ? LIMIT 15", (ipc,)).fetchall()]

        # Compute product summary metrics cleanly matching run attribution formula
        ref_u = D(elig["ref_acc_unit"]) if elig["ref_acc_unit"] else None
        curr_u = D(elig["curr_acc_unit"]) if elig["curr_acc_unit"] else None
        qty = D(elig["eligible_sales_qty"])
        rep = D(elig["reported_std_cogs_usd"]) if elig["reported_std_cogs_usd"] else ZERO
        doc_adj = (curr_u - ref_u) * qty if (ref_u is not None and curr_u is not None) else None
        tp_pct_val = D(str(mv_attr["summary"].get("tp_share_pct") or "100"))
        if doc_adj is not None and elig["classification"] == "REQUIRES_INVESTIGATION" and elig["tp_shift_rules_count"] > 0:
            prop_adj = (doc_adj * (tp_pct_val / Decimal("100"))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        elif doc_adj is not None and elig["tp_shift_rules_count"] > 0:
            prop_adj = doc_adj
        elif elig["classification"] == "UNAFFECTED":
            prop_adj = ZERO
        else:
            prop_adj = None
        norm_c = (rep - (prop_adj if prop_adj is not None else (doc_adj or ZERO)))

        return {
            "A_summary": {
                "ipc": ipc,
                "product_name": elig["product_name"],
                "country": elig["country"],
                "plant_id": pl,
                "applicable_phase": elig["applicable_phase"],
                "classification": elig["classification"],
                "reported_cogs": _conv(rep),
                "documented_adjustment": _conv(doc_adj) if doc_adj is not None else None,
                "proposed_tp_adjustment": _conv(prop_adj) if prop_adj is not None else None,
                "normalized_cogs": _conv(norm_c),
                "currency": (currency or "USD").upper(),
            },
            "B_phase_evidence": {
                "reference_period": f"{policy.get('reference_period_start')}..{policy.get('reference_period_end')}",
                "reference_acc": _conv(ref_u) if ref_u is not None else None,
                "current_acc": _conv(curr_u) if curr_u is not None else None,
                "eligible_sales_qty": elig["eligible_sales_qty"],
                "uom": elig["uom"],
                "formula": (
                    f"(${_conv(curr_u)} - ${_conv(ref_u)}) x {elig['eligible_sales_qty']} {elig['uom']} = ${_conv(doc_adj)}"
                    if doc_adj is not None else "Missing ACC baseline or current record"
                ),
                "policy_version": policy.get("policy_version"),
                "acc_history": hist_d07,
            },
            "C_tp_attribution": mv_attr["breakdown"] | {"tp_share_pct": mv_attr["summary"]["tp_share_pct"]},
            "D_material_traceability": {
                "traceability_completeness": "PLANNED_FALLBACK" if trace_is_planned else ("COMPLETE" if trace_nodes else "NO_TRACE"),
                "non_double_counting_note": "TP cost is traced once at root material/order input slice without adding across BOM levels.",
                "nodes": trace_nodes,
                "edges": trace_edges,
            },
            "E_financial_lifecycle": {
                "non_additive_warning": "Lifecycle stages measure sequential inventory/production states of the same underlying TP uplift — never sum these figures.",
                "purchased_tp_exposure": _conv(purchased_tp),
                "consumed_tp_exposure": _conv(consumed_tp),
                "remaining_inventory_exposure": _conv(remaining_inv_tp),
                "recognized_sold_impact": _conv(recognized_sold_tp),
            },
            "F_supporting_evidence": {
                "sales_billings_d20": d20_ev,
                "cost_estimates_d05": d05_ev,
                "orders_d03": mv_attr["orders"][:15],
                "pricing_rules_d12": sorted({mv for n in trace_nodes if n.get("source_ref") for mv in [n.get("source_ref")]}),
            },
        }
    finally:
        conn.close()


def submit_or_approve_cogs_run(
    *,
    actor: ActorContext,
    run_id: str,
    action: str,  # SUBMIT | APPROVE | REJECT
    comment: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Advance normalization run through dual-control review workflow enforcing Segregation of Duties."""
    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        row = conn.execute("SELECT * FROM cogs_normalization_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            raise KeyError(f"Normalization run {run_id} not found")
        act = action.upper()
        now = _now_iso()
        if act == "SUBMIT":
            conn.execute(
                "UPDATE cogs_normalization_runs SET status = 'SUBMITTED_FOR_REVIEW', submitted_by = ?, updated_at = ? WHERE run_id = ?",
                (actor.user_id, now, run_id),
            )
            new_status = "SUBMITTED_FOR_REVIEW"
        elif act in ("APPROVE", "REJECT"):
            enforce_no_self_approval(str(row["submitted_by"] or row["created_by"]), actor.user_id, action="COGS run approval")
            if not actor.has_permission("financial.normalization.approve"):
                raise PermissionError(f"Role '{actor.role}' lacks financial.normalization.approve permission.")
            new_status = "APPROVED" if act == "APPROVE" else "REJECTED"
            conn.execute(
                "UPDATE cogs_normalization_runs SET status = ?, approved_by = ?, updated_at = ? WHERE run_id = ?",
                (new_status, actor.user_id, now, run_id),
            )
        else:
            raise ValueError(f"Unsupported review action '{action}'")
        conn.commit()
        return {"run_id": run_id, "status": new_status, "acted_by": actor.user_id, "updated_at": now, "comment": comment}
    finally:
        conn.close()


def export_cogs_run_csv(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> str:
    """Export authorized COGS normalization schedule watermarked with approval status."""
    ov = get_cogs_workspace_overview(actor=actor, period=period, country=country, currency=currency, scope=scope, db_path=db_path)
    run = ov.get("latest_run")
    status = run["status"] if run else "DRAFT_UNRUN"
    rows = run["products"] if run else ov["eligible_products"]

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["IFF UC02 Standard COGS Normalization Report", f"Period={period}", f"Country={country}", f"Currency={currency}", f"Status={status}", f"Watermark={'OFFICIAL APPROVED' if status == 'APPROVED' else 'DRAFT / PROVISIONAL'}"])
    w.writerow(["Product", "Name", "Country", "Plant", "Phase", "Classification", "RefACC", "CurrACC", "SalesQty", "ReportedCOGS", "DocumentedAdj", "ProposedTPAdj", "Unresolved", "NormalizedCOGS", "ValidationStatus"])
    for r in rows:
        w.writerow([
            r.get("ipc"), r.get("product_name"), r.get("country"), r.get("plant_id"),
            r.get("applicable_phase"), r.get("classification"), r.get("reference_acc_unit") or "",
            r.get("current_acc_unit") or "", r.get("eligible_sales_qty"), r.get("reported_cogs") or "",
            r.get("documented_adjustment") or "", r.get("proposed_tp_adjustment") or "",
            r.get("unresolved_difference") or "", r.get("normalized_cogs") or "", r.get("validation_status") or "",
        ])
    return buf.getvalue()


def act_on_cogs_exception(
    *,
    actor: ActorContext,
    period: str,
    product_ipc: str,
    action: str,  # ESCALATE | RESOLVE | REQUEST_INFO
    title: str,
    detail: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Create or update an exception in shared audit_exceptions integrated with Exceptions & Reviews."""
    from app.domains.orchestration.service import create_exception
    act = action.upper()
    ex = create_exception(
        period=period,
        category="COGS",
        severity="HIGH" if act == "ESCALATE" else "MEDIUM",
        title=title or f"COGS review ({act}) · {product_ipc}",
        detail=f"[{act}] {detail}",
        owner_role="Tax Specialist" if act == "REQUEST_INFO" else "Finance Controller",
        actor_id=actor.user_id,
        db_path=db_path,
    )
    return {"action": act, "product_ipc": product_ipc, **ex}
