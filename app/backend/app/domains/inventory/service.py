"""C6 - Mixed-Cost SOH Layer Valuation (FIFO/Weighted Avg/LIFO), GIT Unreceived Deduction & Aging Engine."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from app.core.decimal_utils import D, ZERO, d_str, q_precision
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection


def allocate_inventory_layers(
    *,
    layers: List[Dict[str, Any]],
    consumed_qty: Any,
    baseline_unit_price: Any,
    method: str = "FIFO",  # FIFO | WEIGHTED_AVG | LIFO
) -> Dict[str, Any]:
    """Allocate consumption across mixed-cost inventory layers (G03 / G06 / R15).
    Each layer expects: {layer_id, date, qty, unit_price, revision_id}.
    """
    qty_to_consume = D(consumed_qty)
    base_price = D(baseline_unit_price)
    total_qty = sum((D(l["qty"]) for l in layers), ZERO)
    if total_qty <= ZERO or qty_to_consume < ZERO:
        raise ValueError("Inventory pool total_qty must be positive and consumed_qty non-negative")
    if qty_to_consume > total_qty:
        raise ValueError(f"Insufficient inventory: consumed {qty_to_consume} > available {total_qty}")

    normalized_layers = [
        {
            "layer_id": l.get("layer_id", f"L-{idx}"),
            "date": str(l.get("date", "2025-01-01")),
            "qty": D(l["qty"]),
            "unit_price": D(l["unit_price"]),
            "revision_id": l.get("revision_id", "BASE"),
        }
        for idx, l in enumerate(layers)
    ]

    method_u = method.upper()
    consumed_breakdown: List[Dict[str, Any]] = []
    closing_layers: List[Dict[str, Any]] = []

    if method_u == "WEIGHTED_AVG":
        total_val = sum((l["qty"] * l["unit_price"] for l in normalized_layers), ZERO)
        wavg_price = total_val / total_qty
        wavg_premium = (wavg_price - base_price) * qty_to_consume
        share = qty_to_consume / total_qty
        # Proportional revision attribution (matches G06 cumulative + incremental tiers cleanly)
        sorted_by_date = sorted(normalized_layers, key=lambda x: (x["date"], x["unit_price"]))
        prev_price = base_price
        revision_attribution: Dict[str, Decimal] = {}
        remaining_qty_ge = total_qty
        for l in sorted_by_date:
            step_delta = l["unit_price"] - prev_price
            if step_delta != ZERO:
                rev = str(l["revision_id"])
                revision_attribution[rev] = revision_attribution.get(rev, ZERO) + (remaining_qty_ge * share * step_delta)
                prev_price = l["unit_price"]
            remaining_qty_ge -= l["qty"]

        for l in normalized_layers:
            c_q = l["qty"] * share
            rem_q = l["qty"] - c_q
            consumed_breakdown.append(
                {
                    "layer_id": l["layer_id"],
                    "revision_id": l["revision_id"],
                    "consumed_qty": d_str(c_q, 4),
                    "unit_price": d_str(wavg_price, 4),
                    "tp_impact": d_str(c_q * (l["unit_price"] - base_price), 2),
                }
            )
            closing_layers.append(
                {
                    "layer_id": l["layer_id"],
                    "closing_qty": d_str(rem_q, 4),
                    "unit_price": d_str(l["unit_price"], 4),
                    "closing_tp_premium": d_str(rem_q * (l["unit_price"] - base_price), 2),
                }
            )

        return {
            "method": "WEIGHTED_AVG",
            "consumed_qty": d_str(qty_to_consume, 4),
            "weighted_avg_unit_price": d_str(wavg_price, 4),
            "additional_tp_impact": d_str(wavg_premium, 2),
            "closing_qty": d_str(total_qty - qty_to_consume, 4),
            "closing_tp_premium": d_str((total_qty - qty_to_consume) * (wavg_price - base_price), 2),
            "revision_attribution": {k: d_str(v, 2) for k, v in revision_attribution.items()},
            "consumed_breakdown": consumed_breakdown,
            "closing_layers": closing_layers,
        }

    if method_u == "FIFO":
        ordered = sorted(normalized_layers, key=lambda x: (x["date"], x["layer_id"]))
    elif method_u == "LIFO":
        ordered = sorted(normalized_layers, key=lambda x: (x["date"], x["unit_price"], x["layer_id"]), reverse=True)
    else:
        raise ValueError(f"Unsupported inventory method: {method}")

    rem_need = qty_to_consume
    total_tp_impact = ZERO
    total_closing_tp = ZERO
    rev_attr: Dict[str, Decimal] = {}

    for l in ordered:
        take = min(rem_need, l["qty"])
        rem_need -= take
        left = l["qty"] - take
        prem = l["unit_price"] - base_price
        tp_amt = take * prem
        close_amt = left * prem
        total_tp_impact += tp_amt
        total_closing_tp += close_amt
        if take > ZERO:
            rev = str(l["revision_id"])
            rev_attr[rev] = rev_attr.get(rev, ZERO) + tp_amt
            consumed_breakdown.append(
                {
                    "layer_id": l["layer_id"],
                    "revision_id": rev,
                    "consumed_qty": d_str(take, 4),
                    "unit_price": d_str(l["unit_price"], 4),
                    "tp_impact": d_str(tp_amt, 2),
                }
            )
        if left > ZERO:
            closing_layers.append(
                {
                    "layer_id": l["layer_id"],
                    "closing_qty": d_str(left, 4),
                    "unit_price": d_str(l["unit_price"], 4),
                    "closing_tp_premium": d_str(close_amt, 2),
                }
            )

    return {
        "method": method_u,
        "consumed_qty": d_str(qty_to_consume, 4),
        "additional_tp_impact": d_str(total_tp_impact, 2),
        "closing_qty": d_str(total_qty - qty_to_consume, 4),
        "closing_tp_premium": d_str(total_closing_tp, 2),
        "revision_attribution": {k: d_str(v, 2) for k, v in rev_attr.items()},
        "consumed_breakdown": consumed_breakdown,
        "closing_layers": closing_layers,
    }


def compute_git_unreceived(
    *,
    shipped_qty: Any,
    received_qty: Any,
    unit_tp_premium: Any = "0",
) -> Dict[str, Any]:
    """Compute unreceived Goods-in-Transit without double-counting SOH (G07 / R16)."""
    s = D(shipped_qty)
    r = D(received_qty)
    prem = D(unit_tp_premium)
    unreceived = max(ZERO, s - r)
    return {
        "shipped_qty": d_str(s, 4),
        "received_qty": d_str(r, 4),
        "unreceived_git_qty": d_str(unreceived, 4),
        "git_tp_exposure": d_str(unreceived * prem, 2),
        "already_in_soh_qty": d_str(r, 4),
    }


def split_pnl_vs_closing_stock(
    *,
    received_qty: Any,
    sold_qty: Any,
    unit_tp_premium: Any,
) -> Dict[str, Any]:
    """Strict separation of P&L-recognized COGS impact vs unrealized Closing Stock reserve (G08)."""
    rec = D(received_qty)
    sold = D(sold_qty)
    prem = D(unit_tp_premium)
    if sold > rec:
        raise ValueError("Sold quantity cannot exceed available received quantity")
    closing = rec - sold
    return {
        "received_qty": d_str(rec, 4),
        "recognized_pnl_qty": d_str(sold, 4),
        "closing_stock_qty": d_str(closing, 4),
        "recognized_pnl_amount": d_str(sold * prem, 2),
        "unrealized_closing_stock_amount": d_str(closing * prem, 2),
    }


def _receipt_evidence(conn, period, layers):
    """Historical buyer prices only. Never join history into snapshot valuation."""
    keys = {(r["plant_id"], r["ipc"], r["uom"], r["currency"]) for r in layers}
    if not keys:
        return {}
    batches, history = {}, {}
    for row in conn.execute("""
        SELECT buyer_plant, ipc, uom, currency, seller_partner, batch_id, receipt_date,
               receipt_id, unit_price, price_unit, markup_version_id
        FROM D04_purchase_price_history
        WHERE receipt_date <= date(? || '-01', '+1 month', '-1 day')
          AND receipt_id IS NOT NULL AND unit_price IS NOT NULL AND price_unit > 0
        ORDER BY receipt_date DESC
    """, (period,)):
        key = (row["buyer_plant"], row["ipc"], row["uom"], row["currency"])
        if key in keys:
            batches.setdefault((*key, row["batch_id"]), []).append(row)
            history.setdefault((*key, row["seller_partner"]), []).append(row)

    def receipt(row):
        return {"date": row["receipt_date"], "receipt": row["receipt_id"],
                "price": d_str(D(row["unit_price"]) / D(row["price_unit"]), 4)}

    evidence = {}
    for layer in layers:
        key = (layer["plant_id"], layer["ipc"], layer["uom"], layer["currency"])
        batch = (*key, layer["batch_id"])
        matches = batches.get(batch, [])
        if len(matches) != 1:
            continue
        current = matches[0]
        pair = {"current": receipt(current)}
        evidence[batch] = pair
        if not current["seller_partner"] or not current["markup_version_id"]:
            continue
        previous = [r for r in history[(*key, current["seller_partner"])]
                    if r["receipt_date"] < current["receipt_date"] and r["markup_version_id"]
                    and r["markup_version_id"] != current["markup_version_id"]]
        if previous and (len(previous) == 1 or previous[0]["receipt_date"] != previous[1]["receipt_date"]):
            pair["previous"] = receipt(previous[0])
    return evidence


def allocate_chronological_movements(
    *,
    movements: List[Dict[str, Any]],
    method: str = "MOVING_WEIGHTED_AVG",  # MOVING_WEIGHTED_AVG | FIFO | LIFO
    strict_non_negative: bool = False,
) -> Dict[str, Any]:
    """Chronological transaction-by-transaction inventory engine supporting Moving-Weighted-Average, FIFO, and LIFO.
    Processes RECEIPT, TRANSFER_IN, CONSUMPTION, TRANSFER_OUT, RETURN, and REVERSAL chronologically.
    """
    meth = str(method or "MOVING_WEIGHTED_AVG").upper()
    if meth not in ("MOVING_WEIGHTED_AVG", "FIFO", "LIFO"):
        raise ValueError(f"Unsupported chronological method: {method}")

    ordered = sorted(
        movements,
        key=lambda m: (
            str(m.get("posting_date", "1900-01-01")),
            str(m.get("event_ts", "")),
            str(m.get("movement_id", "")),
            int(m.get("line_no", 0) or 0),
        ),
    )

    pool_qty = ZERO
    pool_tp_val = ZERO
    running_avg_tp = ZERO
    total_released_tp = ZERO
    stack_layers: List[Dict[str, Any]] = []  # [{"qty": Decimal, "unit_tp": Decimal, "batch_id": str, "mv_id": str}]
    negative_events: List[Dict[str, Any]] = []
    ledger_trace: List[Dict[str, Any]] = []

    for idx, m in enumerate(ordered):
        mtype = str(m.get("movement_type", "RECEIPT")).upper()
        sq = D(m.get("signed_qty", "0"))
        unit_tp = D(m.get("unit_tp_uplift", "0"))
        batch_id = str(m.get("batch_id", f"B-{idx}"))
        mv_id = str(m.get("mv_id", m.get("markup_version_id", "BASE")))

        if sq > ZERO:
            # RECEIPT, TRANSFER_IN, or positive RETURN/REVERSAL (re-enters at explicit batch TP or current moving avg)
            eff_tp = unit_tp if ("RETURN" not in mtype or unit_tp != ZERO) else running_avg_tp
            pool_qty += sq
            pool_tp_val += sq * eff_tp
            running_avg_tp = (pool_tp_val / pool_qty) if pool_qty > ZERO else ZERO
            stack_layers.append({"qty": sq, "unit_tp": eff_tp, "batch_id": batch_id, "mv_id": mv_id})
            ledger_trace.append({
                "seq": idx + 1,
                "posting_date": str(m.get("posting_date", "")),
                "movement_type": mtype,
                "signed_qty": d_str(sq, 4),
                "pool_qty_after": d_str(pool_qty, 4),
                "running_avg_tp_after": d_str(running_avg_tp, 6),
                "released_tp": "0.00",
            })
        elif sq < ZERO:
            issue_q = -sq
            if issue_q > pool_qty:
                deficit = issue_q - pool_qty
                negative_events.append({
                    "posting_date": str(m.get("posting_date", "")),
                    "movement_id": m.get("movement_id"),
                    "movement_type": mtype,
                    "requested_issue_qty": d_str(issue_q, 4),
                    "available_qty": d_str(pool_qty, 4),
                    "deficit_qty": d_str(deficit, 4),
                })
                if strict_non_negative:
                    raise ValueError(
                        f"Negative inventory prohibited: {mtype} requested {issue_q} > available {pool_qty} on {m.get('posting_date')}"
                    )
                issue_q = pool_qty

            released_step = ZERO
            if meth == "MOVING_WEIGHTED_AVG":
                # Reversal/return-to-vendor on specific positive unit_tp reduces at explicit unit_tp if RETURN/REVERSAL
                if ("RETURN" in mtype or "REVERSAL" in mtype) and unit_tp > ZERO and issue_q > ZERO:
                    released_step = min(pool_tp_val, issue_q * unit_tp)
                    pool_qty -= issue_q
                    pool_tp_val = max(ZERO, pool_tp_val - released_step)
                    running_avg_tp = (pool_tp_val / pool_qty) if pool_qty > ZERO else ZERO
                else:
                    released_step = issue_q * running_avg_tp
                    pool_qty -= issue_q
                    pool_tp_val = max(ZERO, pool_qty * running_avg_tp)
                    total_released_tp += released_step
            else:
                # Chronological FIFO (pop front) or LIFO (pop back)
                rem = issue_q
                while rem > ZERO and stack_layers:
                    pos = 0 if meth == "FIFO" else len(stack_layers) - 1
                    take = min(rem, stack_layers[pos]["qty"])
                    released_step += take * stack_layers[pos]["unit_tp"]
                    stack_layers[pos]["qty"] -= take
                    rem -= take
                    if stack_layers[pos]["qty"] <= ZERO:
                        stack_layers.pop(pos)
                pool_qty -= issue_q
                pool_tp_val = sum((l["qty"] * l["unit_tp"] for l in stack_layers), ZERO)
                running_avg_tp = (pool_tp_val / pool_qty) if pool_qty > ZERO else ZERO
                if not ("RETURN" in mtype or "REVERSAL" in mtype):
                    total_released_tp += released_step

            ledger_trace.append({
                "seq": idx + 1,
                "posting_date": str(m.get("posting_date", "")),
                "movement_type": mtype,
                "signed_qty": d_str(sq, 4),
                "pool_qty_after": d_str(pool_qty, 4),
                "running_avg_tp_after": d_str(running_avg_tp, 6),
                "released_tp": d_str(released_step, 2),
            })

    closing_tp = pool_tp_val if meth == "MOVING_WEIGHTED_AVG" else sum((l["qty"] * l["unit_tp"] for l in stack_layers), ZERO)
    return {
        "method": meth,
        "closing_qty": d_str(pool_qty, 4),
        "closing_tp_premium": d_str(closing_tp, 2),
        "released_tp_impact": d_str(total_released_tp, 2),
        "final_running_avg_tp": d_str(running_avg_tp, 6),
        "negative_inventory_count": len(negative_events),
        "negative_inventory_events": negative_events,
        "trace_length": len(ledger_trace),
        "ledger_trace": ledger_trace,
    }


def _simulate_d22_pool_valuations(
    conn,
    *,
    period: str,
    pool_keys: List[tuple],
) -> Dict[tuple, Dict[str, Any]]:
    """Simulate FIFO, MOVING_WEIGHTED_AVG (chronological), WEIGHTED_AVG (periodic), and LIFO remaining TP reserve across D22 movements."""
    results: Dict[tuple, Dict[str, Any]] = {}
    if not pool_keys:
        return results

    batch_tp = {
        r["batch_id"]: D(r["tp"])
        for r in conn.execute(
            "SELECT batch_id, SUM(tp_uplift_per_kg) AS tp FROM X_batch_tp_cost_slice GROUP BY batch_id"
        ).fetchall()
    }

    for plant_id, ipc in pool_keys:
        movs = conn.execute(
            """
            SELECT movement_id, line_no, posting_date, event_ts, movement_type,
                   batch_id, signed_qty, COALESCE(NULLIF(markup_version_id, ''), 'BASE') AS mv_id
            FROM D22_inventory_movement
            WHERE plant_id = ? AND ipc = ? AND period <= ?
            ORDER BY posting_date ASC, event_ts ASC, movement_id ASC, line_no ASC
            """,
            (plant_id, ipc, period),
        ).fetchall()
        layers: List[Dict[str, Any]] = []
        chron_movs: List[Dict[str, Any]] = []
        consumed_qty = ZERO
        type_counts: Dict[str, int] = {}
        for idx, m in enumerate(movs):
            mtype = str(m["movement_type"] or "").upper()
            type_counts[mtype] = type_counts.get(mtype, 0) + 1
            sq = D(m["signed_qty"])
            tp_rate = batch_tp.get(m["batch_id"], ZERO)
            chron_movs.append({
                "posting_date": m["posting_date"],
                "event_ts": m["event_ts"],
                "movement_id": m["movement_id"],
                "line_no": m["line_no"],
                "movement_type": mtype,
                "batch_id": m["batch_id"],
                "signed_qty": str(sq),
                "unit_tp_uplift": d_str(tp_rate, 6),
                "mv_id": m["mv_id"],
            })
            if sq > ZERO:
                layers.append(
                    {
                        "layer_id": f"{m['batch_id']}#{idx}",
                        "date": str(m["posting_date"]),
                        "qty": str(sq),
                        "unit_price": d_str(tp_rate, 6),
                        "revision_id": m["mv_id"],
                    }
                )
            elif sq < ZERO:
                consumed_qty += -sq

        in_total = sum((D(l["qty"]) for l in layers), ZERO)
        out_eff = min(consumed_qty, in_total) if in_total > ZERO else ZERO
        pool_out: Dict[str, Any] = {
            "in_qty": in_total,
            "out_qty": consumed_qty,
            "movement_types": type_counts,
            "FIFO": ZERO,
            "WEIGHTED_AVG": ZERO,
            "MOVING_WEIGHTED_AVG": ZERO,
            "LIFO": ZERO,
            "FIFO_released": ZERO,
            "WEIGHTED_AVG_released": ZERO,
            "MOVING_WEIGHTED_AVG_released": ZERO,
            "LIFO_released": ZERO,
        }
        if layers and in_total > ZERO:
            for meth in ("FIFO", "WEIGHTED_AVG", "LIFO"):
                alloc = allocate_inventory_layers(
                    layers=layers,
                    consumed_qty=out_eff,
                    baseline_unit_price=ZERO,
                    method=meth,
                )
                pool_out[meth] = D(alloc["closing_tp_premium"])
                pool_out[f"{meth}_released"] = D(alloc["additional_tp_impact"])
            mwa = allocate_chronological_movements(movements=chron_movs, method="MOVING_WEIGHTED_AVG", strict_non_negative=False)
            pool_out["MOVING_WEIGHTED_AVG"] = D(mwa["closing_tp_premium"])
            pool_out["MOVING_WEIGHTED_AVG_released"] = D(mwa["released_tp_impact"])
        results[(plant_id, ipc)] = pool_out
    return results


def get_inventory_intelligence(
    *,
    period: str,
    run_id: Optional[str] = None,
    method: str = "FIFO",
    entity_id: Optional[str] = None,
    plant_id: Optional[str] = None,
    persist: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
    scope=None,
    include_evidence: bool = False,
) -> Dict[str, Any]:
    """Compute SOH layers, GIT balances, D22 dynamic FIFO/WAVG/LIFO valuation comparison, and aging summary."""
    method_u = str(method or "FIFO").upper()
    if method_u not in ("FIFO", "WEIGHTED_AVG", "MOVING_WEIGHTED_AVG", "LIFO"):
        raise ValueError(f"Unsupported inventory valuation method: {method}")

    conn = get_db_connection(db_path)
    try:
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

        soh_where = ["s.period = ?"]
        soh_params: List[Any] = [period]
        if filter_plants is not None:
            ph = ",".join("?" for _ in filter_plants)
            soh_where.append(f"s.plant_id IN ({ph})")
            soh_params.extend(filter_plants)

        soh_rows = conn.execute(
            f"""
            SELECT s.snapshot_id, s.plant_id, s.ipc, s.batch_id, s.qty, s.uom,
                   s.currency, s.value_local, s.valuation_method, s.valuation_price, s.owner_entity,
                   a.age_days AS age_days,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg
            FROM D08_stock_on_hand s
            LEFT JOIN X_inventory_aging a ON a.snapshot_id = s.snapshot_id AND a.batch_id = s.batch_id
                AND a.plant_id = s.plant_id AND a.ipc = s.ipc
            -- Each revision contributes uplift, but a stock layer contributes value and quantity once.
            LEFT JOIN (
                SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg
                FROM X_batch_tp_cost_slice GROUP BY batch_id
            ) t ON t.batch_id = s.batch_id
            WHERE {' AND '.join(soh_where)}
            ORDER BY s.qty DESC, s.plant_id, s.batch_id, s.snapshot_id
            """,
            soh_params,
        ).fetchall()

        git_rows = conn.execute(
            """
            SELECT shipment_id, line_no, ipc, from_plant, to_plant, ship_date, expected_receipt,
                   actual_receipt, qty, uom, currency, value_local, ownership_entity, status, markup_version_id
            FROM D09_goods_in_transit
            WHERE period = ?
            ORDER BY ship_date DESC
            """,
            (period,),
        ).fetchall()

        soh_total_qty = ZERO
        soh_total_val = ZERO
        soh_tp_reserve = ZERO
        aging_buckets = {"0_30": ZERO, "31_90": ZERO, "91_plus": ZERO}
        soh_items: List[Dict[str, Any]] = []
        active_run = run_id or f"RUN-INV-{period}"

        if persist:
            conn.execute("DELETE FROM finance_inventory_layers WHERE run_id = ?", (active_run,))

        if scope is not None:
            soh_rows = [r for r in soh_rows if r["owner_entity"] in scope.entities]
            git_rows = [r for r in git_rows if scope.shipment_allowed(r)]
        receipts = _receipt_evidence(conn, period, soh_rows) if include_evidence else {}

        # Dynamic FIFO / WEIGHTED_AVG / LIFO pool simulation across cumulative D22 movements
        pool_keys = sorted({(r["plant_id"], r["ipc"]) for r in soh_rows})
        d22_pools = _simulate_d22_pool_valuations(conn, period=period, pool_keys=pool_keys)
        pool_fifo_d08: Dict[tuple, Decimal] = {}
        for r in soh_rows:
            k = (r["plant_id"], r["ipc"])
            pool_fifo_d08[k] = pool_fifo_d08.get(k, ZERO) + (D(r["tp_uplift_per_kg"]) * D(r["qty"]))

        method_totals = {"FIFO": ZERO, "WEIGHTED_AVG": ZERO, "MOVING_WEIGHTED_AVG": ZERO, "LIFO": ZERO}
        method_released = {"FIFO": ZERO, "WEIGHTED_AVG": ZERO, "MOVING_WEIGHTED_AVG": ZERO, "LIFO": ZERO}
        movement_type_summary: Dict[str, int] = {}
        for pk, pdata in d22_pools.items():
            method_totals["FIFO"] += pool_fifo_d08.get(pk, pdata["FIFO"])
            method_totals["WEIGHTED_AVG"] += pdata["WEIGHTED_AVG"]
            method_totals["MOVING_WEIGHTED_AVG"] += pdata["MOVING_WEIGHTED_AVG"]
            method_totals["LIFO"] += pdata["LIFO"]
            for m_k in ("FIFO", "WEIGHTED_AVG", "MOVING_WEIGHTED_AVG", "LIFO"):
                method_released[m_k] += pdata[f"{m_k}_released"]
            for mt, cnt in pdata["movement_types"].items():
                movement_type_summary[mt] = movement_type_summary.get(mt, 0) + cnt

        aging_buckets["unknown"] = ZERO
        for r in soh_rows:
            q = D(r["qty"])
            v = D(r["value_local"])
            pk = (r["plant_id"], r["ipc"])
            raw_tp_prem = D(r["tp_uplift_per_kg"]) * q
            if method_u == "FIFO":
                tp_prem = raw_tp_prem
            else:
                pdata = d22_pools.get(pk)
                pool_d08_tp = pool_fifo_d08.get(pk, ZERO)
                target_pool_tp = pdata[method_u] if pdata else raw_tp_prem
                if pool_d08_tp > ZERO:
                    tp_prem = target_pool_tp * (raw_tp_prem / pool_d08_tp)
                else:
                    tp_prem = ZERO
            soh_total_qty += q
            soh_total_val += v
            soh_tp_reserve += tp_prem
            age = int(r["age_days"]) if r["age_days"] not in ("", None) else None
            if age is None:
                aging_buckets["unknown"] += v
            elif age <= 30:
                aging_buckets["0_30"] += v
            elif age <= 90:
                aging_buckets["31_90"] += v
            else:
                aging_buckets["91_plus"] += v

            item = {
                "plant_id": r["plant_id"],
                "entity_id": r["owner_entity"],
                "ipc": r["ipc"],
                "batch_id": r["batch_id"],
                "qty": d_str(q, 4),
                "uom": r["uom"] or "KG",
                "value_local": d_str(v, 2),
                "tp_premium_amount": d_str(tp_prem, 2),
                "age_days": age,
                "currency": r["currency"],
                "valuation_method": method_u,
            }
            if include_evidence:
                item["snapshot_method"] = r["valuation_method"]
                item["tp_uplift_per_kg"] = d_str(r["tp_uplift_per_kg"], 4)
                item["receipt_prices"] = receipts.get((r["plant_id"], r["ipc"], r["uom"], r["currency"], r["batch_id"]))
            soh_items.append(item)
            if persist:
                conn.execute(
                    """
                    INSERT INTO finance_inventory_layers (
                        layer_id, run_id, period, entity_id, plant_id, material_id, batch_id,
                        layer_type, quantity, uom, unit_cost, tp_premium_amount, currency
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'SOH', ?, ?, ?, ?, 'USD')
                    """,
                    (
                        f"SOH-{uuid.uuid4().hex[:10].upper()}",
                        active_run,
                        period,
                        r["owner_entity"],
                        r["plant_id"],
                        r["ipc"],
                        r["batch_id"],
                        item["qty"],
                        item["uom"],
                        d_str(r["valuation_price"], 4),
                        item["tp_premium_amount"],
                    ),
                )

        git_total_qty = ZERO
        git_total_val = ZERO
        git_items: List[Dict[str, Any]] = []
        for g in git_rows:
            if filter_plants is not None and g["from_plant"] not in filter_plants and g["to_plant"] not in filter_plants:
                continue
            q = D(g["qty"])
            v = D(g["value_local"])
            git_total_qty += q
            git_total_val += v
            git_items.append(
                {
                    "shipment_id": g["shipment_id"],
                    "ipc": g["ipc"],
                    "currency": g["currency"],
                    "line_no": g["line_no"],
                    "from_plant": g["from_plant"],
                    "to_plant": g["to_plant"],
                    "ownership_entity": g["ownership_entity"],
                    "status": g["status"],
                    "qty": d_str(q, 4),
                    "uom": g["uom"] or "KG",
                    "value_local": d_str(v, 2),
                    "markup_version_id": g["markup_version_id"],
                }
            )

        if persist:
            conn.commit()

        return {
            "run_id": active_run,
            "period": period,
            "valuation_method": method_u,
            "statutory_status": "ANALYTICAL_SENSITIVITY_ONLY" if method_u == "LIFO" else "IFRS_STATUTORY_ELIGIBLE",
            "method_warning": (
                "LIFO is excluded from IFRS/statutory inventory reporting and provided strictly for analytical sensitivity."
                if method_u == "LIFO"
                else None
            ),
            "currency": "USD",
            "stock_currency_valid": all(r["currency"] == "USD" for r in soh_rows),
            "transit_currency_valid": all(r["currency"] == "USD" for r in git_rows),
            "shipment_scope_limited": scope is not None,
            "soh_total_qty": d_str(soh_total_qty, 4),
            "soh_total_value": d_str(soh_total_val, 2),
            "soh_tp_premium_reserve": d_str(soh_tp_reserve, 2),
            "cogs_released_tp_impact": d_str(method_released[method_u], 2),
            "method_comparison": {
                m_k: {
                    "soh_tp_premium_reserve": d_str(method_totals[m_k], 2),
                    "cogs_released_tp_impact": d_str(method_released[m_k], 2),
                    "statutory_status": "ANALYTICAL_SENSITIVITY_ONLY" if m_k == "LIFO" else "IFRS_STATUTORY_ELIGIBLE",
                    "calculation_basis": (
                        "Transaction-by-transaction chronological moving weighted average"
                        if m_k == "MOVING_WEIGHTED_AVG"
                        else "Periodic cumulative pool weighted average"
                        if m_k == "WEIGHTED_AVG"
                        else "First-In First-Out layer stack"
                        if m_k == "FIFO"
                        else "Analytical Last-In First-Out sensitivity only"
                    ),
                }
                for m_k in ("FIFO", "MOVING_WEIGHTED_AVG", "WEIGHTED_AVG", "LIFO")
            },
            "movement_type_summary": movement_type_summary,
            "git_total_qty": d_str(git_total_qty, 4),
            "git_total_value": d_str(git_total_val, 2),
            "aging_buckets": {k: d_str(v, 2) for k, v in aging_buckets.items()},
            "soh_layers": soh_items,
            "git_shipments": git_items,
        }
    finally:
        conn.close()


def detect_inventory_exceptions_and_exclusions(
    *,
    period: str = "2025-12",
    z_threshold: float = 2.5,
    route_to_e06: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC4/5 ML/Statistical & Rule Exception Detector on Closing SOH + GIT (Rules R19, R36)."""
    import numpy as np

    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT s.snapshot_id, s.plant_id, s.ipc, s.batch_id, s.qty, s.value_local,
                   s.valuation_price, s.owner_entity, m.material_type,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg,
                   COALESCE(t.markup_version_id, 'NONE') AS markup_version_id
            FROM D08_stock_on_hand s
            LEFT JOIN D15_material_plant_master m ON m.ipc = s.ipc AND m.plant_id = s.plant_id
            LEFT JOIN (
                SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg, MAX(markup_version_id) AS markup_version_id
                FROM X_batch_tp_cost_slice GROUP BY batch_id
            ) t ON t.batch_id = s.batch_id
            WHERE s.period = ?
            """,
            (period,),
        ).fetchall()
        ic_ipcs = {r["ipc"] for r in conn.execute("SELECT DISTINCT ipc FROM D12_tp_markup_version").fetchall()}

        exceptions: List[Dict[str, Any]] = []
        unit_tps = [abs(float(r["tp_uplift_per_kg"] or 0.0)) for r in rows if float(r["tp_uplift_per_kg"] or 0.0) > 0]
        med = float(np.median(unit_tps)) if unit_tps else 0.0
        mad = float(np.median(np.abs(np.asarray(unit_tps) - med))) if unit_tps else 0.0
        scale = 1.4826 * mad if mad > 1e-6 else (float(np.std(unit_tps)) if unit_tps else 1.0)
        if scale <= 1e-6:
            scale = 1.0

        for r in rows:
            q = float(r["qty"] or 0.0)
            v = float(r["value_local"] or 0.0)
            tp_u = float(r["tp_uplift_per_kg"] or 0.0)
            ipc = r["ipc"]
            reasons: List[str] = []
            if q <= 0 or v < 0:
                reasons.append("NEGATIVE_OR_ZERO_STOCK")
            if ipc in ic_ipcs and r["markup_version_id"] == "NONE":
                reasons.append("MISSING_MARKUP_VERSION_R19")
            if ipc not in ic_ipcs and tp_u == 0:
                reasons.append("NON_TP_ORIGIN_EXCLUSION")
            z_val = abs(abs(tp_u) - med) / scale if tp_u > 0 else 0.0
            if tp_u > 0 and z_val >= z_threshold:
                reasons.append(f"STATISTICAL_IMPLAUSIBLE_TP_UPLIFT (z={z_val:.2f})")

            if reasons:
                conf = round(max(0.35, 0.92 - 0.15 * len(reasons)), 2)
                exceptions.append({
                    "snapshot_id": r["snapshot_id"],
                    "plant_id": r["plant_id"],
                    "entity_id": r["owner_entity"],
                    "ipc": ipc,
                    "batch_id": r["batch_id"],
                    "qty": round(q, 4),
                    "value_local": round(v, 2),
                    "tp_uplift_per_kg": round(tp_u, 4),
                    "z_score": round(z_val, 2),
                    "exclusion_reasons": reasons,
                    "proposed_action": "EXCLUDE_AND_REVIEW" if "NEGATIVE_OR_ZERO_STOCK" in reasons or "NON_TP_ORIGIN_EXCLUSION" in reasons else "HUMAN_REVIEW_R36",
                    "confidence": conf,
                    "rule_id": "R19",
                })

        if route_to_e06 and exceptions:
            now = datetime.now(timezone.utc).isoformat()
            for ex in [e for e in exceptions if e["proposed_action"] == "HUMAN_REVIEW_R36"][:15]:
                ex_id = f"EXC-R19-{ex['snapshot_id']}-{ex['batch_id']}"
                conn.execute(
                    """
                    INSERT OR IGNORE INTO E06_review_exception (
                        exception_id, run_id, object_type, object_id, code, severity,
                        owner_role, status, message, created_at
                    ) VALUES (?, ?, 'SOH_BATCH', ?, 'R19_SOH_EXCLUSION_REVIEW', 'MEDIUM',
                              'Finance Controller', 'OPEN', ?, ?)
                    """,
                    (
                        ex_id,
                        f"AUTO-UC4-{period}",
                        f"{ex['ipc']}@{ex['plant_id']}:{ex['batch_id']}",
                        f"UC4/5 SOH exception ({', '.join(ex['exclusion_reasons'])}). Confidence {ex['confidence']}.",
                        now,
                    ),
                )
            conn.commit()

        return {
            "rule_id": "R19",
            "period": period,
            "model": "Rule + Robust-MAD Statistical Stock Outlier Detector",
            "evaluated_soh_rows": len(rows),
            "exception_count": len(exceptions),
            "non_tp_excluded_count": sum(1 for e in exceptions if "NON_TP_ORIGIN_EXCLUSION" in e["exclusion_reasons"]),
            "statistical_outlier_count": sum(1 for e in exceptions if any("STATISTICAL" in r for r in e["exclusion_reasons"])),
            "missing_markup_count": sum(1 for e in exceptions if "MISSING_MARKUP_VERSION_R19" in e["exclusion_reasons"]),
            "exceptions": exceptions[:100],
        }
    finally:
        conn.close()
