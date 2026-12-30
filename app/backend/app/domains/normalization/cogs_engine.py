"""C5 - Two-Phase COGS Normalization (Phase 1 ACC vs Phase 2 Consumption, R12 Old-Price Recovery, R13 Transition, R14 BOM Shadow)."""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from app.core.decimal_utils import D, ONE, ZERO, d_str, q_precision
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.lineage.service import explode_bom


def compute_phase1_acc(
    *,
    acc_post: Any,
    acc_pre: Any,
    sales_volume: Any,
    acc_uom: str = "KG",
    sales_uom: str = "KG",
    uom_factor: Any = "1",
) -> Dict[str, Any]:
    """Phase 1 average actual cost proxy (R10): (ACC_post - ACC_pre) * converted_sales_volume."""
    if acc_uom != sales_uom and D(uom_factor) <= ZERO:
        raise ValueError(f"Incompatible units without valid E02 conversion factor: {acc_uom} vs {sales_uom}")
    vol = D(sales_volume) * (ONE if acc_uom == sales_uom else D(uom_factor))
    unit_diff = D(acc_post) - D(acc_pre)
    adj = unit_diff * vol
    return {
        "phase": "PHASE_1",
        "method": "ACC_PROXY_R10",
        "unit_diff": d_str(unit_diff, 4),
        "converted_sales_qty": d_str(vol, 4),
        "uom": acc_uom,
        "adjustment_amount": d_str(adj, 2),
    }


def evaluate_phase_transition(
    *,
    old_stock_share: Any,
    turnover_days: Any,
    threshold_old_share: Any = "0.15",
) -> Dict[str, Any]:
    """Deterministic Phase 1 -> Phase 2 transition advisor (R13)."""
    share = D(old_stock_share)
    days = D(turnover_days)
    thresh = D(threshold_old_share)
    recommended = "PHASE_2" if share <= thresh else "PHASE_1"
    return {
        "old_stock_share": d_str(share, 4),
        "threshold": d_str(thresh, 4),
        "turnover_days": d_str(days, 1),
        "recommended_phase": recommended,
        "reason": (
            f"Old-price stock share {d_str(share * Decimal('100'), 1)}% <= {d_str(thresh * Decimal('100'), 1)}% threshold; consumption-based Phase 2 stabilized."
            if recommended == "PHASE_2"
            else f"Old-price stock share {d_str(share * Decimal('100'), 1)}% > {d_str(thresh * Decimal('100'), 1)}% threshold; stay on Phase 1 ACC proxy."
        ),
    }


def _prior_month(period: str) -> str:
    """Return YYYY-MM preceding the given period."""
    parts = period.split("-")
    if len(parts) != 2:
        return period
    y, m = int(parts[0]), int(parts[1])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def _reconstruct_old_price(unit_price: Decimal, prev_markup: Decimal, curr_markup: Decimal) -> Decimal:
    """R12 documented old-price formula: New unit price / (1 + curr_markup) * (1 + prev_markup)."""
    denom = ONE + curr_markup
    if denom <= ZERO:
        return unit_price
    return (unit_price / denom) * (ONE + prev_markup)


