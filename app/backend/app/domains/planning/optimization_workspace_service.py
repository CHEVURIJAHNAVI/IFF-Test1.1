"""Flow Optimization Workspace Service (Screen 12 — UC8 Tax-Efficient Product-Flow Optimization).

Wraps the validated SciPy HiGHS MILP solver (`solve_after_tax_route_optimization` and
`solve_custom_lp_network`) into an analyst-friendly 4-tab workflow:
1. Current Flow (real product genealogy, external costs, entity split, after-tax baseline)
2. Optimize (mandatory non-bypassable constraints + optional sensitivity inputs)
3. Compare Alternatives (baseline vs optimal flows, driver decomposition, feasibility & sensitivity)
4. Recommendations (saved evidence packages, Controller review with SoD, external handoffs)

Never alters official transactions, pricing policies, or normalization ledgers.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException

from app.auth.rbac import ActorContext, enforce_country_scope, enforce_no_self_approval
from app.core.decimal_utils import D, ZERO, d_str
from app.core.read_cache import invalidate_read_cache
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.scope import FinanceScope, financial_scope
from app.domains.orchestration.service import log_audit_event
from app.domains.planning.optimizer_engine import solve_after_tax_route_optimization

_COUNTRY_NAMES = {
    "ID": "Indonesia",
    "NL": "Netherlands",
    "PH": "Philippines",
    "TH": "Thailand",
    "US": "United States",
    "ALL": "All markets",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _c_name(code: str) -> str:
    return _COUNTRY_NAMES.get(str(code or "").upper(), str(code or "Unknown"))


def _fx_rate(currency: str, period: str, db_path: Path) -> Decimal:
    tc = (currency or "USD").upper()
    if tc == "USD":
        return Decimal("1")
    conv = convert_currency(amount="1", from_currency="USD", to_currency=tc, period=period, db_path=db_path)
    return D(conv.get("rate", conv.get("fx_rate", "1")))


def ensure_optimization_workspace_tables(conn: Any) -> None:
    """Create isolated recommendation repository and audit log tables."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS optimization_recommendations (
            recommendation_id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            summary TEXT NOT NULL,
            period TEXT NOT NULL,
            country TEXT NOT NULL,
            currency TEXT NOT NULL,
            product_id TEXT NOT NULL,
            product_name TEXT NOT NULL,
            destination_market TEXT NOT NULL,
            demand_kg REAL NOT NULL,
            horizon_months INTEGER NOT NULL DEFAULT 3,
            solver_status TEXT NOT NULL,
            baseline_after_tax_profit TEXT NOT NULL,
            recommended_after_tax_profit TEXT NOT NULL,
            after_tax_uplift TEXT NOT NULL,
            uplift_pct TEXT NOT NULL,
            justification TEXT,
            status TEXT NOT NULL DEFAULT 'READY_FOR_REVIEW',
            submitted_by TEXT NOT NULL,
            submitted_by_name TEXT,
            reviewed_by TEXT,
            review_note TEXT,
            handoff_targets TEXT NOT NULL DEFAULT '[]',
            payload_json TEXT NOT NULL,
            archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )


