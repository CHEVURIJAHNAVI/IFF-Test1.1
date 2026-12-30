"""Configuration Store & Segregated State 3 Route/Tax/Tariff Simulation Engine (G10/G14/G15)."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from app.core.decimal_utils import D, ONE, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection

HUNDRED = Decimal("100")

DEFAULT_POLICIES = [
    ("r13_old_stock_threshold", "0.15", "Max legacy old-price inventory share before transitioning Phase 1 -> Phase 2", "TP-POL-2025.01"),
    ("default_decomposition_mode", "cost_first", "Default R07 cost vs markup decomposition ordering (cost_first|markup_first|symmetric)", "TP-POL-2025.01"),
    ("default_variance_basis", "actual_qty", "Default R08 price vs usage variance split basis (actual_qty|planned_qty|symmetric)", "TP-POL-2025.01"),
    ("default_inventory_method", "FIFO", "Default C6 inventory layer valuation convention (FIFO|WEIGHTED_AVG|LIFO)", "TP-POL-2025.01"),
    ("gl_tie_tolerance_usd", "1.00", "Max tolerance in USD for D01 vs D02 GL 4010000 automatic tie-out", "TP-POL-2025.01"),
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_policies(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM config_policies").fetchone()[0]
        if cnt == 0:
            now = _now_iso()
            for key, val, desc, ver in DEFAULT_POLICIES:
                conn.execute(
                    "INSERT INTO config_policies (policy_key, policy_value, description, policy_version, updated_by, updated_at) VALUES (?, ?, ?, ?, 'system.seed', ?)",
                    (key, val, desc, ver, now),
                )
            conn.commit()
        return [dict(r) for r in conn.execute("SELECT * FROM config_policies ORDER BY policy_key").fetchall()]
    finally:
        conn.close()


def update_policy(
    *,
    policy_key: str,
    policy_value: str,
    actor_id: str,
    policy_version: str = "TP-POL-2025.02",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    get_policies(db_path=db_path)
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO config_policies (policy_key, policy_value, description, policy_version, updated_by, updated_at)
            VALUES (?, ?, 'Custom configuration override', ?, ?, ?)
            ON CONFLICT(policy_key) DO UPDATE SET
                policy_value = excluded.policy_value,
                policy_version = excluded.policy_version,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (policy_key, policy_value, policy_version, actor_id, _now_iso()),
        )
        conn.commit()
        return dict(conn.execute("SELECT * FROM config_policies WHERE policy_key = ?", (policy_key,)).fetchone())
    finally:
        conn.close()


def compare_state3_routes(
    *,
    routes: List[Dict[str, Any]],
    persist: bool = True,
    actor_id: str = "planner.demo",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Compare State 3 supply routes on after-tax profit & compliance feasibility (G10 / G15).
    G10 check:
      Route A: rev=100000, mfg=68000, logistics_duties=7000, tax_pct=17 => pre_tax=25000, tax=4250, after_tax=20750
      Route B: rev=100000, mfg=66000, logistics_duties=11000, tax_pct=22 => pre_tax=23000, tax=5060, after_tax=17940
      Delta = 2810.00 in favor of Route A.
    """
    evaluated: List[Dict[str, Any]] = []
    conn = get_db_connection(db_path)
    try:
        for rt in routes:
            rev = D(rt.get("revenue", "0"))
            mfg = D(rt.get("mfg_cost", "0"))
            log_dut = D(rt.get("logistics_duties", "0"))
            tax_pct = D(rt.get("tax_rate_pct", "0"))
            qualified = bool(rt.get("qualified", True))
            tax_compliant = bool(rt.get("tax_compliant", True))
            within_cap = bool(rt.get("within_capacity", True))

            pre_tax = rev - mfg - log_dut
            tax_amt = pre_tax * (tax_pct / HUNDRED) if pre_tax > ZERO else ZERO
            after_tax = pre_tax - tax_amt
            feasible = qualified and tax_compliant and within_cap

            reasons = []
            if not qualified:
                reasons.append("Plant/lane lacks customer or regulatory qualification")
            if not tax_compliant:
                reasons.append("Pending or non-compliant transfer-pricing tax review")
            if not within_cap:
                reasons.append("Exceeds period capacity constraint")

            scen_id = f"SCEN-{uuid.uuid4().hex[:8].upper()}"
            item = {
                "scenario_id": scen_id,
                "is_state3_simulation": True,
                "route_name": rt.get("route_name", "Unnamed Route"),
                "revenue": d_str(rev, 2),
                "mfg_cost": d_str(mfg, 2),
                "logistics_duties": d_str(log_dut, 2),
                "pre_tax_profit": d_str(pre_tax, 2),
                "tax_rate_pct": d_str(tax_pct, 2),
                "tax_amount": d_str(tax_amt, 2),
                "after_tax_profit": d_str(after_tax, 2),
                "feasible": feasible,
                "constraint_notes": "; ".join(reasons) if reasons else "Feasible & Compliant",
            }
            evaluated.append(item)

            if persist:
                conn.execute(
                    """
                    INSERT INTO planning_scenarios (
                        scenario_id, scenario_name, is_state3_simulation, route_name,
                        revenue, mfg_cost, logistics_duties, tax_rate_pct,
                        after_tax_profit, feasible, constraint_notes, created_by, created_at
                    ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        scen_id,
                        f"State3-{item['route_name']}",
                        item["route_name"],
                        item["revenue"],
                        item["mfg_cost"],
                        item["logistics_duties"],
                        item["tax_rate_pct"],
                        item["after_tax_profit"],
                        1 if feasible else 0,
                        item["constraint_notes"],
                        actor_id,
                        _now_iso(),
                    ),
                )
        if persist:
            conn.commit()
    finally:
        conn.close()

    feasible_routes = [r for r in evaluated if r["feasible"]]
    best_feasible = max(feasible_routes, key=lambda r: D(r["after_tax_profit"])) if feasible_routes else None
    spread = ZERO
    if len(evaluated) >= 2:
        vals = sorted([D(r["after_tax_profit"]) for r in evaluated], reverse=True)
        spread = vals[0] - vals[1]

    return {
        "is_state3_simulation": True,
        "segregation_notice": "Segregated State 3 what-if simulation; actual State 2 ledgers are untouched.",
        "routes": evaluated,
        "recommended_feasible_route": best_feasible["route_name"] if best_feasible else None,
        "top_two_after_tax_spread": d_str(spread, 2),
    }


def get_state3_planning_overview(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    conn = get_db_connection(db_path)
    try:
        lanes = [dict(r) for r in conn.execute("SELECT * FROM E15_route_lane ORDER BY lane_id LIMIT 50").fetchall()]
        taxes = [dict(r) for r in conn.execute("SELECT * FROM D26_tax_tariff_assumption LIMIT 50").fetchall()]
        forecasts = [
            dict(r)
            for r in conn.execute(
                "SELECT plan_id, fg_ipc, destination_country, period, forecast_qty, uom, low_qty, high_qty, scenario_id FROM D27_demand_plan ORDER BY period DESC LIMIT 100"
            ).fetchall()
        ]
        constraints = [dict(r) for r in conn.execute("SELECT * FROM D28_supply_constraint LIMIT 50").fetchall()]
        saved = [dict(r) for r in conn.execute("SELECT * FROM planning_scenarios ORDER BY created_at DESC LIMIT 30").fetchall()]
        return {
            "is_state3_simulation": True,
            "route_lanes": lanes,
            "tax_tariffs": taxes,
            "demand_forecast_bands": forecasts,
            "supply_constraints": constraints,
            "saved_scenarios": saved,
        }
    finally:
        conn.close()