def compute_cogs_normalization(
    *,
    period: str,
    run_id: Optional[str] = None,
    phase_override: Optional[str] = None,  # AUTO | PHASE_1 | PHASE_2
    entity_id: Optional[str] = None,
    plant_id: Optional[str] = None,
    ref_start: Optional[str] = None,
    ref_end: Optional[str] = None,
    enable_bom_shadow: bool = True,
    persist: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
    scope=None,
) -> Dict[str, Any]:
    """Independently compute Phase 1 (ACC vs configurable reference window), Phase 2 (prior-month RM price variance * consumed qty + R12 old-price protection), 5-stage lifecycle split, R13 transition, and BOM shadow, then reconcile vs E04."""
    conn = get_db_connection(db_path)
    try:
        pol_map = {
            r["policy_key"]: r["policy_value"]
            for r in conn.execute("SELECT policy_key, policy_value FROM config_policies").fetchall()
        }
        thresh = D(pol_map.get("r13_old_stock_threshold", "0.15"))
        cfg_ref_start = ref_start or pol_map.get("cogs_phase1_ref_start", "2025-07")
        cfg_ref_end = ref_end or pol_map.get("cogs_phase1_ref_end", "2025-09")
        cfg_fallback_mode = pol_map.get("cogs_phase1_fallback_mode", "PRIOR_QUARTER")
        prior_period = _prior_month(period)

        filter_plants: Optional[List[str]] = None
        if scope is not None:
            filter_plants = sorted(scope.plants)
        elif plant_id and plant_id != "All plants":
            filter_plants = [plant_id]
        elif entity_id and entity_id != "All entities":
            filter_plants = [
                r["plant_id"]
                for r in conn.execute("SELECT DISTINCT plant_id FROM D16_organization_master WHERE entity_id = ?", (entity_id,)).fetchall()
            ]

        # Build plant->entity and partner/entity lookup
        plant_to_entity = {
            r["plant_id"]: r["entity_id"]
            for r in conn.execute("SELECT plant_id, entity_id FROM D16_organization_master").fetchall()
        }
        ic_partner_ids = {
            r["partner_id"]
            for r in conn.execute("SELECT partner_id FROM D17_partner_master WHERE LOWER(COALESCE(intercompany, 'false')) IN ('1','true','yes')").fetchall()
        }

        # 1. Phase 1 ACC from D07_average_actual_cost compared against configurable reference window
        acc_curr_rows = conn.execute(
            """
            SELECT ipc, plant_id, period, acc_per_base_unit, base_uom, currency, sales_volume, acc_value
            FROM D07_average_actual_cost
            WHERE period = ?
            """,
            (period,),
        ).fetchall()

        # Fetch reference-window D07 rows strictly prior to or within configured window
        ref_rows_all = conn.execute(
            """
            SELECT ipc, plant_id, period, acc_per_base_unit, base_uom, currency, sales_volume
            FROM D07_average_actual_cost
            WHERE period >= ? AND period <= ? AND period < ?
            ORDER BY period
            """,
            (cfg_ref_start, cfg_ref_end, period),
        ).fetchall()
        ref_source_label = f"{cfg_ref_start}..{cfg_ref_end}"
        ref_is_fallback = False

        if not ref_rows_all and cfg_fallback_mode != "NONE":
            # Fallback to earliest available 3 prior periods before target period (marked explicitly as fallback needing approval)
            prior_periods = [
                r[0]
                for r in conn.execute(
                    "SELECT DISTINCT period FROM D07_average_actual_cost WHERE period < ? ORDER BY period DESC LIMIT 3",
                    (period,),
                ).fetchall()
            ]
            if prior_periods:
                ph = ",".join("?" for _ in prior_periods)
                ref_rows_all = conn.execute(
                    f"SELECT ipc, plant_id, period, acc_per_base_unit, base_uom, currency, sales_volume FROM D07_average_actual_cost WHERE period IN ({ph})",
                    prior_periods,
                ).fetchall()
                ref_source_label = f"FALLBACK_PRIOR_3M({min(prior_periods)}..{max(prior_periods)})"
                ref_is_fallback = True

        # Group reference ACC (sales-volume weighted average, fallback unweighted mean)
        ref_acc_accum: Dict[tuple, Dict[str, Decimal]] = {}
        for rr in ref_rows_all:
            k = (rr["ipc"], rr["plant_id"])
            acc_u = D(rr["acc_per_base_unit"])
            vol = D(rr["sales_volume"] or "0")
            b = ref_acc_accum.setdefault(k, {"w_sum": ZERO, "v_sum": ZERO, "u_sum": ZERO, "cnt": ZERO})
            b["w_sum"] += acc_u * vol
            b["v_sum"] += vol
            b["u_sum"] += acc_u
            b["cnt"] += ONE
        ref_acc_map: Dict[tuple, Decimal] = {}
        for k, b in ref_acc_accum.items():
            if b["v_sum"] > ZERO:
                ref_acc_map[k] = b["w_sum"] / b["v_sum"]
            elif b["cnt"] > ZERO:
                ref_acc_map[k] = b["u_sum"] / b["cnt"]

        # 2. Prior-month RM price variance & markup reconstruction (for Documented Phase 2 R11)
        prior_po_rows = conn.execute(
            """
            SELECT c.plant_id, c.component_ipc, c.input_batch_id, c.actual_qty, c.input_uom,
                   c.standard_unit_cost, c.actual_unit_cost,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg,
                   COALESCE(t.markup_version_id, 'NONE') AS markup_version_id,
                   m.previous_markup, m.current_markup
            FROM D03_process_order_component c
            LEFT JOIN (
                SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg,
                       MAX(NULLIF(markup_version_id, 'NONE')) AS markup_version_id
                FROM X_batch_tp_cost_slice GROUP BY batch_id
            ) t ON t.batch_id = c.input_batch_id
            LEFT JOIN D12_tp_markup_version m ON m.markup_version_id = t.markup_version_id
            WHERE substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ?
            """,
            (prior_period,),
        ).fetchall()

        prior_rm_unit_delta: Dict[tuple, Dict[str, Any]] = {}
        for pr in prior_po_rows:
            if D(pr["tp_uplift_per_kg"]) == ZERO and pr["markup_version_id"] == "NONE":
                continue
            pk = (pr["component_ipc"], pr["plant_id"])
            q_p = D(pr["actual_qty"])
            act_c = D(pr["actual_unit_cost"])
            std_c = D(pr["standard_unit_cost"])
            raw_unit_delta = act_c - std_c
            # Apply R12 old-price formula where markup metadata exists and current > previous
            if pr["previous_markup"] not in (None, "") and pr["current_markup"] not in (None, ""):
                pm, cm = D(pr["previous_markup"]), D(pr["current_markup"])
                if cm > pm:
                    old_p = _reconstruct_old_price(act_c, pm, cm)
                    tp_unit_delta = min(max(ZERO, raw_unit_delta), max(ZERO, act_c - old_p)) if raw_unit_delta > ZERO else raw_unit_delta
                else:
                    tp_unit_delta = D(pr["tp_uplift_per_kg"]) if D(pr["tp_uplift_per_kg"]) != ZERO else raw_unit_delta
            else:
                tp_unit_delta = D(pr["tp_uplift_per_kg"]) if D(pr["tp_uplift_per_kg"]) != ZERO else raw_unit_delta
            acc_p = prior_rm_unit_delta.setdefault(pk, {"tp_num": ZERO, "raw_num": ZERO, "den": ZERO})
            acc_p["tp_num"] += tp_unit_delta * q_p
            acc_p["raw_num"] += raw_unit_delta * q_p
            acc_p["den"] += q_p

        prior_rm_rate_by_key: Dict[tuple, Dict[str, Decimal]] = {
            k: {
                "tp_unit_delta": v["tp_num"] / v["den"],
                "raw_unit_delta": v["raw_num"] / v["den"],
            }
            for k, v in prior_rm_unit_delta.items()
            if v["den"] > ZERO
        }

        # 3. Current-period consumption (D03) for Phase 2 + Embedded Production TP + BOM R13 RM->FG mapping
        po_rows = conn.execute(
            """
            SELECT c.order_id, c.plant_id, c.output_ipc, c.component_ipc, c.input_batch_id,
                   c.actual_qty, c.input_uom, c.standard_unit_cost, c.actual_unit_cost,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg,
                   COALESCE(t.markup_version_id, 'NONE') AS markup_version_id,
                   p.seller_partner
            FROM D03_process_order_component c
            LEFT JOIN (
                SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg,
                       MAX(NULLIF(markup_version_id, 'NONE')) AS markup_version_id
                FROM X_batch_tp_cost_slice GROUP BY batch_id
            ) t ON t.batch_id = c.input_batch_id
            LEFT JOIN D04_purchase_price_history p ON p.batch_id = c.input_batch_id AND p.ipc = c.component_ipc AND p.buyer_plant = c.plant_id
            WHERE substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ?
            """,
            (period,),
        ).fetchall()

        # 4. External Sold Finished-Goods Recognized TP COGS (D20 + X_batch_tp_cost_slice)
        sold_fg_rows = conn.execute(
            """
            SELECT b.billing_id, b.entity_id, b.plant_id, b.fg_ipc, b.batch_id, b.qty,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg
            FROM D20_sales_billing_line b
            LEFT JOIN (
                SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg
                FROM X_batch_tp_cost_slice GROUP BY batch_id
            ) t ON t.batch_id = b.batch_id
            WHERE b.period = ? AND LOWER(COALESCE(b.is_intercompany, 'false')) IN ('false', '0', '')
            """,
            (period,),
        ).fetchall()
        recognized_sold_cogs_total = ZERO
        recognized_by_key: Dict[tuple, Decimal] = {}
        for sr in sold_fg_rows:
            pl = sr["plant_id"]
            if filter_plants is not None and pl not in filter_plants:
                continue
            ent = sr["entity_id"] or plant_to_entity.get(pl, pl)
            rec_amt = D(sr["qty"]) * D(sr["tp_uplift_per_kg"])
            recognized_sold_cogs_total += rec_amt
            recognized_by_key[(sr["fg_ipc"], pl, ent)] = recognized_by_key.get((sr["fg_ipc"], pl, ent), ZERO) + rec_amt

        # 5. Closing SOH / GIT cross-reference (unrealized exposure, non-additive)
        soh_res_rows = conn.execute(
            """
            SELECT s.plant_id, s.owner_entity, s.qty, COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg
            FROM D08_stock_on_hand s
            LEFT JOIN (
                SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg
                FROM X_batch_tp_cost_slice GROUP BY batch_id
            ) t ON t.batch_id = s.batch_id
            WHERE s.period = ?
            """,
            (period,),
        ).fetchall()
        unrealized_inventory_total = ZERO
        for ir in soh_res_rows:
            if filter_plants is not None and ir["plant_id"] not in filter_plants:
                continue
            unrealized_inventory_total += D(ir["qty"]) * D(ir["tp_uplift_per_kg"])

        # 6. E07 phase decisions (RM scope) + BOM output->RM linkage + E04 oracle ledger
        e07_all = [dict(r) for r in conn.execute("SELECT * FROM E07_phase_decision WHERE month = ?", (period,)).fetchall()]
        e07_map = {(r["scope_ipc"], r["entity_id"]): r for r in e07_all}

        # Map output_ipc -> component RMs transitively via D03 & D06 so multi-level FG->SEMI->RM E07 decisions propagate
        direct_children: Dict[str, set] = {}
        for r in po_rows:
            direct_children.setdefault(r["output_ipc"], set()).add(r["component_ipc"])
        for br in conn.execute("SELECT parent_ipc, child_ipc FROM D06_bom_edge").fetchall():
            direct_children.setdefault(br["parent_ipc"], set()).add(br["child_ipc"])

        def _all_desc_rms(root_ipc: str) -> set:
            seen, stack = set(), [root_ipc]
            while stack:
                cur = stack.pop()
                for ch in direct_children.get(cur, ()):
                    if ch not in seen:
                        seen.add(ch)
                        stack.append(ch)
            return seen

        output_to_rms: Dict[str, set] = {k: _all_desc_rms(k) for k in direct_children}

        reference_rows = conn.execute(
            "SELECT entity_id, amount_group FROM E04_normalization_ledger WHERE period = ? AND UPPER(component) LIKE '%COGS%'",
            (period,),
        ).fetchall()
        amounts = [
            D(r["amount_group"])
            for r in reference_rows
            if r["amount_group"] not in (None, "")
            and (scope is None or (scope.complete_entities and r["entity_id"] in scope.entities))
        ]
        # Net E04 sums seller negatives + buyer positives (=0.00 globally), while buyer-positive E04 ties to external sold COGS ($73,295.35)
        e04_cogs_net_total = sum(amounts, ZERO)
        e04_cogs_buyer_total = sum((a for a in amounts if a > ZERO), ZERO)

        exclusions = []
        missing_reference_exceptions: List[Dict[str, Any]] = []
        phase1_total = ZERO
        phase2_total = ZERO
        phase2_prior_rm_delta_component = ZERO
        phase2_semi_fallback_component = ZERO
        production_embedded_total = ZERO
        r12_recovered_old_price_qty = ZERO
        r12_excluded_old_price_amount = ZERO
        normalized_lines: List[Dict[str, Any]] = []
        by_mat_plant: Dict[tuple, Dict[str, Any]] = {}

        # Evaluate Phase 2 documented (R11) & production-embedded TP separately
        for r in po_rows:
            pl = r["plant_id"]
            if filter_plants is not None and pl not in filter_plants:
                continue
            ent = plant_to_entity.get(pl, pl)
            qty = D(r["actual_qty"])
            tp_uplift = D(r["tp_uplift_per_kg"])
            price_diff = D(r["actual_unit_cost"]) - D(r["standard_unit_cost"])
            is_ext_vendor = bool(r["seller_partner"]) and r["seller_partner"] not in ic_partner_ids and "EXT" in str(r["seller_partner"]).upper()

            # R12: Exclude old-price batches (NONE / 0 uplift) and strictly external non-IC supplier lots
            if (tp_uplift == ZERO and r["markup_version_id"] == "NONE") or is_ext_vendor:
                excl_amt = max(ZERO, price_diff * qty)
                exclusions.append({
                    "order_id": r["order_id"], "batch": r["input_batch_id"],
                    "material": r["component_ipc"], "plant": pl, "quantity": d_str(qty, 4),
                    "unit": r["input_uom"], "excluded": d_str(excl_amt, 2),
                    "reason": "EXTERNAL_SUPPLIER" if is_ext_vendor else "R12_PRE_REVISION_STOCK",
                })
                r12_recovered_old_price_qty += qty
                r12_excluded_old_price_amount += excl_amt
                p2_doc_adj = ZERO
                prod_emb_adj = ZERO
                p2_basis = "R12_EXCLUDED"
            else:
                prod_emb_adj = tp_uplift * qty
                prior_rates = prior_rm_rate_by_key.get((r["component_ipc"], pl))
                if prior_rates is not None:
                    p2_doc_adj = prior_rates["tp_unit_delta"] * qty
                    phase2_prior_rm_delta_component += p2_doc_adj
                    p2_basis = "R11_PRIOR_MONTH_RM_DELTA"
                else:
                    # Fallback when prior-month PO/order data absent for SEMI or new batch: cumulative batch TP slice explicitly separated
                    p2_doc_adj = prod_emb_adj
                    phase2_semi_fallback_component += p2_doc_adj
                    p2_basis = "SEMI_OR_BATCH_CUMULATIVE_SLICE"

            phase2_total += p2_doc_adj
            production_embedded_total += prod_emb_adj

            key = (r["output_ipc"], pl, ent)
            entry = by_mat_plant.setdefault(
                key,
                {
                    "ipc": r["output_ipc"],
                    "plant_id": pl,
                    "entity_id": ent,
                    "qty_consumed": ZERO,
                    "phase2_amount": ZERO,
                    "phase2_prior_rm_delta": ZERO,
                    "phase2_semi_fallback": ZERO,
                    "production_embedded_amount": ZERO,
                    "recognized_sold_amount": recognized_by_key.get((r["output_ipc"], pl, ent), ZERO),
                    "phase1_amount": ZERO,
                    "uom": r["input_uom"] or "KG",
                    "refs": [],
                    "p2_bases": set(),
                },
            )
            entry["qty_consumed"] += qty
            entry["phase2_amount"] += p2_doc_adj
            if p2_basis == "R11_PRIOR_MONTH_RM_DELTA":
                entry["phase2_prior_rm_delta"] += p2_doc_adj
            elif p2_basis == "SEMI_OR_BATCH_CUMULATIVE_SLICE":
                entry["phase2_semi_fallback"] += p2_doc_adj
            entry["p2_bases"].add(p2_basis)
            entry["production_embedded_amount"] += prod_emb_adj
            entry["consumption_available"] = entry.get("consumption_available", True) and r["actual_qty"] not in (None, "")
            if r["order_id"] and r["order_id"] not in entry["refs"] and len(entry["refs"]) < 5:
                entry["refs"].append(r["order_id"])

        # Evaluate Phase 1 ACC (D07 current vs configurable reference window)
        for a in acc_curr_rows:
            pl = a["plant_id"]
            if filter_plants is not None and pl not in filter_plants:
                continue
            ent = plant_to_entity.get(pl, pl)
            ref_val = ref_acc_map.get((a["ipc"], pl))
            has_ref = ref_val is not None and a["acc_per_base_unit"] not in (None, "") and a["sales_volume"] not in (None, "")
            key = (a["ipc"], pl, ent)
            entry = by_mat_plant.setdefault(
                key,
                {
                    "ipc": a["ipc"],
                    "plant_id": pl,
                    "entity_id": ent,
                    "qty_consumed": D(a["sales_volume"] or "0"),
                    "phase2_amount": ZERO,
                    "production_embedded_amount": ZERO,
                    "recognized_sold_amount": recognized_by_key.get((a["ipc"], pl, ent), ZERO),
                    "phase1_amount": ZERO,
                    "uom": a["base_uom"] or "KG",
                    "refs": [f"D07:{a['ipc']}@{pl}"],
                },
            )
            if has_ref:
                res = compute_phase1_acc(
                    acc_post=a["acc_per_base_unit"],
                    acc_pre=ref_val,
                    sales_volume=a["sales_volume"],
                    acc_uom=a["base_uom"] or "KG",
                    sales_uom=a["base_uom"] or "KG",
                )
                p1_amt = D(res["adjustment_amount"])
                phase1_total += p1_amt
                entry["phase1_amount"] += p1_amt
                entry["estimate_inputs"] = {
                    "average_cost": a["acc_per_base_unit"],
                    "sales_volume": a["sales_volume"],
                    "baseline": d_str(ref_val, 4),
                    "reference_period": ref_source_label,
                    "reference_is_fallback": ref_is_fallback,
                    "unit": a["base_uom"],
                }
                entry["estimate_available"] = True
            else:
                # Never fabricate 0 financial impact for missing reference period ACC
                entry["estimate_inputs"] = {
                    "average_cost": a["acc_per_base_unit"],
                    "sales_volume": a["sales_volume"],
                    "baseline": None,
                    "reference_period": ref_source_label,
                    "reference_is_fallback": ref_is_fallback,
                    "unit": a["base_uom"],
                }
                entry["estimate_available"] = False
                missing_reference_exceptions.append({
                    "ipc": a["ipc"],
                    "plant_id": pl,
                    "period": period,
                    "reason": f"Missing approved D07 reference ACC for {a['ipc']} at {pl} in window {ref_source_label}",
                })

        # Live data-driven R13 metrics (purchase stabilization, SOH turnover days from D08/D22, sales lag from D03->D20)
        d04_curr_rows = conn.execute(
            """
            SELECT p.ipc, p.buyer_plant AS plant_id, p.qty,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift
            FROM D04_purchase_price_history p
            LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
              ON t.batch_id = p.batch_id
            WHERE substr(p.receipt_date, 1, 7) = ?
            """,
            (period,),
        ).fetchall()
        purch_stats: Dict[tuple, Dict[str, Decimal]] = {}
        for pr in d04_curr_rows:
            k = (pr["ipc"], pr["plant_id"])
            st = purch_stats.setdefault(k, {"tot": ZERO, "old": ZERO})
            pq = D(pr["qty"])
            st["tot"] += pq
            if D(pr["tp_uplift"]) == ZERO:
                st["old"] += pq

        soh_qty_by_ip: Dict[tuple, Decimal] = {}
        for sr_q in conn.execute(
            "SELECT ipc, plant_id, SUM(qty) AS q FROM D08_stock_on_hand WHERE period = ? GROUP BY ipc, plant_id",
            (period,),
        ).fetchall():
            soh_qty_by_ip[(sr_q["ipc"], sr_q["plant_id"])] = D(sr_q["q"])

        p_prev2 = _prior_month(_prior_month(period))
        outflow_90d_by_ip: Dict[tuple, Decimal] = {}
        for mr in conn.execute(
            """
            SELECT ipc, plant_id, SUM(-signed_qty) AS out_q
            FROM D22_inventory_movement
            WHERE period >= ? AND period <= ? AND signed_qty < 0
            GROUP BY ipc, plant_id
            """,
            (p_prev2, period),
        ).fetchall():
            outflow_90d_by_ip[(mr["ipc"], mr["plant_id"])] = D(mr["out_q"])

        # D05 standard unit cost & latest RM TP uplift map for R14 dollar-rolled BOM shadow
        d05_unit_cost: Dict[tuple, Decimal] = {}
        for cr in conn.execute(
            "SELECT component_ipc, plant_id, AVG(unit_cost) AS uc FROM D05_cost_estimate_component GROUP BY component_ipc, plant_id"
        ).fetchall():
            d05_unit_cost[(cr["component_ipc"], cr["plant_id"])] = D(cr["uc"])
        d05_global_cost: Dict[str, Decimal] = {}
        for cr in conn.execute(
            "SELECT component_ipc, AVG(unit_cost) AS uc FROM D05_cost_estimate_component GROUP BY component_ipc"
        ).fetchall():
            d05_global_cost[cr["component_ipc"]] = D(cr["uc"])
        rm_tp_rate: Dict[str, Decimal] = {}
        for rr in conn.execute(
            """
            SELECT p.ipc, AVG(COALESCE(t.tp_uplift_per_kg, 0)) AS avg_tp
            FROM D04_purchase_price_history p
            JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
              ON t.batch_id = p.batch_id
            WHERE substr(p.receipt_date, 1, 7) = ? AND COALESCE(t.tp_uplift_per_kg, 0) > 0
            GROUP BY p.ipc
            """,
            (period,),
        ).fetchall():
            rm_tp_rate[rr["ipc"]] = D(rr["avg_tp"])

        # Dollar-rolled BOM Shadow check for top FGs (R14) using D05 unit costs + D04/X_batch TP rates
        bom_shadow_samples: List[Dict[str, Any]] = []
        if enable_bom_shadow and scope is None:
            fg_rows = conn.execute(
                "SELECT DISTINCT parent_ipc, plant_id FROM D06_bom_edge WHERE parent_ipc LIKE '%FG%' LIMIT 5"
            ).fetchall()
            as_of = f"{period}-28" if len(period) == 7 else "2025-12-28"
            for fg in fg_rows:
                try:
                    exp = explode_bom(
                        parent_ipc=fg["parent_ipc"],
                        plant_id=fg["plant_id"],
                        target_qty="100",
                        as_of_date=as_of,
                        db_path=db_path,
                    )
                    base_cost_100 = ZERO
                    rolled_tp_100 = ZERO
                    for leaf_ipc, req_qty_s in exp["leaf_rm_requirements"].items():
                        rq = D(req_qty_s)
                        uc = d05_unit_cost.get((leaf_ipc, fg["plant_id"]), d05_global_cost.get(leaf_ipc, ZERO))
                        base_cost_100 += rq * uc
                        rolled_tp_100 += rq * rm_tp_rate.get(leaf_ipc, ZERO)
                    uplift_pct = (rolled_tp_100 / base_cost_100 * Decimal("100")) if base_cost_100 > ZERO else ZERO
                    bom_shadow_samples.append(
                        {
                            "fg_ipc": fg["parent_ipc"],
                            "plant_id": fg["plant_id"],
                            "target_qty": "100.0000",
                            "resolved_bom_revision": exp.get("resolved_bom_revision"),
                            "resolved_alternative": exp.get("resolved_alternative"),
                            "leaf_rm_requirements": exp["leaf_rm_requirements"],
                            "baseline_bom_cost_100kg": d_str(base_cost_100, 2),
                            "rolled_tp_uplift_100kg": d_str(rolled_tp_100, 2),
                            "shadow_tp_cost_100kg": d_str(base_cost_100 + rolled_tp_100, 2),
                            "shadow_uplift_pct": d_str(uplift_pct, 2),
                            "r14_override_status": "SHADOW_VALIDATION_ACTIVE",
                        }
                    )
                except Exception:
                    pass

        selected_total = ZERO
        phase_transition_eval: List[Dict[str, Any]] = []
        for (_, pl, ent), item in sorted(by_mat_plant.items()):
            # Match direct E07 decision or component RM E07 decision via BOM/PO linkage
            decision = e07_map.get((item["ipc"], ent), {})
            linked_rms = output_to_rms.get(item["ipc"], set())
            if not decision:
                matching_rm_decs = [e07_map[(rm, ent)] for rm in linked_rms if (rm, ent) in e07_map]
                if matching_rm_decs:
                    # Pick most conservative (highest old_stock_share) RM constraint feeding this output
                    decision = max(matching_rm_decs, key=lambda x: float(x.get("old_stock_share") or 0))

            # Compute live data-driven R13 metrics from D04/D08/D22
            scope_rm = decision.get("scope_ipc") or (sorted(linked_rms)[0] if linked_rms else item["ipc"])
            p_st = purch_stats.get((scope_rm, pl))
            live_old_share = (p_st["old"] / p_st["tot"]) if (p_st and p_st["tot"] > ZERO) else None
            soh_q = soh_qty_by_ip.get((item["ipc"], pl), ZERO)
            out_90 = outflow_90d_by_ip.get((item["ipc"], pl), ZERO)
            live_turnover_days = (soh_q / (out_90 / Decimal("90"))) if out_90 > ZERO else None

            default_share = decision.get("old_stock_share") in (None, "")
            old_share = D(decision["old_stock_share"]) if not default_share else (live_old_share if live_old_share is not None else Decimal("0.10"))
            t_days = (
                D(decision["turnover_days"])
                if decision.get("turnover_days") not in (None, "")
                else (live_turnover_days if live_turnover_days is not None else Decimal("30.0"))
            )
            adv = evaluate_phase_transition(old_stock_share=old_share, turnover_days=t_days, threshold_old_share=thresh)
            if decision or live_turnover_days is not None or live_old_share is not None:
                phase_transition_eval.append({
                    "ipc": item["ipc"],
                    "scope_rm_ipc": decision.get("scope_ipc") or scope_rm,
                    "entity_id": ent,
                    "plant_id": pl,
                    "old_stock_share": adv["old_stock_share"],
                    "live_old_stock_share": d_str(live_old_share, 4) if live_old_share is not None else None,
                    "turnover_days": adv["turnover_days"],
                    "live_turnover_days": d_str(live_turnover_days, 2) if live_turnover_days is not None else None,
                    "purchase_stabilized": (live_old_share <= thresh) if live_old_share is not None else None,
                    "recommended_phase": adv["recommended_phase"],
                    "e07_recommended": decision.get("recommended_phase"),
                    "approved_phase": decision.get("approved_phase") or "PENDING",
                    "confidence": decision.get("confidence"),
                    "reason": adv["reason"],
                })

            chosen_phase = phase_override if phase_override in ("PHASE_1", "PHASE_2") else adv["recommended_phase"]
            amt = item["phase2_amount"] if chosen_phase == "PHASE_2" else item["phase1_amount"]
            selected_total += amt
            normalized_lines.append(
                {
                    "ipc": item["ipc"],
                    "plant_id": pl,
                    "entity_id": ent,
                    "phase_applied": chosen_phase,
                    "transition": {
                        "share": adv["old_stock_share"],
                        "threshold": adv["threshold"],
                        "turnover_days": adv["turnover_days"],
                        "default_share": default_share,
                        "scope_rm_ipc": decision.get("scope_ipc"),
                    },
                    "estimate_available": item.get("estimate_available", False),
                    "estimate_inputs": item.get("estimate_inputs"),
                    "consumption_available": item.get("consumption_available", False),
                    "consumption_orders": item["refs"] if "consumption_available" in item else [],
                    "recommended_phase": adv["recommended_phase"],
                    "oracle_e07_phase": decision.get("approved_phase") or "N/A",
                    "quantity": d_str(item["qty_consumed"], 4),
                    "uom": item["uom"],
                    "phase1_acc_amount": d_str(item["phase1_amount"], 2) if item.get("estimate_available") else None,
                    "phase2_consumption_amount": d_str(item["phase2_amount"], 2),
                    "phase2_prior_rm_delta": d_str(item.get("phase2_prior_rm_delta", ZERO), 2),
                    "phase2_semi_fallback": d_str(item.get("phase2_semi_fallback", ZERO), 2),
                    "phase2_attribution_basis": "+".join(sorted(item.get("p2_bases") or ["PHASE_1_ONLY"])),
                    "production_embedded_amount": d_str(item["production_embedded_amount"], 2),
                    "recognized_sold_amount": d_str(item["recognized_sold_amount"], 2),
                    "selected_amount": d_str(amt, 2),
                    "currency": "USD",
                    "source_references": item["refs"],
                }
            )

        active_run = run_id or f"RUN-COGS-{period}"
        if persist:
            conn.execute("DELETE FROM finance_cogs_results WHERE run_id = ?", (active_run,))
            for ln in normalized_lines[:300]:
                conn.execute(
                    """
                    INSERT INTO finance_cogs_results (
                        id, run_id, period, entity_id, plant_id, material_id, phase_applied,
                        amount, currency, quantity, uom, source_references_json, calculation_method
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'USD', ?, ?, ?, ?)
                    """,
                    (
                        f"COGS-{uuid.uuid4().hex[:10].upper()}",
                        active_run,
                        period,
                        ln["entity_id"],
                        ln["plant_id"],
                        ln["ipc"],
                        ln["phase_applied"],
                        ln["selected_amount"],
                        ln["quantity"],
                        ln["uom"],
                        json.dumps(ln["source_references"]),
                        f"{ln['phase_applied']}|R11_PRIOR_RM|R12_OLD_PRICE_RECOVERY|R14_BOM_SHADOW",
                    ),
                )
            conn.commit()

        return {
            "run_id": active_run,
            "period": period,
            "phase_mode": phase_override or "AUTO",
            "phase1_reference_window": ref_source_label,
            "phase1_reference_is_fallback": ref_is_fallback,
            "input_coverage": {
                "rows": len(normalized_lines),
                "average_cost_rows": sum(r["estimate_inputs"] is not None for r in normalized_lines),
                "estimate_rows": sum(bool(r["estimate_available"]) for r in normalized_lines),
                "consumption_rows": sum(bool(r["consumption_available"]) for r in normalized_lines),
                "selected_missing": sum(
                    not (r["estimate_available"] if r["phase_applied"] == "PHASE_1" else r["consumption_available"])
                    for r in normalized_lines
                ),
                "reference_rows": len(amounts),
            },
            "currency": "USD",
            "phase1_acc_total": d_str(phase1_total, 2),
            "phase2_consumption_total": d_str(phase2_total, 2),
            "selected_cogs_normalization": d_str(selected_total, 2),
            "lifecycle_breakdown": {
                "documented_phase2_cogs_r11": d_str(phase2_total, 2),
                "phase2_prior_rm_delta_component": d_str(phase2_prior_rm_delta_component, 2),
                "phase2_semi_fallback_component": d_str(phase2_semi_fallback_component, 2),
                "phase2_decomposition_exact_match": (
                    q_precision(phase2_prior_rm_delta_component + phase2_semi_fallback_component) == q_precision(phase2_total)
                ),
                "production_embedded_tp_d03": d_str(production_embedded_total, 2),
                "recognized_sold_cogs_tp_d20": d_str(recognized_sold_cogs_total, 2),
                "unrealized_inventory_tp_d08": d_str(unrealized_inventory_total, 2),
                "phase2_vs_recognized_diff": d_str(phase2_total - recognized_sold_cogs_total, 2),
                "recognized_vs_e04_buyer_diff": d_str(recognized_sold_cogs_total - e04_cogs_buyer_total, 2),
                "non_additive_reconciliation_note": (
                    "Phase 2 (prior-month RM price delta + SEMI cumulative batch fallback) measures monthly consumption impact; "
                    "D03 embedded TP reflects all batch slices consumed in production; D20 recognized COGS matches buyer-positive E04; "
                    "D08 SOH reserve remains unrealized on balance sheet."
                ),
            },
            "r12_old_price_qty_recovered": d_str(r12_recovered_old_price_qty, 4),
            "r12_old_price_excluded_amount": d_str(r12_excluded_old_price_amount, 2),
            "reference_available": bool(amounts),
            "oracle_e04_cogs_reference": d_str(e04_cogs_net_total, 2) if amounts else None,
            "oracle_e04_buyer_cogs_reference": d_str(e04_cogs_buyer_total, 2) if amounts else None,
            "oracle_reconciliation_diff": d_str(selected_total - e04_cogs_net_total, 2) if amounts else None,
            "recognized_vs_e04_buyer_diff": d_str(recognized_sold_cogs_total - e04_cogs_buyer_total, 2) if amounts else None,
            "phase_transition_eval": phase_transition_eval,
            "missing_reference_exceptions": missing_reference_exceptions,
            "excluded_stock": exclusions,
            "bom_shadow_samples": bom_shadow_samples,
            "lines": normalized_lines,
        }
    finally:
        conn.close()
