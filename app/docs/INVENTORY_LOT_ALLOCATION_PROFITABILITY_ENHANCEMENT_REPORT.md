# Inventory Movement, Lot Allocation & Order Profitability Enhancement Report

## 1. Executive Summary & Capability Classification

This enhancement extends the existing **Inventory & GIT** workspace inside the Finance Controller persona without adding new sidebar tabs or altering existing approved accounting methodologies (`FIFO`, Phase 1/Phase 2 COGS normalization, `Country Profit Bridge`, or `Manufacturing Variance`).

| Capability Area | Status | Evidence / Notes |
|---|---|---|
| Inventory Movement & Destination Intelligence (`ACTUAL` / `CONFIRMED` / `EXPECTED`) | **Completed** | Uses live `D03`, `D13`, `D20`, `D22`, `D27`, `D06`, and `inv_lot_allocations`. Distinctly separates issued cohorts, open reservations, and demand-plan projections without uniform TP averaging. |
| Lot-Level Inventory Composition & Multi-Source Analysis | **Completed** | Preserves individual suppliers, purchase dates, POs, FX rates, historical `D12` markups, and `TP` vs `Non-TP` acquisition cost deltas (`variance_attribution_engine`). |
| Order-Level Lot Allocation & Independent Percentages | **Completed** | Deterministic `allocate_order_lots` computes `% of lot used` and `% of order fulfilled` independently with non-overallocation and duplicate-reservation guards. |
| Multi-Level Product Cost Genealogy (`ACTUAL_GENEALOGY` vs `PLANNED_BOM_ESTIMATE`) | **Completed** | Recursive `X_batch_lineage` + `D03_process_order_component` traversal preserves financial conservation across intermediates; `D06_bom_edge` is kept strictly labeled as planned estimate. |
| Order Profitability Comparison & Local vs. Group Recognition | **Completed** | Side-by-side `Reported Accounting` vs `Lot-Attributed Analytical` vs `Normalized` margins for external & intercompany sales, preventing internal IC margin double-counting. |
| Constrained What-If Lot Allocation Simulator & Margin Forecasting | **Completed** | Non-mutating scenario testing with plant/quantity/expiry checks (`inv/allocation-scenarios`) and `D27`-backed profitability outlook with `<3` period refusal gate. |
| Unified Knowledge Graph, AI Specialist Tools & Triggers | **Completed** | Added `build_lot_level_trace` in `knowledge_graph.py`, `tool_inv_lot_destinations` + `tool_inv_order_profitability` (total 25 RBAC tools), and `INV_T06`/`INV_T07` triggers. |
| Confirmed Batch Reservations in Canonical Snapshot (`2025-12`) | **Dataset Gap / Disclosed** | Canonical `D08`/`D03` hold `CLOSED` orders (`D09` open GIT in `2025-11`, `$0` open GIT in `2025-12`). `inv_lot_allocations` supports live confirmed reservations; empty canonical state discloses `0.00 KG` honestly rather than fabricating orders. |
| Live ERP / SAP S/4HANA Integration | **Synthetic Mode Only** | All runtime data reads/writes operate against `data/uc02_state2.db`. |

---

## 2. Existing Capabilities Reused

- **Core Inventory Valuation & Aging:** `backend/app/domains/inventory/service.py` (`get_inventory_intelligence`, `allocate_inventory_layers`, `allocate_chronological_movements`, `compute_git_unreceived`) and `backend/app/domains/inventory/inventory_workspace_service.py` (`get_inventory_workspace_overview`, `get_material_investigation`, `get_git_shipment_investigation`, roll-forward & E04/D29 reconciliation).
- **TP vs Non-TP Decomposition:** `backend/app/domains/finance/variance_attribution_engine.py` (`decompose_variance_line`, `cost_first` policy mode).
- **Forecasting & Phase Transition Alignment:** `backend/app/domains/normalization/phase_transition_service.py` (`_add_months`, `evaluate_phase_transition_intelligence`) and `backend/app/domains/planning/forecast_engine.py`.
- **RBAC, Scope & Currency:** `backend/app/auth/rbac.py`, `backend/app/domains/finance/scope.py` (`financial_scope`), `backend/app/domains/context/semantic_model.py` (`convert_currency` using `D18_fx_rate`).
- **Unified Knowledge Graph & AI Orchestrator:** `backend/app/domains/context/knowledge_graph.py`, `backend/app/domains/intelligence/orchestrator.py`, `backend/app/domains/workflows/trigger_engine.py`.

---

## 3. New & Enhanced Components and Endpoints

