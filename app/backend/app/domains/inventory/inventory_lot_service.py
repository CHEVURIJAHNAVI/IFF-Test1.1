"""Lot-Level Inventory Intelligence, Destination Allocation, Cost Decomposition & Conservation Service.

Implements Part C (Inventory Movement & Destination: Actual | Confirmed | Expected),
Part D (Lot-Level Inventory Composition, Multi-Source / Multi-Price Analysis & Independent Allocation Math),
and Part K (Lot & Allocation Reconciliation Controls) strictly on canonical SQLite records.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid

from app.core.decimal_utils import D, ONE, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.scope import FinanceScope
from app.domains.finance.variance_attribution_engine import decompose_variance_line
from app.domains.inventory.inventory_workspace_service import (
    _country_scope_entities_plants,
    ensure_inventory_workspace_tables,
    resolve_inventory_policy,
)
from app.domains.normalization.phase_transition_service import _add_months


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_lot_allocation_table(conn) -> None:
    """Create lot-to-order allocation table idempotently."""
    ensure_inventory_workspace_tables(conn)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS inv_lot_allocations (
            allocation_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            source_lot_id TEXT NOT NULL,
            plant_id TEXT NOT NULL,
            ipc TEXT NOT NULL,
            destination_order_id TEXT NOT NULL,
            destination_type TEXT NOT NULL,
            destination_ipc TEXT,
            destination_entity TEXT,
            required_order_qty TEXT NOT NULL,
            allocated_qty TEXT NOT NULL,
            actual_issued_qty TEXT DEFAULT '0',
            evidence_status TEXT NOT NULL DEFAULT 'CONFIRMED',
            allocation_status TEXT NOT NULL DEFAULT 'OPEN',
            cost_basis TEXT NOT NULL DEFAULT 'LOT_SPECIFIC',
            allocated_material_cost TEXT NOT NULL,
            allocated_tp_exposure TEXT NOT NULL DEFAULT '0',
            unit_selling_price TEXT,
            source_evidence TEXT,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(source_lot_id, destination_order_id, evidence_status)
        );
        """
    )


