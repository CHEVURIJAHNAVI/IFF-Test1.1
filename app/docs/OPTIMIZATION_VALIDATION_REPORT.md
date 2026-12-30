# Optimization Validation Report (`UC8`) — IFF UC02 (Post-Remediation)

## 1. Constrained Multi-Echelon MILP/LP Formulation (`planning/optimizer_engine.py`)
- **Solver Engine:** Real HiGHS Linear/Mixed-Integer solver (`scipy.optimize.milp` over NumPy constraint matrices), replacing the prior greedy loop heuristic.
- **Exact Constraints Enforced:**
  1. **Segregated Country Destination Demand (`D27`):** `SUM_{l -> country c} x_l == demand_by_country[c]` separately for Thailand (`1,584 kg`) and Philippines (`1,584 kg`) at `1.0x` scale — no cross-country demand pooling.
  2. **Intermediate Plant Echelon Mass Balance:** `SUM inbound(p) == bom_input_per_output * SUM outbound(p)` at each Indonesian manufacturing plant.
  3. **Exact `D28` / `E15` Capacities:** Uses exact `min(E15.max_qty_per_period, D28.capacity_qty)` (`<= 5,000 kg`), removing the artificial `* 5.0` multiplier.
  4. **MILP Minimum Order Linking (`min_order_qty > 0`):** Binary indicators `z_l in {0, 1}` with `min_order * z_l <= x_l <= cap * z_l`.
  5. **Bilateral Affiliate CIT & `R30` Substance Gate:** Uses seller & destination CIT rates (`D26`: `NL 17%`, `US 18%`, `ID 19%`, `TH 20%`, `PH 21%`), entity revenue/COGS (`D20`), and bilateral tariff assumptions (`D26`), tagging `tax_substance_gate`.
  6. **Strict Infeasibility Detection:** Fails closed with `INFEASIBLE_CAPACITY_SHORTFALL` or `INFEASIBLE_COUNTRY_ROUTE_BLOCKED` when constraints cannot be met.

## 2. Independent & Browser Verification (`REM-08`)
- `tests/test_stage5_remediation_optimizer.py::test_custom_lp_small_case_exact_kkt_optimum_min_order_and_infeasibility`: Verified exact small-case analytical optimum (`$1,020.00`), active `min_order_kg=40` MILP reallocation (`$960.00`), and capacity shortfall detection.
- `tests/test_stage5_remediation_optimizer.py::test_live_state2_optimizer_enforces_country_demand_d26_and_capacity_shortfall`: Verified `TH CIT = 20%`, `PH CIT = 21%`, `TH=1,584 kg`, `PH=1,584 kg`, upstream=downstream conservation, and `8.0x` demand -> `INFEASIBLE_CAPACITY_SHORTFALL`.
- **Chromium UI Verified:** `Strategic Opportunities` (`FlowOptimizationScreen.tsx`) defaults `TH CIT %` to `D26 Baseline (20%)` and solves to `OPTIMAL` (`$126,978.19 -> $132,684.39`, `+$5,706.2`, `DEMO-LANE-ID1-PH1 = 1,584 kg`, `DEMO-LANE-ID1-TH1 = 1,584 kg`).