### Backend Modules & Schema
- `backend/app/db/state2_db.py`: Added `inv_lot_allocations` table (`UNIQUE(source_lot_id, destination_order_id, evidence_status)` preventing duplicate reservations).
- `backend/app/domains/inventory/inventory_lot_service.py`: `allocate_order_lots`, `get_inventory_lots_catalog`, `get_material_destinations` (`ACTUAL`, `CONFIRMED`, `EXPECTED`), `get_overview_movement_intelligence`.
- `backend/app/domains/inventory/order_profitability_service.py`: `get_order_cost_genealogy`, `get_order_lot_allocation_and_profitability`, `simulate_order_what_if_lots`, `get_profitability_and_destination_forecast`.
- `backend/app/domains/context/knowledge_graph.py`: Added `build_lot_level_trace` connecting `SUPPLYING_ENTITY -> PURCHASE_TX -> INVENTORY_LOT -> PROCESS_ORDER -> OUTPUT_LOT -> SALES_ORDER`.
- `backend/app/domains/intelligence/orchestrator.py` & `backend/app/domains/workflows/trigger_engine.py`: Added `tool_inv_lot_destinations`, `tool_inv_order_profitability` (25 total RBAC tools), order ID extraction (`DEMO-ORD/SALE/IC-...`), and triggers `INV_T06_MULTI_SOURCE_COST_SPREAD` & `INV_T07_ORDER_LOT_MARGIN_VARIANCE`.

### FastAPI REST Endpoints (`backend/app/api/v1_routes.py` & `frontend/src/services/v1Api.ts`)
- `GET /api/v1/inventory/overview-intelligence`
- `GET /api/v1/inventory/materials/{material_id}/lots`
- `GET /api/v1/inventory/materials/{material_id}/destinations`
- `GET /api/v1/inventory/orders/{order_id}/lot-allocation`
- `POST /api/v1/inventory/allocation-scenarios`
- `GET /api/v1/inventory/profitability-forecast`
- `GET /api/v1/context/knowledge-graph/lots`

### Frontend Components (4-Level Progressive Disclosure, `#711C3A` Design System)
- `frontend/src/modules/financeController/inventory/InventoryWorkspace.tsx`: Preserved 4 KPIs & normalization workflow; added compact **Inventory Movement & Cost Intelligence** summary card on `1. Overview` with secondary CTA **Investigate Inventory Movement →**.
- `frontend/src/modules/financeController/inventory/InventoryOutlookView.tsx`: Added **Inventory Movement & Destination Intelligence** (3-mode switcher, segmented destination bar, expandable destination orders) & **Lot-Attributed Profitability Outlook** (`D27` horizon).
- `frontend/src/modules/financeController/inventory/MaterialInvestigationDrawer.tsx`: Added **Inventory Lot Composition** summary + expandable lot table (`Lot | Supplier | Purchase Date | Remaining Qty | Cost/Unit | TP Exposure` + toggleable PO/FX/Reserved/`TP vs Non-TP` deltas).
- `frontend/src/modules/financeController/inventory/OrderInvestigationDrawer.tsx` *(new)*: Level 3 & 4 drawer displaying contributing lot breakdown, independent fulfillment %, Reported vs. Analytical vs. Normalized profitability comparison, Local vs. Group recognition note, collapsed Multi-Level Product Cost Genealogy tree, and collapsed What-If Lot Allocation Simulator.

---

## 4. Independent Calculation & Test Verification Results

### Backend & Frontend Automated Test Runs
- **Full Backend Regression (`pytest -q`):** **213 passed in 635.57s (`0` failed, `0` skipped)** — includes:
  - `tests/test_inventory_lot_profitability_suite.py`: **13 test suites covering all 35 mandatory scenarios + Section 44 exact numerical fixture** (`1,000 kg` / `$141,000` pool -> `400 kg` order = `$55,500` lot cost at `$138.75/kg`, `LOT-001 40%/50%`, `LOT-002 50%/37.5%`, `LOT-003 25%/12.5%`; `$80,000` rev -> `$24,500` analytical GP (`30.625%`) vs `$23,600` reported (`29.5%`) = `$900` spread; `overallocation`/`duplicate` ValueErrors; multi-level conservation; external vs IC elimination; forecast `<3` period refusal; constrained What-If simulator; KG DAG; RBAC `controller.id` 403 isolation).
  - `tests/test_inventory_workspace_suite.py`: **32/32 passed** (E04/D29 `$53,590.25` tie-out, roll-forward diff `$0.00`, SoD, GIT cutoff).
  - `tests/test_stage6_and_e2e.py`: **2/2 passed** (25-tool RBAC registry verified).