def allocate_order_lots(
    *,
    lots: List[Dict[str, Any]],
    allocations: List[Dict[str, Any]],
    required_order_qty: Any,
    official_accounting_unit_cost: Optional[Any] = None,
    unit_selling_price: Optional[Any] = None,
    conversion_cost: Any = ZERO,
    allocation_timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    """Deterministic lot-level order allocation & analytical vs accounting comparison engine (Sections 12-16, 44).

    Enforces:
    - Independent computation of % of lot used (allocated / available_before) and % of order fulfilled (allocated / required)
    - Partial order fulfillment preserved honestly (never coerced to 100%)
    - Non-overallocation (allocated <= available_before) and duplicate lot prevention
    - Exact conservation between Lot-Attributed Analytical Cost and Remaining Inventory Cost
    """
    req_q = D(required_order_qty)
    if req_q <= ZERO:
        raise ValueError("Required order quantity must be positive.")

    lot_map: Dict[str, Dict[str, Any]] = {}
    for l in lots:
        lid = str(l["lot_id"])
        if lid in lot_map:
            raise ValueError(f"Duplicate lot identifier '{lid}' in lot pool.")
        avail = D(l.get("available_qty", l.get("remaining_qty", "0")))
        ucost = D(l.get("unit_cost", "0"))
        utp = D(l.get("tp_uplift_per_kg", "0"))
        lot_map[lid] = {
            **l,
            "lot_id": lid,
            "available_qty": avail,
            "unit_cost": ucost,
            "tp_uplift_per_kg": utp,
        }

    total_pool_qty = sum((v["available_qty"] for v in lot_map.values()), ZERO)
    total_pool_cost = sum((v["available_qty"] * v["unit_cost"] for v in lot_map.values()), ZERO)

    seen_alloc_lots: set[str] = set()
    allocated_total_qty = ZERO
    allocated_material_cost = ZERO
    allocated_tp_exposure = ZERO
    lot_lines: List[Dict[str, Any]] = []
    used_by_lot: Dict[str, Decimal] = {}

    for a in allocations:
        lid = str(a["lot_id"])
        if lid not in lot_map:
            raise ValueError(f"Unknown or ineligible lot '{lid}' referenced in allocation.")
        if lid in seen_alloc_lots:
            raise ValueError(f"Duplicate allocation line detected for lot '{lid}'.")
        seen_alloc_lots.add(lid)

        aq = D(a["allocated_qty"])
        if aq < ZERO:
            raise ValueError(f"Allocated quantity for '{lid}' cannot be negative.")
        avail = lot_map[lid]["available_qty"]
        if aq > avail:
            raise ValueError(
                f"Attempted overallocation on lot '{lid}': requested {d_str(aq, 2)} exceeds available {d_str(avail, 2)}."
            )

        ucost = lot_map[lid]["unit_cost"]
        utp = lot_map[lid]["tp_uplift_per_kg"]
        l_cost = aq * ucost
        l_tp = aq * utp
        pct_lot_used = (aq / avail * Decimal("100")) if avail > ZERO else ZERO
        pct_order_fulfilled = (aq / req_q * Decimal("100")) if req_q > ZERO else ZERO

        allocated_total_qty += aq
        allocated_material_cost += l_cost
        allocated_tp_exposure += l_tp
        used_by_lot[lid] = aq

        lot_lines.append({
            "lot_id": lid,
            "supplier": lot_map[lid].get("supplier") or lot_map[lid].get("supplying_entity") or "Internal",
            "supplying_entity": lot_map[lid].get("supplying_entity"),
            "purchase_date": lot_map[lid].get("purchase_date"),
            "available_before_allocation": d_str(avail, 2),
            "allocated_qty": d_str(aq, 2),
            "remaining_after_allocation": d_str(avail - aq, 2),
            "pct_of_lot_used": float(round(pct_lot_used, 2)),
            "pct_of_order_fulfilled": float(round(pct_order_fulfilled, 2)),
            "lot_unit_cost": d_str(ucost, 4),
            "allocated_cost": d_str(l_cost, 2),
            "tp_uplift_per_kg": d_str(utp, 4),
            "allocated_tp_exposure": d_str(l_tp, 2),
            "evidence_status": a.get("evidence_status") or lot_map[lid].get("evidence_status") or "CONFIRMED",
        })

    if allocated_total_qty > req_q:
        raise ValueError(f"Allocated quantity {d_str(allocated_total_qty, 2)} exceeds required order quantity {d_str(req_q, 2)}.")

    unfulfilled_qty = req_q - allocated_total_qty
    order_fulfillment_pct = float(round((allocated_total_qty / req_q * Decimal("100")) if req_q > ZERO else ZERO, 2))
    pool_used_pct = float(round((allocated_total_qty / total_pool_qty * Decimal("100")) if total_pool_qty > ZERO else ZERO, 2))
    conv_cost = D(conversion_cost)
    total_lot_prod_cost = allocated_material_cost + conv_cost
    lot_unit_cost_avg = (allocated_material_cost / allocated_total_qty) if allocated_total_qty > ZERO else ZERO
    rem_pool_qty = total_pool_qty - allocated_total_qty
    rem_pool_cost = total_pool_cost - allocated_material_cost

    # Accounting vs Analytical Perspective Comparison
    wavg_unit = (total_pool_cost / total_pool_qty) if total_pool_qty > ZERO else ZERO
    acct_unit = D(official_accounting_unit_cost) if official_accounting_unit_cost is not None else None
    acct_cogs = (acct_unit * allocated_total_qty + conv_cost) if acct_unit is not None else None

    prof_block: Optional[Dict[str, Any]] = None
    if unit_selling_price is not None:
        sp = D(unit_selling_price)
        rev = sp * allocated_total_qty
        ana_gp = rev - total_lot_prod_cost
        ana_margin_pct = float(round((ana_gp / rev * Decimal("100")) if rev > ZERO else ZERO, 3))
        acct_gp = (rev - acct_cogs) if acct_cogs is not None else None
        acct_margin_pct = float(round((acct_gp / rev * Decimal("100")) if (acct_gp is not None and rev > ZERO) else ZERO, 3)) if acct_gp is not None else None
        prof_block = {
            "sales_qty": d_str(allocated_total_qty, 2),
            "unit_selling_price": d_str(sp, 4),
            "revenue": d_str(rev, 2),
            "analytical_lot_cost": d_str(total_lot_prod_cost, 2),
            "analytical_gross_profit": d_str(ana_gp, 2),
            "analytical_gross_margin_pct": ana_margin_pct,
            "reported_accounting_cogs": d_str(acct_cogs, 2) if acct_cogs is not None else None,
            "reported_gross_profit": d_str(acct_gp, 2) if acct_gp is not None else None,
            "reported_gross_margin_pct": acct_margin_pct,
            "analytical_vs_accounting_profit_diff": d_str(ana_gp - acct_gp, 2) if acct_gp is not None else None,
            "is_partial_material_margin": conv_cost == ZERO,
            "explanation": (
                f"Lot-attributed material cost (${d_str(lot_unit_cost_avg, 2)}/kg) differs from accounting cost basis "
                f"(${d_str(acct_unit, 2)}/kg), creating a ${d_str(ana_gp - acct_gp, 2)} analytical vs accounting margin spread."
                if acct_unit is not None and acct_gp is not None
                else "Analytical lot margin computed from physical contributing lots; accounting basis unavailable."
            ),
        }

    return {
        "required_order_qty": d_str(req_q, 2),
        "allocated_qty": d_str(allocated_total_qty, 2),
        "unfulfilled_qty": d_str(unfulfilled_qty, 2),
        "order_fulfillment_pct": order_fulfillment_pct,
        "pool_total_qty_before": d_str(total_pool_qty, 2),
        "pool_total_cost_before": d_str(total_pool_cost, 2),
        "pool_used_pct": pool_used_pct,
        "remaining_pool_qty": d_str(rem_pool_qty, 2),
        "remaining_pool_cost": d_str(rem_pool_cost, 2),
        "lot_attributed_material_cost": d_str(allocated_material_cost, 2),
        "conversion_cost": d_str(conv_cost, 2),
        "lot_attributed_total_cost": d_str(total_lot_prod_cost, 2),
        "lot_attributed_unit_cost": d_str(lot_unit_cost_avg, 4),
        "pool_weighted_avg_unit_cost": d_str(wavg_unit, 4),
        "total_allocated_tp_exposure": d_str(allocated_tp_exposure, 2),
        "contributing_lot_count": len(lot_lines),
        "supplying_entity_count": len({l["supplying_entity"] for l in lot_lines if l.get("supplying_entity")}),
        "denominators": {
            "pct_of_lot_used": "allocated_qty_from_lot / available_lot_qty_before_allocation * 100",
            "pct_of_order_fulfilled": "allocated_qty_from_lot / required_order_qty * 100",
            "allocation_timestamp": allocation_timestamp or _now_iso(),
        },
        "lots": lot_lines,
        "profitability": prof_block,
    }


def get_inventory_lots_catalog(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    ipc: Optional[str] = None,
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Retrieve physical lot/batch composition preserving individual suppliers, dates, acquisition costs & TP vs Non-TP attribution."""
    conn = get_db_connection(db_path)
    try:
        ensure_lot_allocation_table(conn)
        policy = resolve_inventory_policy(country=country, period=period, db_path=db_path)
        entities, plants, plant_to_ctry = _country_scope_entities_plants(conn, country, scope)
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE
        ph_p = ",".join("?" for _ in plants) if plants else "'__NONE__'"

        where = ["s.period = ?", f"s.plant_id IN ({ph_p})"]
        params: List[Any] = [period, *plants]
        if ipc:
            where.append("s.ipc = ?")
            params.append(ipc)

        rows = conn.execute(
            f"""
            SELECT s.snapshot_id, s.plant_id, s.ipc, s.batch_id, s.qty, s.uom, s.value_local,
                   s.currency, s.valuation_method, s.valuation_price, s.owner_entity,
                   a.age_days, a.receipt_or_production_date,
                   m.material_description, m.material_type,
                   bm.production_order_id, bm.unit_cost AS bm_unit_cost, bm.group_unit_cost AS bm_group_cost,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg,
                   t.markup_version_id AS slice_mv_id
            FROM D08_stock_on_hand s
            LEFT JOIN X_inventory_aging a ON a.snapshot_id = s.snapshot_id AND a.batch_id = s.batch_id AND a.plant_id = s.plant_id AND a.ipc = s.ipc
            LEFT JOIN D15_material_plant_master m ON m.plant_id = s.plant_id AND m.ipc = s.ipc
            LEFT JOIN X_batch_master bm ON bm.batch_id = s.batch_id
            LEFT JOIN (
                SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg, MAX(markup_version_id) AS markup_version_id
                FROM X_batch_tp_cost_slice GROUP BY batch_id
            ) t ON t.batch_id = s.batch_id
            WHERE {' AND '.join(where)}
            ORDER BY s.ipc ASC, COALESCE(a.receipt_or_production_date, '2025-01-01') ASC, s.batch_id ASC
            """,
            params,
        ).fetchall() if plants else []

        # Purchase history & partner master lookup
        d04_by_batch: Dict[str, Dict[str, Any]] = {}
        for dr in conn.execute(
            """
            SELECT d.batch_id, d.po_id, d.receipt_id, d.seller_partner, d.order_date, d.receipt_date,
                   d.qty AS orig_qty, d.unit_price, d.price_unit, d.currency AS tx_currency,
                   d.incoterm, d.markup_version_id, d.underlying_cost_per_kg,
                   p.entity_id AS supplier_entity, p.country AS supplier_country, p.intercompany AS supplier_is_ic
            FROM D04_purchase_price_history d
            LEFT JOIN D17_partner_master p ON p.partner_id = d.seller_partner
            WHERE d.batch_id IS NOT NULL AND d.batch_id != ''
            """
        ).fetchall():
            d04_by_batch[dr["batch_id"]] = dict(dr)

        # Fallback receipt lookup from D22 RECEIPT/TRANSFER_IN movements
        d22_orig_qty: Dict[str, Decimal] = {}
        for mr in conn.execute(
            "SELECT batch_id, SUM(signed_qty) AS rq FROM D22_inventory_movement WHERE period <= ? AND signed_qty > 0 GROUP BY batch_id",
            (period,),
        ).fetchall():
            d22_orig_qty[mr["batch_id"]] = D(mr["rq"])

        # D12 markup versions
        mv_map = {r["markup_version_id"]: dict(r) for r in conn.execute("SELECT * FROM D12_tp_markup_version").fetchall()}

        # Confirmed reservations in inv_lot_allocations
        res_by_lot: Dict[str, Decimal] = {}
        for ar in conn.execute(
            "SELECT source_lot_id, SUM(allocated_qty) AS rq FROM inv_lot_allocations WHERE period = ? AND evidence_status IN ('CONFIRMED','ACTUAL') AND allocation_status != 'REVERSED' GROUP BY source_lot_id",
            (period,),
        ).fetchall():
            res_by_lot[ar["source_lot_id"]] = D(ar["rq"])

        # Baseline reference unit price per IPC (earliest approved base/un-uplifted purchase/batch cost)
        baseline_cost_by_ipc: Dict[str, Decimal] = {}
        for r in rows:
            ip = r["ipc"]
            d04 = d04_by_batch.get(r["batch_id"])
            cand = D(d04["underlying_cost_per_kg"]) if (d04 and d04.get("underlying_cost_per_kg") not in (None, "")) else (
                D(r["bm_group_cost"]) if r["bm_group_cost"] not in (None, "") else D(r["valuation_price"]) - D(r["tp_uplift_per_kg"])
            )
            if ip not in baseline_cost_by_ipc or cand < baseline_cost_by_ipc[ip]:
                baseline_cost_by_ipc[ip] = max(ZERO, cand)

        lots_out: List[Dict[str, Any]] = []
        mat_stats: Dict[str, Dict[str, Any]] = {}

        for r in rows:
            bid = r["batch_id"]
            ip = r["ipc"]
            rem_q = D(r["qty"])
            reserved_q = min(rem_q, res_by_lot.get(bid, ZERO))
            avail_q = max(ZERO, rem_q - reserved_q)

            d04 = d04_by_batch.get(bid)
            orig_curr = str((d04["tx_currency"] if d04 else None) or r["currency"] or "USD").upper()
            tx_to_usd = D(convert_currency(amount="1", from_currency=orig_curr, to_currency="USD", period=period).get("rate", "1")) if orig_curr != "USD" else ONE

            val_p_usd = D(r["valuation_price"])
            orig_p = (D(d04["unit_price"]) / D(d04["price_unit"] or 1)) if d04 else val_p_usd
            orig_p_usd = orig_p * tx_to_usd
            tp_u_usd = D(r["tp_uplift_per_kg"])
            mv_id = (d04.get("markup_version_id") if d04 else None) or r["slice_mv_id"]
            mv = mv_map.get(mv_id) if mv_id else None

            # Decompose cost delta vs IPC reference baseline into TP-related vs Non-TP using governance engine
            base_u = baseline_cost_by_ipc.get(ip, val_p_usd)
            und_c1 = D(d04["underlying_cost_per_kg"]) * tx_to_usd if (d04 and d04.get("underlying_cost_per_kg") not in (None, "")) else max(ZERO, val_p_usd - tp_u_usd)
            dec = decompose_variance_line(
                planned_qty=rem_q,
                actual_qty=rem_q,
                std_unit_cost=base_u,
                actual_unit_cost=val_p_usd,
                c0=base_u,
                c1=und_c1,
                m0=D(mv["previous_markup"]) if mv else ZERO,
                m1=D(mv["current_markup"]) if mv else ZERO,
                batch_tp_uplift_per_kg=tp_u_usd,
                variance_basis="actual_qty",
                decomposition_mode="cost_first",
                has_pricing_evidence=bool(d04 or tp_u_usd > ZERO or val_p_usd == base_u),
            )

            orig_q = D(d04["orig_qty"]) if d04 else max(rem_q, d22_orig_qty.get(bid, rem_q))
            sup_name = d04["seller_partner"] if d04 else ("Internal Manufacturing" if r["production_order_id"] else "Warehouse Stock")
            sup_entity = d04["supplier_entity"] if d04 else (r["owner_entity"] if r["production_order_id"] else "External/Unknown")
            sup_country = d04["supplier_country"] if d04 else plant_to_ctry.get(r["plant_id"], "")

            lot_rec = {
                "lot_id": bid,
                "batch_id": bid,
                "ipc": ip,
                "material_name": r["material_description"] or ip,
                "material_type": r["material_type"] or "RM",
                "plant_id": r["plant_id"],
                "country": plant_to_ctry.get(r["plant_id"], ""),
                "supplier": sup_name,
                "supplying_entity": sup_entity,
                "supplying_country": sup_country,
                "receiving_entity": r["owner_entity"],
                "po_id": d04["po_id"] if d04 else None,
                "production_order_id": r["production_order_id"] or None,
                "purchase_date": d04["order_date"] if d04 else None,
                "receipt_date": (d04["receipt_date"] if d04 else None) or r["receipt_or_production_date"],
                "original_received_qty": d_str(orig_q, 2),
                "remaining_qty": d_str(rem_q, 2),
                "reserved_qty": d_str(reserved_q, 2),
                "available_qty": d_str(avail_q, 2),
                "uom": r["uom"] or "KG",
                "original_purchase_price": d_str(orig_p, 4),
                "original_currency": orig_curr,
                "fx_rate_to_reporting": d_str(tx_to_usd * fx_rate, 6),
                "unit_cost": d_str(val_p_usd * fx_rate, 4),
                "currency": currency.upper(),
                "total_lot_value": d_str(D(r["value_local"]) * fx_rate, 2),
                "markup_version_id": mv_id or "BASE",
                "historical_tp_markup_pct": round(float(mv["current_markup"]) * 100, 1) if mv else 0.0,
                "tp_uplift_per_kg": d_str(tp_u_usd * fx_rate, 4),
                "remaining_tp_exposure": d_str(tp_u_usd * rem_q * fx_rate, 2),
                "tp_cost_delta": d_str(D(dec["tp_markup_variance"]) * fx_rate, 2),
                "non_tp_cost_delta": d_str((D(dec["underlying_cost_variance"]) + D(dec["other_variance"])) * fx_rate, 2),
                "age_days": r["age_days"],
                "incoterm": d04["incoterm"] if d04 else "N/A",
                "evidence_status": "ACTUAL_RECEIPT" if d04 else ("MANUFACTURED_BATCH" if r["production_order_id"] else "STOCK_SNAPSHOT"),
            }
            lots_out.append(lot_rec)

            ms = mat_stats.setdefault(ip, {
                "ipc": ip,
                "material_name": r["material_description"] or ip,
                "material_type": r["material_type"] or "RM",
                "lot_count": 0,
                "suppliers": set(),
                "supplying_entities": set(),
                "markup_versions": set(),
                "costs": [],
                "total_qty": ZERO,
                "total_value": ZERO,
                "total_tp_exposure": ZERO,
            })
            ms["lot_count"] += 1
            ms["suppliers"].add(sup_name)
            if sup_entity:
                ms["supplying_entities"].add(sup_entity)
            ms["markup_versions"].add(mv_id or "BASE")
            ms["costs"].append(float(val_p_usd * fx_rate))
            ms["total_qty"] += rem_q
            ms["total_value"] += D(r["value_local"]) * fx_rate
            ms["total_tp_exposure"] += tp_u_usd * rem_q * fx_rate

        material_lot_summaries = []
        for ip, ms in mat_stats.items():
            min_c = min(ms["costs"]) if ms["costs"] else 0.0
            max_c = max(ms["costs"]) if ms["costs"] else 0.0
            spread = max_c - min_c
            material_lot_summaries.append({
                "ipc": ip,
                "material_name": ms["material_name"],
                "material_type": ms["material_type"],
                "lot_count": ms["lot_count"],
                "supplying_entity_count": len(ms["supplying_entities"]),
                "suppliers": sorted(ms["suppliers"]),
                "markup_version_count": len(ms["markup_versions"]),
                "min_unit_cost": round(min_c, 2),
                "max_unit_cost": round(max_c, 2),
                "cost_spread": round(spread, 2),
                "is_multi_source": len(ms["supplying_entities"]) > 1,
                "has_cost_spread": spread > 1.0,
                "total_qty": d_str(ms["total_qty"], 2),
                "total_value": d_str(ms["total_value"], 2),
                "total_tp_exposure": d_str(ms["total_tp_exposure"], 2),
                "currency": currency.upper(),
            })
        material_lot_summaries.sort(key=lambda x: (x["has_cost_spread"], x["cost_spread"], D(x["total_tp_exposure"])), reverse=True)

        return {
            "period": period,
            "country": (country or "ALL").upper(),
            "currency": currency.upper(),
            "approved_accounting_basis": policy.get("approved_method", "FIFO"),
            "total_lots": len(lots_out),
            "multi_source_materials_count": sum(1 for m in material_lot_summaries if m["is_multi_source"]),
            "cost_spread_materials_count": sum(1 for m in material_lot_summaries if m["has_cost_spread"]),
            "material_summaries": material_lot_summaries,
            "lots": lots_out,
        }
    finally:
        conn.close()


def get_material_destinations(
    *,
    ipc: str,
    plant_id: Optional[str] = None,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build 3-mode (ACTUAL | CONFIRMED | EXPECTED) Inventory Movement & Destination intelligence without mixing cohorts."""
    conn = get_db_connection(db_path)
    try:
        ensure_lot_allocation_table(conn)
        lot_cat = get_inventory_lots_catalog(period=period, country=country, ipc=ipc, currency=currency, scope=scope, db_path=db_path)
        lots = lot_cat["lots"]
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE

        avail_qty = sum((D(l["remaining_qty"]) for l in lots), ZERO)
        avail_val = sum((D(l["total_lot_value"]) for l in lots), ZERO)
        avail_tp = sum((D(l["remaining_tp_exposure"]) for l in lots), ZERO)
        confirmed_res_qty = sum((D(l["reserved_qty"]) for l in lots), ZERO)
        unallocated_qty = max(ZERO, avail_qty - confirmed_res_qty)

        # Resolve material name & plants
        mat_row = conn.execute("SELECT material_description, material_type FROM D15_material_plant_master WHERE ipc = ? LIMIT 1", (ipc,)).fetchone()
        mat_name = mat_row["material_description"] if mat_row else ipc
        mat_type = mat_row["material_type"] if mat_row else "RM"
        entities, plants, _ = _country_scope_entities_plants(conn, country, scope)
        if plant_id:
            plants = [p for p in plants if p == plant_id] or [plant_id]
        ph_p = ",".join("?" for _ in plants) if plants else "'__NONE__'"

        # ------------------------------------------------------------
        # MODE 1: ACTUAL MOVEMENTS (Historical period movements & orders)
        # ------------------------------------------------------------
        # 1a. Internal Manufacturing Consumption (D03)
        d03_orders = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT order_id, plant_id, output_ipc, MAX(actual_output_qty) AS output_qty,
                       SUM(actual_qty) AS consumed_qty, SUM(actual_qty * actual_unit_cost) AS mat_cost,
                       MAX(finish_ts) AS finish_ts
                FROM D03_process_order_component
                WHERE component_ipc = ? AND substr(COALESCE(finish_ts, start_ts), 1, 7) = ? AND plant_id IN ({ph_p})
                GROUP BY order_id, plant_id, output_ipc
                ORDER BY SUM(actual_qty) DESC
                """,
                [ipc, period, *plants],
            ).fetchall()
        ] if plants else []
        # 1b. Intercompany Sales (D13) & Internal Transfers (D22 TRANSFER_OUT)
        d13_sales = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT b.billing_id AS order_id, b.seller_entity, b.buyer_entity, b.seller_plant, b.buyer_plant,
                       o_to.country AS destination_country, b.qty, b.net_value, b.duty_amount, b.billing_date, b.markup_version_id
                FROM D13_intercompany_bill_line b
                LEFT JOIN (SELECT DISTINCT entity_id, country FROM D16_organization_master) o_to ON o_to.entity_id = b.buyer_entity
                WHERE b.ipc = ? AND b.period = ? AND b.seller_plant IN ({ph_p})
                ORDER BY b.qty DESC
                """,
                [ipc, period, *plants],
            ).fetchall()
        ] if plants else []
        # 1c. External Sales (D20)
        d20_sales = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT billing_id AS order_id, customer_id, destination_country, plant_id, entity_id,
                       qty, net_revenue, standard_cogs, billing_date, batch_id
                FROM D20_sales_billing_line
                WHERE fg_ipc = ? AND period = ? AND LOWER(COALESCE(is_intercompany,'false')) IN ('false','0','') AND plant_id IN ({ph_p})
                ORDER BY qty DESC
                """,
                [ipc, period, *plants],
            ).fetchall()
        ] if plants else []

        act_mfg_q = sum((D(r["consumed_qty"]) for r in d03_orders), ZERO)
        act_ic_q = sum((D(r["qty"]) for r in d13_sales), ZERO)
        act_ext_q = sum((D(r["qty"]) for r in d20_sales), ZERO)
        act_tot_q = act_mfg_q + act_ic_q + act_ext_q

        actual_mode = {
            "mode": "ACTUAL",
            "cohort_note": f"Historical physical movements posted in {period} (separate from closing available SOH of {d_str(avail_qty, 2)} KG).",
            "total_issued_qty": d_str(act_tot_q, 2),
            "buckets": [
                {
                    "destination_type": "INTERNAL_MANUFACTURING",
                    "label": "Internal Manufacturing Consumption",
                    "qty": d_str(act_mfg_q, 2),
                    "share_pct": round(float(act_mfg_q / act_tot_q * 100), 1) if act_tot_q > ZERO else 0.0,
                    "order_count": len(d03_orders),
                    "orders": [
                        {
                            "order_id": o["order_id"],
                            "order_type": "PRODUCTION",
                            "destination_product": o["output_ipc"],
                            "plant_id": o["plant_id"],
                            "qty": d_str(o["consumed_qty"], 2),
                            "date": str(o["finish_ts"])[:10],
                            "allocated_cost": d_str(D(o["mat_cost"]) * fx_rate, 2),
                        }
                        for o in d03_orders[:20]
                    ],
                },
                {
                    "destination_type": "INTERCOMPANY_SALE",
                    "label": "Intercompany Sales & Plant Transfers",
                    "qty": d_str(act_ic_q, 2),
                    "share_pct": round(float(act_ic_q / act_tot_q * 100), 1) if act_tot_q > ZERO else 0.0,
                    "order_count": len(d13_sales),
                    "orders": [
                        {
                            "order_id": s["order_id"],
                            "order_type": "INTERCOMPANY_SALE",
                            "sending_entity": s["seller_entity"],
                            "receiving_entity": s["buyer_entity"],
                            "destination_country": s["destination_country"] or "",
                            "qty": d_str(s["qty"], 2),
                            "date": s["billing_date"],
                            "transfer_revenue": d_str(D(s["net_value"]) * fx_rate, 2),
                        }
                        for s in d13_sales[:20]
                    ],
                },
                {
                    "destination_type": "EXTERNAL_SALE",
                    "label": "External Customer Sales",
                    "qty": d_str(act_ext_q, 2),
                    "share_pct": round(float(act_ext_q / act_tot_q * 100), 1) if act_tot_q > ZERO else 0.0,
                    "order_count": len(d20_sales),
                    "orders": [
                        {
                            "order_id": e["order_id"],
                            "order_type": "EXTERNAL_SALE",
                            "customer_id": e["customer_id"],
                            "destination_country": e["destination_country"],
                            "qty": d_str(e["qty"], 2),
                            "date": e["billing_date"],
                            "revenue": d_str(D(e["net_revenue"]) * fx_rate, 2),
                        }
                        for e in d20_sales[:20]
                    ],
                },
            ],
        }

        # ------------------------------------------------------------
        # MODE 2: CONFIRMED ALLOCATIONS (`inv_lot_allocations`)
        # ------------------------------------------------------------
        conf_rows = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM inv_lot_allocations WHERE ipc = ? AND period = ? AND evidence_status = 'CONFIRMED' AND allocation_status != 'REVERSED'",
                (ipc, period),
            ).fetchall()
        ]
        conf_by_type: Dict[str, List[Dict[str, Any]]] = {}
        for cr in conf_rows:
            conf_by_type.setdefault(cr["destination_type"], []).append(cr)

        conf_buckets = []
        for dt, lbl in (
            ("INTERNAL_MANUFACTURING", "Internal Manufacturing"),
            ("INTERNAL_TRANSFER", "Internal Plant Transfers"),
            ("INTERCOMPANY_SALE", "Intercompany Sales"),
            ("EXTERNAL_SALE", "External Sales"),
        ):
            items = conf_by_type.get(dt, [])
            q_sum = sum((D(it["allocated_qty"]) for it in items), ZERO)
            tp_sum = sum((D(it["allocated_tp_exposure"]) for it in items), ZERO)
            conf_buckets.append({
                "destination_type": dt,
                "label": lbl,
                "qty": d_str(q_sum, 2),
                "share_pct": round(float(q_sum / avail_qty * 100), 1) if avail_qty > ZERO else 0.0,
                "allocated_tp_exposure": d_str(tp_sum * fx_rate, 2),
                "order_count": len(items),
                "orders": [
                    {
                        "order_id": it["destination_order_id"],
                        "order_type": dt,
                        "source_lot_id": it["source_lot_id"],
                        "destination_product": it["destination_ipc"],
                        "qty": it["allocated_qty"],
                        "evidence_status": "CONFIRMED",
                    }
                    for it in items
                ],
            })
        conf_buckets.append({
            "destination_type": "UNALLOCATED",
            "label": "Remaining / Unallocated Stock",
            "qty": d_str(unallocated_qty, 2),
            "share_pct": round(float(unallocated_qty / avail_qty * 100), 1) if avail_qty > ZERO else 0.0,
            "allocated_tp_exposure": d_str(avail_tp, 2),
            "order_count": 0,
            "unallocated_reason": "No open confirmed order reservations recorded in canonical SAP snapshot; expected allocations driven by D27 demand plan.",
            "orders": [],
        })

        # ------------------------------------------------------------
        # MODE 3: EXPECTED MOVEMENTS (Lot-Specific FIFO projection over D27 + D06 BOM + Historical Lane Split)
        # ------------------------------------------------------------
        # Derive forward monthly demand/consumption horizon M+1..M+3
        p1, p3 = _add_months(period, 1), _add_months(period, 3)
        # Historical mix across Mfg, IC Sale, External Sale over trailing 3m
        hist_p_start = _add_months(period, -2)
        h_mov = conn.execute(
            f"""
            SELECT movement_type, SUM(-signed_qty) AS q
            FROM D22_inventory_movement
            WHERE ipc = ? AND period >= ? AND period <= ? AND signed_qty < 0 AND plant_id IN ({ph_p})
            GROUP BY movement_type
            """,
            [ipc, hist_p_start, period, *plants],
        ).fetchall() if plants else []
        h_map = {r["movement_type"]: D(r["q"]) / Decimal("3") for r in h_mov}
        h_mfg_rate = h_map.get("CONSUMPTION", ZERO)
        h_ic_rate = h_map.get("TRANSFER_OUT", ZERO)
        h_ext_rate = h_map.get("SALE", ZERO)

        # Also pull forward D27 demand plan linked via D06 BOM or direct FG match
        d27_q = ZERO
        if mat_type == "FG":
            r_d27 = conn.execute("SELECT COALESCE(SUM(forecast_qty), 0) AS q FROM D27_demand_plan WHERE fg_ipc = ? AND period >= ? AND period <= ?", (ipc, p1, p3)).fetchone()
            d27_q = D(r_d27["q"] if r_d27 else "0")
        else:
            # Traverse BOM to FGs carrying D27 demand
            r_d27 = conn.execute(
                """
                SELECT COALESCE(SUM(d.forecast_qty * COALESCE(e.child_qty, 0.25)), 0) AS q
                FROM D27_demand_plan d
                JOIN (SELECT DISTINCT parent_ipc, child_ipc, child_qty FROM D06_bom_edge) e ON e.parent_ipc = d.fg_ipc
                WHERE e.child_ipc = ? AND d.period >= ? AND d.period <= ?
                """,
                (ipc, p1, p3),
            ).fetchone()
            d27_q = D(r_d27["q"] if r_d27 else "0")

        # Expected allocation capped cleanly at unallocated_qty, weighted by real forward horizon demand & rates without uniform TP assumption
        demand_mfg = max(h_mfg_rate * Decimal("2"), d27_q * Decimal("0.5") if mat_type != "FG" else ZERO)
        demand_ic = h_ic_rate * Decimal("2")
        demand_ext = max(h_ext_rate * Decimal("2"), d27_q * Decimal("0.85") if mat_type == "FG" else ZERO)
        tot_demand = demand_mfg + demand_ic + demand_ext

        scale = min(ONE, unallocated_qty / tot_demand) if tot_demand > ZERO else ZERO
        exp_mfg_q = (demand_mfg * scale).quantize(Decimal("0.01"))
        exp_ic_q = (demand_ic * scale).quantize(Decimal("0.01"))
        exp_ext_q = (demand_ext * scale).quantize(Decimal("0.01"))
        # Prevent rounding overshoot above unallocated_qty
        if exp_mfg_q + exp_ic_q + exp_ext_q > unallocated_qty:
            excess = (exp_mfg_q + exp_ic_q + exp_ext_q) - unallocated_qty
            if exp_mfg_q >= excess:
                exp_mfg_q -= excess
            elif exp_ext_q >= excess:
                exp_ext_q -= excess
            else:
                exp_ic_q = max(ZERO, exp_ic_q - excess)
        exp_rem_q = max(ZERO, unallocated_qty - (exp_mfg_q + exp_ic_q + exp_ext_q))

        # Walk closing lots in FIFO order to attribute lot-specific (non-uniform!) TP exposure & cost to each expected bucket
        lot_cursor = [
            {
                "lot_id": l["lot_id"],
                "rem": D(l["available_qty"]),
                "tp_per_kg": D(l["tp_uplift_per_kg"]),
                "cost_per_kg": D(l["unit_cost"]),
            }
            for l in lots
            if D(l["available_qty"]) > ZERO
        ]

        def _take_fifo_tp(target_q: Decimal) -> Tuple[Decimal, Decimal]:
            need = target_q
            tp_acc = ZERO
            cost_acc = ZERO
            for lc in lot_cursor:
                if need <= ZERO:
                    break
                if lc["rem"] <= ZERO:
                    continue
                tk = min(need, lc["rem"])
                lc["rem"] -= tk
                need -= tk
                tp_acc += tk * lc["tp_per_kg"]
                cost_acc += tk * lc["cost_per_kg"]
            return tp_acc, cost_acc

        exp_mfg_tp, exp_mfg_cost = _take_fifo_tp(exp_mfg_q)
        exp_ic_tp, exp_ic_cost = _take_fifo_tp(exp_ic_q)
        exp_ext_tp, exp_ext_cost = _take_fifo_tp(exp_ext_q)
        exp_rem_tp, exp_rem_cost = _take_fifo_tp(exp_rem_q)

        # Attach planned BOM/demand reference orders for Expected drilldown
        exp_mfg_orders = []
        if exp_mfg_q > ZERO:
            bom_p = conn.execute("SELECT DISTINCT parent_ipc, plant_id FROM D06_bom_edge WHERE child_ipc = ? LIMIT 5", (ipc,)).fetchall()
            if bom_p:
                share_q = exp_mfg_q / D(len(bom_p))
                for idx, bp in enumerate(bom_p):
                    exp_mfg_orders.append({
                        "order_id": f"PLAN-MFG-{ipc}-{bp['parent_ipc']}-{p1}",
                        "order_type": "PLANNED_PRODUCTION",
                        "destination_product": bp["parent_ipc"],
                        "plant_id": bp["plant_id"],
                        "qty": d_str(share_q, 2),
                        "expected_date": f"{p1}-15",
                        "allocated_cost": d_str(exp_mfg_cost / D(len(bom_p)), 2),
                        "evidence_status": "ESTIMATED",
                    })
        exp_ext_orders = []
        if exp_ext_q > ZERO:
            d27_rows = conn.execute(
                "SELECT fg_ipc, destination_country, period, forecast_qty FROM D27_demand_plan WHERE fg_ipc = ? AND period >= ? AND period <= ? LIMIT 4",
                (ipc, p1, p3),
            ).fetchall()
            for dr in d27_rows:
                exp_ext_orders.append({
                    "order_id": f"PLAN-SALE-{dr['fg_ipc']}-{dr['period']}",
                    "order_type": "PLANNED_EXTERNAL_SALE",
                    "destination_country": dr["destination_country"],
                    "qty": d_str(min(exp_ext_q, D(dr["forecast_qty"])), 2),
                    "expected_date": f"{dr['period']}-20",
                    "allocated_cost": d_str(exp_ext_cost / D(max(1, len(d27_rows))), 2),
                    "evidence_status": "ESTIMATED",
                })

        expected_mode = {
            "mode": "EXPECTED",
            "horizon": f"{p1}..{p3}",
            "cohort_note": f"Forecast destination split for current closing stock ({d_str(avail_qty, 2)} KG) using lot-specific FIFO cost & TP attribution — never uniform average.",
            "evidence_status": "ESTIMATED",
            "buckets": [
                {
                    "destination_type": "INTERNAL_MANUFACTURING",
                    "label": "Expected Internal Manufacturing",
                    "qty": d_str(exp_mfg_q, 2),
                    "share_pct": round(float(exp_mfg_q / avail_qty * 100), 1) if avail_qty > ZERO else 0.0,
                    "allocated_cost": d_str(exp_mfg_cost, 2),
                    "allocated_tp_exposure": d_str(exp_mfg_tp, 2),
                    "orders": exp_mfg_orders,
                },
                {
                    "destination_type": "INTERCOMPANY_SALE",
                    "label": "Expected Intercompany Sales",
                    "qty": d_str(exp_ic_q, 2),
                    "share_pct": round(float(exp_ic_q / avail_qty * 100), 1) if avail_qty > ZERO else 0.0,
                    "allocated_cost": d_str(exp_ic_cost, 2),
                    "allocated_tp_exposure": d_str(exp_ic_tp, 2),
                    "orders": [],
                },
                {
                    "destination_type": "EXTERNAL_SALE",
                    "label": "Expected External Sales",
                    "qty": d_str(exp_ext_q, 2),
                    "share_pct": round(float(exp_ext_q / avail_qty * 100), 1) if avail_qty > ZERO else 0.0,
                    "allocated_cost": d_str(exp_ext_cost, 2),
                    "allocated_tp_exposure": d_str(exp_ext_tp, 2),
                    "orders": exp_ext_orders,
                },
                {
                    "destination_type": "UNALLOCATED",
                    "label": "Expected Remaining Inventory",
                    "qty": d_str(exp_rem_q, 2),
                    "share_pct": round(float(exp_rem_q / avail_qty * 100), 1) if avail_qty > ZERO else 0.0,
                    "allocated_cost": d_str(exp_rem_cost, 2),
                    "allocated_tp_exposure": d_str(exp_rem_tp, 2),
                    "orders": [],
                },
            ],
        }

        return {
            "ipc": ipc,
            "material_name": mat_name,
            "material_type": mat_type,
            "period": period,
            "currency": currency.upper(),
            "current_stock_summary": {
                "available_qty": d_str(avail_qty, 2),
                "reported_inventory_value": d_str(avail_val, 2),
                "incremental_tp_exposure": d_str(avail_tp, 2),
                "confirmed_allocated_qty": d_str(confirmed_res_qty, 2),
                "unallocated_qty": d_str(unallocated_qty, 2),
                "lot_count": len(lots),
            },
            "actual_movements": actual_mode,
            "confirmed_allocations": {"mode": "CONFIRMED", "buckets": conf_buckets},
            "expected_movements": expected_mode,
        }
    finally:
        conn.close()


def get_overview_movement_intelligence(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build compact Overview card 'Inventory Movement & Cost Intelligence' using value/counts without cross-UOM qty summing."""
    conn = get_db_connection(db_path)
    try:
        lot_cat = get_inventory_lots_catalog(period=period, country=country, currency=currency, scope=scope, db_path=db_path)
        lots = lot_cat["lots"]
        mats = lot_cat["material_summaries"]
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE
        _, plants, _ = _country_scope_entities_plants(conn, country, scope)
        ph_p = ",".join("?" for _ in plants) if plants else "'__NONE__'"

        # Confirmed value
        conf_val = sum((D(r["allocated_material_cost"]) for r in conn.execute("SELECT allocated_material_cost FROM inv_lot_allocations WHERE period = ? AND evidence_status = 'CONFIRMED' AND allocation_status != 'REVERSED'", (period,)).fetchall()), ZERO) * fx_rate
        total_inv_val = sum((D(l["total_lot_value"]) for l in lots), ZERO)
        unalloc_val = max(ZERO, total_inv_val - conf_val)

        # Estimate Expected forward destination shares by value across top RM/FG categories using actual trailing mix without summing units
        mov_vals = conn.execute(
            f"""
            SELECT movement_type, ABS(SUM(signed_value)) AS v
            FROM D22_inventory_movement
            WHERE period = ? AND signed_qty < 0 AND plant_id IN ({ph_p})
            GROUP BY movement_type
            """,
            [period, *plants],
        ).fetchall() if plants else []
        mv_v = {r["movement_type"]: D(r["v"]) for r in mov_vals}
        tot_mv_v = mv_v.get("CONSUMPTION", ZERO) + mv_v.get("TRANSFER_OUT", ZERO) + mv_v.get("SALE", ZERO)

        exp_mfg_val = (total_inv_val * mv_v.get("CONSUMPTION", ZERO) / tot_mv_v) if tot_mv_v > ZERO else ZERO
        exp_ic_val = (total_inv_val * mv_v.get("TRANSFER_OUT", ZERO) / tot_mv_v) if tot_mv_v > ZERO else ZERO
        exp_ext_val = (total_inv_val * mv_v.get("SALE", ZERO) / tot_mv_v) if tot_mv_v > ZERO else ZERO

        # Detect orders with material lot profitability / unit-cost differences in D03/D20
        ord_spread_cnt = conn.execute(
            f"""
            SELECT COUNT(*) FROM (
                SELECT order_id
                FROM D03_process_order_component
                WHERE substr(COALESCE(finish_ts, start_ts), 1, 7) = ? AND plant_id IN ({ph_p})
                GROUP BY order_id, component_ipc
                HAVING COUNT(DISTINCT input_batch_id) > 1 AND MAX(actual_unit_cost) - MIN(actual_unit_cost) > 5.0
            )
            """,
            [period, *plants],
        ).fetchone()[0] if plants else 0

        top_mat = next((m for m in mats if m["has_cost_spread"]), mats[0] if mats else None)
        finding_text = (
            f"{top_mat['material_name']} ({top_mat['ipc']}) is currently held across {top_mat['lot_count']} inventory lots "
            f"with acquisition costs ranging from {currency} {top_mat['min_unit_cost']} to {currency} {top_mat['max_unit_cost']}/kg. "
            f"Upcoming order profitability depends on which lots are allocated."
            if top_mat
            else f"No closing inventory lots with cost spread identified for {period}."
        )

        return {
            "period": period,
            "country": (country or "ALL").upper(),
            "currency": currency.upper(),
            "closing_value": d_str(total_inv_val, 2),
            "confirmed_allocated_value": d_str(conf_val, 2),
            "unconfirmed_or_unallocated_value": d_str(unalloc_val, 2),
            "expected_destination_value_mix": {
                "internal_manufacturing_value": d_str(exp_mfg_val, 2),
                "intercompany_sales_value": d_str(exp_ic_val, 2),
                "external_sales_value": d_str(exp_ext_val, 2),
            },
            "multi_source_materials_count": lot_cat["multi_source_materials_count"],
            "cost_spread_materials_count": lot_cat["cost_spread_materials_count"],
            "orders_with_lot_cost_variance_count": int(ord_spread_cnt or 0),
            "highlighted_finding": finding_text,
            "top_material_ipc": top_mat["ipc"] if top_mat else None,
        }
    finally:
        conn.close()
