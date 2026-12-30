"""Lot-Level Product & Order Profitability, Multi-Level Cost Genealogy, Local vs Group Recognition & What-If Scenario Engine.

Implements:
- Part E (Order Profitability Intelligence, Accounting vs Analytical Comparison, TP vs Non-TP Decomposition)
- Part F (Production Order Cost Attribution, Yield/Scrap & Conversion, Recursive Anti-Double-Counting Multi-Level Cost Genealogy)
- Part G (Intercompany vs External Profitability, Group Elimination & Downstream Destination Trace)
- Part I (Forecast Destinations & Profitability + Constrained Non-Mutating Lot What-If Simulator)
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.core.decimal_utils import D, ONE, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.scope import FinanceScope
from app.domains.finance.variance_attribution_engine import decompose_variance_line
from app.domains.inventory.inventory_lot_service import (
    allocate_order_lots,
    ensure_lot_allocation_table,
    get_inventory_lots_catalog,
)
from app.domains.inventory.inventory_workspace_service import _country_scope_entities_plants
from app.domains.normalization.phase_transition_service import _add_months


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_order_cost_genealogy(
    *,
    conn,
    seed_batch_ids: List[str],
    output_ipc: str,
    plant_id: str,
    period: str,
    fx_rate: Decimal,
    currency: str,
    max_depth: int = 4,
) -> Dict[str, Any]:
    """Traverse X_batch_lineage + D03_process_order_component recursively without double-counting parent/child costs.

    Distinguishes ACTUAL batch genealogy from PLANNED BOM estimates (`D06_bom_edge`).
    """
    visited: set[str] = set()
    actual_nodes: List[Dict[str, Any]] = []
    root_rm_contributions: Dict[Tuple[str, str], Dict[str, Any]] = {}

    d04_map = {
        r["batch_id"]: dict(r)
        for r in conn.execute(
            "SELECT batch_id, seller_partner, po_id, order_date, receipt_date, unit_price, price_unit, currency, markup_version_id, underlying_cost_per_kg FROM D04_purchase_price_history WHERE batch_id IS NOT NULL AND batch_id != ''"
        ).fetchall()
    }
    bm_map = {
        r["batch_id"]: dict(r)
        for r in conn.execute("SELECT batch_id, ipc, plant_id, unit_cost, group_unit_cost, production_order_id FROM X_batch_master").fetchall()
    }
    tp_map = {
        r["batch_id"]: D(r["tp"])
        for r in conn.execute("SELECT batch_id, SUM(tp_uplift_per_kg) AS tp FROM X_batch_tp_cost_slice GROUP BY batch_id").fetchall()
    }
    mat_names = {
        r["ipc"]: (r["material_description"], r["material_type"])
        for r in conn.execute("SELECT DISTINCT ipc, material_description, material_type FROM D15_material_plant_master").fetchall()
    }
    d12_map = {r["markup_version_id"]: dict(r) for r in conn.execute("SELECT markup_version_id, previous_markup, current_markup FROM D12_tp_markup_version").fetchall()}

    def _walk(batch_id: str, depth: int, share_factor: Decimal, parent_batch: Optional[str]) -> None:
        if not batch_id or batch_id in visited or depth > max_depth:
            return
        visited.add(batch_id)

        bm = bm_map.get(batch_id, {})
        ipc = bm.get("ipc") or "UNKNOWN"
        m_name, m_type = mat_names.get(ipc, (ipc, "RM"))
        d04 = d04_map.get(batch_id)
        tp_u = tp_map.get(batch_id, ZERO)
        unit_c = D(bm.get("unit_cost") or (D(d04["unit_price"]) / D(d04["price_unit"] or 1) if d04 else "0"))
        mv_id = d04["markup_version_id"] if d04 else None
        mv = d12_map.get(mv_id) if mv_id else None

        # Check actual D03 manufacturing inputs feeding this batch
        d03_inputs = conn.execute(
            """
            SELECT component_ipc, input_batch_id, actual_qty, actual_output_qty, actual_unit_cost, conversion_cost_order, order_id
            FROM D03_process_order_component
            WHERE output_batch_id = ?
            """,
            (batch_id,),
        ).fetchall()

        # Check X_batch_lineage parent batches (covers INTERCOMPANY / MANUFACTURING links)
        lin_parents = conn.execute(
            "SELECT parent_batch_id, input_qty_kg, relationship FROM X_batch_lineage WHERE child_batch_id = ?",
            (batch_id,),
        ).fetchall()

        has_children = bool(d03_inputs or lin_parents)
        node_entry = {
            "batch_id": batch_id,
            "parent_batch_id": parent_batch,
            "ipc": ipc,
            "material_name": m_name,
            "material_type": m_type,
            "plant_id": bm.get("plant_id"),
            "depth": depth,
            "contribution_factor": float(round(share_factor, 4)),
            "unit_cost": d_str(unit_c * fx_rate, 4),
            "tp_uplift_per_kg": d_str(tp_u * fx_rate, 4),
            "supplier": d04["seller_partner"] if d04 else None,
            "po_id": d04["po_id"] if d04 else None,
            "purchase_date": d04["order_date"] if d04 else None,
            "markup_version_id": mv_id,
            "current_markup_pct": round(float(mv["current_markup"]) * 100, 1) if mv else None,
            "evidence_type": "ACTUAL_GENEALOGY",
            "leaf_origin": not has_children,
        }
        actual_nodes.append(node_entry)

        if not has_children:
            rk = (ipc, d04["seller_partner"] if d04 else str(bm.get("plant_id") or ""))
            agg = root_rm_contributions.setdefault(rk, {
                "ipc": ipc,
                "material_name": m_name,
                "supplier": d04["seller_partner"] if d04 else bm.get("plant_id"),
                "origin_plant": bm.get("plant_id"),
                "batch_ids": [],
                "effective_share_factor": ZERO,
                "unit_cost": d_str(unit_c * fx_rate, 4),
                "tp_uplift_per_kg": d_str(tp_u * fx_rate, 4),
            })
            agg["batch_ids"].append(batch_id)
            agg["effective_share_factor"] += share_factor
            return

        if d03_inputs:
            tot_in = sum((D(ir["actual_qty"]) for ir in d03_inputs), ZERO)
            for ir in d03_inputs:
                sub_f = (D(ir["actual_qty"]) / tot_in * share_factor) if tot_in > ZERO else share_factor
                _walk(ir["input_batch_id"], depth + 1, sub_f, batch_id)
        else:
            tot_in = sum((D(lr["input_qty_kg"]) for lr in lin_parents), ZERO)
            for lr in lin_parents:
                sub_f = (D(lr["input_qty_kg"]) / tot_in * share_factor) if tot_in > ZERO else share_factor
                _walk(lr["parent_batch_id"], depth + 1, sub_f, batch_id)

    for sb in seed_batch_ids:
        _walk(sb, 0, ONE, None)

    # Separately load Planned BOM Estimate (`D06_bom_edge`) so missing batch links never masquerade as actual genealogy
    planned_bom = [
        {
            "parent_ipc": r["parent_ipc"],
            "child_ipc": r["child_ipc"],
            "plant_id": r["plant_id"],
            "child_qty_per_unit": r["child_qty"],
            "yield_fraction": r["yield_fraction"],
            "scrap_fraction": r["scrap_fraction"],
            "evidence_type": "PLANNED_BOM_ESTIMATE",
        }
        for r in conn.execute(
            "SELECT DISTINCT parent_ipc, child_ipc, plant_id, child_qty, yield_fraction, scrap_fraction FROM D06_bom_edge WHERE parent_ipc = ?",
            (output_ipc,),
        ).fetchall()
    ]

    return {
        "output_ipc": output_ipc,
        "plant_id": plant_id,
        "currency": currency.upper(),
        "conservation_note": "Leaf raw-material & intermediate contributions preserve original sourcing costs without double-counting nested intermediates.",
        "actual_node_count": len(actual_nodes),
        "actual_nodes": actual_nodes,
        "leaf_root_contributors": [
            {**v, "effective_share_factor": float(round(v["effective_share_factor"], 4))}
            for v in root_rm_contributions.values()
        ],
        "planned_bom_estimates": planned_bom,
    }


def get_order_lot_allocation_and_profitability(
    *,
    order_id: str,
    period: str = "2025-12",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Unified investigation for Production Orders (`D03`), External Sales (`D20`), Intercompany Sales (`D13`), and Planned Orders."""
    conn = get_db_connection(db_path)
    try:
        ensure_lot_allocation_table(conn)
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE

        # 1. Check Production Order (`D03_process_order_component`)
        d03_rows = conn.execute(
            """
            SELECT d.*, m.material_description AS out_name, cm.material_description AS comp_name,
                   o.entity_id, o.country
            FROM D03_process_order_component d
            LEFT JOIN (SELECT DISTINCT ipc, material_description FROM D15_material_plant_master) m ON m.ipc = d.output_ipc
            LEFT JOIN (SELECT DISTINCT ipc, material_description FROM D15_material_plant_master) cm ON cm.ipc = d.component_ipc
            LEFT JOIN (SELECT DISTINCT plant_id, entity_id, country FROM D16_organization_master) o ON o.plant_id = d.plant_id
            WHERE d.order_id = ?
            ORDER BY d.component_line ASC
            """,
            (order_id,),
        ).fetchall()

        if d03_rows:
            first = d03_rows[0]
            if scope is not None and first["plant_id"] not in scope.plants:
                raise PermissionError(f"Order {order_id} plant {first['plant_id']} is outside authorized scope.")
            out_ipc = first["output_ipc"]
            plant_id = first["plant_id"]
            plan_out = D(first["planned_output_qty"])
            act_out = D(first["actual_output_qty"])
            conv_cost = D(first["conversion_cost_order"] or "0") * fx_rate
            out_batch = first["output_batch_id"]

            d04_by_batch = {
                r["batch_id"]: dict(r)
                for r in conn.execute(
                    "SELECT batch_id, seller_partner, po_id, order_date, receipt_date, underlying_cost_per_kg, markup_version_id FROM D04_purchase_price_history WHERE batch_id IS NOT NULL"
                ).fetchall()
            }
            tp_map = {r["batch_id"]: D(r["tp"]) for r in conn.execute("SELECT batch_id, SUM(tp_uplift_per_kg) AS tp FROM X_batch_tp_cost_slice GROUP BY batch_id").fetchall()}
            mv_map = {r["markup_version_id"]: dict(r) for r in conn.execute("SELECT * FROM D12_tp_markup_version").fetchall()}

            req_tot = sum((D(r["planned_qty"]) for r in d03_rows), ZERO)
            alloc_tot = sum((D(r["actual_qty"]) for r in d03_rows), ZERO)
            mat_cost_tot = ZERO
            std_cost_tot = ZERO
            tp_tot = ZERO
            non_tp_tot = ZERO
            lots_used: List[Dict[str, Any]] = []

            for r in d03_rows:
                ibid = r["input_batch_id"]
                aq = D(r["actual_qty"])
                pq = D(r["planned_qty"])
                au = D(r["actual_unit_cost"]) * fx_rate
                su = D(r["standard_unit_cost"]) * fx_rate
                lc = aq * au
                sc = pq * su
                mat_cost_tot += lc
                std_cost_tot += sc

                d04 = d04_by_batch.get(ibid, {})
                tp_u = tp_map.get(ibid, ZERO) * fx_rate
                mv = mv_map.get(d04.get("markup_version_id"))
                und_c1 = D(d04.get("underlying_cost_per_kg") or (D(r["actual_unit_cost"]) - tp_map.get(ibid, ZERO))) * fx_rate
                dec = decompose_variance_line(
                    planned_qty=pq,
                    actual_qty=aq,
                    std_unit_cost=su,
                    actual_unit_cost=au,
                    planned_output_qty=plan_out,
                    actual_output_qty=act_out,
                    c0=su,
                    c1=und_c1,
                    m0=D(mv["previous_markup"]) if mv else ZERO,
                    m1=D(mv["current_markup"]) if mv else ZERO,
                    batch_tp_uplift_per_kg=tp_u,
                    variance_basis="actual_qty",
                    decomposition_mode="cost_first",
                    has_pricing_evidence=bool(d04 or tp_u > ZERO),
                )
                tp_tot += D(dec["tp_markup_variance"])
                non_tp_tot += D(dec["non_tp_variance"])

                lots_used.append({
                    "lot_id": ibid,
                    "component_ipc": r["component_ipc"],
                    "component_name": r["comp_name"] or r["component_ipc"],
                    "supplier": d04.get("seller_partner") or "Internal Manufacturing",
                    "po_id": d04.get("po_id"),
                    "purchase_date": d04.get("order_date"),
                    "planned_qty": d_str(pq, 2),
                    "allocated_qty": d_str(aq, 2),
                    "pct_of_order_fulfilled": round(float(aq / alloc_tot * 100), 2) if alloc_tot > ZERO else 0.0,
                    "lot_unit_cost": d_str(au, 4),
                    "standard_unit_cost": d_str(su, 4),
                    "allocated_cost": d_str(lc, 2),
                    "allocated_tp_exposure": d_str(tp_u * aq, 2),
                    "tp_variance_component": dec["tp_markup_variance"],
                    "evidence_status": "ACTUAL",
                })

            total_prod_cost = mat_cost_tot + conv_cost
            unit_prod_cost = (total_prod_cost / act_out) if act_out > ZERO else ZERO
            yield_pct = round(float(act_out / plan_out * 100), 2) if plan_out > ZERO else 100.0
            genealogy = get_order_cost_genealogy(
                conn=conn, seed_batch_ids=[out_batch], output_ipc=out_ipc, plant_id=plant_id, period=period, fx_rate=fx_rate, currency=currency
            )

            return {
                "order_id": order_id,
                "order_type": "PRODUCTION",
                "output_ipc": out_ipc,
                "output_name": first["out_name"] or out_ipc,
                "output_batch_id": out_batch,
                "plant_id": plant_id,
                "country": first["country"],
                "currency": currency.upper(),
                "evidence_status": "ACTUAL",
                "summary": {
                    "planned_output_qty": d_str(plan_out, 2),
                    "actual_output_qty": d_str(act_out, 2),
                    "yield_pct": yield_pct,
                    "required_input_qty": d_str(req_tot, 2),
                    "allocated_input_qty": d_str(alloc_tot, 2),
                    "contributing_lot_count": len(lots_used),
                    "supplying_entity_count": len({l["supplier"] for l in lots_used}),
                    "lot_attributed_material_cost": d_str(mat_cost_tot, 2),
                    "conversion_cost": d_str(conv_cost, 2),
                    "total_production_cost": d_str(total_prod_cost, 2),
                    "lot_attributed_unit_cost": d_str(unit_prod_cost, 4),
                    "standard_cost_baseline": d_str(std_cost_tot + conv_cost, 2),
                    "tp_cost_attribution": d_str(tp_tot, 2),
                    "non_tp_cost_attribution": d_str(non_tp_tot, 2),
                },
                "perspectives": {
                    "physical_lot_genealogy": f"Consumed {len(lots_used)} input lots producing {d_str(act_out, 2)} KG batch {out_batch}.",
                    "official_accounting": f"Standard planned production baseline ${d_str(std_cost_tot + conv_cost, 2)}.",
                    "analytical_lot_cost": f"Actual contributing lot cost ${d_str(total_prod_cost, 2)} (${d_str(unit_prod_cost, 2)}/kg).",
                },
                "lots": lots_used,
                "genealogy": genealogy,
                "profitability_comparison": None,
            }

        # 2. Check External Sales Order (`D20_sales_billing_line` + `X_sales_actual_cost`)
        d20_row = conn.execute(
            """
            SELECT d.*, m.material_description, o.country, x.actual_cogs, x.quantity_kg AS actual_ship_qty, x.batch_id AS x_batch
            FROM D20_sales_billing_line d
            LEFT JOIN (SELECT DISTINCT ipc, material_description FROM D15_material_plant_master) m ON m.ipc = d.fg_ipc
            LEFT JOIN (SELECT DISTINCT plant_id, country FROM D16_organization_master) o ON o.plant_id = d.plant_id
            LEFT JOIN X_sales_actual_cost x ON x.billing_id = d.billing_id
            WHERE d.billing_id = ? LIMIT 1
            """,
            (order_id,),
        ).fetchone()

        if d20_row:
            if scope is not None and d20_row["plant_id"] not in scope.plants:
                raise PermissionError(f"Sales order {order_id} is outside authorized scope.")
            qty = D(d20_row["qty"])
            rev = D(d20_row["net_revenue"]) * fx_rate
            std_cogs = D(d20_row["standard_cogs"]) * fx_rate
            lot_cogs = D(d20_row["actual_cogs"] if d20_row["actual_cogs"] is not None else d20_row["standard_cogs"]) * fx_rate
            batch_id = d20_row["x_batch"] or d20_row["batch_id"]
            unit_sp = (rev / qty) if qty > ZERO else ZERO

            tp_slice = D(conn.execute("SELECT COALESCE(SUM(tp_uplift_per_kg), 0) FROM X_batch_tp_cost_slice WHERE batch_id = ?", (batch_id,)).fetchone()[0]) * fx_rate
            embedded_tp = tp_slice * qty
            norm_cogs = max(ZERO, lot_cogs - embedded_tp)

            rep_gp = rev - std_cogs
            ana_gp = rev - lot_cogs
            norm_gp = rev - norm_cogs
            rep_margin = round(float(rep_gp / rev * 100), 3) if rev > ZERO else 0.0
            ana_margin = round(float(ana_gp / rev * 100), 3) if rev > ZERO else 0.0
            norm_margin = round(float(norm_gp / rev * 100), 3) if rev > ZERO else 0.0

            genealogy = get_order_cost_genealogy(
                conn=conn, seed_batch_ids=[batch_id], output_ipc=d20_row["fg_ipc"], plant_id=d20_row["plant_id"], period=period, fx_rate=fx_rate, currency=currency
            )

            # Build root lot breakdown from upstream process order + root genealogy
            root_lots = []
            for lr in genealogy["leaf_root_contributors"]:
                sh = D(str(lr["effective_share_factor"]))
                root_lots.append({
                    "lot_id": ", ".join(lr["batch_ids"][:2]),
                    "component_ipc": lr["ipc"],
                    "component_name": lr["material_name"],
                    "supplier": lr["supplier"] or "Internal",
                    "allocated_qty": d_str(qty * sh, 2),
                    "pct_of_order_fulfilled": round(float(sh * 100), 2),
                    "lot_unit_cost": lr["unit_cost"],
                    "allocated_cost": d_str(qty * sh * D(lr["unit_cost"]), 2),
                    "allocated_tp_exposure": d_str(qty * sh * D(lr["tp_uplift_per_kg"]), 2),
                    "evidence_status": "ACTUAL",
                })

            return {
                "order_id": order_id,
                "order_type": "EXTERNAL_SALE",
                "output_ipc": d20_row["fg_ipc"],
                "output_name": d20_row["material_description"] or d20_row["fg_ipc"],
                "output_batch_id": batch_id,
                "plant_id": d20_row["plant_id"],
                "entity_id": d20_row["entity_id"],
                "customer_id": d20_row["customer_id"],
                "destination_country": d20_row["destination_country"],
                "currency": currency.upper(),
                "evidence_status": "ACTUAL",
                "recognition_status": "EXTERNAL_GROUP_RECOGNIZED",
                "summary": {
                    "sales_qty": d_str(qty, 2),
                    "unit_selling_price": d_str(unit_sp, 4),
                    "revenue": d_str(rev, 2),
                    "reported_accounting_cogs": d_str(std_cogs, 2),
                    "lot_attributed_cogs": d_str(lot_cogs, 2),
                    "incremental_tp_attribution": d_str(embedded_tp, 2),
                    "normalized_cogs": d_str(norm_cogs, 2),
                    "contributing_lot_count": len(root_lots) or 1,
                },
                "profitability_comparison": {
                    "revenue": d_str(rev, 2),
                    "reported_accounting_cogs": d_str(std_cogs, 2),
                    "reported_gross_profit": d_str(rep_gp, 2),
                    "reported_gross_margin_pct": rep_margin,
                    "analytical_lot_cost": d_str(lot_cogs, 2),
                    "analytical_gross_profit": d_str(ana_gp, 2),
                    "analytical_gross_margin_pct": ana_margin,
                    "normalized_cogs": d_str(norm_cogs, 2),
                    "normalized_gross_profit": d_str(norm_gp, 2),
                    "normalized_gross_margin_pct": norm_margin,
                    "analytical_vs_accounting_diff": d_str(ana_gp - rep_gp, 2),
                    "group_recognition_note": "External sale realizes revenue and embedded TP elimination at consolidated group level (unlike intercompany transfers).",
                    "explanation": (
                        f"Actual shipped lot {batch_id} carried ${d_str(lot_cogs, 2)} lot-attributed COGS vs "
                        f"${d_str(std_cogs, 2)} standard accounting COGS (difference ${d_str(ana_gp - rep_gp, 2)}). "
                        f"Note: analytical difference is not an official GL adjustment."
                    ),
                },
                "lots": root_lots or [{
                    "lot_id": batch_id,
                    "component_ipc": d20_row["fg_ipc"],
                    "component_name": d20_row["material_description"] or d20_row["fg_ipc"],
                    "supplier": d20_row["entity_id"],
                    "allocated_qty": d_str(qty, 2),
                    "pct_of_order_fulfilled": 100.0,
                    "lot_unit_cost": d_str(lot_cogs / qty if qty > ZERO else ZERO, 4),
                    "allocated_cost": d_str(lot_cogs, 2),
                    "allocated_tp_exposure": d_str(embedded_tp, 2),
                    "evidence_status": "ACTUAL",
                }],
                "genealogy": genealogy,
            }

        # 3. Check Intercompany Billing / Sale (`D13_intercompany_bill_line`)
        d13_row = conn.execute(
            """
            SELECT b.*, m.material_description, o_to.country AS destination_country, mv.previous_markup, mv.current_markup,
                   d04.underlying_cost_per_kg, d04.batch_id AS po_batch
            FROM D13_intercompany_bill_line b
            LEFT JOIN (SELECT DISTINCT ipc, material_description FROM D15_material_plant_master) m ON m.ipc = b.ipc
            LEFT JOIN (SELECT DISTINCT entity_id, country FROM D16_organization_master) o_to ON o_to.entity_id = b.buyer_entity
            LEFT JOIN D12_tp_markup_version mv ON mv.markup_version_id = b.markup_version_id
            LEFT JOIN D04_purchase_price_history d04 ON d04.shipment_id = b.shipment_id
            WHERE b.billing_id = ? LIMIT 1
            """,
            (order_id,),
        ).fetchone()

        if d13_row:
            if scope is not None and d13_row["seller_plant"] not in scope.plants and d13_row["buyer_plant"] not in scope.plants:
                raise PermissionError(f"Intercompany order {order_id} is outside authorized scope.")
            qty = D(d13_row["qty"])
            rev = D(d13_row["net_value"]) * fx_rate
            duty = D(d13_row["duty_amount"] or "0") * fx_rate
            und_unit = D(d13_row["underlying_cost_per_kg"] if d13_row["underlying_cost_per_kg"] is not None else "0") * fx_rate
            seller_cogs = und_unit * qty if und_unit > ZERO else (rev / (ONE + D(d13_row["current_markup"] or "0.2")))
            local_gp = rev - seller_cogs
            new_ic_markup = max(ZERO, rev - seller_cogs)
            batch_id = d13_row["po_batch"] or ""

            return {
                "order_id": order_id,
                "order_type": "INTERCOMPANY_SALE",
                "output_ipc": d13_row["ipc"],
                "output_name": d13_row["material_description"] or d13_row["ipc"],
                "output_batch_id": batch_id,
                "plant_id": d13_row["seller_plant"],
                "buyer_plant": d13_row["buyer_plant"],
                "sending_entity": d13_row["seller_entity"],
                "receiving_entity": d13_row["buyer_entity"],
                "destination_country": d13_row["destination_country"],
                "currency": currency.upper(),
                "evidence_status": "ACTUAL" if batch_id else "CONFIRMED",
                "recognition_status": "INTERNAL_TO_GROUP_UNREALIZED",
                "summary": {
                    "sales_qty": d_str(qty, 2),
                    "transfer_revenue_local": d_str(rev, 2),
                    "selling_entity_cogs": d_str(seller_cogs, 2),
                    "selling_entity_local_profit": d_str(local_gp, 2),
                    "receiving_entity_inventory_cost": d_str(rev + duty, 2),
                    "customs_duty_non_eliminable": d_str(duty, 2),
                    "additional_ic_markup_introduced": d_str(new_ic_markup, 2),
                    "group_external_profit_recognized": "0.00",
                },
                "profitability_comparison": {
                    "revenue": d_str(rev, 2),
                    "reported_accounting_cogs": d_str(seller_cogs, 2),
                    "reported_gross_profit": d_str(local_gp, 2),
                    "analytical_lot_cost": d_str(seller_cogs, 2),
                    "analytical_gross_profit": d_str(local_gp, 2),
                    "group_recognition_note": (
                        f"Intercompany sale from {d13_row['seller_entity']} to {d13_row['buyer_entity']} exits local country inventory "
                        "but remains INSIDE IFF consolidated group inventory. Internal margin ($"
                        f"{d_str(local_gp, 2)}) eliminates at group consolidation; customs duty (${d_str(duty, 2)}) remains real external cost."
                    ),
                },
                "lots": [
                    {
                        "lot_id": batch_id or order_id,
                        "component_ipc": d13_row["ipc"],
                        "component_name": d13_row["material_description"] or d13_row["ipc"],
                        "supplier": d13_row["seller_entity"],
                        "allocated_qty": d_str(qty, 2),
                        "pct_of_order_fulfilled": 100.0,
                        "lot_unit_cost": d_str(seller_cogs / qty if qty > ZERO else ZERO, 4),
                        "allocated_cost": d_str(seller_cogs, 2),
                        "allocated_tp_exposure": d_str(new_ic_markup, 2),
                        "evidence_status": "ACTUAL" if batch_id else "ESTIMATED",
                    }
                ],
                "genealogy": get_order_cost_genealogy(
                    conn=conn, seed_batch_ids=[batch_id] if batch_id else [], output_ipc=d13_row["ipc"], plant_id=d13_row["seller_plant"], period=period, fx_rate=fx_rate, currency=currency
                ),
            }

        # 4. Check Planned / Confirmed Reservation Orders (`inv_lot_allocations` or `PLAN-...`)
        conf_lines = conn.execute("SELECT * FROM inv_lot_allocations WHERE destination_order_id = ?", (order_id,)).fetchall()
        if conf_lines:
            req_q = D(conf_lines[0]["required_order_qty"])
            dest_ipc = conf_lines[0]["destination_ipc"] or conf_lines[0]["ipc"]
            lot_cat = get_inventory_lots_catalog(period=period, country="ALL", ipc=conf_lines[0]["ipc"], currency=currency, scope=scope, db_path=db_path)
            l_by_id = {l["lot_id"]: l for l in lot_cat["lots"]}
            chosen_lots = [l_by_id[cl["source_lot_id"]] for cl in conf_lines if cl["source_lot_id"] in l_by_id]
            alloc_in = [{"lot_id": cl["source_lot_id"], "allocated_qty": cl["allocated_qty"], "evidence_status": cl["evidence_status"]} for cl in conf_lines]
            sp = D(conf_lines[0]["unit_selling_price"]) * fx_rate if conf_lines[0]["unit_selling_price"] else None
            alc = allocate_order_lots(lots=chosen_lots, allocations=alloc_in, required_order_qty=req_q, unit_selling_price=sp)
            return {
                "order_id": order_id,
                "order_type": conf_lines[0]["destination_type"],
                "output_ipc": dest_ipc,
                "currency": currency.upper(),
                "evidence_status": conf_lines[0]["evidence_status"],
                "summary": alc,
                "profitability_comparison": alc["profitability"],
                "lots": alc["lots"],
                "genealogy": {"actual_nodes": [], "planned_bom_estimates": []},
            }

        raise KeyError(f"Order '{order_id}' not found across process orders, IC billings, sales billings, or lot allocations.")
    finally:
        conn.close()


