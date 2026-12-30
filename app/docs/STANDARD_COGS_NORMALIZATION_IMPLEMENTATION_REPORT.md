# Standard COGS Normalization Enhancement — Implementation Report

**Repository:** `D:\UC-02\uc02-product-flow-explorer`  
**Completion Date:** 2026-12-23  
**Workflow Pattern:** **Understand → Calculate → Investigate → Predict → Validate → Act** inside the existing Finance Controller workspace (`Standard COGS Normalization` tab).

---

## 1. Existing Capabilities Reused
- **Core COGS Calculations (`backend/app/domains/normalization/cogs_engine.py`):** Reused `compute_phase1_acc`, `evaluate_phase_transition`, `_reconstruct_old_price`, and `compute_cogs_normalization` (R10 ACC proxy, R11 prior-month RM price delta × consumed qty, R12 old-price exclusion, R13 transition checks, R14 BOM shadow, and E04 ledger tie-out).
- **TP vs Non-TP Attribution (`backend/app/domains/finance/variance_attribution_engine.py`):** Reused deterministic `cost_first` attribution to isolate TP markup shifts from non-TP supplier cost and consumption movements.
- **Lineage & Inventory (`backend/app/domains/lineage/service.py`, `inventory/service.py`, `knowledge_graph.py`):** Reused batch/BOM traceability and SOH/GIT inventory valuation layers.
- **Predictive Demand Backtesting (`backend/app/domains/planning/forecast_engine.py`):** Reused leak-free expanding-window backtester (`HOLT_TREND` winner, `WAPE 5.25%`) and `_holt_predict`.
- **RBAC, Exceptions & Audit (`auth/rbac.py`, `orchestration/service.py`):** Reused `FinanceScope`, `enforce_no_self_approval`, `financial.normalization.approve`, and `audit_exceptions`.

---

## 2. New Capabilities Implemented
1. **Effective-Dated Approved Country Phase Policies (`cogs_country_phase_policies`):** Replaced free user phase override with governed country policies (`TH` and `PH` in `PHASE_1`, `ID` in `PHASE_2` with configurable sold-intermediate treatment).
2. **Automated Product Eligibility & 9-Item Readiness Checklist:** Classifies every eligible sold FG and intermediate product (`TP_AFFECTED`, `UNAFFECTED`, `REQUIRES_INVESTIGATION`, `INSUFFICIENT_DATA`) distinguishing blocking ACC/policy gaps from warnings.
3. **Controlled Staged COGS Runs (`cogs_normalization_runs`):** Executes 8 deterministic calculation stages, tracks Draft → Submitted → Approved state, preserves Documented Methodology amounts separately from Attribution-Reviewed proposals, and surfaces non-TP ACC contamination exceptions.
4. **Phase Transition Intelligence (`phase_transition_service.py`):**
   - Visual Phase Transition Timeline (`TP Revision -> Phase 1 -> Assessment -> Forecast Window -> Approved Date`).
   - Statistical Purchase Stabilization (`D04` & `D12` variability CV, revised volume %, months since TP revision).
   - 5 Uncombined Inventory & Turnover Indicators (`RM`, `SEMI`, `FG`, `Consumption`, `Sales Recognition` with exact numerators/denominators).
   - Delaying Material Contributors ranked by old-stock exposure & estimated depletion months.
   - Predictive Old-Stock Depletion Curve (`Faster`, `Expected`, `Slower`) + non-mutating **What-If Simulator**.
   - **Parallel Phase 2 Preview** on strictly comparable country scope without activating Phase 2.
   - Segregation-of-Duties **Phase Transition Submission & Approval Workflow** updating future effective periods cleanly while keeping closed historical runs immutable.

---

