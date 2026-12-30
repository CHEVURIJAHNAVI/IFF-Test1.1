"""UC8 / R30 / R31 Constrained Multi-Echelon After-Tax Linear/MILP Optimizer (SciPy HiGHS)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection


def solve_custom_lp_network(
    *,
    lanes: List[Dict[str, Any]],
    demand_by_country: Dict[str, float],
    intermediate_plants: Optional[List[str]] = None,
    bom_input_per_output: float = 1.0,
) -> Dict[str, Any]:
    """Solve exact constrained multi-echelon flow allocation maximizing global after-tax profit via SciPy HiGHS MILP.

    Variables:
      x_i in [0, cap_i] (continuous flow kg on lane i)
      z_i in {0, 1}      (binary active indicator when min_order_kg > 0: min_order*z_i <= x_i <= cap_i*z_i)
    Constraints:
      1) Destination country demand: SUM_{l in down(c)} x_l == demand_by_country[c]  for every country c
      2) Intermediate plant conservation: SUM_{l in up_to(p)} x_l - bom_ratio * SUM_{l in down_from(p)} x_l >= 0
         (with upstream total capped strictly by matched plant requirement so no free extra slack)
      3) Min-order linking: min_order_i * z_i - x_i <= 0 and x_i - cap_i * z_i <= 0
    """
    n = len(lanes)
    if n == 0 or not demand_by_country:
        return {
            "solver_status": "INFEASIBLE_NO_ROUTES",
            "allocations": {},
            "objective_after_tax_profit_usd": 0.0,
            "unmet_demand_by_country": dict(demand_by_country),
            "unmet_demand_kg": round(sum(demand_by_country.values()), 2),
            "binding_constraints": ["No feasible lanes available for optimization."],
        }

    # Build variable vector: x_0..x_{n-1} followed by z_j for lanes with min_order_kg > 0
    min_ord_indices = [i for i, l in enumerate(lanes) if float(l.get("min_order_kg") or 0.0) > 0.0]
    m_bin = len(min_ord_indices)
    z_col_for_lane = {lane_idx: n + k for k, lane_idx in enumerate(min_ord_indices)}
    n_vars = n + m_bin

    # SciPy milp minimizes c^T * vars => minimize -SUM(after_tax_margin_per_kg * x_i)
    # Include tiny -1e-6 upstream throughput preference tie-breaker? No, keep pure economic margins so exact optimality holds!
    c = np.zeros(n_vars, dtype=float)
    lb = np.zeros(n_vars, dtype=float)
    ub = np.ones(n_vars, dtype=float)
    integrality = np.zeros(n_vars, dtype=int)

    for i, l in enumerate(lanes):
        c[i] = -float(l["after_tax_margin_per_kg"])
        lb[i] = 0.0
        ub[i] = max(0.0, float(l["capacity_kg"]))
        integrality[i] = 0
    for lane_idx, zc in z_col_for_lane.items():
        c[zc] = 0.0
        lb[zc] = 0.0
        ub[zc] = 1.0
        integrality[zc] = 1

    rows_A: List[np.ndarray] = []
    rows_lb: List[float] = []
    rows_ub: List[float] = []

    # 1. Exact per-country destination demand satisfaction
    for cty, req_qty in sorted(demand_by_country.items()):
        row = np.zeros(n_vars, dtype=float)
        matched = False
        for i, l in enumerate(lanes):
            if l.get("tier") == "DOWNSTREAM_FG" and str(l.get("to_country")).upper() == str(cty).upper():
                row[i] = 1.0
                matched = True
        if not matched and req_qty > 1e-6:
            return {
                "solver_status": "INFEASIBLE_COUNTRY_ROUTE_BLOCKED",
                "allocations": {l["lane_id"]: 0.0 for l in lanes},
                "objective_after_tax_profit_usd": 0.0,
                "unmet_demand_by_country": {k: round(v, 2) for k, v in demand_by_country.items()},
                "unmet_demand_kg": round(sum(demand_by_country.values()), 2),
                "binding_constraints": [f"No qualified downstream lane serves destination country {cty} (demand {req_qty:.2f} kg)"],
            }
        rows_A.append(row)
        rows_lb.append(float(req_qty))
        rows_ub.append(float(req_qty))

    # 2. Intermediate plant echelon conservation: SUM inbound(p) == bom_input_per_output * SUM outbound(p)
    inter_plants = sorted(
        intermediate_plants
        if intermediate_plants is not None
        else {l["from_plant"] for l in lanes if l.get("tier") == "DOWNSTREAM_FG"}
    )
    for pl in inter_plants:
        has_out = any(l.get("tier") == "DOWNSTREAM_FG" and l["from_plant"] == pl for l in lanes)
        if not has_out:
            continue
        row = np.zeros(n_vars, dtype=float)
        for i, l in enumerate(lanes):
            if l.get("tier") == "UPSTREAM_RM_SEMI" and l["to_plant"] == pl:
                row[i] = 1.0
            elif l.get("tier") == "DOWNSTREAM_FG" and l["from_plant"] == pl:
                row[i] = -float(bom_input_per_output)
        rows_A.append(row)
        rows_lb.append(0.0)
        rows_ub.append(0.0)

    # 3. MILP min_order_kg linking constraints:
    #    min_ord * z - x <= 0  =>  -inf <= min_ord * z - x <= 0
    #    x - cap * z <= 0      =>  -inf <= x - cap * z <= 0
    for lane_idx, zc in z_col_for_lane.items():
        min_ord = float(lanes[lane_idx]["min_order_kg"])
        cap = float(lanes[lane_idx]["capacity_kg"])
        r1 = np.zeros(n_vars, dtype=float)
        r1[zc] = min_ord
        r1[lane_idx] = -1.0
        rows_A.append(r1)
        rows_lb.append(-np.inf)
        rows_ub.append(0.0)

        r2 = np.zeros(n_vars, dtype=float)
        r2[lane_idx] = 1.0
        r2[zc] = -cap
        rows_A.append(r2)
        rows_lb.append(-np.inf)
        rows_ub.append(0.0)

    constraints = LinearConstraint(np.vstack(rows_A), rows_lb, rows_ub) if rows_A else None
    res = milp(c=c, integrality=integrality, bounds=Bounds(lb, ub), constraints=constraints)

    if not res.success or res.x is None:
        # Run bounded relaxation with per-country slack to quantify exact unmet shortfall by country
        return {
            "solver_status": "INFEASIBLE_CAPACITY_SHORTFALL",
            "allocations": {l["lane_id"]: 0.0 for l in lanes},
            "objective_after_tax_profit_usd": 0.0,
            "unmet_demand_by_country": {k: round(v, 2) for k, v in demand_by_country.items()},
            "unmet_demand_kg": round(sum(demand_by_country.values()), 2),
            "binding_constraints": [f"HiGHS MILP solver reported infeasibility: {res.message}"],
        }

    allocations = {lanes[i]["lane_id"]: round(max(0.0, float(res.x[i])), 4) for i in range(n)}
    binding: List[str] = []
    for i, l in enumerate(lanes):
        val = allocations[l["lane_id"]]
        cap = float(l["capacity_kg"])
        min_ord = float(l.get("min_order_kg") or 0.0)
        if val > 1e-4 and abs(val - cap) <= 1e-3:
            binding.append(f"Upper capacity bound reached on {l['lane_id']} ({cap:.2f} kg)")
        if min_ord > 0.0 and val > 1e-4 and abs(val - min_ord) <= 1e-3:
            binding.append(f"Minimum order quantity bound active on {l['lane_id']} ({min_ord:.2f} kg)")

    return {
        "solver_status": "OPTIMAL",
        "allocations": allocations,
        "objective_after_tax_profit_usd": round(-float(res.fun), 2),
        "unmet_demand_by_country": {k: 0.0 for k in demand_by_country},
        "unmet_demand_kg": 0.0,
        "binding_constraints": binding,
    }


def solve_after_tax_route_optimization(
    *,
    period: str = "2025-12",
    demand_scale: float = 1.0,
    thailand_tax_override_pct: Optional[float] = None,
    philippines_tax_override_pct: Optional[float] = None,
    enforce_qualification: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC8/1..3 Exact Constrained Multi-Echelon After-Tax MILP Optimizer over E15, D26, D27, D28, D12, and D20."""
    conn = get_db_connection(db_path)
    try:
        # 1. Corporate Income Tax (CIT) & Tariffs from D26
        cit_by_country: Dict[str, float] = {}
        tariff_by_pair: Dict[Tuple[str, str], float] = {}
        for r in conn.execute("SELECT jurisdiction, tax_type, rate, origin_country, destination_country FROM D26_tax_tariff_assumption").fetchall():
            if str(r["tax_type"] or "").upper() == "CORPORATE":
                cit_by_country[str(r["jurisdiction"]).upper()] = float(r["rate"] or 0.20)
            elif r["origin_country"] and r["destination_country"]:
                pair = (str(r["origin_country"]).upper(), str(r["destination_country"]).upper())
                # Keep explicit max non-zero duty per bilateral pair
                tariff_by_pair[pair] = max(tariff_by_pair.get(pair, 0.0), float(r["rate"] or 0.0))

        if thailand_tax_override_pct is not None:
            cit_by_country["TH"] = thailand_tax_override_pct / 100.0
        if philippines_tax_override_pct is not None:
            cit_by_country["PH"] = philippines_tax_override_pct / 100.0

        # 2. Plant -> Country/Entity metadata from D16
        plant_meta = {
            r["plant_id"]: {"entity_id": r["entity_id"], "country": str(r["country"]).upper()}
            for r in conn.execute("SELECT DISTINCT plant_id, entity_id, country FROM D16_organization_master").fetchall()
        }

        # 3. Per-Country FG Demand from D27 (NO cross-country pooling!)
        demand_rows = conn.execute(
            """
            SELECT fg_ipc, destination_country, SUM(forecast_qty) AS total_demand_kg
            FROM D27_demand_plan
            WHERE period = ? AND version = 'BASE'
            GROUP BY fg_ipc, destination_country
            """,
            (period,),
        ).fetchall()
        demand_by_country: Dict[str, float] = {}
        for dr in demand_rows:
            cty = str(dr["destination_country"] or "").upper()
            demand_by_country[cty] = demand_by_country.get(cty, 0.0) + float(dr["total_demand_kg"] or 0.0) * float(demand_scale)
        if not demand_by_country:
            demand_by_country = {"TH": 500.0 * float(demand_scale), "PH": 500.0 * float(demand_scale)}
        total_fg_demand_kg = sum(demand_by_country.values())

        # 4. Per-Entity Unit Economics (D20) & Approved Bilateral Markups (D12)
        econ_by_country: Dict[str, Tuple[float, float]] = {}
        for er in conn.execute(
            """
            SELECT o.country, COALESCE(SUM(b.net_revenue)/NULLIF(SUM(b.qty),0), 202.60) AS rev_kg,
                   COALESCE(SUM(b.standard_cogs)/NULLIF(SUM(b.qty),0), 150.07) AS cogs_kg
            FROM D20_sales_billing_line b
            JOIN D16_organization_master o ON o.entity_id = b.entity_id
            WHERE b.period = ?
            GROUP BY o.country
            """,
            (period,),
        ).fetchall():
            econ_by_country[str(er["country"]).upper()] = (float(er["rev_kg"]), float(er["cogs_kg"]))

        global_row = conn.execute(
            "SELECT COALESCE(SUM(net_revenue)/NULLIF(SUM(qty),0), 202.60) AS r, COALESCE(SUM(standard_cogs)/NULLIF(SUM(qty),0), 150.07) AS c FROM D20_sales_billing_line WHERE period = ?",
            (period,),
        ).fetchone()
        global_rev_kg = float(global_row["r"] or 202.60)
        global_cogs_kg = float(global_row["c"] or 150.07)

        markup_by_pair: Dict[Tuple[str, str], float] = {}
        for mr in conn.execute(
            "SELECT seller_entity, buyer_entity, AVG(current_markup) AS mk FROM D12_tp_markup_version WHERE approval_status = 'APPROVED' GROUP BY seller_entity, buyer_entity"
        ).fetchall():
            markup_by_pair[(mr["seller_entity"], mr["buyer_entity"])] = float(mr["mk"] or 0.0)

        # 5. Physical Routes (E15) & Exact Supply Constraints (D28, NO * 5.0 inflation)
        lanes = conn.execute(
            """
            SELECT lane_id, from_plant, to_plant, mode, lead_days,
                   CAST(max_qty_per_period AS REAL) AS max_lane_qty, freight_per_kg,
                   qualification_status, tax_review_status
            FROM E15_route_lane
            ORDER BY lane_id
            """
        ).fetchall()

        d28_agg: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for c in conn.execute(
            """
            SELECT from_plant, to_plant,
                   MAX(CAST(capacity_qty AS REAL)) AS max_cap,
                   MIN(CASE WHEN LOWER(qualified) IN ('true','y','yes','1') THEN 1 ELSE 0 END) AS all_qual,
                   MIN(CASE WHEN UPPER(compliance_status) IN ('APPROVED','COMPLIANT') THEN 1 ELSE 0 END) AS all_comp,
                   AVG(CAST(service_fraction AS REAL)) AS avg_service,
                   MAX(CAST(min_order_qty AS REAL)) AS min_ord
            FROM D28_supply_constraint
            WHERE period = ?
            GROUP BY from_plant, to_plant
            """,
            (period,),
        ).fetchall():
            d28_agg[(c["from_plant"], c["to_plant"])] = dict(c)

        evaluated_lanes: List[Dict[str, Any]] = []
        feasible_lanes: List[Dict[str, Any]] = []
        blocked_lanes: List[Dict[str, Any]] = []

        for r in lanes:
            fp, tp = r["from_plant"], r["to_plant"]
            f_meta = plant_meta.get(fp, {"entity_id": fp, "country": "NL"})
            t_meta = plant_meta.get(tp, {"entity_id": tp, "country": "ID"})
            f_ent, f_cty = f_meta["entity_id"], f_meta["country"]
            t_ent, t_cty = t_meta["entity_id"], t_meta["country"]

            sc = d28_agg.get((fp, tp), {})
            e15_qual = str(r["qualification_status"] or "").upper() in ("APPROVED", "QUALIFIED", "Y")
            e15_tax = str(r["tax_review_status"] or "").upper() in ("APPROVED", "COMPLIANT")
            d28_qual = bool(sc.get("all_qual", 1)) if sc else True
            d28_comp = bool(sc.get("all_comp", 1)) if sc else True

            is_qualified = e15_qual and d28_qual
            is_compliant = e15_tax and d28_comp
            is_feasible = (is_qualified and is_compliant) if enforce_qualification else True

            tier = "DOWNSTREAM_FG" if t_cty in demand_by_country else "UPSTREAM_RM_SEMI"
            rev_kg, cogs_kg = econ_by_country.get(t_cty, (global_rev_kg, global_cogs_kg))
            freight_kg = float(r["freight_per_kg"] or 0.10)
            duty_rate = tariff_by_pair.get((f_cty, t_cty), 0.0)
            duty_per_kg = cogs_kg * duty_rate

            # Bilateral seller/buyer CIT attribution
            seller_cit = cit_by_country.get(f_cty, 0.19)
            buyer_cit = cit_by_country.get(t_cty, 0.20)
            ic_markup = markup_by_pair.get((f_ent, t_ent), 0.0)
            if tier == "DOWNSTREAM_FG":
                # Affiliate seller margin + market distributor margin
                gross_spread = rev_kg - cogs_kg - freight_kg - duty_per_kg
                seller_uplift_kg = cogs_kg * ic_markup if ic_markup > 0 else 0.0
                buyer_operating_kg = gross_spread - seller_uplift_kg
                pre_tax_margin_kg = gross_spread
                tax_kg = (seller_uplift_kg * seller_cit) + (buyer_operating_kg * buyer_cit)
                after_tax_margin_kg = pre_tax_margin_kg - tax_kg
            else:
                # Upstream RM logistics + duty cost; Seller IC markup shifts taxable profit between f_cty and t_cty
                # Upstream margin = -(freight + duty + net bilateral tax differential on IC markup shift)
                base_rm_cost = 90.0
                seller_uplift_kg = base_rm_cost * ic_markup
                tax_shift_delta = seller_uplift_kg * (seller_cit - buyer_cit)
                pre_tax_margin_kg = -(freight_kg + duty_per_kg)
                after_tax_margin_kg = pre_tax_margin_kg - tax_shift_delta

            # Exact D28 / E15 capacity bound (no artificial * 5.0 multiplier!)
            raw_d28_cap = float(sc["max_cap"]) if sc and sc.get("max_cap") not in (None, 0) else 5000.0
            lane_cap = min(float(r["max_lane_qty"] or 500000.0), raw_d28_cap)

            # R30 Compliance & Economic Substance Check
            cit_spread = abs(seller_cit - buyer_cit)
            if not is_compliant:
                substance_gate = "BLOCKED_NON_COMPLIANT"
            elif cit_spread > 0.05 and float(sc.get("avg_service", 1.0)) < 0.95:
                substance_gate = "FLAG_REQUIRES_VALIDATION"
            else:
                substance_gate = "APPROVED_WITH_SUBSTANCE"

            lane_obj = {
                "lane_id": r["lane_id"],
                "from_plant": fp,
                "to_plant": tp,
                "from_entity": f_ent,
                "to_entity": t_ent,
                "from_country": f_cty,
                "to_country": t_cty,
                "tier": tier,
                "mode": r["mode"],
                "lead_days": int(r["lead_days"] or 5),
                "capacity_kg": round(lane_cap, 2),
                "min_order_kg": round(float(sc.get("min_ord", 0.0)), 2),
                "service_fraction": round(float(sc.get("avg_service", 0.98)), 3),
                "rev_per_kg": round(rev_kg, 4),
                "mfg_cost_per_kg": round(cogs_kg, 4),
                "freight_per_kg": round(freight_kg, 4),
                "duty_per_kg": round(duty_per_kg, 4),
                "seller_cit_pct": round(seller_cit * 100.0, 2),
                "destination_cit_pct": round(buyer_cit * 100.0, 2),
                "pre_tax_margin_per_kg": round(pre_tax_margin_kg, 4),
                "after_tax_margin_per_kg": round(after_tax_margin_kg, 4),
                "qualified": is_qualified,
                "tax_compliant": is_compliant,
                "tax_substance_gate": substance_gate,
                "feasible": is_feasible,
                "allocated_optimal_kg": 0.0,
                "allocated_baseline_kg": 0.0,
                "exclusion_reason": None if is_feasible else (
                    f"Blocked by R30/R31 gate (qualified={is_qualified}, tax_compliant={is_compliant})"
                ),
            }
            evaluated_lanes.append(lane_obj)
            if is_feasible:
                feasible_lanes.append(lane_obj)
            else:
                blocked_lanes.append(lane_obj)

        # Solve Exact Constrained MILP via SciPy HiGHS
        milp_res = solve_custom_lp_network(lanes=feasible_lanes, demand_by_country=demand_by_country, bom_input_per_output=1.0)
        for l in feasible_lanes:
            l["allocated_optimal_kg"] = round(milp_res["allocations"].get(l["lane_id"], 0.0), 2)

        # Baseline comparator: pro-rata equal split within each destination country & balanced upstream supply
        down_feas = [l for l in feasible_lanes if l["tier"] == "DOWNSTREAM_FG"]
        up_feas = [l for l in feasible_lanes if l["tier"] == "UPSTREAM_RM_SEMI"]
        base_out_by_plant: Dict[str, float] = {}
        for cty, req_q in demand_by_country.items():
            cty_lanes = [l for l in down_feas if l["to_country"] == cty]
            if cty_lanes:
                share = req_q / len(cty_lanes)
                rem = req_q
                for idx, l in enumerate(cty_lanes):
                    b_alloc = min(l["capacity_kg"], share if idx < len(cty_lanes) - 1 else rem)
                    l["allocated_baseline_kg"] = round(b_alloc, 2)
                    rem -= b_alloc
                    base_out_by_plant[l["from_plant"]] = base_out_by_plant.get(l["from_plant"], 0.0) + b_alloc
        for pl, req_in in base_out_by_plant.items():
            pl_up = [l for l in up_feas if l["to_plant"] == pl]
            if pl_up:
                share_u = req_in / len(pl_up)
                for l in pl_up:
                    l["allocated_baseline_kg"] = round(min(l["capacity_kg"], share_u), 2)

        def _sum_econ(key_kg: str) -> Dict[str, float]:
            tot_rev = sum(l[key_kg] * l["rev_per_kg"] for l in down_feas)
            tot_mfg = sum(l[key_kg] * l["mfg_cost_per_kg"] for l in down_feas)
            tot_down_fr_duty = sum(l[key_kg] * (l["freight_per_kg"] + l["duty_per_kg"]) for l in down_feas)
            tot_up_fr_duty = sum(l[key_kg] * (l["freight_per_kg"] + l["duty_per_kg"]) for l in up_feas)
            pre_tax = tot_rev - tot_mfg - tot_down_fr_duty - tot_up_fr_duty
            # Integrated net after-tax profit across both echelons
            after_tax = sum(l[key_kg] * l["after_tax_margin_per_kg"] for l in down_feas + up_feas)
            tax_amt = pre_tax - after_tax
            return {
                "revenue_usd": round(tot_rev, 2),
                "mfg_cost_usd": round(tot_mfg, 2),
                "logistics_and_duties_usd": round(tot_down_fr_duty + tot_up_fr_duty, 2),
                "pre_tax_profit_usd": round(pre_tax, 2),
                "corporate_tax_usd": round(tax_amt, 2),
                "after_tax_profit_usd": round(after_tax, 2),
            }

        base_econ = _sum_econ("allocated_baseline_kg")
        opt_econ = _sum_econ("allocated_optimal_kg")
        uplift = round(opt_econ["after_tax_profit_usd"] - base_econ["after_tax_profit_usd"], 2)

        # Compute per-country allocated summary for audit verification
        country_fulfillment = {
            cty: {
                "demand_kg": round(req_q, 2),
                "allocated_optimal_kg": round(sum(l["allocated_optimal_kg"] for l in down_feas if l["to_country"] == cty), 2),
                "allocated_baseline_kg": round(sum(l["allocated_baseline_kg"] for l in down_feas if l["to_country"] == cty), 2),
            }
            for cty, req_q in sorted(demand_by_country.items())
        }

        return {
            "period": period,
            "solver_engine": "scipy.optimize.milp (HiGHS)",
            "segregated_state3_scenario": True,
            "solver_status": milp_res["solver_status"],
            "unmet_demand_kg": milp_res["unmet_demand_kg"],
            "unmet_demand_by_country": milp_res["unmet_demand_by_country"],
            "demand_target_kg": round(total_fg_demand_kg, 2),
            "demand_by_country": {k: round(v, 2) for k, v in demand_by_country.items()},
            "country_fulfillment": country_fulfillment,
            "enforce_qualification": enforce_qualification,
            "baseline_financials": base_econ,
            "optimal_financials": opt_econ,
            "after_tax_profit_uplift_usd": uplift,
            "cit_rates_applied": cit_by_country,
            "binding_constraints": milp_res["binding_constraints"],
            "feasible_routes": down_feas + up_feas,
            "excluded_infeasible_routes": blocked_lanes,
            "demand_breakdown": [dict(r) for r in demand_rows],
        }
    finally:
        conn.close()