def simulate_order_what_if_lots(
    *,
    ipc: str,
    required_order_qty: Any,
    lot_allocations: List[Dict[str, Any]],  # [{"lot_id": str, "allocated_qty": str}]
    unit_selling_price: Optional[Any] = None,
    plant_id: Optional[str] = None,
    period: str = "2025-12",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Non-mutating What-If Lot Allocation Simulator enforcing operational feasibility (plant, qty, expiry, no DB write)."""
    lot_cat = get_inventory_lots_catalog(period=period, country="ALL", ipc=ipc, currency=currency, scope=scope, db_path=db_path)
    eligible = [l for l in lot_cat["lots"] if (not plant_id or l["plant_id"] == plant_id)]
    if not eligible:
        return {"feasible": False, "constraint_violations": [f"No eligible stock lots found for {ipc} in selected scope."], "simulation": None}

    violations: List[str] = []
    # Check plant compatibility & expiry/shelf-life (e.g. aged > 365 days flagged)
    el_map = {l["lot_id"]: l for l in eligible}
    for req_l in lot_allocations:
        lid = str(req_l.get("lot_id", ""))
        lot = el_map.get(lid)
        if not lot:
            violations.append(f"Lot '{lid}' does not match material {ipc} / target plant {plant_id or 'any'}.")
            continue
        if lot.get("age_days") is not None and int(lot["age_days"]) > 365:
            violations.append(f"Lot '{lid}' exceeds 365-day shelf-life operational limit ({lot['age_days']} days).")

    tot_avail_q = sum((D(l["available_qty"]) for l in eligible), ZERO)
    tot_avail_val = sum((D(l["available_qty"]) * D(l["unit_cost"]) for l in eligible), ZERO)
    acct_wavg = (tot_avail_val / tot_avail_q) if tot_avail_q > ZERO else ZERO

    try:
        res = allocate_order_lots(
            lots=eligible,
            allocations=lot_allocations,
            required_order_qty=required_order_qty,
            official_accounting_unit_cost=acct_wavg,
            unit_selling_price=unit_selling_price,
        )
    except ValueError as exc:
        violations.append(str(exc))
        res = None

    return {
        "feasible": len(violations) == 0 and res is not None,
        "non_mutating": True,
        "analytical_scenario_label": "SIMULATED_SCENARIO_ONLY_NOT_OFFICIAL_ACCOUNTING",
        "constraint_violations": violations,
        "simulation": res,
        "governance_note": "Analytical simulation explores margin sensitivity across eligible lots without altering official reservations or GL postings.",
    }


def get_profitability_and_destination_forecast(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Forecast upcoming product destinations & expected analytical margin drivers based on remaining lot costs & D27 demand."""
    conn = get_db_connection(db_path)
    try:
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE
        lot_cat = get_inventory_lots_catalog(period=period, country=country, currency=currency, scope=scope, db_path=db_path)
        entities, plants, _ = _country_scope_entities_plants(conn, country, scope)
        ph_p = ",".join("?" for _ in plants) if plants else "'__NONE__'"

        # Verify history length for forecast credibility
        hist_p_cnt = int(
            conn.execute(
                f"SELECT COUNT(DISTINCT period) FROM D20_sales_billing_line WHERE period <= ? AND plant_id IN ({ph_p})",
                [period, *plants],
            ).fetchone()[0]
        ) if plants else 0
        insufficient = hist_p_cnt < 3

        # Prior period average selling price & realized margin vs remaining FG/RM lot cost
        fg_sales_stats = conn.execute(
            f"""
            SELECT fg_ipc, AVG(net_revenue / NULLIF(qty, 0)) AS avg_sp, AVG(standard_cogs / NULLIF(qty, 0)) AS avg_std_cogs,
                   SUM(qty) AS period_qty, SUM(net_revenue) AS period_rev
            FROM D20_sales_billing_line
            WHERE period = ? AND LOWER(COALESCE(is_intercompany,'false')) IN ('false','0','') AND plant_id IN ({ph_p})
            GROUP BY fg_ipc
            ORDER BY SUM(net_revenue) DESC
            LIMIT 12
            """,
            [period, *plants],
        ).fetchall() if plants else []

        p1 = _add_months(period, 1)
        p3 = _add_months(period, 3)
        mat_sum_map = {m["ipc"]: m for m in lot_cat["material_summaries"]}
        product_forecasts: List[Dict[str, Any]] = []
        for fs in fg_sales_stats:
            fg = fs["fg_ipc"]
            sp = D(fs["avg_sp"] or "0") * fx_rate
            prev_cost = D(fs["avg_std_cogs"] or "0") * fx_rate
            ms = mat_sum_map.get(fg)
            rem_cost = D(str(ms["max_unit_cost"])) if ms else prev_cost
            d27 = conn.execute(
                "SELECT COALESCE(SUM(forecast_qty), 0) AS fq FROM D27_demand_plan WHERE fg_ipc = ? AND period >= ? AND period <= ?",
                (fg, p1, p3),
            ).fetchone()
            fq = D(d27["fq"] if d27 else "0")
            prev_margin = round(float((sp - prev_cost) / sp * 100), 2) if sp > ZERO else 0.0
            proj_margin = round(float((sp - rem_cost) / sp * 100), 2) if sp > ZERO else 0.0
            product_forecasts.append({
                "fg_ipc": fg,
                "material_name": ms["material_name"] if ms else fg,
                "forecast_horizon": f"{p1}..{p3}",
                "expected_sales_qty": d_str(fq, 2),
                "expected_selling_price": d_str(sp, 2),
                "prior_period_margin_pct": prev_margin,
                "projected_lot_margin_pct": proj_margin,
                "margin_change_pts": round(proj_margin - prev_margin, 2),
                "profitability_driver": (
                    "Higher-cost remaining lots compress projected analytical gross margin."
                    if proj_margin < prev_margin - 0.5
                    else ("Favorable lot mix supports margin stability." if proj_margin >= prev_margin else "Neutral lot mix.")
                ),
                "currency": currency.upper(),
                "classification": "FORECAST_ESTIMATE",
            })

        return {
            "period": period,
            "country": (country or "ALL").upper(),
            "currency": currency.upper(),
            "insufficient_history": insufficient,
            "history_periods": hist_p_cnt,
            "forecast_horizon": f"{p1}..{p3}",
            "note": (
                "Insufficient historical sales periods (<3) for reliable profitability forecasting."
                if insufficient
                else "Projected analytical margins compare D27 demand horizon against remaining SOH lot acquisition costs; distinctly separated from recognized accounting profit."
            ),
            "product_profitability_forecasts": [] if insufficient else product_forecasts,
        }
    finally:
        conn.close()