## 3. Frontend Components Created or Modified
- Created [StandardCogsWorkspace.tsx](file:///D:/UC-02/uc02-product-flow-explorer/frontend/src/modules/financeController/cogs/StandardCogsWorkspace.tsx) (3 internal views: `1. Normalization Overview`, `2. Normalization Results`, `3. Phase Transition Intelligence`).
- Created [CogsProductDrawer.tsx](file:///D:/UC-02/uc02-product-flow-explorer/frontend/src/modules/financeController/cogs/CogsProductDrawer.tsx) (6-section A–F product investigation drawer with 12-month ACC chart, expandable multi-level BOM trace, 6-stage lifecycle, and SAP source evidence).
- Created [PhaseTransitionView.tsx](file:///D:/UC-02/uc02-product-flow-explorer/frontend/src/modules/financeController/cogs/PhaseTransitionView.tsx).
- Modified [Balances.tsx](file:///D:/UC-02/uc02-product-flow-explorer/frontend/src/modules/financeController/Balances.tsx) (wired `Cogs` to `StandardCogsWorkspace` while preserving `cogsCoverage` and `Inventory` intact) and [v1Api.ts](file:///D:/UC-02/uc02-product-flow-explorer/frontend/src/services/v1Api.ts).

---

## 4. Backend Services & APIs Created or Modified
- Created [cogs_workspace_service.py](file:///D:/UC-02/uc02-product-flow-explorer/backend/app/domains/normalization/cogs_workspace_service.py)
- Created [phase_transition_service.py](file:///D:/UC-02/uc02-product-flow-explorer/backend/app/domains/normalization/phase_transition_service.py)
- Modified [state2_db.py](file:///D:/UC-02/uc02-product-flow-explorer/backend/app/db/state2_db.py) (`cogs_country_phase_policies`, `cogs_normalization_runs`, `cogs_phase_transition_requests`)
- Added 12 REST endpoints in [v1_routes.py](file:///D:/UC-02/uc02-product-flow-explorer/backend/app/api/v1_routes.py):
  - `GET /api/v1/cogs-workspace/overview`
  - `POST /api/v1/cogs-workspace/runs`
  - `POST /api/v1/cogs-workspace/runs/{run_id}/review`
  - `GET /api/v1/cogs-workspace/products/{ipc}/details`
  - `POST /api/v1/cogs-workspace/exceptions/act`
  - `GET /api/v1/cogs-workspace/phase-transition`
  - `POST /api/v1/cogs-workspace/phase-transition/what-if`
  - `POST /api/v1/cogs-workspace/phase-transition/compare-phases`
  - `POST /api/v1/cogs-workspace/phase-transition/submit`
  - `POST /api/v1/cogs-workspace/phase-transition/{request_id}/decide`
  - `POST /api/v1/cogs-workspace/triggers/dispatch`
  - `GET /api/v1/cogs-workspace/export`

---

## 5. AI Agents, Semantic Layer, Knowledge Graph & Datasets
- **5 Logical Agents (`orchestrator.py` & `intelligence/service.py`):** Registered `tool_cogs_workspace_status`, `tool_cogs_product_deep_dive`, and `tool_phase_transition_intelligence` alongside existing `tool_cogs_normalization` and `tool_flow_trace`, routing across `COGS Normalization Agent`, `Product Traceability Agent`, `TP Attribution Agent`, `Phase Transition Agent`, and `Financial Validation Agent`.
- **Proactive Triggers (`trigger_engine.py`):** Added `COGS_T01_NON_TP_CONTAMINATION`, `COGS_T03_STALE_RUN`, and `dispatch_cogs_event(...)`.
- **Datasets Consumed:** `D03`, `D04`, `D05`, `D06`, `D07`, `D08`, `D12`, `D13`, `D14`, `D15`, `D16`, `D18`, `D20`, `D22`, `E02`, `E04`, `E07`, `X_batch_tp_cost_slice`, `X_forecast_actual_comparison`.

---

## 6. Validation, Forecasts & Automated Test Results (Verified Post-Final-Edit)
- **Full Backend Regression (`pytest -q`):** **168 passed in 208.67s** (`0` failed, `0` skipped) — including all 26 COGS/Phase Transition scenarios in [test_cogs_workspace_suite.py](file:///D:/UC-02/uc02-product-flow-explorer/backend/tests/test_cogs_workspace_suite.py).
- **Frontend Tests & Build (`npm test -- --run; npm run build`):** **16 passed across 3 files**, TypeScript + Vite build exited `0` (`dist/assets/index-dXBtrAm-.js 537.70 kB`).
- **Live Browser E2E Verification (`http://127.0.0.1:8011`, `1440x900` & `390x844`):**
  - `0` console errors, `0` failed HTTP requests (`>= 400`).
  - **Phase 1 `TH` Run (`2025-12`):** `Reported COGS = $267,878.88`, `Documented Phase 1 = $17,442.45`, `Proposed TP-Attributed = $15,944.55`, `Normalized COGS = $251,934.33`, `Unresolved / Non-TP = $1,497.90` (`6` exceptions flagged).
  - **`DEMO-FG-019` Drawer:** Matches schedule (`Documented = $2,424.94`, `Proposed TP = $2,114.55`, `Normalized = $31,556.25`) with 16 multi-level BOM nodes, 6-stage lifecycle (`Purchased $21,207.50`, `Consumed $5,660.75`, `SOH $566.08`, `Sold $5,324.23`), and 12-month ACC trend chart.
  - **Phase Transition Intelligence (`TH`):** `Continue Phase 1`, Purchase Stabilization `5 mo` (`Price CV = 0.0132`), 5 separate turnover bars (`52.2%` RM, `76.3%` SEMI, `100%` FG), Holt forecast (`WAPE 5.25%`) predicting `2026-03 to 2026-04`, What-If (`Demand x 1.3 -> 2026-03`), and Parallel Comparison (`$17,442.43` vs `$33,796.03`).
  - **Approved Phase 2 Experience (`ID`):** `Phase 2 — Material Consumption-Based`, `10` sold intermediates (`$574,287.20` reported, `$43,446.29` TP adj, `$530,840.91` normalized COGS).
- **Captured Screenshot Paths:**
  - Overview (`TH` Phase 1): `browser_evidence/.../step_4_shot_1_overview_th.png` (`step_59_shot_1_fix1_view1_checklist_full.png`)
  - Phase 1 Results (`TH`): `step_59_shot_2_fix2_view2_results_desktop.png`
  - Product Drawer (`DEMO-FG-019`): `step_62_shot_1_fix3_drawer_header_parity.png`
  - Phase Transition Intelligence: `step_14_shot_1_phase_transition.png`
  - Parallel Phase 2 Comparison: `step_16_shot_1_parallel_preview.png`
  - Approved Phase 2 (`ID`): `step_20_shot_1_phase2_id.png`
  - Mobile (`390x844`): `step_64_shot_1_fix4_mobile_waterfall.png`

---

## 7. Business Problem Traceability Matrix

| Business Problem | Frontend Capability | Backend & AI Implementation | Source Evidence | Test Coverage |
|---|---|---|---|---|
| Embedded TP in FGs | Eligibility summary & Results schedule | `_build_product_eligibility_and_readiness`, `Product Traceability Agent` | `D20`, `D14`, `D12` | `test_03_04_10_11_13`, `test_09` |
| Complex multi-level BOM | Expandable D Drawer Trace tab | Multi-level `D03`/`D06` walker with Planned BOM fallback | `D03`, `D06`, `X_batch_*` | `test_03_04_10_11_13` |
| Manual Phase 1 / Phase 2 | Staged `Run` workflow + View 2 Results | `compute_phase1_acc`, `compute_cogs_normalization`, `COGS Normalization Agent` | `D07`, `D20`, `D03`, `D04` | `test_01_to_05`, `test_09` |
| Non-TP ACC contamination | Documented vs Proposed TP Bridge & Exceptions | Shared `variance_attribution_engine`, `TP Attribution Agent` | `D03`, `D04`, `D12` | `test_03_04_10_11_13` |
| Phase 2 transition timing | Timeline, 5 Turnovers, Delaying Materials, Forecast | `phase_transition_service`, `Phase Transition Agent`, `forecast_engine` (`HOLT_TREND`) | `D04`, `D08`, `D22`, `D12` | `test_12_17_18_19_20` |
| What-If & Parallel Comparison | Simulator controls + Parallel Preview card | `simulate_transition_what_if`, `compare_phase1_vs_phase2_parallel` | `D07`, `D03`, `E04` | `test_12_17_18_19_20` |
| Approval & SoD Governance | Submit/Approve Run & Transition Workflow | `submit_or_approve_cogs_run`, `decide_phase_transition_request` | `cogs_country_phase_policies` | `test_21_22_23_24`, `test_25_26` |

---

## 8. Limitations & Business Rules Requiring IFF / Srividya Confirmation
1. **Synthetic Data Scope:** Calculations operate on the supplied SQLite State 2 synthetic ledger (`data/uc02_state2.db`) rather than live SAP RFC extracts.
2. **Configurable Policies Seeded Provisionally (`TH`/`PH` = Phase 1 ref `2025-04..2025-06`, `ID` = Phase 2 sold intermediates, `15%` old-stock share threshold, `30` stabilization days):** All thresholds and initial effective-dated country assignments are governed configuration records requiring official IFF Tax & Finance sign-off prior to production cutover.
3. **Sold Intermediates vs Finished Goods:** Inclusion of `D13` intercompany intermediates inside COGS normalization is controlled via `include_sold_intermediates` in `cogs_country_phase_policies` awaiting confirmation for entities outside `ID`.
