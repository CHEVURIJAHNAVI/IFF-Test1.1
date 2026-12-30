# Standard COGS Normalization Workspace — Acceptance Report

**Date:** 2026-12-30  
**Scope:** Finance Analyst — Standard COGS Normalization (UC3)  
**Theme & Design System:** IFF Burgundy Enterprise UI (`#711c3a`), Lean UX, Priority Guide, Progressive Disclosure

---

## 1. Implemented Functionality & UI

The Standard COGS Normalization workspace ([StandardCogsWorkspace.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/cogs/StandardCogsWorkspace.tsx)) and tab routing ([Journey.tsx](file:///d:/IFF%202.0/app/frontend/src/Journey.tsx)) implement the exact three approved tabs:

1. **Tab 1 — Normalization**
   - **Priority 1 (Applicability & Attention):** Scope header (`country · period`), applicability classification (applicable vs. not applicable / no eligible sales vs. unconfigured policy), and primary execution CTA (`Run Phase 1/2 Normalization` or `Refresh Normalization`).
   - **Priority 2 (Approved Methodology & AI Recommendation):** Displays the active effective-dated policy (`PHASE_1`, `PHASE_2`, or `MIXED_PHASE_1_AND_2`), policy version, effective date, approved ACC baseline window, candidate Phase 2 transition window, and contextual AI explanation, with direct link to **Phase Transition**.
   - **Priority 3 (System-Calculated Adjustment):** Displays total proposed COGS adjustment, run status (`Preliminary`, `Submitted`, `Approved`, `Stale`), eligible product counts, run governance actions (`Submit for approval`, `Approve run`), Finance Excel reconciliation link, and CSV export.
   - **Priority 4 (Products Requiring Attention):** Master-detail actionable queue prioritizing products requiring investigation, missing inputs, or TP-affected calculations, with search and toggle to show all eligible products.
   - **Priority 5 (Product-Level Calculation & Progressive Disclosure):**
     - **Phase 1 review:** Historical ACC reference, Current ACC, eligible sales quantity, Phase 1 formula, and calculated adjustment.
     - **Phase 2 review:** Equivalent old price, revised price, applicable consumption, and consumption-based impact.
     - **Financial recognition & non-double-counting:** Progressive disclosure separating purchased TP exposure, embedded manufacturing impact, remaining unsold inventory, and recognized sold COGS.
     - **Supporting evidence & contextual navigation:** Expandable reference evidence, 6-section SAP/BOM drawer ([CogsProductDrawer.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/cogs/CogsProductDrawer.tsx)), and direct links to BOM Explorer, Inventory & GIT, Manufacturing Variance, and Exceptions.

2. **Tab 2 — Phase Transition**
   - Powered by [PhaseTransitionView.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/cogs/PhaseTransitionView.tsx) and `phase_transition_service.py`:
     - Current approved phase vs. system recommendation (`Maintain` vs. `Recommend Phase 2`) with milestone timeline.
     - Purchase stabilization assessment (`D04` & `D12`) and uncombined inventory/cost turnover indicators.
     - Leak-free predictive old-stock depletion forecast (`HOLT_TREND`), What-If scenario simulator, delaying materials breakdown, and Phase 1 vs. Phase 2 parallel comparison bridge.
     - Dual-control Phase Transition Approval workflow (AI recommendations never auto-switch approved phases; unauthorized approval attempts are rejected by RBAC).

3. **Tab 3 — History**
   - Enhanced [cogs_workspace_service.py](file:///d:/IFF%202.0/app/backend/app/domains/normalization/cogs_workspace_service.py) (`get_cogs_workspace_overview`) to return persisted `run_history` and `phase_decisions`.
   - Left/Right split view: Calculation version timeline with statuses on the left; immutable run details, policy/source metadata, two-version adjustment delta comparator, phase-transition decision history, and `Resume in Normalization` action on the right.

---

## 2. Verification Results

- **Backend COGS & Phase Transition Test Suite:** `pytest tests/ -k "cogs or phase"` — **16/16 passed** (`test_cogs_workspace_suite.py` and phase transition tests).
- **Frontend Production Build:** `tsc -b && vite build` — **0 TypeScript errors**, built cleanly.
- **Live Browser Verification (`http://127.0.0.1:8031/`):**
  - Verified **Tab 1 (Normalization):** Executed `Run Phase 2 Normalization` (`POST /api/v1/cogs-workspace/runs` → HTTP 200, `$43,446.29`), inspected product queue (`10` eligible products), expanded recognition & reference evidence, and tested `Refresh Normalization`.
  - Verified **Tab 2 (Phase Transition):** Confirmed stabilization metrics, turnover bars, `HOLT_TREND` depletion forecast, delaying materials, and transition approval workflow.
  - Verified **Tab 3 (History):** Confirmed version timeline (`v1`, `v2`), version detail panel, and two-version comparison selector.

---

## 3. Goal Coverage

| Goal ID | Description | Coverage |
|---|---|---|
| G01 | Understand priorities | Priority 1–4 ordering, attention queue |
| G03 | Understand financial impacts | Product & run-level COGS adjustments |
| G07 | Perform standard COGS normalization | Deterministic Phase 1 & Phase 2 runs |
| G08 | Determine phase-transition timing | Stabilization, turnover, & depletion forecast |
| G10 | Understand impact realization | Financial recognition lifecycle breakdown |
| G13 | Reconcile financial results | Reconciliation status & Finance Excel link |
| G14 | Resolve or escalate exceptions | Blocking/provisional flags & Raise Exception |
| G16 | Validate calculations and evidence | Formula breakdown, ACC history, BOM/SAP drawer |
| G17 / G18 | Prepare & submit results | Submit / Approve dual-control workflow |
| G21 | Complete assigned work on time | Readiness & run lifecycle tracking |

---

## 4. Remaining Limitations

- In the Manufacturing Variance workspace (`Tab 2`), `POST /api/v1/manufacturing-variance/investigations/run` returned HTTP 500 for certain ad-hoc order evidence loads in the live session (noted in the Manufacturing Variance acceptance report).
- Existing frontend unit tests (`vitest`) were not separately executed; TypeScript type-checking (`tsc -b`), Vite bundling, 16 backend COGS/phase tests, and live end-to-end browser flows all passed.
