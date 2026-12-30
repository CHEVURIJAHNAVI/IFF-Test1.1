"""Stage 5 Independent Constrained LP/MILP Optimizer Tests: Country Demand Separation, Mass Balance, min_order_qty & Infeasibility."""
from __future__ import annotations

from app.domains.planning.optimizer_engine import solve_after_tax_route_optimization, solve_custom_lp_network


def test_custom_lp_small_case_exact_kkt_optimum_min_order_and_infeasibility() -> None:
    # 1. Exact small 4-lane multi-echelon network with known hand-derived global optimum:
    # Upstream: UP1 (NL->ID1, cap=200, margin=-1/kg), UP2 (US->ID2, cap=200, margin=-2/kg)
    # Downstream to TH (demand=120 kg):
    #   DN1 (ID1->TH1, cap=100, margin=$10/kg)
    #   DN2 (ID2->TH2, cap=100, margin=$8/kg)
    # Because DN1 has capacity 100 kg and higher integrated margin (10 - 1 = $9/kg vs 8 - 2 = $6/kg),
    # exact LP optimum MUST allocate: DN1=100, DN2=20, UP1=100, UP2=20 -> Obj = 100*9 + 20*6 = $1,020.00
    lanes = [
        {"lane_id": "UP1", "from_plant": "NL1", "to_plant": "ID1", "to_country": "ID", "tier": "UPSTREAM_RM_SEMI", "capacity_kg": 200.0, "min_order_kg": 0.0, "after_tax_margin_per_kg": -1.0},
        {"lane_id": "UP2", "from_plant": "US1", "to_plant": "ID2", "to_country": "ID", "tier": "UPSTREAM_RM_SEMI", "capacity_kg": 200.0, "min_order_kg": 0.0, "after_tax_margin_per_kg": -2.0},
        {"lane_id": "DN1", "from_plant": "ID1", "to_plant": "TH1", "to_country": "TH", "tier": "DOWNSTREAM_FG", "capacity_kg": 100.0, "min_order_kg": 0.0, "after_tax_margin_per_kg": 10.0},
        {"lane_id": "DN2", "from_plant": "ID2", "to_plant": "TH2", "to_country": "TH", "tier": "DOWNSTREAM_FG", "capacity_kg": 100.0, "min_order_kg": 0.0, "after_tax_margin_per_kg": 8.0},
    ]
    res = solve_custom_lp_network(lanes=lanes, demand_by_country={"TH": 120.0}, bom_input_per_output=1.0)
    assert res["solver_status"] == "OPTIMAL"
    assert res["allocations"] == {"UP1": 100.0, "UP2": 20.0, "DN1": 100.0, "DN2": 20.0}
    assert res["objective_after_tax_profit_usd"] == 1020.0

    # 2. Enforce min_order_kg=40 on DN2 -> forcing 40 kg on DN2 leaves only 80 kg for DN1 (80*9 + 40*6 = 720 + 240 = $960.00)
    lanes[3]["min_order_kg"] = 40.0
    res_min = solve_custom_lp_network(lanes=lanes, demand_by_country={"TH": 120.0}, bom_input_per_output=1.0)
    assert res_min["solver_status"] == "OPTIMAL"
    assert res_min["allocations"] == {"UP1": 80.0, "UP2": 40.0, "DN1": 80.0, "DN2": 40.0}
    assert res_min["objective_after_tax_profit_usd"] == 960.0

    # 3. Exceed total capacity (demand=250 > 200 cap) -> must fail closed as INFEASIBLE_CAPACITY_SHORTFALL
    res_inf = solve_custom_lp_network(lanes=lanes, demand_by_country={"TH": 250.0}, bom_input_per_output=1.0)
    assert res_inf["solver_status"] == "INFEASIBLE_CAPACITY_SHORTFALL"
    assert res_inf["unmet_demand_kg"] > 0


def test_live_state2_optimizer_enforces_country_demand_d26_and_capacity_shortfall() -> None:
    # Default uses exact D26 rates (TH CIT = 20%, PH CIT = 21%) and keeps TH & PH demand strictly segregated
    opt = solve_after_tax_route_optimization(period="2025-12", demand_scale=1.0, enforce_qualification=True)
    assert opt["solver_engine"] == "scipy.optimize.milp (HiGHS)"
    assert opt["solver_status"] == "OPTIMAL"
    assert opt["cit_rates_applied"]["TH"] == 0.2
    assert opt["cit_rates_applied"]["PH"] == 0.21
    assert opt["country_fulfillment"]["TH"]["allocated_optimal_kg"] == opt["country_fulfillment"]["TH"]["demand_kg"]
    assert opt["country_fulfillment"]["PH"]["allocated_optimal_kg"] == opt["country_fulfillment"]["PH"]["demand_kg"]

    # Upstream conservation: total upstream allocated == total downstream allocated
    up_kg = sum(l["allocated_optimal_kg"] for l in opt["feasible_routes"] if l["tier"] == "UPSTREAM_RM_SEMI")
    dn_kg = sum(l["allocated_optimal_kg"] for l in opt["feasible_routes"] if l["tier"] == "DOWNSTREAM_FG")
    assert abs(up_kg - dn_kg) <= 0.1

    # No * 5.0 cap inflation: each lane cap is bounded by D28 max_cap (<= 5000 kg); 8x demand must become infeasible!
    assert all(l["capacity_kg"] <= 5000.0 for l in opt["feasible_routes"])
    opt_inf = solve_after_tax_route_optimization(period="2025-12", demand_scale=8.0, enforce_qualification=True)
    assert opt_inf["solver_status"] == "INFEASIBLE_CAPACITY_SHORTFALL"
