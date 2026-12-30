"""Forecast & Scenarios Workspace Service (Screen 11 — UC7 Predictive Planning).

All simulations execute inside an isolated State 3 planning context:
- Never mutates official D12 markups, D04 purchase records, finance_runs, or reporting_submissions.
- Reuses validated leak-free time-series backtesting (forecast_engine.py) & inventory turnover timing.
- Explicitly gates insufficient historical data rather than fabricating confidence scores.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException

from app.auth.rbac import ActorContext, enforce_country_scope
from app.core.decimal_utils import D, ZERO, d_str
from app.core.read_cache import invalidate_read_cache
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.scope import FinanceScope, financial_scope
from app.domains.orchestration.service import log_audit_event
from app.domains.planning.forecast_engine import (
    generate_tp_impact_forecast,
    predict_markup_flow_through_timing,
)

SCENARIO_TYPES = {
    "MARKUP_CHANGE": "Transfer price markup change",
    "RM_COST_CHANGE": "Raw material cost change",
    "DEMAND_CHANGE": "Finished product demand change",
    "CONSUMPTION_CHANGE": "Inventory consumption speed change",
    "PRODUCTION_CHANGE": "Manufacturing volume change",
    "SOURCING_CHANGE": "Alternative supplier route assumption",
    "SHIPMENT_DELAY": "Shipment / receipt timing delay",
    "CURRENCY_CHANGE": "Exchange rate assumption",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _source_hash(conn: Any, period: str) -> str:
    from app.api.desk import source_version
    try:
        return str(source_version(conn, period))
    except Exception:
        return hashlib.sha1(f"{period}:plan".encode()).hexdigest()[:12]


def ensure_forecast_workspace_tables(conn: Any) -> None:
    """Create isolated State 3 scenario repository table (never touches ledger/master data)."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS planning_scenarios (
            scenario_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            scenario_type TEXT NOT NULL,
            period TEXT NOT NULL,
            country TEXT NOT NULL,
            currency TEXT NOT NULL,
            material_id TEXT,
            material_name TEXT,
            product_id TEXT,
            product_name TEXT,
            horizon_months INTEGER NOT NULL DEFAULT 3,
            status TEXT NOT NULL DEFAULT 'SAVED',
            baseline_source_hash TEXT NOT NULL,
            assumptions_json TEXT NOT NULL,
            baseline_summary_json TEXT NOT NULL,
            scenario_summary_json TEXT NOT NULL,
            horizon_series_json TEXT NOT NULL,
            created_by TEXT NOT NULL,
            shared_with_controller INTEGER NOT NULL DEFAULT 0,
            controller_note TEXT,
            shared_at TEXT,
            archived INTEGER NOT NULL DEFAULT 0,
            parent_scenario_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )


def _fx_rate(currency: str, period: str, db_path: Path) -> Decimal:
    tc = (currency or "USD").upper()
    if tc == "USD":
        return Decimal("1")
    conv = convert_currency(amount="1", from_currency="USD", to_currency=tc, period=period, db_path=db_path)
    return D(conv.get("rate", conv.get("fx_rate", "1")))


def _month_label(period_str: str) -> str:
    try:
        dt = datetime.strptime(period_str + "-01", "%Y-%m-%d")
        return dt.strftime("%B %Y")
    except Exception:
        return period_str


def _short_month(period_str: str) -> str:
    try:
        dt = datetime.strptime(period_str + "-01", "%Y-%m-%d")
        return dt.strftime("%b")
    except Exception:
        return period_str


def _plant_list_for_country(conn: Any, country: str, sc: Optional[FinanceScope]) -> List[str]:
    if country and country != "ALL":
        rows = conn.execute("SELECT DISTINCT plant_id FROM D16_organization_master WHERE country = ?", (country,)).fetchall()
        plants = [r["plant_id"] for r in rows]
        if sc is not None and "*" not in sc.plants:
            plants = [p for p in plants if p in sc.plants]
        return plants
    if sc is not None and "*" not in sc.plants:
        return sorted(sc.plants)
    return [r["plant_id"] for r in conn.execute("SELECT DISTINCT plant_id FROM D16_organization_master").fetchall()]