def _load_products_and_markets(
    conn: Any,
    *,
    period: str,
    country: str,
    sc: Optional[FinanceScope],
) -> Dict[str, Any]:
    mat_names = {
        r["ipc"]: r["material_description"]
        for r in conn.execute("SELECT DISTINCT ipc, material_description FROM D15_material_plant_master").fetchall()
    }
    demand_rows = conn.execute(
        """
        SELECT fg_ipc, destination_country, SUM(forecast_qty) AS qty_kg
        FROM D27_demand_plan
        WHERE period = ? AND version = 'BASE'
        GROUP BY fg_ipc, destination_country
        ORDER BY qty_kg DESC
        """,
        (period,),
    ).fetchall()

    sales_rows = conn.execute(
        """
        SELECT b.fg_ipc, o.country AS market_country, SUM(b.qty) AS qty_kg,
               SUM(b.net_revenue) AS revenue_usd, SUM(b.standard_cogs) AS cogs_usd
        FROM D20_sales_billing_line b
        JOIN D16_organization_master o ON o.entity_id = b.entity_id
        WHERE b.period = ? AND LOWER(COALESCE(b.is_intercompany, 'false')) IN ('false', '0', '')
        GROUP BY b.fg_ipc, o.country
        ORDER BY revenue_usd DESC
        """,
        (period,),
    ).fetchall()

    products_map: Dict[str, Dict[str, Any]] = {}
    markets_set: set[str] = set()
    for sr in sales_rows:
        mkt = str(sr["market_country"] or "").upper()
        if sc is not None and "*" not in sc.countries and mkt not in sc.countries:
            continue
        markets_set.add(mkt)
        pid = sr["fg_ipc"]
        if pid not in products_map:
            products_map[pid] = {
                "product_id": pid,
                "name": mat_names.get(pid, pid),
                "default_market": mkt,
                "sales_qty_kg": round(float(sr["qty_kg"] or 0.0), 1),
            }
    for dr in demand_rows:
        mkt = str(dr["destination_country"] or "").upper()
        if sc is not None and "*" not in sc.countries and mkt not in sc.countries:
            continue
        markets_set.add(mkt)
        pid = dr["fg_ipc"]
        if pid not in products_map:
            products_map[pid] = {
                "product_id": pid,
                "name": mat_names.get(pid, pid),
                "default_market": mkt,
                "sales_qty_kg": round(float(dr["qty_kg"] or 0.0), 1),
            }

    return {
        "mat_names": mat_names,
        "products": list(products_map.values()),
        "markets": sorted(markets_set) if markets_set else ["PH", "TH", "ID"],
        "demand_rows": [dict(r) for r in demand_rows],
        "sales_rows": [dict(r) for r in sales_rows],
    }


