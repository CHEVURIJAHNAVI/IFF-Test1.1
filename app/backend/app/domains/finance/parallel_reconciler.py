"""C7 / R35 Parallel Reconciliation Engine against D29_finance_parallel_result Benchmark."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.inventory.service import get_inventory_intelligence


def reconcile_parallel_benchmark(
    *,
    period: str = "2025-12",
    scope=None,
    tolerance_abs: Decimal = Decimal("1.00"),
    tolerance_pct: Decimal = Decimal("0.01"),
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Compare live deterministic engines against approved D29_finance_parallel_result per entity & component (Rule R35)."""
    conn = get_db_connection(db_path)
    try:
        d29_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT reference_id, entity_id, period, component, ipc, method,
                       amount, currency, workbook_version, cell_ref, approval_status
                FROM D29_finance_parallel_result
                WHERE period = ?
                ORDER BY entity_id, component
                """,
                (period,),
            ).fetchall()
        ]
        ent_to_plants: Dict[str, List[str]] = {}
        for org in conn.execute("SELECT DISTINCT entity_id, plant_id FROM D16_organization_master").fetchall():
            ent_to_plants.setdefault(org["entity_id"], []).append(org["plant_id"])
    finally:
        conn.close()

    if scope is not None:
        d29_rows = [r for r in d29_rows if r["entity_id"] in scope.entities]

    var_res = compute_period_manufacturing_variance(scope=scope, period=period, persist=False, db_path=db_path)
    inv_res = get_inventory_intelligence(scope=scope, period=period, method="FIFO", persist=False, db_path=db_path)
    ctry_res = compute_country_profitability_bridge(period=period, persist=False, db_path=db_path)

    # Aggregate live engine calculations by entity_id cleanly
    calc_var_by_ent: Dict[str, Decimal] = {}
    for ln in var_res.get("order_lines", []):
        pl = ln.get("plant_id")
        ent = next((e for e, pls in ent_to_plants.items() if pl in pls), pl)
        line_var = D(ln.get("price_variance", "0")) + D(ln.get("usage_variance", "0"))
        calc_var_by_ent[ent] = calc_var_by_ent.get(ent, ZERO) + line_var
    for wc in var_res.get("work_centres", []):
        pl = wc.get("plant_id")
        ent = next((e for e, pls in ent_to_plants.items() if pl in pls), pl)
        calc_var_by_ent[ent] = calc_var_by_ent.get(ent, ZERO) + D(wc.get("amount", "0"))

    calc_soh_by_ent: Dict[str, Decimal] = {}
    for s in inv_res.get("soh_layers", []):
        ent = s.get("entity_id")
        calc_soh_by_ent[ent] = calc_soh_by_ent.get(ent, ZERO) + D(s.get("value_local", "0"))

    calc_git_by_ent: Dict[str, Decimal] = {}
    for g in inv_res.get("git_shipments", []):
        ent = g.get("ownership_entity")
        calc_git_by_ent[ent] = calc_git_by_ent.get(ent, ZERO) + D(g.get("value_local", "0"))

    calc_gp_by_ent: Dict[str, Decimal] = {
        r["entity_id"]: D(r.get("reported_profit", "0")) for r in ctry_res.get("country_rows", [])
    }

    comparisons: List[Dict[str, Any]] = []
    within_count = 0
    out_count = 0

    for row in d29_rows:
        ent = row["entity_id"]
        comp = str(row["component"]).upper()
        expected = D(row["amount"])
        if comp == "VARIANCE":
            calculated = calc_var_by_ent.get(ent, ZERO)
        elif comp == "STOCK_VALUE":
            calculated = calc_soh_by_ent.get(ent, ZERO)
        elif comp == "GIT_VALUE":
            calculated = calc_git_by_ent.get(ent, ZERO)
        elif comp == "GROSS_PROFIT":
            calculated = calc_gp_by_ent.get(ent, ZERO)
        else:
            calculated = ZERO

        abs_diff = abs(calculated - expected)
        pct_diff = (abs_diff / abs(expected)) if expected != ZERO else (ZERO if abs_diff == ZERO else Decimal("1"))
        tol_ok = (abs_diff <= tolerance_abs) or (pct_diff <= tolerance_pct)
        if tol_ok:
            within_count += 1
        else:
            out_count += 1

        comparisons.append({
            "reference_id": row["reference_id"],
            "entity_id": ent,
            "component": comp,
            "expected_amount": d_str(expected, 2),
            "calculated_amount": d_str(calculated, 2),
            "absolute_diff": d_str(abs_diff, 4),
            "pct_diff": d_str(pct_diff * Decimal("100"), 4),
            "tolerance_abs": d_str(tolerance_abs, 2),
            "tolerance_pct": d_str(tolerance_pct * Decimal("100"), 2),
            "status": "WITHIN_TOLERANCE" if tol_ok else "OUT_OF_TOLERANCE",
            "workbook_version": row["workbook_version"],
            "cell_ref": row["cell_ref"],
            "owner_role": "Finance Controller",
        })

    return {
        "rule_id": "R35",
        "period": period,
        "scope_filtered": scope is not None,
        "total_rows": len(comparisons),
        "matched_within_tolerance": within_count,
        "out_of_tolerance_count": out_count,
        "all_reconciled": out_count == 0 and len(comparisons) > 0,
        "comparisons": comparisons,
    }


def evaluate_consecutive_parallel_closes(
    *,
    anchor_period: str = "2025-12",
    required_consecutive_n: int = 3,
    tolerance_abs: Decimal = Decimal("1.00"),
    tolerance_pct: Decimal = Decimal("0.01"),
    lookback_months: int = 6,
    scope=None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Rule R35: Track whether automated normalization reconciles to Finance D29 within tolerance for N consecutive closes."""
    conn = get_db_connection(db_path)
    try:
        periods = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT period FROM D29_finance_parallel_result WHERE period <= ? ORDER BY period DESC LIMIT ?",
                (anchor_period, lookback_months),
            ).fetchall()
        ]
    finally:
        conn.close()

    periods_asc = sorted(periods)
    period_results: List[Dict[str, Any]] = []
    streak = 0
    for p in periods_asc:
        r = reconcile_parallel_benchmark(
            period=p,
            scope=scope,
            tolerance_abs=tolerance_abs,
            tolerance_pct=tolerance_pct,
            db_path=db_path,
        )
        passed = bool(r["all_reconciled"])
        streak = (streak + 1) if passed else 0
        period_results.append({
            "period": p,
            "total_rows": r["total_rows"],
            "matched_within_tolerance": r["matched_within_tolerance"],
            "out_of_tolerance_count": r["out_of_tolerance_count"],
            "passed": passed,
            "running_streak": streak,
        })

    return {
        "rule_id": "R35",
        "anchor_period": anchor_period,
        "required_consecutive_n": required_consecutive_n,
        "tolerance_abs_usd": d_str(tolerance_abs, 2),
        "tolerance_pct": d_str(tolerance_pct * Decimal("100"), 2),
        "awaiting_finance_confirmation": True,
        "confirmation_note": "Required N closes and materiality tolerance must be signed off by Finance Controller before Excel cut-over.",
        "current_consecutive_streak": streak,
        "cutover_eligible": streak >= required_consecutive_n,
        "evaluated_periods": period_results,
    }