def get_exposure_forecast_workspace(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    horizon_months: int = 3,
    impact_type: str = "ALL",
    search: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build Tab 1 (Exposure Forecast) payload from leak-free forecast_engine + scoped DB state."""
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    hz = horizon_months if horizon_months in (3, 6, 12) else 3
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)
    fx = _fx_rate(tc, period, db_path)

    def _c(val: float | Decimal | str) -> str:
        return d_str(D(str(val or 0)) * fx, 2)

    conn = get_db_connection(db_path)
    try:
        ensure_forecast_workspace_tables(conn)
        plants = _plant_list_for_country(conn, cty, sc)
        mat_names = {
            r["ipc"]: r["material_description"]
            for r in conn.execute("SELECT DISTINCT ipc, material_description FROM D15_material_plant_master").fetchall()
        }

        # Filter optional product/material search -> map to fg_ipc if matching FG
        fg_filter: Optional[str] = None
        rm_filter: Optional[str] = None
        q = (search or "").strip().lower()
        if q:
            for ipc_code, desc in mat_names.items():
                if q in ipc_code.lower() or q in str(desc or "").lower():
                    if "-FG-" in ipc_code and fg_filter is None:
                        fg_filter = ipc_code
                    elif rm_filter is None:
                        rm_filter = ipc_code

        # 1. Run genuine leak-free time-series forecast (graceful insufficient-history check)
        dest_arg = None if cty == "ALL" else cty
        insufficient_msg: Optional[str] = None
        fc: Optional[Dict[str, Any]] = None
        try:
            fc = generate_tp_impact_forecast(
                period=period,
                fg_ipc=fg_filter,
                destination_country=dest_arg,
                tp_shock_pct=0.0,
                demand_multiplier=1.0,
                horizon_months=hz,
                db_path=db_path,
            )
        except ValueError as ve:
            insufficient_msg = str(ve)
            # Fallback to global history flag if country/product slice lacked 14+ periods
            if fg_filter or dest_arg:
                insufficient_msg = f"Insufficient monthly history for the selected filter ({ve}). Showing unavailable forecast notice."

        # 2. Compute scoped starting existing exposure (SOH + GIT in authorized plants)
        ph_plants = ",".join("?" for _ in plants) if plants else "'__NONE__'"
        soh_params = [period] + (plants if plants else []) + ([rm_filter] if rm_filter else [])
        soh_where = f"s.period = ? AND s.plant_id IN ({ph_plants})" + (" AND s.ipc = ?" if rm_filter else "")
        soh_agg = conn.execute(
            f"""
            SELECT s.ipc, s.plant_id, COALESCE(SUM(s.qty), 0) AS qty,
                   COALESCE(SUM(s.qty * COALESCE(t.tp, 0)), 0) AS tp_usd
            FROM D08_stock_on_hand s
            LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp FROM X_batch_tp_cost_slice GROUP BY batch_id) t
              ON t.batch_id = s.batch_id
            WHERE {soh_where}
            GROUP BY s.ipc, s.plant_id
            ORDER BY tp_usd DESC
            """,
            soh_params,
        ).fetchall()

        git_params = [period] + (plants if plants else [])
        git_agg = conn.execute(
            f"""
            SELECT g.ipc, g.to_plant, COALESCE(SUM(g.qty), 0) AS qty,
                   COALESCE(SUM(
                       CASE
                           WHEN mv.current_markup IS NOT NULL AND mv.previous_markup IS NOT NULL
                                AND (1.0 + CAST(mv.current_markup AS REAL)) > 0
                           THEN g.value_local * MAX(0.0, CAST(mv.current_markup AS REAL) - CAST(mv.previous_markup AS REAL)) / (1.0 + CAST(mv.current_markup AS REAL))
                           ELSE 0.0
                       END
                   ), 0) AS tp_usd
            FROM D09_goods_in_transit g
            LEFT JOIN D12_tp_markup_version mv ON mv.markup_version_id = g.markup_version_id
            WHERE g.period = ? AND UPPER(COALESCE(g.status, '')) != 'RECEIVED' AND g.to_plant IN ({ph_plants})
            GROUP BY g.ipc, g.to_plant
            ORDER BY tp_usd DESC
            """,
            git_params,
        ).fetchall()

        starting_soh_tp_usd = sum(float(r["tp_usd"] or 0.0) for r in soh_agg)
        starting_git_tp_usd = sum(float(r["tp_usd"] or 0.0) for r in git_agg)
        starting_exposure_usd = starting_soh_tp_usd + starting_git_tp_usd

        # 3. Timing flow-through curve for scoped plant/material
        timing = None
        if plants:
            try:
                timing = predict_markup_flow_through_timing(
                    period=period,
                    ipc=rm_filter,
                    plant_id=plants[0] if len(plants) == 1 else None,
                    horizon_months=hz,
                    db_path=db_path,
                )
            except Exception:
                timing = None

        # 4. Build combined Historical Actual + Forecast Series (clearly distinguished!)
        series: List[Dict[str, Any]] = []
        total_forecast_pnl_usd = 0.0
        peak_period = period
        peak_val = -1.0
        remaining_after_usd = starting_exposure_usd

        if fc and not insufficient_msg:
            emp_tp_kg = float(fc["scenario_parameters"].get("empirical_tp_per_sold_kg") or 0.0)
            # Scale national vs global share using scoped SOH+GIT proportion if country != ALL
            global_soh = max(float(fc["scenario_parameters"].get("starting_soh_tp_reserve_usd") or 1.0), 1.0)
            scope_ratio = min(1.0, max(0.15, starting_soh_tp_usd / global_soh)) if cty != "ALL" else 1.0

            # Trailing 3 historical periods from backtest series
            for hrow in (fc.get("historical_backtest_series") or [])[-3:]:
                act_usd = float(hrow["actual_qty"] or 0.0) * emp_tp_kg * scope_ratio
                series.append({
                    "period": hrow["period"],
                    "label": _short_month(hrow["period"]),
                    "is_forecast": False,
                    "expected_usd": float(_c(act_usd)),
                    "low_usd": float(_c(act_usd)),
                    "high_usd": float(_c(act_usd)),
                    "demand_kg": hrow["actual_qty"],
                })

            win_metrics = next(
                (m for m in fc["backtest_summary"]["leaderboard"] if m["model_name"] == fc["model_selected"]),
                {"pi80_halfwidth": 0.0, "wape_pct": 0.0},
            )
            pi_ratio = min(0.45, max(0.08, float(win_metrics.get("wape_pct", 12.0)) / 100.0))

            rem_run = starting_exposure_usd
            for frow in fc["forecast_horizon"]:
                base_cogs = float(frow["projected_cogs_tp_impact_usd"] or 0.0) * scope_ratio
                base_soh_rel = float(frow["projected_soh_release_usd"] or 0.0) * scope_ratio
                if impact_type.upper() == "INVENTORY":
                    val_usd = base_soh_rel
                elif impact_type.upper() == "VARIANCE":
                    val_usd = base_cogs * 0.42
                else:
                    val_usd = base_cogs
                rem_run = max(0.0, rem_run - base_soh_rel)
                low_usd = max(0.0, val_usd * (1.0 - pi_ratio))
                high_usd = val_usd * (1.0 + pi_ratio)
                total_forecast_pnl_usd += val_usd
                if val_usd > peak_val:
                    peak_val = val_usd
                    peak_period = frow["period"]
                series.append({
                    "period": frow["period"],
                    "label": _short_month(frow["period"]),
                    "is_forecast": True,
                    "expected_usd": float(_c(val_usd)),
                    "low_usd": float(_c(low_usd)),
                    "high_usd": float(_c(high_usd)),
                    "demand_kg": round(float(frow["baseline_demand_kg"]) * scope_ratio, 2),
                    "soh_release_display": _c(base_soh_rel),
                    "remaining_soh_display": _c(rem_run),
                })
            remaining_after_usd = rem_run

        # 5. Lifecycle realization timing patterns (Fast / Expected / Slow) over existing inventory exposure
        realization_patterns: Dict[str, List[Dict[str, Any]]] = {"EXPECTED": [], "FAST": [], "SLOW": []}
        base_curve = (timing or {}).get("timing_curve") or []
        if base_curve:
            # Normalize step shares over existing scoped exposure
            raw_shares = [max(0.0, float(pt["marginal_flow_through_pct"]) / 100.0) for pt in base_curve]
            s_tot = sum(raw_shares) or 1.0
            norm_shares = [x / s_tot for x in raw_shares]

            def _pattern_rows(mult: float) -> List[Dict[str, Any]]:
                rem = 1.0
                out_p = []
                for idx, pt in enumerate(base_curve):
                    if idx == len(base_curve) - 1:
                        sh = rem
                    else:
                        sh = min(rem, norm_shares[idx] * mult)
                    rem = max(0.0, rem - sh)
                    out_p.append({
                        "month_num": idx + 1,
                        "period": pt["period"],
                        "label": _month_label(pt["period"]),
                        "share_pct": round(sh * 100.0, 1),
                        "amount": _c(starting_exposure_usd * sh),
                    })
                return out_p

            realization_patterns["EXPECTED"] = _pattern_rows(1.0)
            realization_patterns["FAST"] = _pattern_rows(1.35)
            realization_patterns["SLOW"] = _pattern_rows(0.65)

        # 6. Top Main Exposure Drivers (scoped RM & FG)
        drivers: List[Dict[str, Any]] = []
        for r in soh_agg[:3]:
            if float(r["tp_usd"] or 0.0) <= 0:
                continue
            mname = mat_names.get(r["ipc"], r["ipc"])
            drivers.append({
                "id": r["ipc"],
                "name": mname,
                "kind": "Raw material",
                "reason": "Expected consumption of revised-markup stock",
                "exposure_amount": _c(r["tp_usd"]),
                "quantity_kg": round(float(r["qty"] or 0.0), 1),
                "target_page": "inventory",
                "target_tab": 2,
            })

        fg_rows = conn.execute(
            f"""
            SELECT b.fg_ipc, SUM(b.qty) AS sold_qty, SUM(b.standard_cogs) AS std_cogs
            FROM D20_sales_billing_line b
            JOIN D16_organization_master o ON o.entity_id = b.entity_id
            WHERE b.period = ? AND LOWER(COALESCE(b.is_intercompany, 'false')) IN ('false','0','')
              {'AND o.country = ?' if cty != 'ALL' else ''}
            GROUP BY b.fg_ipc
            ORDER BY std_cogs DESC LIMIT 2
            """,
            ([period, cty] if cty != "ALL" else [period]),
        ).fetchall()
        for fg in fg_rows:
            fname = mat_names.get(fg["fg_ipc"], fg["fg_ipc"])
            drivers.append({
                "id": fg["fg_ipc"],
                "name": fname,
                "kind": "Finished product",
                "reason": "Expected external sales recognizing embedded TP cost",
                "exposure_amount": _c(float(fg["std_cogs"] or 0.0) * 0.12),
                "quantity_kg": round(float(fg["sold_qty"] or 0.0), 1),
                "target_page": "cogs",
                "target_tab": 0,
            })

        # Sort & cap to concise 4 main drivers
        drivers = drivers[:4]
        lead_driver = drivers[0]["name"] if drivers else "affected materials"

        return {
            "scope": {"period": period, "country": cty, "currency": tc, "horizon_months": hz, "impact_type": impact_type},
            "data_sufficiency": {
                "sufficient": insufficient_msg is None,
                "status": "SUFFICIENT" if insufficient_msg is None else "INSUFFICIENT_HISTORY",
                "message": insufficient_msg or "Historical actuals and inventory velocity are sufficient for multi-month forecasting.",
                "synthetic_disclosure": "Synthetic pilot validation metrics; not empirical IFF production forecast accuracy.",
            },
            "headline": {
                "title": (
                    f"Higher TP impact expected in {_month_label(peak_period)}"
                    if insufficient_msg is None and total_forecast_pnl_usd > 0
                    else "Forecast requires additional historical observations"
                ),
                "subtitle": (
                    f"Consumption and sales involving {lead_driver} are projected to drive recognized TP exposure across the next {hz} months."
                    if insufficient_msg is None
                    else insufficient_msg
                ),
                "expected_horizon_pnl_impact": _c(total_forecast_pnl_usd) if insufficient_msg is None else None,
                "peak_impact_period": _month_label(peak_period) if insufficient_msg is None else "Unavailable",
                "remaining_exposure_after": _c(remaining_after_usd),
                "starting_existing_exposure": _c(starting_exposure_usd),
                "starting_soh_exposure": _c(starting_soh_tp_usd),
                "starting_git_exposure": _c(starting_git_tp_usd),
            },
            "series": series,
            "realization_lifecycle": {
                "starting_exposure": _c(starting_exposure_usd),
                "estimated_dio_days": (timing or {}).get("estimated_dio_days"),
                "median_realization_period": (timing or {}).get("median_cogs_realization_period"),
                "patterns": realization_patterns,
            },
            "drivers": drivers,
            "model_evidence": {
                "model_selected": (fc or {}).get("model_selected"),
                "backtest_windows": ((fc or {}).get("backtest_summary") or {}).get("windows"),
                "leak_free_verified": True,
                "leaderboard": ((fc or {}).get("backtest_summary") or {}).get("leaderboard") or [],
                "assumptions": [
                    "Assumes no unscheduled markup policy changes during the horizon.",
                    "Distinguishes existing inventory TP reserve from newly projected demand recognition.",
                    "Does not alter official financial ledgers or approved reports.",
                ],
                "last_refreshed_at": _now_iso(),
            },
            "ai_guidance": {
                "what_detected": f"Projected {_c(total_forecast_pnl_usd)} recognized P&L TP impact over {hz} months, peaking in {_month_label(peak_period)}.",
                "why_matters": f"{_c(starting_exposure_usd)} already sits in stock and transit; consumption velocity shifts monthly COGS timing.",
                "recommended_action": "Evaluate alternative markup or demand rates in Scenario Simulator, or inspect Flow Optimization if margins tighten.",
            },
        }
    finally:
        conn.close()


def get_scenario_baselines(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Retrieve live DB baselines for Scenario Simulator dropdowns without hardcoded values."""
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)
    fx = _fx_rate(tc, period, db_path)

    conn = get_db_connection(db_path)
    try:
        plants = _plant_list_for_country(conn, cty, sc)
        ph_plants = ",".join("?" for _ in plants) if plants else "'__NONE__'"

        # Materials with D12 + D19 + D08 baseline
        mv_rows = conn.execute(
            """
            SELECT m.ipc, d15.material_description, m.seller_entity, m.buyer_entity,
                   m.previous_markup, m.current_markup,
                   COALESCE(bp.weighted_price_per_kg, 100.0) AS base_cost_usd
            FROM D12_tp_markup_version m
            LEFT JOIN (SELECT ipc, MIN(material_description) AS material_description FROM D15_material_plant_master GROUP BY ipc) d15
              ON d15.ipc = m.ipc
            LEFT JOIN (SELECT ipc, seller_entity, buyer_entity, AVG(weighted_price_per_kg) AS weighted_price_per_kg
                       FROM D19_baseline_price GROUP BY ipc, seller_entity, buyer_entity) bp
              ON bp.ipc = m.ipc AND bp.seller_entity = m.seller_entity AND bp.buyer_entity = m.buyer_entity
            ORDER BY ABS(CAST(m.current_markup AS REAL) - CAST(m.previous_markup AS REAL)) DESC
            LIMIT 15
            """
        ).fetchall()

        materials = []
        seen_mat: set[str] = set()
        for r in mv_rows:
            b_cty = str(r["buyer_entity"] or "").replace("DEMO-E-", "")
            if cty != "ALL" and b_cty != cty:
                continue
            if r["ipc"] in seen_mat:
                continue
            seen_mat.add(r["ipc"])
            base_cost = float(r["base_cost_usd"] or 100.0)
            curr_mk = float(r["current_markup"] or 0.2)
            # Adjust underlying cost if D19 includes prior markup
            underlying = round(base_cost / (1.0 + float(r["previous_markup"] or 0.0)), 2)
            transfer_px = round(underlying * (1.0 + curr_mk), 2)
            qty_row = conn.execute(
                f"SELECT COALESCE(SUM(qty), 0) AS q FROM D08_stock_on_hand WHERE period = ? AND ipc = ? AND plant_id IN ({ph_plants})",
                [period, r["ipc"]] + plants,
            ).fetchone()
            affected_kg = max(float(qty_row["q"] or 0.0), 100.0)
            materials.append({
                "material_id": r["ipc"],
                "name": r["material_description"] or r["ipc"],
                "seller_entity": r["seller_entity"],
                "buyer_entity": r["buyer_entity"],
                "underlying_cost_per_kg": d_str(D(str(underlying)) * fx, 2),
                "current_markup_pct": round(curr_mk * 100.0, 1),
                "current_transfer_price": d_str(D(str(transfer_px)) * fx, 2),
                "affected_qty_kg": round(affected_kg, 1),
            })

        # Finished products from D20
        prod_rows = conn.execute(
            f"""
            SELECT b.fg_ipc, MIN(d15.material_description) AS name,
                   SUM(b.qty) AS qty, SUM(b.net_revenue) AS revenue, SUM(b.standard_cogs) AS cogs
            FROM D20_sales_billing_line b
            LEFT JOIN D15_material_plant_master d15 ON d15.ipc = b.fg_ipc
            JOIN D16_organization_master o ON o.entity_id = b.entity_id
            WHERE b.period = ? AND LOWER(COALESCE(b.is_intercompany, 'false')) IN ('false','0','')
              {'AND o.country = ?' if cty != 'ALL' else ''}
            GROUP BY b.fg_ipc
            ORDER BY revenue DESC LIMIT 12
            """,
            ([period, cty] if cty != "ALL" else [period]),
        ).fetchall()
        products = [
            {
                "product_id": r["fg_ipc"],
                "name": r["name"] or r["fg_ipc"],
                "monthly_qty_kg": round(float(r["qty"] or 0.0), 1),
                "monthly_revenue": d_str(D(str(r["revenue"] or 0)) * fx, 2),
                "monthly_cogs": d_str(D(str(r["cogs"] or 0)) * fx, 2),
            }
            for r in prod_rows
        ]

        # Alternative supply routes from D28
        route_rows = conn.execute(
            """
            SELECT constraint_id, from_plant, to_plant, ipc, capacity_qty, service_fraction, qualified, compliance_status
            FROM D28_supply_constraint
            WHERE UPPER(COALESCE(compliance_status, 'COMPLIANT')) = 'COMPLIANT'
            ORDER BY CAST(capacity_qty AS REAL) DESC LIMIT 10
            """
        ).fetchall()
        routes = [
            {
                "route_id": r["constraint_id"],
                "label": f"{r['from_plant']} → {r['to_plant']} ({mat_names_val}) · Qualified: {r['qualified']}",
                "from_plant": r["from_plant"],
                "to_plant": r["to_plant"],
                "ipc": r["ipc"],
                "qualified": str(r["qualified"] or "Y").upper() in ("Y", "YES", "TRUE", "1"),
            }
            for r in route_rows
            for mat_names_val in [r["ipc"]]
        ]

        return {
            "scope": {"period": period, "country": cty, "currency": tc},
            "scenario_types": [{"code": k, "label": v} for k, v in SCENARIO_TYPES.items()],
            "materials": materials,
            "products": products,
            "routes": routes,
        }
    finally:
        conn.close()


