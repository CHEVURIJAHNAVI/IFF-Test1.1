"""C4 - Deterministic Manufacturing Variance, Cost/Markup Decomposition & GL 4010000 Tie-Out."""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from app.core.decimal_utils import D, ONE, ZERO, d_str, q_precision
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection

TWO = Decimal("2")


def decompose_cost_vs_markup(
    *,
    c0: Any,
    m0: Any,
    c1: Any,
    m1: Any,
    qty: Any = "1",
    mode: str = "cost_first",
) -> Dict[str, Any]:
    """Decompose TP delta into cost_component vs markup_component cleanly in Decimal (G02 / R07).
    G02 check: c0=100, m0=0.20, c1=120, m1=0.25 => p0=120, p1=150, delta=30:
      - cost_first: cost=24.00, markup=6.00
      - markup_first: cost=25.00, markup=5.00
      - symmetric: cost=24.50, markup=5.50
    """
    dc0, dm0, dc1, dm1, dqty = D(c0), D(m0), D(c1), D(m1), D(qty)
    p0 = dc0 * (ONE + dm0)
    p1 = dc1 * (ONE + dm1)
    total_delta = (p1 - p0) * dqty

    if mode == "cost_first":
        cost_part = (dc1 - dc0) * (ONE + dm0) * dqty
        markup_part = dc1 * (dm1 - dm0) * dqty
    elif mode == "markup_first":
        markup_part = dc0 * (dm1 - dm0) * dqty
        cost_part = (dc1 - dc0) * (ONE + dm1) * dqty
    elif mode == "symmetric":
        mid_m = (dm0 + dm1) / TWO
        mid_c = (dc0 + dc1) / TWO
        cost_part = (dc1 - dc0) * (ONE + mid_m) * dqty
        markup_part = mid_c * (dm1 - dm0) * dqty
    else:
        raise ValueError(f"Unsupported decomposition mode: {mode}")

    reconciled = q_precision(cost_part + markup_part - total_delta) == ZERO
    return {
        "mode": mode,
        "p0": d_str(p0, 4),
        "p1": d_str(p1, 4),
        "total_delta": d_str(total_delta, 2),
        "cost_component": d_str(cost_part, 2),
        "markup_component": d_str(markup_part, 2),
        "reconciled": reconciled,
    }


def split_price_vs_usage_variance(
    *,
    planned_qty: Any,
    actual_qty: Any,
    std_unit_cost: Any,
    actual_unit_cost: Any,
    basis: str = "actual_qty",
) -> Dict[str, Any]:
    """Decompose total material variance (actual_qty*actual_cost - planned_qty*std_cost) (G01 / G04 / R08).
    G04 check: planned_qty=10, std_cost=120, actual_qty=12, actual_cost=150 => total=600:
      - actual_qty basis: price=360.00, usage=240.00
      - planned_qty basis: price=300.00, usage=300.00
      - symmetric basis: price=330.00, usage=270.00
    """
    qp, qa, ps, pa = D(planned_qty), D(actual_qty), D(std_unit_cost), D(actual_unit_cost)
    total = (qa * pa) - (qp * ps)

    if basis == "actual_qty":
        price_var = (pa - ps) * qa
        usage_var = (qa - qp) * ps
    elif basis == "planned_qty":
        price_var = (pa - ps) * qp
        usage_var = (qa - qp) * pa
    elif basis == "symmetric":
        price_var = (pa - ps) * ((qa + qp) / TWO)
        usage_var = (qa - qp) * ((pa + ps) / TWO)
    else:
        raise ValueError(f"Unsupported variance basis: {basis}")

    return {
        "basis": basis,
        "total_variance": d_str(total, 2),
        "price_variance": d_str(price_var, 2),
        "usage_variance": d_str(usage_var, 2),
        "reconciled": q_precision(price_var + usage_var - total) == ZERO,
    }


