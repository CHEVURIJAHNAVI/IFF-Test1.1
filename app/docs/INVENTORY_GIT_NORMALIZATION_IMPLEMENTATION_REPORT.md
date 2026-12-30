# Inventory & GIT Normalization & Intelligence — Implementation Report

## 1. Executive Summary
The **Inventory & GIT** tab inside the Finance Controller workspace has been redesigned into an enterprise-grade, three-view financial decision intelligence workspace combining **Level 1 — Deterministic Automation** with **Level 2 — Graph, Cost-Layer, GIT Cutoff, and Predictive Runoff Intelligence**:
- **View 1 — Overview** (`What is happening, and what should I do now?`): High-signal KPIs, mutually exclusive exposure categorization (`Raw Materials`, `Intermediates (SEMI)`, `Finished Goods`, `Goods in Transit`) with explicit zero-double-counting protection, locked approved costing policy (`FIFO`), data readiness gate separating `BLOCKING` vs `WARNING` checks, and proactive AI findings.
- **View 2 — Normalization Results** (`How much should inventory be normalized, and why?`): Staged normalization execution (`inv_normalization_runs`), financial roll-forward bridge (`Opening + New Additions - Released to COGS ± Transit/Timing/FX == Closing`), `All Inventory | Stock on Hand | Goods in Transit` scope subviews, Documented Historical Reconstruction vs Approved Cost-Layer (`FIFO`) vs Analytical Simulations (`MWA`, `Weighted Avg`, `LIFO`), **Material Investigation Drawer** (mixed old/new pricing stacked bar + 7 collapsed sections), **GIT Shipment Investigation Drawer**, and blocking exception workflow with dual-control Segregation of Duties (`SoD`).
- **View 3 — Exposure & Outlook** (`Where does remaining TP exposure reside, and when will it affect profitability?`): Synchronized with `Standard COGS Normalization -> Phase Transition Intelligence` via shared `phase_transition_service.py` and `forecast_engine.py`, delivering a 6-stage non-additive lifecycle visualization, leak-free reserve runoff & future exposure forecast (`Backtest WAPE: 5.25% HOLT_TREND`), prioritized slow-turnover contributors, and a collapsed non-mutating **What-If Scenario Simulator**.

---

## 2. Business Problems & Analytical Hypotheses Traceability Matrix

| Problem / Hypothesis | Requirement / Challenge | Backend Service & Engine | API Endpoint / Tool | Frontend UI Component | Verification Status |
|---|---|---|---|---|---|
| **P09** | Purchase, consumption & sales timing differences | `inventory_workspace_service.py` (`_compute_inventory_payload`, Financial Roll-Forward) & `inventory/service.py` | `GET /api/v1/inventory-workspace/overview` | `InventoryWorkspace.tsx` (Roll-Forward Bridge) & `InventoryOutlookView.tsx` | Verified (`test_12`, `test_20`, E2E) |
| **P10** | Mixed old and new TP pricing inventory | `inventory/service.py` (`_simulate_d22_pool_valuations`, `allocate_inventory_layers`, `allocate_chronological_movements`) & `inventory_workspace_service.py` | `GET /api/v1/inventory-workspace/materials/{ipc}/details` | `MaterialInvestigationDrawer.tsx` (Mixed Stacked Bar, Batch Schedule) | Verified (`test_09`, `test_10`, `test_11`, E2E on `DEMO-RM-025`) |
| **P11** | TP costs embedded in intermediates & finished goods | `X_batch_rm_genealogy`, `D06_bom_edge`, `D14_product_flow_evidence` in `get_material_investigation` | `GET /api/v1/inventory-workspace/materials/{ipc}/details` (`multi_level_traceability`) | `MaterialInvestigationDrawer.tsx` (Section 4 BOM & Genealogy) + Mutually Exclusive Category Panel | Verified (`test_04`, `test_18`, zero double-counting) |
| **P12** | TP impact on Goods in Transit (GIT) | `_evaluate_git_recognition` (`D09`, `X_shipment_event`, `D04` Incoterms, duplicate SOH+GIT detection) & `compute_git_unreceived` | `GET /api/v1/inventory-workspace/git/{shipment_id}/details`, `/api/v1/inventory/git-check` | `InventoryWorkspace.tsx` (`GIT` scope) & `GitShipmentDrawer.tsx` | Verified (`test_13`–`test_17`, E2E `2025-11` & `2025-12`) |
| **P13** | Manual historical price reconstruction & FX conversion | `_reconstruct_historical_price` (`Current / (1 + curr_m) * (1 + prev_m)`) + `D18_fx_rate` `convert_currency` | `GET /api/v1/inventory-workspace/overview?currency=...`, `.../materials/{ipc}/details` | `MaterialInvestigationDrawer.tsx` Reconstruction Card & Global Currency Selector | Verified (`test_07`, `test_08`, `test_19`) |
| **P14** | Dependency on IT/manual SAP extracts across D04/D08/D09/D12/D22 | `run_inventory_normalization` staged pipeline & `inv_normalization_runs` persistence | `POST /api/v1/inventory-workspace/runs`, `GET /api/v1/inventory-workspace/export` | `InventoryWorkspace.tsx` (`Run Normalization`, `Export CSV`, Readiness Checks) | Verified (`test_02`, `test_25`, `test_29`) |
| **P15** | Exception identification & review bottlenecks | `detect_inventory_exceptions_and_exclusions` (MAD outlier + missing rules + GIT cutoff/duplicate SOH+GIT) & `act_on_inventory_exception` | `POST /api/v1/inventory-workspace/exceptions/act` | `InventoryWorkspace.tsx` Priority Exceptions Panel & Submit blocking gate | Verified (`test_03`, `test_16`, `test_26`, `test_27`) |
| **P22** | Consolidated multi-entity / multi-country governance & SoD | `resolve_inventory_policy`, `review_inventory_run`, `enforce_no_self_approval`, `financial_scope` | `POST /api/v1/inventory-workspace/runs/{run_id}/review` | Locked Costing Policy Box & Submit / Approve / Reject controls | Verified (`test_01`, `test_25`, `test_28`) |
| **H03** | Mixed-price inventory attribution sensitivity (FIFO vs MWA vs LIFO) | Dual methodology calculation (`FIFO` Statutory vs `MWA` Chronological vs `WAVG` vs `LIFO` Analytical Only) | `tool_inv_material_deep_dive`, `material_details` | Toggleable simulation columns & Drawer Method Comparison | Verified (`test_09`, `test_10`, `test_11`, E2E) |
| **H07** | Predictive inventory turnover & future COGS timing | `inventory_outlook_service.py` sharing `evaluate_phase_transition_intelligence` & `run_leak_free_backtest` | `GET /api/v1/inventory-workspace/outlook`, `POST /api/v1/inventory-workspace/outlook/what-if` | `InventoryOutlookView.tsx` (6-Stage Lifecycle, Runoff Chart, Contributors, What-If Simulator) | Verified (`test_20`–`test_24`, E2E) |