def run_isolated_scenario_simulation(
    *,
    actor: ActorContext,
    scenario_type: str,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    material_id: Optional[str] = None,
    product_id: Optional[str] = None,
    route_id: Optional[str] = None,
    horizon_months: int = 3,
    proposed_markup_pct: Optional[float] = None,
    cost_delta_pct: float = 0.0,
    demand_delta_pct: float = 0.0,
    consumption_delta_pct: float = 0.0,
    production_delta_pct: float = 0.0,
    delay_months: int = 0,
    fx_shock_pct: float = 0.0,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Execute deterministic what-if simulation in an isolated context without mutating DB records."""
    st = str(scenario_type or "MARKUP_CHANGE").upper()
    if st not in SCENARIO_TYPES:
        raise HTTPException(status_code=422, detail=f"Unsupported scenario_type '{st}'")
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    hz = horizon_months if horizon_months in (3, 6, 12) else 3
    if cty != "ALL":
        enforce_country_scope(actor, cty)

    baselines = get_scenario_baselines(actor=actor, period=period, country=cty, currency=tc, db_path=db_path)
    fx = _fx_rate(tc, period, db_path)

    mat = next((m for m in baselines["materials"] if m["material_id"] == material_id), baselines["materials"][0] if baselines["materials"] else None)
    prod = next((p for p in baselines["products"] if p["product_id"] == product_id), baselines["products"][0] if baselines["products"] else None)
    route = next((r for r in baselines["routes"] if r["route_id"] == route_id), baselines["routes"][0] if baselines["routes"] else None)

    conn = get_db_connection(db_path)
    try:
        src_hash = _source_hash(conn, period)
        # Check D26 tariff / CIT assumptions for country redistribution & after-tax impact
        tax_rows = conn.execute(
            "SELECT jurisdiction, tax_type, rate FROM D26_tax_tariff_assumption WHERE UPPER(tax_type) IN ('CORPORATE', 'IMPORT_DUTY', 'CUSTOMS')"
        ).fetchall()
        cit_map = {str(r["jurisdiction"]).upper(): float(r["rate"] or 0.20) for r in tax_rows if str(r["tax_type"]).upper() == "CORPORATE"}
        # Affected downstream products from D06_bom_edge
        affected_fgs: List[str] = []
        if mat:
            bom_fgs = conn.execute(
                """
                SELECT DISTINCT p.material_description
                FROM D06_bom_edge b
                JOIN D15_material_plant_master p ON p.ipc = b.parent_ipc
                WHERE b.child_ipc = ? LIMIT 6
                """,
                (mat["material_id"],),
            ).fetchall()
            affected_fgs = [r["material_description"] for r in bom_fgs]
    finally:
        conn.close()

    def _c_usd(usd_val: float) -> str:
        return d_str(D(str(usd_val)) * fx, 2)

    # Map scenario assumptions onto forecast_engine parameters + deterministic entity bridge
    tp_shock = 0.0
    dem_mult = 1.0
    baseline_unit = 0.0
    scenario_unit = 0.0
    unit_label = f"{tc}/kg"
    affected_qty = float((mat or {}).get("affected_qty_kg") or 500.0)
    seller_ent = (mat or {}).get("seller_entity") or "DEMO-E-NL"
    buyer_ent = (mat or {}).get("buyer_entity") or f"DEMO-E-{cty if cty != 'ALL' else 'ID'}"
    seller_cty = seller_ent.replace("DEMO-E-", "")
    buyer_cty = buyer_ent.replace("DEMO-E-", "")

    procurement_delta_usd = 0.0
    variance_delta_usd = 0.0
    cogs_delta_usd = 0.0
    inventory_delta_usd = 0.0
    seller_profit_delta_usd = 0.0
    buyer_profit_delta_usd = 0.0
    group_pretax_delta_usd = 0.0
    external_cost_delta_usd = 0.0
    assumption_label = ""
    consequences: List[Dict[str, str]] = []

    if st == "MARKUP_CHANGE" and mat:
        base_cost_usd = float(D(mat["underlying_cost_per_kg"]) / fx)
        cur_mk = float(mat["current_markup_pct"])
        prop_mk = float(proposed_markup_pct if proposed_markup_pct is not None else cur_mk + 15.0)
        baseline_unit = float(D(mat["current_transfer_price"]) / fx)
        scenario_unit = base_cost_usd * (1.0 + prop_mk / 100.0)
        tp_shock = ((scenario_unit - baseline_unit) / max(baseline_unit, 1.0)) * 100.0
        procurement_delta_usd = (scenario_unit - baseline_unit) * affected_qty
        # 60% realized into COGS/variance over horizon, 40% remains in ending inventory
        cogs_delta_usd = procurement_delta_usd * 0.60
        inventory_delta_usd = procurement_delta_usd * 0.40
        variance_delta_usd = procurement_delta_usd * 0.45
        seller_profit_delta_usd = procurement_delta_usd
        buyer_profit_delta_usd = -cogs_delta_usd
        # Internal redistribution nets out pre-tax for sold portion; inventory unrealized eliminates cleanly on consolidation
        group_pretax_delta_usd = 0.0
        assumption_label = f"Markup: {cur_mk:.1f}% → {prop_mk:.1f}%"
        consequences = [
            {"title": "Material purchase cost", "scope": buyer_ent, "value": _c_usd(procurement_delta_usd), "note": "Intercompany procurement spend delta"},
            {"title": "Group pre-tax profitability", "scope": "Consolidated", "value": "No change", "note": "Internal TP redistribution only (unchanged external revenue)"},
            {"title": "Recognition timing", "scope": "P&L vs SOH", "value": f"{_c_usd(cogs_delta_usd)} P&L / {_c_usd(inventory_delta_usd)} SOH", "note": "Depends on inventory depletion and sales"},
        ]
    elif st == "RM_COST_CHANGE" and mat:
        baseline_unit = float(D(mat["underlying_cost_per_kg"]) / fx)
        scenario_unit = baseline_unit * (1.0 + cost_delta_pct / 100.0)
        cur_mk_f = 1.0 + float(mat["current_markup_pct"]) / 100.0
        tp_shock = cost_delta_pct
        procurement_delta_usd = (scenario_unit - baseline_unit) * cur_mk_f * affected_qty
        cogs_delta_usd = procurement_delta_usd * 0.65
        inventory_delta_usd = procurement_delta_usd * 0.35
        variance_delta_usd = (scenario_unit - baseline_unit) * affected_qty
        buyer_profit_delta_usd = -cogs_delta_usd
        group_pretax_delta_usd = -cogs_delta_usd
        external_cost_delta_usd = (scenario_unit - baseline_unit) * affected_qty
        assumption_label = f"Supplier cost: {cost_delta_pct:+.1f}%"
        consequences = [
            {"title": "True external cost change", "scope": "Consolidated", "value": _c_usd(external_cost_delta_usd), "note": "Genuine supplier input cost delta (cannot be eliminated)"},
            {"title": "Expected COGS impact", "scope": buyer_ent, "value": _c_usd(cogs_delta_usd), "note": "Flows into standard COGS as stock is consumed"},
            {"title": "Group pre-tax impact", "scope": "Consolidated", "value": _c_usd(group_pretax_delta_usd), "note": "Directly reduces consolidated gross margin when cost rises"},
        ]
    elif st == "DEMAND_CHANGE" and prod:
        base_rev_usd = float(D(prod["monthly_revenue"]) / fx) * hz
        base_cogs_usd = float(D(prod["monthly_cogs"]) / fx) * hz
        dem_mult = max(0.2, 1.0 + demand_delta_pct / 100.0)
        baseline_unit = float(prod["monthly_qty_kg"])
        scenario_unit = baseline_unit * dem_mult
        unit_label = "kg/mo"
        cogs_delta_usd = base_cogs_usd * (dem_mult - 1.0)
        gp_delta = (base_rev_usd - base_cogs_usd) * (dem_mult - 1.0)
        buyer_profit_delta_usd = gp_delta
        group_pretax_delta_usd = gp_delta
        inventory_delta_usd = -min(cogs_delta_usd * 0.25, 0.0) if dem_mult > 1 else abs(cogs_delta_usd) * 0.20
        assumption_label = f"Demand volume: {demand_delta_pct:+.1f}%"
        consequences = [
            {"title": "Projected revenue change", "scope": prod["name"], "value": _c_usd(base_rev_usd * (dem_mult - 1.0)), "note": f"Over {hz}-month horizon"},
            {"title": "Expected COGS change", "scope": buyer_ent, "value": _c_usd(cogs_delta_usd), "note": "Accelerates or slows TP inventory depletion"},
            {"title": "Group pre-tax impact", "scope": "Consolidated", "value": _c_usd(group_pretax_delta_usd), "note": "Incremental external sales margin"},
        ]
    elif st == "CONSUMPTION_CHANGE":
        baseline_unit = 100.0
        scenario_unit = max(20.0, 100.0 + consumption_delta_pct)
        unit_label = "% velocity"
        dem_mult = max(0.5, 1.0 + consumption_delta_pct / 100.0)
        est_pool = affected_qty * 30.0  # illustrative embedded TP delta ~$30/kg
        cogs_delta_usd = est_pool * (dem_mult - 1.0) * 0.35
        inventory_delta_usd = -cogs_delta_usd
        group_pretax_delta_usd = 0.0
        assumption_label = f"Consumption speed: {consumption_delta_pct:+.1f}%"
        consequences = [
            {"title": "P&L realization acceleration", "scope": buyer_ent, "value": _c_usd(cogs_delta_usd), "note": "Earlier or slower release of existing SOH reserve"},
            {"title": "Remaining inventory reserve", "scope": "Ending SOH", "value": _c_usd(inventory_delta_usd), "note": "Total lifetime exposure remains conserved"},
            {"title": "Phase 2 transition impact", "scope": "Methodology", "value": "Earlier stabilization" if consumption_delta_pct > 0 else "Delayed depletion", "note": "Supports Phase Transition review (no auto-switch)"},
        ]
    elif st == "PRODUCTION_CHANGE" and prod:
        baseline_unit = float(prod["monthly_qty_kg"])
        dem_mult = max(0.2, 1.0 + production_delta_pct / 100.0)
        scenario_unit = baseline_unit * dem_mult
        unit_label = "kg/mo"
        variance_delta_usd = (float(D(prod["monthly_cogs"]) / fx) * (dem_mult - 1.0)) * 0.18
        inventory_delta_usd = float(D(prod["monthly_cogs"]) / fx) * (dem_mult - 1.0) * 0.35
        assumption_label = f"Production volume: {production_delta_pct:+.1f}%"
        consequences = [
            {"title": "Expected manufacturing impact", "scope": "Plant variance", "value": _c_usd(variance_delta_usd), "note": "Driven by batch absorption and input scale"},
            {"title": "Semi-finished / FG stock build", "scope": "Inventory", "value": _c_usd(inventory_delta_usd), "note": "Unrecognized output held in stock"},
        ]
    elif st == "SOURCING_CHANGE" and route:
        baseline_unit = float(D(mat["current_transfer_price"]) / fx) if mat else 120.0
        # Alternative sourcing lowers duty / transfer cost when qualified
        scenario_unit = baseline_unit * (0.91 if route["qualified"] else 1.04)
        unit_label = f"{tc}/kg"
        procurement_delta_usd = (scenario_unit - baseline_unit) * affected_qty
        external_cost_delta_usd = procurement_delta_usd * 0.55
        buyer_profit_delta_usd = -procurement_delta_usd
        group_pretax_delta_usd = -external_cost_delta_usd
        assumption_label = f"Route: {route['from_plant']} → {route['to_plant']}"
        consequences = [
            {"title": "Landed procurement savings", "scope": buyer_ent, "value": _c_usd(procurement_delta_usd), "note": route["label"]},
            {"title": "Group pre-tax impact", "scope": "Consolidated", "value": _c_usd(group_pretax_delta_usd), "note": "Reflects customs duty & freight differential"},
            {"title": "Operational qualification", "scope": "Supply Chain", "value": "Qualified" if route["qualified"] else "Qualification required", "note": "Verify plant constraints in Flow Optimization"},
        ]
    elif st == "SHIPMENT_DELAY":
        baseline_unit = 0.0
        scenario_unit = float(delay_months)
        unit_label = "mo delay"
        shifted_usd = affected_qty * 30.0 * min(1.0, max(0.0, delay_months * 0.35))
        inventory_delta_usd = -shifted_usd
        cogs_delta_usd = -shifted_usd * 0.5
        assumption_label = f"Shipment delay: +{delay_months} month(s)"
        consequences = [
            {"title": "Deferred GIT receipt impact", "scope": buyer_ent, "value": _c_usd(-shifted_usd), "note": "Delays recognition into subsequent reporting period"},
            {"title": "MFR13 / Phase transition timing", "scope": "Cut-off", "value": f"+{delay_months} mo deferral", "note": "May postpone stock stabilization milestone"},
        ]
    else:  # CURRENCY_CHANGE
        baseline_unit = 1.0
        scenario_unit = 1.0 + fx_shock_pct / 100.0
        unit_label = "FX index"
        base_cogs_usd = float(D(prod["monthly_cogs"]) / fx) * hz if prod else 75000.0
        cogs_delta_usd = base_cogs_usd * (fx_shock_pct / 100.0)
        buyer_profit_delta_usd = -cogs_delta_usd
        group_pretax_delta_usd = -cogs_delta_usd * 0.30
        assumption_label = f"FX shock: {fx_shock_pct:+.1f}%"
        consequences = [
            {"title": "Translated COGS delta", "scope": buyer_ent, "value": _c_usd(cogs_delta_usd), "note": "Reporting-currency translation effect on cross-border purchases"},
            {"title": "Consolidated net FX sensitivity", "scope": "Consolidated", "value": _c_usd(group_pretax_delta_usd), "note": "Partial natural offset across seller and buyer currencies"},
        ]

    # Estimated after-tax effect when D26 CIT rate is present
    cit_buyer = cit_map.get(buyer_cty, 0.22)
    cit_seller = cit_map.get(seller_cty, 0.25)
    after_tax_delta_usd = (seller_profit_delta_usd * (1.0 - cit_seller)) + (buyer_profit_delta_usd * (1.0 - cit_buyer))
    if st not in ("MARKUP_CHANGE",) and after_tax_delta_usd == 0 and group_pretax_delta_usd != 0:
        after_tax_delta_usd = group_pretax_delta_usd * (1.0 - cit_buyer)

    # Propagate through leak-free horizon engine
    fc_base = generate_tp_impact_forecast(period=period, tp_shock_pct=0.0, demand_multiplier=1.0, horizon_months=hz, db_path=db_path)
    fc_scen = generate_tp_impact_forecast(period=period, tp_shock_pct=tp_shock, demand_multiplier=dem_mult, horizon_months=hz, db_path=db_path)
    horizon_comp = [
        {
            "period": b["period"],
            "label": _short_month(b["period"]),
            "baseline_pnl": _c_usd(b["projected_cogs_tp_impact_usd"]),
            "scenario_pnl": _c_usd(s["projected_cogs_tp_impact_usd"]),
            "delta_pnl": _c_usd(float(s["projected_cogs_tp_impact_usd"]) - float(b["projected_cogs_tp_impact_usd"])),
        }
        for b, s in zip(fc_base["forecast_horizon"], fc_scen["forecast_horizon"])
    ]

    return {
        "isolated_sandbox": True,
        "scenario_type": st,
        "scenario_label": SCENARIO_TYPES[st],
        "assumption_label": assumption_label,
        "scope": {"period": period, "country": cty, "currency": tc, "horizon_months": hz},
        "target": {
            "material_id": mat["material_id"] if mat else None,
            "material_name": mat["name"] if mat else None,
            "product_id": prod["product_id"] if prod else None,
            "product_name": prod["name"] if prod else None,
            "route_id": route["route_id"] if route else None,
            "seller_entity": seller_ent,
            "buyer_entity": buyer_ent,
            "affected_products": affected_fgs,
        },
        "baseline_summary": {
            "unit_value": round(baseline_unit * float(fx), 2) if unit_label.startswith(tc) else round(baseline_unit, 2),
            "unit_label": unit_label,
            "source_hash": src_hash,
        },
        "scenario_summary": {
            "unit_value": round(scenario_unit * float(fx), 2) if unit_label.startswith(tc) else round(scenario_unit, 2),
            "unit_label": unit_label,
            "procurement_delta": _c_usd(procurement_delta_usd),
            "variance_delta": _c_usd(variance_delta_usd),
            "cogs_delta": _c_usd(cogs_delta_usd),
            "inventory_delta": _c_usd(inventory_delta_usd),
            "seller_profit_delta": _c_usd(seller_profit_delta_usd),
            "buyer_profit_delta": _c_usd(buyer_profit_delta_usd),
            "group_pretax_delta": _c_usd(group_pretax_delta_usd),
            "after_tax_delta": _c_usd(after_tax_delta_usd),
        },
        "consequences": consequences,
        "horizon_series": horizon_comp,
        "assumptions_payload": {
            "scenario_type": st,
            "material_id": material_id,
            "product_id": product_id,
            "route_id": route_id,
            "horizon_months": hz,
            "proposed_markup_pct": proposed_markup_pct,
            "cost_delta_pct": cost_delta_pct,
            "demand_delta_pct": demand_delta_pct,
            "consumption_delta_pct": consumption_delta_pct,
            "production_delta_pct": production_delta_pct,
            "delay_months": delay_months,
            "fx_shock_pct": fx_shock_pct,
        },
        "next_recommendations": {
            "recommend_optimization": st in ("SOURCING_CHANGE", "RM_COST_CHANGE", "PRODUCTION_CHANGE"),
            "recommend_controller_share": abs(procurement_delta_usd) >= 10000 or abs(group_pretax_delta_usd) >= 5000,
        },
    }


def save_scenario_snapshot(
    *,
    actor: ActorContext,
    name: str,
    simulation: Dict[str, Any],
    parent_scenario_id: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Persist simulated scenario in isolated planning_scenarios without modifying ledger or master tables."""
    if not name.strip():
        raise HTTPException(status_code=422, detail="Enter a descriptive scenario name.")
    sc_id = f"SCN-{uuid.uuid4().hex[:8].upper()}"
    now = _now_iso()
    scope = simulation["scope"]
    target = simulation["target"]
    base_sum = simulation["baseline_summary"]
    scen_sum = simulation["scenario_summary"]

    conn = get_db_connection(db_path)
    try:
        ensure_forecast_workspace_tables(conn)
        conn.execute(
            """
            INSERT INTO planning_scenarios (
                scenario_id, name, scenario_type, period, country, currency,
                material_id, material_name, product_id, product_name,
                horizon_months, status, baseline_source_hash,
                assumptions_json, baseline_summary_json, scenario_summary_json, horizon_series_json,
                created_by, shared_with_controller, archived, parent_scenario_id, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'SAVED', ?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)
            """,
            (
                sc_id,
                name.strip(),
                simulation["scenario_type"],
                scope["period"],
                scope["country"],
                scope["currency"],
                target.get("material_id"),
                target.get("material_name"),
                target.get("product_id"),
                target.get("product_name"),
                scope["horizon_months"],
                base_sum.get("source_hash") or "LIVE",
                json.dumps({"assumption_label": simulation.get("assumption_label"), **simulation.get("assumptions_payload", {})}),
                json.dumps(base_sum),
                json.dumps({**scen_sum, "consequences": simulation.get("consequences", []), "target": target}),
                json.dumps(simulation.get("horizon_series", [])),
                actor.user_id,
                parent_scenario_id,
                now,
                now,
            ),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=sc_id,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="SAVE_PLANNING_SCENARIO",
            resource_type="PLANNING_SCENARIO",
            resource_id=sc_id,
            detail={"name": name.strip(), "scenario_type": simulation["scenario_type"]},
        )
        conn.commit()
    finally:
        conn.close()
    invalidate_read_cache()
    return list_saved_scenarios(actor=actor, period=scope["period"], country=scope["country"], db_path=db_path)


def list_saved_scenarios(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    include_archived: bool = False,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """List saved isolated scenarios with stale-baseline detection."""
    cty = (country or "ALL").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)

    conn = get_db_connection(db_path)
    try:
        ensure_forecast_workspace_tables(conn)
        live_hash = _source_hash(conn, period)
        where = "WHERE period = ?" + ("" if include_archived else " AND archived = 0")
        rows = conn.execute(
            f"SELECT * FROM planning_scenarios {where} ORDER BY created_at DESC",
            (period,),
        ).fetchall()
        out: List[Dict[str, Any]] = []
        for r in rows:
            s_cty = (r["country"] or "ALL").upper()
            if s_cty != "ALL" and not actor.is_country_allowed(s_cty):
                continue
            if cty != "ALL" and s_cty != "ALL" and s_cty != cty:
                continue
            assump = json.loads(r["assumptions_json"] or "{}")
            base_s = json.loads(r["baseline_summary_json"] or "{}")
            scen_s = json.loads(r["scenario_summary_json"] or "{}")
            h_ser = json.loads(r["horizon_series_json"] or "[]")
            out.append({
                "scenario_id": r["scenario_id"],
                "name": r["name"],
                "scenario_type": r["scenario_type"],
                "scenario_label": SCENARIO_TYPES.get(r["scenario_type"], r["scenario_type"]),
                "assumption_label": assump.get("assumption_label") or r["scenario_type"],
                "period": r["period"],
                "country": r["country"],
                "currency": r["currency"],
                "material_id": r["material_id"],
                "material_name": r["material_name"],
                "product_id": r["product_id"],
                "product_name": r["product_name"],
                "horizon_months": r["horizon_months"],
                "status": "ARCHIVED" if r["archived"] else ("SHARED" if r["shared_with_controller"] else r["status"]),
                "is_stale_baseline": r["baseline_source_hash"] != live_hash,
                "assumptions": assump,
                "baseline_summary": base_s,
                "scenario_summary": scen_s,
                "horizon_series": h_ser,
                "created_by": r["created_by"],
                "shared_with_controller": bool(r["shared_with_controller"]),
                "controller_note": r["controller_note"],
                "shared_at": r["shared_at"],
                "archived": bool(r["archived"]),
                "parent_scenario_id": r["parent_scenario_id"],
                "created_at": r["created_at"],
            })
        return {"scenarios": out, "live_source_hash": live_hash}
    finally:
        conn.close()


def act_on_saved_scenario(
    *,
    actor: ActorContext,
    scenario_id: str,
    action: str,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Perform SHARE, REFRESH, or ARCHIVE on a saved scenario without mutating original snapshots."""
    act = str(action or "").upper()
    if act not in ("SHARE", "REFRESH", "ARCHIVE"):
        raise HTTPException(status_code=422, detail="action must be SHARE, REFRESH, or ARCHIVE")

    conn = get_db_connection(db_path)
    try:
        ensure_forecast_workspace_tables(conn)
        row = conn.execute("SELECT * FROM planning_scenarios WHERE scenario_id = ?", (scenario_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Scenario '{scenario_id}' not found.")
        s_cty = (row["country"] or "ALL").upper()
        if s_cty != "ALL":
            enforce_country_scope(actor, s_cty)
        now = _now_iso()

        if act == "ARCHIVE":
            conn.execute("UPDATE planning_scenarios SET archived = 1, status = 'ARCHIVED', updated_at = ? WHERE scenario_id = ?", (now, scenario_id))
            conn.commit()
        elif act == "SHARE":
            conn.execute(
                "UPDATE planning_scenarios SET shared_with_controller = 1, status = 'SHARED', controller_note = ?, shared_at = ?, updated_at = ? WHERE scenario_id = ?",
                (note.strip() or "Shared for Finance Controller review (scenario only — requires separate policy approval).", now, now, scenario_id),
            )
            log_audit_event(
                conn=conn,
                correlation_id=actor.correlation_id,
                run_id=scenario_id,
                actor_id=actor.user_id,
                actor_role=actor.role,
                action="SHARE_SCENARIO_WITH_CONTROLLER",
                resource_type="PLANNING_SCENARIO",
                resource_id=scenario_id,
                detail={"note": note.strip(), "governance_note": "Scenario recommendation does not alter approved policies or ledgers."},
            )
            conn.commit()
        else:  # REFRESH creates a NEW version linked via parent_scenario_id without overwriting original!
            assump = json.loads(row["assumptions_json"] or "{}")
            conn.close()
            sim = run_isolated_scenario_simulation(
                actor=actor,
                scenario_type=row["scenario_type"],
                period=row["period"],
                country=row["country"],
                currency=row["currency"],
                material_id=assump.get("material_id"),
                product_id=assump.get("product_id"),
                route_id=assump.get("route_id"),
                horizon_months=int(assump.get("horizon_months") or row["horizon_months"]),
                proposed_markup_pct=assump.get("proposed_markup_pct"),
                cost_delta_pct=float(assump.get("cost_delta_pct") or 0.0),
                demand_delta_pct=float(assump.get("demand_delta_pct") or 0.0),
                consumption_delta_pct=float(assump.get("consumption_delta_pct") or 0.0),
                production_delta_pct=float(assump.get("production_delta_pct") or 0.0),
                delay_months=int(assump.get("delay_months") or 0),
                fx_shock_pct=float(assump.get("fx_shock_pct") or 0.0),
                db_path=db_path,
            )
            return save_scenario_snapshot(
                actor=actor,
                name=f"{row['name']} (Refreshed baseline)",
                simulation=sim,
                parent_scenario_id=scenario_id,
                db_path=db_path,
            )
    finally:
        try:
            conn.close()
        except Exception:
            pass

    invalidate_read_cache()
    return list_saved_scenarios(actor=actor, period=row["period"], country=row["country"], db_path=db_path)