def compute_period_manufacturing_variance(
    *,
    period: str,
    run_id: Optional[str] = None,
    variance_basis: str = "actual_qty",
    decomposition_mode: str = "cost_first",
    entity_id: Optional[str] = None,
    plant_id: Optional[str] = None,
    persist: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
    scope=None,
    include_evidence: bool = False,
) -> Dict[str, Any]:
    """Compute variance across D03 process orders & X_workcentre_activity and tie out to D01 & D02 GL 4010000."""
    conn = get_db_connection(db_path)
    try:
        # Resolve plant filter from entity if given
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

        where_d03 = ["substr(COALESCE(finish_ts, start_ts), 1, 7) = ?"]
        params: List[Any] = [period]
        if filter_plants is not None:
            ph = ",".join("?" for _ in filter_plants)
            where_d03.append(f"plant_id IN ({ph})")
            params.extend(filter_plants)

        po_rows = conn.execute(
            f"""
            SELECT order_id, component_line, plant_id, output_ipc, component_ipc,
                   planned_qty, actual_qty, input_uom, standard_unit_cost, actual_unit_cost,
                   currency, conversion_cost_order, input_batch_id
            FROM D03_process_order_component
            WHERE {' AND '.join(where_d03)}
            """,
            params,
        ).fetchall()

        # Check purchase history markup versions by input_batch_id for TP attribution
        batch_tp = {
            r["batch_id"]: D(r["tp_uplift_per_kg"])
            for r in conn.execute("SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id").fetchall()
        }

        # Read D01 recorded categories & D02 GL 4010000 for tie-out
        d01_where = ["period = ?"]
        d01_params: List[Any] = [period]
        if filter_plants is not None:
            ph = ",".join("?" for _ in filter_plants)
            d01_where.append(f"plant_id IN ({ph})")
            d01_params.extend(filter_plants)

        d01_rows = conn.execute(
            f"SELECT variance_id, company_code, plant_id, ipc, order_id, variance_type, account_code, amount_local, currency, source_doc_id FROM D01_manufacturing_variance WHERE {' AND '.join(d01_where)}",
            d01_params,
        ).fetchall()

        d02_rows = conn.execute(
            "SELECT gl_id, company_code, account_code, net_amount, currency FROM D02_gl_variance WHERE period = ?",
            (period,),
        ).fetchall()
        # GL is posted by company, so partial plant access cannot establish a tie-out.
        d02_rows = [r for r in d02_rows if str(r["account_code"]) == "4010000"
                    and (scope is None or (scope.complete_companies and r["company_code"] in scope.companies))]
        available = bool(d02_rows and d01_rows)

        wc_rows = conn.execute(
            "SELECT order_id, plant_id, workcentre_variance, standard_conversion_cost, actual_conversion_cost FROM X_workcentre_activity WHERE period = ?",
            (period,),
        ).fetchall()

        # Compute deterministic categories independently
        cat_totals: Dict[str, Decimal] = {
            "RM_PRICE": ZERO,
            "RM_USAGE": ZERO,
            "WORK_CENTRE": ZERO,
            "OTHER": ZERO,
            "TP_RELATED": ZERO,
            "UNRESOLVED": ZERO,
        }
        line_items: List[Dict[str, Any]] = []

        for r in po_rows:
            split = split_price_vs_usage_variance(
                planned_qty=r["planned_qty"],
                actual_qty=r["actual_qty"],
                std_unit_cost=r["standard_unit_cost"],
                actual_unit_cost=r["actual_unit_cost"],
                basis=variance_basis,
            )
            p_var = D(split["price_variance"])
            u_var = D(split["usage_variance"])
            qa = D(r["actual_qty"])
            tp_per_kg = batch_tp.get(r["input_batch_id"], ZERO)
            tp_rel = min(abs(p_var), tp_per_kg * qa) if p_var > ZERO and tp_per_kg > ZERO else ZERO
            if p_var < ZERO and tp_per_kg > ZERO:
                tp_rel = -min(abs(p_var), tp_per_kg * qa)

            cat_totals["RM_PRICE"] += p_var
            cat_totals["RM_USAGE"] += u_var
            cat_totals["TP_RELATED"] += tp_rel

            line_items.append(
                {
                    "order_id": r["order_id"],
                    "plant_id": r["plant_id"],
                    "output_ipc": r["output_ipc"],
                    "component_ipc": r["component_ipc"],
                    "planned_qty": d_str(r["planned_qty"], 4),
                    "actual_qty": d_str(r["actual_qty"], 4),
                    "std_unit_cost": d_str(r["standard_unit_cost"], 4),
                    "actual_unit_cost": d_str(r["actual_unit_cost"], 4),
                    "price_variance": split["price_variance"],
                    "usage_variance": split["usage_variance"],
                    "tp_related_component": d_str(tp_rel, 2),
                    "non_tp_price_variance": d_str(p_var - tp_rel, 2),
                    "basis": variance_basis,
                    "source_references": [r["order_id"], r["input_batch_id"] or "NO_BATCH"],
                }
            )

        for w in wc_rows:
            if filter_plants is not None and w["plant_id"] not in filter_plants:
                continue
            cat_totals["WORK_CENTRE"] += D(w["workcentre_variance"])

        # D01 recorded total vs D02 GL 4010000
        d01_by_cat: Dict[str, Decimal] = {}
        d01_total = ZERO
        for d1 in d01_rows:
            vtype = str(d1["variance_type"] or "UNRESOLVED").upper()
            amt = D(d1["amount_local"])
            d01_by_cat[vtype] = d01_by_cat.get(vtype, ZERO) + amt
            d01_total += amt
            if vtype in ("OTHER", "UNRESOLVED"):
                cat_totals[vtype] += amt

        pol_row = conn.execute("SELECT policy_value FROM config_policies WHERE policy_key = 'gl_tie_tolerance_usd'").fetchone()
        tol = D(pol_row["policy_value"]) if pol_row else Decimal("1.00")

        gl_4010000_total = sum((D(r["net_amount"]) for r in d02_rows if str(r["account_code"]) == "4010000"), ZERO)
        computed_total = cat_totals["RM_PRICE"] + cat_totals["RM_USAGE"] + cat_totals["WORK_CENTRE"] + cat_totals["OTHER"] + cat_totals["UNRESOLVED"]
        unresolved_before_gl = cat_totals["UNRESOLVED"]
        gl_diff = gl_4010000_total - d01_total
        computed_vs_gl_diff = computed_total - gl_4010000_total
        computed_vs_d01_diff = computed_total - d01_total
        gl_reconciled = available and abs(gl_diff) <= tol and abs(computed_vs_gl_diff) <= tol
        if available and not gl_reconciled:
            cat_totals["UNRESOLVED"] += gl_diff

        # Compare only the two posting sources. A missing side is not a zero posting.
        companies = []
        if include_evidence:
            amounts = {}
            for rows, side, field in ((d01_rows, "recorded", "amount_local"), (d02_rows, "ledger", "net_amount")):
                for row in rows:
                    pair = amounts.setdefault(row["company_code"], {})
                    pair[side] = pair.get(side, ZERO) + D(row[field])
            for company, pair in amounts.items():
                companies.append({
                    "company_code": company,
                    **{key: d_str(amount, 2) for key, amount in pair.items()},
                    "difference": d_str(pair["ledger"] - pair["recorded"], 2) if len(pair) == 2 else None,
                })

        active_run = run_id or f"RUN-VAR-{period}"
        if persist:
            conn.execute("DELETE FROM finance_variance_results WHERE run_id = ?", (active_run,))
            for cat, amt in cat_totals.items():
                conn.execute(
                    """
                    INSERT INTO finance_variance_results (
                        id, run_id, period, entity_id, plant_id, material_id, process_order_id,
                        variance_category, amount, currency, cost_component, markup_component,
                        source_references_json, calculation_method
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'USD', ?, ?, ?, ?)
                    """,
                    (
                        f"VAR-{uuid.uuid4().hex[:10].upper()}",
                        active_run,
                        period,
                        entity_id or "ALL",
                        plant_id or "ALL",
                        "ALL",
                        "AGG",
                        cat,
                        d_str(amt, 2),
                        d_str(amt if cat != "TP_RELATED" else ZERO, 2),
                        d_str(amt if cat == "TP_RELATED" else ZERO, 2),
                        json.dumps([f"D03:{period}", f"D01:{period}", "D02:4010000"]),
                        f"basis={variance_basis};decomp={decomposition_mode}",
                    ),
                )
            conn.commit()

        return {
            "run_id": active_run,
            "period": period,
            "variance_basis": variance_basis,
            "decomposition_mode": decomposition_mode,
            "currency": "USD",
            "categories": {k: d_str(v, 2) for k, v in cat_totals.items()},
            "unresolved_before_gl": d_str(unresolved_before_gl, 2),
            "computed_total_variance": d_str(computed_total, 2),
            "d01_recorded_total": d_str(d01_total, 2),
            "d01_by_category": {k: d_str(v, 2) for k, v in sorted(d01_by_cat.items())},
            "gl_4010000_total": d_str(gl_4010000_total, 2) if d02_rows else None,
            "gl_reconciliation_diff": d_str(gl_diff, 2) if available else None,
            "computed_vs_gl_diff": d_str(computed_vs_gl_diff, 2) if available else None,
            "computed_vs_d01_diff": d_str(computed_vs_d01_diff, 2) if d01_rows else None,
            "gl_reconciled": gl_reconciled,
            "gl_available": available,
            "gl_tolerance": d_str(tol, 2),
            "recorded_count": len(d01_rows),
            "order_count": len(line_items),
            "distinct_order_count": len({r["order_id"] for r in line_items}),
            "order_lines": line_items,
            "work_centres": [{"plant_id": r["plant_id"], "order_id": r["order_id"],
                              "amount": d_str(D(r["workcentre_variance"]), 2)}
                             for r in wc_rows if filter_plants is None or r["plant_id"] in filter_plants],
            "source_references": [f"D03({len(po_rows)} rows)", f"D01({len(d01_rows)} rows)", f"D02({len(d02_rows)} rows)"],
            **({"company_comparison": companies} if include_evidence else {}),
            "recorded_references": [dict(r) for r in d01_rows[:None if include_evidence else 50]],
            "ledger_references": [dict(r) for r in d02_rows[:None if include_evidence else 50]],
        }
    finally:
        conn.close()