- **Frontend Unit & Build (`npm test -- --run && tsc -b && vite build`):** **16 passed (3 files)** and clean production build (`dist/assets/index-DHqHEVEC.js`, `616.39 kB`).

### Live Browser E2E Verification (`http://127.0.0.1:8011`, 1440×900, `Alice Chen` / `2025-12`)
- **Console Errors:** `0` | **HTTP ≥ 400 Responses:** `0` across all 23 requests (including `/api/v1/intelligence/ask` `HTTP 200`).
- **Observed Live Numbers:**
  - Enhanced Overview: Closing Inventory `$355,667.99`, FIFO TP Reserve `$53,590.25`; Expected Mfg `$183,062.30`, Expected IC `$103,853.88`, Expected External `$68,751.82`, Unallocated `$355,668.00`; `5` Multi-Source & `5` Cost-Spread materials, `5` orders with lot cost variance.
  - Material Drawer (`DEMO-RM-025`): `13` lots, `2` supplying entities, `$105.60 – $149.60/kg` cost range, Policy `FIFO`.
  - Production Order Drawer (`DEMO-ORD-0001771`): `110.00 KG`, `7` contributing lots, `$15,074.64` lot-attributed cost, `$608.80` TP attribution, `14`-node expanded `ACTUAL_GENEALOGY` + separate `PLANNED_BOM_ESTIMATE`.
  - External Sales Drawer (`DEMO-SALE-0001420`, `225.00 KG`): Revenue `$43,521.30`, Reported COGS `$32,238.00` (`$11,283.30` / `25.926%`) vs Lot-Attributed Analytical COGS `$38,028.20` (`$5,493.11` / `12.622%`) vs Normalized COGS `$32,933.52` (`$10,587.78` / `24.328%`).
  - Ask AI (`"Which inventory lots supplied DEMO-ORD-0001756 and where will DEMO-RM-025 stock go next?"`): Grounded `GEMINI_TOOL_CALLING` answer citing all 9 contributing lots & `DEMO-RM-025` destination split.
- **Captured Screenshot Paths:**
  - Enhanced Overview: `C:\Users\jchevuri.intern\.gemini\antigravity\brain\3f0c0993-84e1-481c-939d-dc4e192554f0\browser_sandbox\screenshots\step_6_shot_1.png`
  - Inventory Movement & Destination: `C:\Users\jchevuri.intern\.gemini\antigravity\brain\3f0c0993-84e1-481c-939d-dc4e192554f0\browser_sandbox\screenshots\step_8_shot_1.png`
  - Material Lot Composition Drawer: `C:\Users\jchevuri.intern\.gemini\antigravity\brain\3f0c0993-84e1-481c-939d-dc4e192554f0\browser_sandbox\screenshots\step_12_shot_1.png`
  - Order Lot Allocation Drawer: `C:\Users\jchevuri.intern\.gemini\antigravity\brain\3f0c0993-84e1-481c-939d-dc4e192554f0\browser_sandbox\screenshots\step_14_shot_1.png`
  - Product Cost Genealogy Tree: `C:\Users\jchevuri.intern\.gemini\antigravity\brain\3f0c0993-84e1-481c-939d-dc4e192554f0\browser_sandbox\screenshots\step_16_shot_1.png`
  - External Sales Profitability Comparison: `C:\Users\jchevuri.intern\.gemini\antigravity\brain\3f0c0993-84e1-481c-939d-dc4e192554f0\browser_sandbox\screenshots\step_20_shot_1.png`
  - Ask AI Grounded Response: `C:\Users\jchevuri.intern\.gemini\antigravity\brain\3f0c0993-84e1-481c-939d-dc4e192554f0\browser_sandbox\screenshots\step_28_shot_1.png`

---

## 5. Remaining Limitations & Rules Requiring Finance Confirmation
1. **Open Order Batch Reservations:** Canonical ERP extracts (`D03`, `D09`) contain closed production orders and periodic GIT without open batch-level reservation tables (`RESB`/`VBBE`); confirmed reservations in `inv_lot_allocations` start empty unless populated via API/SAP extract.
2. **Partial Material Margin vs Full Conversion COGS:** Sales orders linked strictly to raw/material lot acquisitions without complete packaging/overhead records must be reviewed under the partial material margin disclosure.
3. **Forecast Lot Mix Policy:** Projected `D27` margin attribution uses remaining closing lot cost spreads paired with FIFO lot-priority consumption; Finance approval is required before using analytical lot margins in management KPI targets.