---

## 3. Observed Financial Verification Results (`2025-12`, Global Scope, `USD`)
- **Closing Inventory Value (`SOH + GIT`):** `$355,667.99` (`$292,809.28` Raw Materials + `$62,858.72` Finished Goods + `$0.00` Intermediates + `$0.00` GIT — `2025-12` shipments completed GR on `2025-12-04`; `2025-11` carries live open GIT lines e.g. `DEMO-SHIP-0002875` at `$1,700.00` / `$700.00` TP).
- **Approved FIFO TP Reserve (`E04_normalization_ledger INVENTORY` Tie-Out):** `$53,590.25` (Category rounded breakdown: `$46,136.92` RM + `$7,453.34` FG + `-$0.01` rounding residual = `$53,590.25`, `E04 Variance: $0.00`, `D29 Stock Variance: $0.00`).
- **Documented Methodology vs Cost-Layer Variance:** `$34,111.78` documented uniform reconstruction vs `$53,590.25` approved FIFO batch-layer reserve (`−$19,478.47` variance).
- **Financial Roll-Forward Bridge:** Opening `$59,139.99` + New Additions `$373,019.20` − Released to COGS `$371,428.93` ± Transit/Timing/FX `−$7,140.00` = Closing `$53,590.25` (`Bridge Diff: $0.00`).
- **Mixed Layer Spotlight (`DEMO-RM-025` @ `DEMO-P-ID1`):** `351.10 KG` (`13` batches: `38%` / `133.46 KG` base/old pricing `$14,093.38` vs `62%` / `217.64 KG` revised TP `$32,558.94`; Approved FIFO `$9,576.16` vs Analytical MWA `$7,720.44` vs Periodic WAVG `$2,784.80` vs LIFO `$0.00`).

---

## 4. AI Specialist Tools & Event Triggers Added
- **Four New Typed RBAC Agent Tools** (`backend/app/domains/intelligence/orchestrator.py`, total registry now **23 tools**):
  1. `tool_inv_workspace_status` — *Inventory & Cost-Layer Intelligence Agent*
  2. `tool_inv_material_deep_dive` — *Historical Pricing & Reconciliation Agent*
  3. `tool_inv_git_investigation` — *GIT Cutoff & Ownership Agent*
  4. `tool_inv_exposure_outlook` — *Aging & Exposure Horizon Agent*
- **Proactive Business Triggers** (`backend/app/domains/workflows/trigger_engine.py`): `INV_T01_MIXED_PRICING_MATERIAL`, `INV_T03_DUPLICATE_SOH_GIT`, `INV_T05_STALE_RUN`, plus `dispatch_inventory_event(...)` marking stale `inv_normalization_runs` on pricing/movement events (`POST /api/v1/inventory-workspace/triggers/dispatch`).

---

## 5. Preserved Baselines & Limitations Disclosed
- Preserved `get_inventory_intelligence(...)`, `cogsCoverage`, `ageKey`, `Cogs`, `Manufacturing Variance`, `GL Reconciliation`, `Country Profit Bridge`, and all existing design tokens cleanly.
- Analytical methods (`MWA`, `Weighted Avg`, `LIFO`) are strictly marked `SIMULATION / ANALYTICAL ONLY` and cannot override the Tax/Finance-locked `FIFO` closing policy.
- All data originates deterministically from synthetic SQLite tables (`data/uc02_state2.db`) without claiming live ERP/SAP connectivity.
- Pre-auth initial page load emits a standard `401` on `/api/v1/auth/me` prior to demo login; all authenticated calls across views, drawers, simulator, Ask AI, and adjacent tabs completed with HTTP `< 400` and `0` console errors.