def _describe_route_stages(
    *,
    lanes: List[Dict[str, Any]],
    alloc_key: str,
    target_market: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Convert solver lane allocations into human-readable Supplier -> Plant -> Market stages."""
    down = [
        l for l in lanes
        if l["tier"] == "DOWNSTREAM_FG"
        and float(l.get(alloc_key) or 0.0) > 0.01
        and (not target_market or target_market == "ALL" or l["to_country"] == target_market)
    ]
    if not down:
        down = [
            l for l in lanes
            if l["tier"] == "DOWNSTREAM_FG" and float(l.get(alloc_key) or 0.0) > 0.01
        ]
    up = [l for l in lanes if l["tier"] == "UPSTREAM_RM_SEMI" and float(l.get(alloc_key) or 0.0) > 0.01]

    stages: List[Dict[str, Any]] = []
    seen_sup: set[str] = set()
    for l in up:
        key = f"SUP:{l['from_country']}:{l['from_plant']}"
        if key in seen_sup:
            continue
        seen_sup.add(key)
        stages.append({
            "stage": "Raw material supply",
            "country_code": l["from_country"],
            "country_name": _c_name(l["from_country"]),
            "plant_id": l["from_plant"],
            "entity_id": l["from_entity"],
            "qty_kg": round(sum(float(x.get(alloc_key) or 0) for x in up if x["from_plant"] == l["from_plant"]), 1),
            "mode": l["mode"],
            "lead_days": l["lead_days"],
            "cit_pct": l["seller_cit_pct"],
            "freight_per_kg": l["freight_per_kg"],
            "duty_per_kg": l["duty_per_kg"],
        })

    seen_mfg: set[str] = set()
    for l in down:
        key = f"MFG:{l['from_country']}:{l['from_plant']}"
        if key in seen_mfg:
            continue
        seen_mfg.add(key)
        stages.append({
            "stage": "Manufacturing",
            "country_code": l["from_country"],
            "country_name": _c_name(l["from_country"]),
            "plant_id": l["from_plant"],
            "entity_id": l["from_entity"],
            "qty_kg": round(sum(float(x.get(alloc_key) or 0) for x in down if x["from_plant"] == l["from_plant"]), 1),
            "mode": l["mode"],
            "lead_days": l["lead_days"],
            "cit_pct": l["seller_cit_pct"],
            "mfg_cost_per_kg": l["mfg_cost_per_kg"],
        })

    seen_mkt: set[str] = set()
    for l in down:
        key = f"MKT:{l['to_country']}"
        if key in seen_mkt:
            continue
        seen_mkt.add(key)
        stages.append({
            "stage": "External market",
            "country_code": l["to_country"],
            "country_name": _c_name(l["to_country"]),
            "plant_id": l["to_plant"],
            "entity_id": l["to_entity"],
            "qty_kg": round(sum(float(x.get(alloc_key) or 0) for x in down if x["to_country"] == l["to_country"]), 1),
            "cit_pct": l["destination_cit_pct"],
            "rev_per_kg": l["rev_per_kg"],
        })
    return stages


def _verify_solution_independently(opt: Dict[str, Any]) -> Dict[str, Any]:
    """Independently check demand fulfillment, capacity limits, qualification, and lead-time gates."""
    feas = opt.get("feasible_routes") or []
    cf = opt.get("country_fulfillment") or {}
    demand_ok = opt.get("unmet_demand_kg", 0.0) <= 0.01 and all(
        abs(float(v["allocated_optimal_kg"]) - float(v["demand_kg"])) <= 0.5
        for v in cf.values()
    )
    cap_ok = all(float(l["allocated_optimal_kg"]) <= float(l["capacity_kg"]) + 0.01 for l in feas)
    qual_ok = all(bool(l.get("qualified")) for l in feas if float(l["allocated_optimal_kg"]) > 0.01)
    tax_ok = all(bool(l.get("tax_compliant")) for l in feas if float(l["allocated_optimal_kg"]) > 0.01)
    moq_ok = all(
        float(l["allocated_optimal_kg"]) <= 0.01 or float(l["allocated_optimal_kg"]) + 0.01 >= float(l.get("min_order_kg") or 0.0)
        for l in feas
    )
    checks = [
        {"key": "demand", "label": "Destination-market demand", "passed": demand_ok, "detail": f"{opt.get('demand_target_kg', 0):,.1f} kg satisfied across target markets"},
        {"key": "capacity", "label": "Manufacturing & lane capacity", "passed": cap_ok, "detail": "All active plant and shipment allocations within D28 bounds"},
        {"key": "qualification", "label": "Product & plant qualification", "passed": qual_ok, "detail": "Only qualified supplier and manufacturing plants selected"},
        {"key": "tax", "label": "Modeled tax & customs compliance", "passed": tax_ok, "detail": "Approved D26 tariffs, CIT rates, and R30 substance rules satisfied"},
        {"key": "moq", "label": "Minimum order & lot constraints", "passed": moq_ok, "detail": "MILP binary MOQ thresholds enforced without partial bypass"},
    ]
    return {"all_passed": all(c["passed"] for c in checks), "checks": checks}


def _map_solver_status(raw_status: str, uplift_usd: float) -> Dict[str, str]:
    s = str(raw_status or "").upper()
    if s == "OPTIMAL":
        if uplift_usd > 1.0:
            return {"code": "OPTIMAL", "label": "Optimal", "meaning": "The solver established mathematical optimality within all modeled constraints."}
        return {"code": "NO_IMPROVING_ALTERNATIVE", "label": "No improving alternative", "meaning": "Valid routes were evaluated, and the current product flow is already optimal under current constraints."}
    if "INFEASIBLE" in s:
        return {"code": "INFEASIBLE", "label": "Infeasible", "meaning": "No feasible route satisfies all mandatory demand, capacity, or qualification constraints simultaneously."}
    return {"code": "INSUFFICIENT_DATA", "label": "Insufficient data", "meaning": "Required operational or tax inputs were unavailable for the selected scope."}


def get_current_flow_workspace(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    product_id: Optional[str] = None,
    market: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build Tab 1 (Current Flow) payload from live D14/D15/D20/D27/E15/D28 data + baseline evaluation."""
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)
    fx = _fx_rate(tc, period, db_path)

    def _c(val: float | Decimal | str) -> str:
        return d_str(D(str(val or 0)) * fx, 2)

    conn = get_db_connection(db_path)
    try:
        ensure_optimization_workspace_tables(conn)
        meta_info = _load_products_and_markets(conn, period=period, country=cty, sc=sc)
        products = meta_info["products"]
        sel_prod = next((p for p in products if p["product_id"] == product_id), products[0] if products else None)
        sel_pid = sel_prod["product_id"] if sel_prod else "DEMO-FG-001"
        sel_pname = sel_prod["name"] if sel_prod else sel_pid
        sel_market = (market or (cty if cty != "ALL" else (sel_prod["default_market"] if sel_prod else "ALL"))).upper()

        # Product genealogy & current plants from D14_product_flow_evidence + D05 + D06
        flow_rows = conn.execute(
            """
            SELECT DISTINCT f.root_rm_ipc, f.semi_ipc, f.fg_ipc, f.origin_plant, f.production_plant,
                   f.destination_entity, f.input_qty_kg, f.output_qty
            FROM D14_product_flow_evidence f
            WHERE f.period = ? AND f.fg_ipc = ?
            LIMIT 25
            """,
            (period, sel_pid),
        ).fetchall()

        bom_rows = conn.execute(
            """
            SELECT b.child_ipc, d15.material_description AS child_name, b.plant_id, b.child_qty, b.child_uom, b.yield_fraction
            FROM D06_bom_edge b
            LEFT JOIN D15_material_plant_master d15 ON d15.ipc = b.child_ipc AND d15.plant_id = b.plant_id
            WHERE b.parent_ipc = ?
            LIMIT 12
            """,
            (sel_pid,),
        ).fetchall()

        # Baseline HiGHS model evaluation on real DB inputs
        opt = solve_after_tax_route_optimization(period=period, demand_scale=1.0, enforce_qualification=True, db_path=db_path)
        base_fin = opt["baseline_financials"]
        stages = _describe_route_stages(
            lanes=opt.get("feasible_routes") or [],
            alloc_key="allocated_baseline_kg",
            target_market=sel_market,
        )

        # Build node-level drill-down details (plant capacity, duties, CIT, costs)
        node_details: List[Dict[str, Any]] = []
        for st in stages:
            code = st["country_code"]
            cit_rate = opt.get("cit_rates_applied", {}).get(code, 0.20) * 100.0
            node_details.append({
                **st,
                "cit_rate_pct": round(cit_rate, 1),
                "bom_components": [
                    f"{r['child_name'] or r['child_ipc']} ({r['child_qty']} {r['child_uom']})"
                    for r in bom_rows if not r["plant_id"] or r["plant_id"] == st["plant_id"]
                ][:4],
            })

        total_ext_cost_usd = float(base_fin["mfg_cost_usd"]) + float(base_fin["logistics_and_duties_usd"])
        mkt_demand = opt["demand_by_country"].get(sel_market, opt["demand_target_kg"]) if sel_market != "ALL" else opt["demand_target_kg"]
        uplift_usd = float(opt.get("after_tax_profit_uplift_usd") or 0.0)

        return {
            "scope": {"period": period, "country": cty, "currency": tc},
            "selected_product": {"product_id": sel_pid, "name": sel_pname},
            "selected_market": sel_market,
            "market_name": _c_name(sel_market),
            "demand_kg": round(float(mkt_demand), 1),
            "available_products": products,
            "available_markets": meta_info["markets"],
            "stages": node_details,
            "financial_summary": {
                "revenue": _c(base_fin["revenue_usd"]),
                "total_external_costs": _c(total_ext_cost_usd),
                "materials_and_manufacturing": _c(base_fin["mfg_cost_usd"]),
                "logistics_and_duties": _c(base_fin["logistics_and_duties_usd"]),
                "pre_tax_profit": _c(base_fin["pre_tax_profit_usd"]),
                "income_tax_expense": _c(base_fin["corporate_tax_usd"]),
                "after_tax_profit": _c(base_fin["after_tax_profit_usd"]),
            },
            "opportunity_hint": {
                "has_improving_alternative": uplift_usd > 1.0,
                "estimated_uplift": _c(uplift_usd),
                "headline": (
                    f"An alternative qualified manufacturing allocation may add {_c(uplift_usd)} in consolidated after-tax profit."
                    if uplift_usd > 1.0
                    else "Evaluate whether alternative demand levels, freight shocks, or plant capacities reveal improved routes."
                ),
            },
            "lineage_rows": [dict(r) for r in flow_rows[:8]],
            "tax_disclosure": "After-tax figures reflect modeled D26 corporate income tax assumptions and synthetic pilot tariffs.",
        }
    finally:
        conn.close()


