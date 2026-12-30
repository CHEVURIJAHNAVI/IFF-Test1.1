# Inventory & GIT Normalization Workspace — Acceptance Report

**Date:** 2026-12-30  
**Scope:** Finance Analyst — Inventory & GIT Normalization (UC4)  
**Theme & Design System:** IFF Burgundy Enterprise UI (`#711c3a`), Lean UX, Priority Guide, Progressive Disclosure

---

## 1. Implemented Functionality & Architecture

The Inventory & GIT workspace ([InventoryWorkspace.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/inventory/InventoryWorkspace.tsx)) and tab routing ([Journey.tsx](file:///d:/IFF%202.0/app/frontend/src/Journey.tsx)) implement the exact four approved tabs:

1. **Tab 1 — Stock on Hand**
   - **Priority 1–3:** Period/entity header with MFR13 data freshness indicator, **Inventory TP exposure** (`soh_tp_reserve`), **Affected materials** count (`approved_method` policy), and **Old-markup vs. Revised-markup** composition bar (`old_qty` / `new_qty`).
   - **Priority 4–5:** Master-detail layout prioritizing materials requiring attention (`is_mixed_pricing`, `old_qty > 0`, `max_age_days >= 90`) with search and toggle for all affected materials; selected material detail showing current qty, remaining TP exposure (`fifo_tp_reserve`), old vs. revised qty, max inventory age, approved valuation method, progressive disclosure for calculation & reconciliation evidence, and direct links to **Inspect cost layers**, **Lot & batch genealogy** ([MaterialInvestigationDrawer.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/inventory/MaterialInvestigationDrawer.tsx)), **Phase Transition**, and **Exceptions**.
   - **Run Execution:** `Run Normalization` / `Refresh Normalization` executes deterministic inventory calculation (`POST /api/v1/inventory-workspace/runs`).

2. **Tab 2 — Goods in Transit**
   - Displays **Exposure in eligible shipments**, **Affected shipments**, **MFR13 coverage** (`Available` vs `Preliminary`), and `Check & Refresh MFR13` button (`POST /api/v1/inventory-workspace/triggers/dispatch` with `MFR13_SNAPSHOT_ARRIVED`).
   - Master-detail shipment review with visual **Dispatched (`from_plant`, `shipped_qty`) → In transit (`unreceived_git_qty`) → Awaiting receipt (`to_plant`, `tp_premium_amount`)** lifecycle card, progressive disclosure for PO/billing/markup/ownership details, and full shipment drawer ([GitShipmentDrawer.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/inventory/GitShipmentDrawer.tsx)).

3. **Tab 3 — Cost Layers & Consumption**
   - Material selector and **Valuation Method Evaluator** (`FIFO (Approved Policy)`, `Periodic Weighted Avg (Analytical)`, `Moving Weighted Avg (Analytical)`) with explicit guardrail preventing analytical methods from overwriting official adjustments.
   - Displays **Received**, **Consumed**, **Remaining**, **Consumed cost**, **Consumed TP impact**, **Remaining TP exposure**, and **TP conservation check**.
   - **Inventory lots & contributions** (`invMaterialLots`), **Where did the inventory go?** (`invMaterialDestinations` across `Actual`, `Confirmed`, `Expected` with [OrderInvestigationDrawer.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/inventory/OrderInvestigationDrawer.tsx)), and progressive disclosure for **Future realization outlook & what-if depletion simulator** ([InventoryOutlookView.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/inventory/InventoryOutlookView.tsx)).

4. **Tab 4 — Normalization History**
   - Enhanced [inventory_workspace_service.py](file:///d:/IFF%202.0/app/backend/app/domains/inventory/inventory_workspace_service.py) (`get_inventory_workspace_overview`) to return `run_history` and `mfr13_status`.
   - Left/Right split view: Recent calculations timeline on the left; immutable approved vs. draft run details, **Compare two versions** selector (SOH & GIT TP deltas), `Submit for approval` / `Approve run`, `Download evidence CSV`, and links to Stock on Hand, Exceptions, and Financial Reconciliation.

---

## 2. Verification Results

- **Backend Inventory Test Suite:** `pytest tests/ -k "inventory"` — **50/50 passed** (`test_inventory_workspace_suite.py` & `test_inventory_lot_profitability_suite.py`).
- **Frontend Production Build:** `tsc -b && vite build` — **0 TypeScript errors**.
- **Live Browser Verification (`http://127.0.0.1:8031/`):**
  - Verified all 4 tabs across `2025-12 · ID` and `2025-11 · All countries`:
    - Executed `Run Normalization` & `Refresh Normalization` (`INV-RUN-2025-12-ID-033D0D`, SOH TP `$46,136.92`).
    - Executed `Check & Refresh MFR13` (`MFR13 available`, 80 records).
    - Verified lot composition, conservation equation, valuation method switching, and expandable Future realization outlook.
    - Verified version timeline (`v1`, `v2`), version comparison, and CSV download (`inventory_git_normalization_2025-12_ID.csv`).

---

## 3. Goal Coverage

| Goal ID | Description | Coverage |
|---|---|---|
| G03 | Understand financial impacts | SOH & GIT TP reserves, mixed-markup composition |
| G05 | Trace product flows | Lot genealogy, shipment lifecycle, destination mapping |
| G08 | Determine phase-transition timing | Old-markup stock tracking & Phase Transition link |
| G09 | Normalize inventory and GIT | Deterministic FIFO / MFR13 calculations |
| G10 | Understand impact realization | Consumed vs. remaining TP & destination flow |
| G13 | Reconcile results | Reconciliation checks & SOH/GIT non-duplication |
| G14 | Resolve exceptions | Cutoff/ownership/mixed-cost flags & Exceptions link |
| G16 | Validate calculations | Lot-level contributions & conservation check |
| G19 | Anticipate future impacts | Depletion outlook & What-If simulator |