def detect_variance_anomalies(
    *,
    period: str = "2025-12",
    z_threshold: float = 2.0,
    top_k: int = 15,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC2/3 Multivariate Statistical & Robust MAD Outlier Scoring across D03 process order consumption lines."""
    import numpy as np

    conn = get_db_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT c.order_id, c.plant_id, c.output_ipc, c.component_ipc, c.input_batch_id,
                   c.planned_qty, c.actual_qty, c.standard_unit_cost, c.actual_unit_cost,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg
            FROM D03_process_order_component c
            LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
              ON t.batch_id = c.input_batch_id
            WHERE substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ?
            """,
            (period,),
        ).fetchall()
        if not rows:
            return {"period": period, "evaluated_orders": 0, "anomaly_count": 0, "anomalies": []}

        feats = []
        meta = []
        for r in rows:
            pq = float(r["planned_qty"] or 0.0)
            aq = float(r["actual_qty"] or 0.0)
            sc = float(r["standard_unit_cost"] or 0.0)
            ac = float(r["actual_unit_cost"] or 0.0)
            tp = float(r["tp_uplift_per_kg"] or 0.0)
            price_var = (ac - sc) * aq
            usage_var = (aq - pq) * sc
            non_tp_price_var = ((ac - sc) - tp) * aq
            tot_abs = abs(price_var) + abs(usage_var)
            feats.append([abs(price_var), abs(usage_var), abs(non_tp_price_var), tot_abs])
            meta.append({
                "order_id": r["order_id"],
                "plant_id": r["plant_id"],
                "output_ipc": r["output_ipc"],
                "component_ipc": r["component_ipc"],
                "price_variance": round(price_var, 2),
                "usage_variance": round(usage_var, 2),
                "non_tp_price_variance": round(non_tp_price_var, 2),
                "tp_component_variance": round(tp * aq, 2),
                "total_abs_variance": round(tot_abs, 2),
            })

        arr = np.asarray(feats, dtype=float)
        med = np.median(arr, axis=0)
        mad = np.median(np.abs(arr - med), axis=0)
        std = np.std(arr, axis=0)
        scale = np.where(mad > 1e-6, 1.4826 * mad, np.where(std > 1e-6, std, 1.0))
        z_mat = (arr - med) / scale
        # Multivariate composite anomaly score (L2 norm of positive excess z-scores)
        composite = np.sqrt(np.sum(np.maximum(z_mat, 0.0) ** 2, axis=1))

        scored: List[Dict[str, Any]] = []
        for idx, item in enumerate(meta):
            sc_val = float(composite[idx])
            is_anom = sc_val >= z_threshold
            drivers = []
            if float(z_mat[idx, 0]) >= 1.5:
                drivers.append(f"Price spike z={float(z_mat[idx, 0]):.2f}")
            if float(z_mat[idx, 1]) >= 1.5:
                drivers.append(f"Usage/yield spike z={float(z_mat[idx, 1]):.2f}")
            if float(z_mat[idx, 2]) >= 1.5:
                drivers.append(f"Underlying non-TP cost jump z={float(z_mat[idx, 2]):.2f}")
            scored.append(
                item
                | {
                    "anomaly_score": round(sc_val, 3),
                    "z_price": round(float(z_mat[idx, 0]), 2),
                    "z_usage": round(float(z_mat[idx, 1]), 2),
                    "z_non_tp": round(float(z_mat[idx, 2]), 2),
                    "is_anomaly": bool(is_anom),
                    "severity": "HIGH" if sc_val >= 3.5 else ("MEDIUM" if is_anom else "LOW"),
                    "drivers": drivers or ["Within statistical baseline"],
                }
            )

        anomalies = sorted((s for s in scored if s["is_anomaly"]), key=lambda x: x["anomaly_score"], reverse=True)
        return {
            "period": period,
            "model": "Robust-MAD Multivariate Z-Score Outlier Detector",
            "z_threshold": z_threshold,
            "evaluated_lines": len(scored),
            "anomaly_count": len(anomalies),
            "anomalies": anomalies[:top_k],
        }
    finally:
        conn.close()