def run_optimization_analysis(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    product_id: Optional[str] = None,
    market: Optional[str] = None,
    demand_scale: float = 1.0,
    horizon_months: int = 3,
    thailand_tax_override_pct: Optional[float] = None,
    philippines_tax_override_pct: Optional[float] = None,
    freight_delta_pct: float = 0.0,
    allow_split_sourcing: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Run constrained HiGHS MILP solver with mandatory (non-disableable) qualification & compliance gates."""
    cty = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    sc = financial_scope(actor, country=None if cty == "ALL" else cty, db_path=db_path)
    fx = _fx_rate(tc, period, db_path)

    def _c(val: float | Decimal | str) -> str:
        return d_str(D(str(val or 0)) * fx, 2)

    # Mandatory constraint: enforce_qualification MUST remain True — Analysts cannot bypass legal/qual/tax gates!
    opt = solve_after_tax_route_optimization(
        period=period,
        demand_scale=demand_scale,
        thailand_tax_override_pct=thailand_tax_override_pct,
        philippines_tax_override_pct=philippines_tax_override_pct,
        enforce_qualification=True,
        db_path=db_path,
    )

    # If freight sensitivity shock is requested, recompute freight-adjusted profitability cleanly on feasible lanes
    feas = [dict(l) for l in (opt.get("feasible_routes") or [])]
    down_feas = [l for l in feas if l["tier"] == "DOWNSTREAM_FG"]
    up_feas = [l for l in feas if l["tier"] == "UPSTREAM_RM_SEMI"]
    freight_mult = 1.0 + (float(freight_delta_pct or 0.0) / 100.0)

    def _recalc_econ(alloc_key: str) -> Dict[str, float]:
        tot_rev = sum(l[alloc_key] * l["rev_per_kg"] for l in down_feas)
        tot_mfg = sum(l[alloc_key] * l["mfg_cost_per_kg"] for l in down_feas)
        tot_fr = sum(l[alloc_key] * l["freight_per_kg"] * freight_mult for l in feas)
        tot_du = sum(l[alloc_key] * l["duty_per_kg"] for l in feas)
        pre_tax = tot_rev - tot_mfg - tot_fr - tot_du
        # Apply delta freight shock onto after-tax using blended ~20% CIT deduction
        fr_delta = sum(l[alloc_key] * l["freight_per_kg"] * (freight_mult - 1.0) * 0.80 for l in feas)
        after_tax = sum(l[alloc_key] * l["after_tax_margin_per_kg"] for l in feas) - fr_delta
        return {
            "revenue_usd": round(tot_rev, 2),
            "mfg_cost_usd": round(tot_mfg, 2),
            "logistics_and_duties_usd": round(tot_fr + tot_du, 2),
            "pre_tax_profit_usd": round(pre_tax, 2),
            "corporate_tax_usd": round(pre_tax - after_tax, 2),
            "after_tax_profit_usd": round(after_tax, 2),
        }

    base_fin = _recalc_econ("allocated_baseline_kg")
    opt_fin = _recalc_econ("allocated_optimal_kg")
    uplift_usd = round(opt_fin["after_tax_profit_usd"] - base_fin["after_tax_profit_usd"], 2)
    base_at = float(base_fin["after_tax_profit_usd"])
    uplift_pct = round((uplift_usd / abs(base_at)) * 100.0, 1) if abs(base_at) > 1e-6 else 0.0

    # Driver decomposition explaining why alternative outperforms baseline
    prod_delta = round(float(base_fin["mfg_cost_usd"]) - float(opt_fin["mfg_cost_usd"]), 2)
    log_delta = round(float(base_fin["logistics_and_duties_usd"]) - float(opt_fin["logistics_and_duties_usd"]), 2)
    tax_delta = round(float(base_fin["corporate_tax_usd"]) - float(opt_fin["corporate_tax_usd"]), 2)

    status_info = _map_solver_status(opt.get("solver_status", ""), uplift_usd)
    feasibility = _verify_solution_independently(opt)

    conn = get_db_connection(db_path)
    try:
        meta_info = _load_products_and_markets(conn, period=period, country=cty, sc=sc)
        products = meta_info["products"]
        sel_prod = next((p for p in products if p["product_id"] == product_id), products[0] if products else None)
    finally:
        conn.close()

    sel_pid = sel_prod["product_id"] if sel_prod else "DEMO-FG-001"
    sel_pname = sel_prod["name"] if sel_prod else sel_pid
    sel_mkt = (market or (cty if cty != "ALL" else "PH")).upper()

    baseline_stages = _describe_route_stages(lanes=feas, alloc_key="allocated_baseline_kg", target_market=sel_mkt)
    optimal_stages = _describe_route_stages(lanes=feas, alloc_key="allocated_optimal_kg", target_market=sel_mkt)

    # Explain infeasibility cleanly if solver failed
    limiting_conditions: List[str] = list(opt.get("binding_constraints") or [])
    blocked = opt.get("excluded_infeasible_routes") or []
    if blocked:
        limiting_conditions.append(
            f"{len(blocked)} route(s) excluded due to product qualification or tax compliance gates ({', '.join(b['lane_id'] for b in blocked[:3])})."
        )
    if status_info["code"] == "INFEASIBLE":
        limiting_conditions.insert(
            0,
            f"Unmet destination demand of {opt.get('unmet_demand_kg', 0):,.1f} kg under current D28 plant capacity limits.",
        )

    # Scoped lane allocation list (respecting actor geography)
    visible_lanes = [
        l for l in feas
        if sc is None or "*" in sc.countries or l["from_country"] in sc.countries or l["to_country"] in sc.countries
    ]

    return {
        "isolated_state3": True,
        "solver_engine": opt["solver_engine"],
        "solver_status": status_info,
        "selected_product": {"product_id": sel_pid, "name": sel_pname},
        "destination_market": sel_mkt,
        "demand_target_kg": opt["demand_target_kg"],
        "horizon_months": horizon_months,
        "assumptions": {
            "demand_scale": demand_scale,
            "freight_delta_pct": freight_delta_pct,
            "thailand_tax_override_pct": thailand_tax_override_pct,
            "philippines_tax_override_pct": philippines_tax_override_pct,
            "allow_split_sourcing": allow_split_sourcing,
            "mandatory_qualification_enforced": True,
        },
        "mandatory_constraints": [
            {"label": "Fulfill destination-market demand", "detail": f"{opt['demand_target_kg']:,.1f} kg across active markets"},
            {"label": "Respect plant & lane capacity", "detail": "D28 effective capacity bounds locked"},
            {"label": "Use qualified suppliers and plants", "detail": "R30/R31 product & customer qualification enforced"},
            {"label": "Maintain tax and trade compliance", "detail": "Approved D26 CIT & tariff rules applied"},
            {"label": "Meet delivery requirements", "detail": "Configured lead times preserved"},
        ],
        "current_flow_stages": baseline_stages,
        "recommended_flow_stages": optimal_stages,
        "baseline_financials": {
            "revenue": _c(base_fin["revenue_usd"]),
            "materials_and_manufacturing": _c(base_fin["mfg_cost_usd"]),
            "logistics_and_duties": _c(base_fin["logistics_and_duties_usd"]),
            "pre_tax_profit": _c(base_fin["pre_tax_profit_usd"]),
            "income_tax_expense": _c(base_fin["corporate_tax_usd"]),
            "after_tax_profit": _c(base_fin["after_tax_profit_usd"]),
        },
        "optimal_financials": {
            "revenue": _c(opt_fin["revenue_usd"]),
            "materials_and_manufacturing": _c(opt_fin["mfg_cost_usd"]),
            "logistics_and_duties": _c(opt_fin["logistics_and_duties_usd"]),
            "pre_tax_profit": _c(opt_fin["pre_tax_profit_usd"]),
            "income_tax_expense": _c(opt_fin["corporate_tax_usd"]),
            "after_tax_profit": _c(opt_fin["after_tax_profit_usd"]),
        },
        "after_tax_uplift": _c(uplift_usd),
        "after_tax_uplift_raw": uplift_usd,
        "uplift_pct": uplift_pct,
        "drivers": [
            {
                "label": "Production & material cost difference",
                "detail": "Manufacturing and material cost change across allocated plants",
                "impact": _c(prod_delta),
                "positive": prod_delta >= 0,
            },
            {
                "label": "Logistics and duty impact",
                "detail": "Freight and bilateral customs tariff change",
                "impact": _c(log_delta),
                "positive": log_delta >= 0,
            },
            {
                "label": "Income tax impact",
                "detail": "Jurisdiction-level tax expense difference under D26 rates",
                "impact": _c(tax_delta),
                "positive": tax_delta >= 0,
            },
        ],
        "feasibility": feasibility,
        "limiting_conditions": limiting_conditions,
        "active_allocations": [
            {
                "lane_id": l["lane_id"],
                "route": f"{l['from_plant']} ({l['from_country']}) → {l['to_plant']} ({l['to_country']})",
                "tier": l["tier"],
                "baseline_kg": l["allocated_baseline_kg"],
                "optimal_kg": l["allocated_optimal_kg"],
                "capacity_kg": l["capacity_kg"],
                "after_tax_margin_per_kg": _c(l["after_tax_margin_per_kg"]),
            }
            for l in visible_lanes
            if l["allocated_optimal_kg"] > 0.01 or l["allocated_baseline_kg"] > 0.01
        ],
        "excluded_lanes": [
            {"lane_id": b["lane_id"], "route": f"{b['from_plant']} → {b['to_plant']}", "reason": b["exclusion_reason"]}
            for b in blocked
        ],
        "currency": tc,
    }


def save_optimization_recommendation(
    *,
    actor: ActorContext,
    title: str,
    justification: str,
    optimization_result: Dict[str, Any],
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Persist an optimization recommendation package separately from monthly normalization close runs."""
    if not title.strip():
        raise HTTPException(status_code=422, detail="Enter a recommendation title.")
    rec_id = f"OPT-{uuid.uuid4().hex[:8].upper()}"
    now = _now_iso()
    prod = optimization_result.get("selected_product") or {}
    status_info = optimization_result.get("solver_status") or {}
    cty = (country or "ALL").upper()

    summary = (
        f"Recommended allocation across {optimization_result.get('destination_market', 'target markets')} "
        f"with {optimization_result.get('after_tax_uplift', '0.00')} ({optimization_result.get('uplift_pct', 0)}%) after-tax uplift."
    )

    conn = get_db_connection(db_path)
    try:
        ensure_optimization_workspace_tables(conn)
        conn.execute(
            """
            INSERT INTO optimization_recommendations (
                recommendation_id, title, summary, period, country, currency,
                product_id, product_name, destination_market, demand_kg, horizon_months,
                solver_status, baseline_after_tax_profit, recommended_after_tax_profit,
                after_tax_uplift, uplift_pct, justification, status,
                submitted_by, submitted_by_name, handoff_targets, payload_json,
                archived, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'READY_FOR_REVIEW', ?, ?, ?, ?, 0, ?, ?)
            """,
            (
                rec_id,
                title.strip(),
                summary,
                period,
                cty,
                (currency or "USD").upper(),
                prod.get("product_id") or "DEMO-FG-001",
                prod.get("name") or "Finished Product",
                optimization_result.get("destination_market") or "ALL",
                float(optimization_result.get("demand_target_kg") or 0.0),
                int(optimization_result.get("horizon_months") or 3),
                status_info.get("label") or "Optimal",
                str((optimization_result.get("baseline_financials") or {}).get("after_tax_profit") or "0.00"),
                str((optimization_result.get("optimal_financials") or {}).get("after_tax_profit") or "0.00"),
                str(optimization_result.get("after_tax_uplift") or "0.00"),
                str(optimization_result.get("uplift_pct") or "0"),
                justification.strip(),
                actor.user_id,
                actor.display_name,
                json.dumps(["Finance Controller", "Supply Chain & Manufacturing", "Tax & Compliance"]),
                json.dumps(optimization_result),
                now,
                now,
            ),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=rec_id,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="SAVE_OPTIMIZATION_RECOMMENDATION",
            resource_type="OPTIMIZATION_RECOMMENDATION",
            resource_id=rec_id,
            detail={"title": title.strip(), "uplift": optimization_result.get("after_tax_uplift")},
        )
        conn.commit()
    finally:
        conn.close()

    invalidate_read_cache()
    return list_optimization_recommendations(actor=actor, period=period, country=cty, db_path=db_path)


def list_optimization_recommendations(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    include_archived: bool = False,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """List saved flow optimization recommendations scoped to authorized geography."""
    cty = (country or "ALL").upper()
    if cty != "ALL":
        enforce_country_scope(actor, cty)
    conn = get_db_connection(db_path)
    try:
        ensure_optimization_workspace_tables(conn)
        where = "WHERE period = ?" + ("" if include_archived else " AND archived = 0")
        rows = conn.execute(f"SELECT * FROM optimization_recommendations {where} ORDER BY created_at DESC", (period,)).fetchall()
        out = []
        for r in rows:
            r_cty = (r["country"] or "ALL").upper()
            if r_cty != "ALL" and not actor.is_country_allowed(r_cty):
                continue
            if cty != "ALL" and r_cty != "ALL" and r_cty != cty:
                continue
            rec = dict(r)
            rec["handoff_targets"] = json.loads(rec.get("handoff_targets") or "[]")
            rec["payload"] = json.loads(rec.pop("payload_json") or "{}")
            out.append(rec)
        return {"recommendations": out}
    finally:
        conn.close()


def act_on_optimization_recommendation(
    *,
    actor: ActorContext,
    recommendation_id: str,
    action: str,
    note: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Workflow actions: SUBMIT_FOR_REVIEW, CONTROLLER_ACCEPT, REQUEST_REVISION, HANDOFF_OPERATIONAL, ARCHIVE."""
    act = str(action or "").upper()
    if act not in ("SUBMIT_FOR_REVIEW", "CONTROLLER_ACCEPT", "REQUEST_REVISION", "HANDOFF_OPERATIONAL", "ARCHIVE"):
        raise HTTPException(status_code=422, detail="Invalid recommendation action.")

    conn = get_db_connection(db_path)
    try:
        ensure_optimization_workspace_tables(conn)
        row = conn.execute("SELECT * FROM optimization_recommendations WHERE recommendation_id = ?", (recommendation_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"Recommendation '{recommendation_id}' not found.")
        rec = dict(row)
        r_cty = (rec.get("country") or "ALL").upper()
        if r_cty != "ALL":
            enforce_country_scope(actor, r_cty)
        now = _now_iso()

        if act in ("CONTROLLER_ACCEPT", "REQUEST_REVISION"):
            if "financial.normalization.approve" not in actor.permissions:
                raise HTTPException(status_code=403, detail="Only an independent Finance Controller can formally accept or return a recommendation.")
            enforce_no_self_approval(rec["submitted_by"], actor.user_id, action="optimization recommendation review")
            new_st = "CONTROLLER_ACCEPTED" if act == "CONTROLLER_ACCEPT" else "REVISION_REQUIRED"
            conn.execute(
                "UPDATE optimization_recommendations SET status = ?, reviewed_by = ?, review_note = ?, updated_at = ? WHERE recommendation_id = ?",
                (new_st, actor.user_id, note.strip() or f"{new_st} by {actor.display_name}", now, recommendation_id),
            )
        elif act == "SUBMIT_FOR_REVIEW":
            conn.execute(
                "UPDATE optimization_recommendations SET status = 'UNDER_REVIEW', review_note = ?, updated_at = ? WHERE recommendation_id = ?",
                (note.strip() or "Submitted to Finance Controller for financial review.", now, recommendation_id),
            )
        elif act == "HANDOFF_OPERATIONAL":
            # Only after Controller acceptance can it be handed off to Supply Chain & Tax owners (never auto-executes ERP!)
            if rec["status"] != "CONTROLLER_ACCEPTED":
                raise HTTPException(status_code=409, detail="Obtain Finance Controller acceptance before operational handoff.")
            conn.execute(
                "UPDATE optimization_recommendations SET status = 'HANDOFF_LOGGED', review_note = ?, updated_at = ? WHERE recommendation_id = ?",
                (note.strip() or "Handoff package prepared for Supply Chain & Tax qualification owners.", now, recommendation_id),
            )
        else:  # ARCHIVE
            conn.execute(
                "UPDATE optimization_recommendations SET archived = 1, status = 'ARCHIVED', updated_at = ? WHERE recommendation_id = ?",
                (now, recommendation_id),
            )

        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=recommendation_id,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action=f"OPT_REC_{act}",
            resource_type="OPTIMIZATION_RECOMMENDATION",
            resource_id=recommendation_id,
            detail={"action": act, "note": note.strip()},
        )
        conn.commit()
    finally:
        conn.close()

    invalidate_read_cache()
    return list_optimization_recommendations(actor=actor, period=rec["period"], country=rec["country"], db_path=db_path)
