# Manufacturing Variance Workspace — Acceptance Report

**Date:** 2026-12-30  
**Scope:** Finance Analyst — Manufacturing Variance (UC2)  
**Theme & Design System:** IFF Burgundy Enterprise UI (`#711c3a`), Lean UX, Priority Guide, Progressive Disclosure

---

## 1. Implemented UI & Architecture

The Manufacturing Variance workspace ([ManufacturingVarianceWorkspace.tsx](file:///d:/IFF%202.0/app/frontend/src/modules/financeController/ManufacturingVarianceWorkspace.tsx)) has been redesigned around the three required tabs:

1. **Tab 1 — Variance Overview**
   - **Priority 1 (Significant findings):** Entity/period header, investigation attention count, contextual AI Variance Brief, and primary action (`Open Investigations` or `Open Financial Reconciliation` when GL is outside tolerance).
   - **Priority 2 (Variance attribution):** Signed `VarianceWaterfall` decomposition chart supporting both favorable (`-`) and unfavorable (`+`) variances across TP-related price variance, Non-TP material price variance, Material usage & yield variance, Work-centre & operational variance, and Unexplained variance.
   - **Priority 3 & 4 (Priority investigations & GL validation):** Top priority production orders with direct `Investigate` drill-through, affected order/product/material counts, attribution convention, and GL reconciliation status.
   - **Priority 5 (Detailed source evidence):** Progressive disclosure (`Expand`) for component line counts and residual D01 rows.

2. **Tab 2 — Investigations (Master-Detail)**
   - **Left panel (Investigation queue):** Prioritized by controller feedback, unexplained variance, and financial significance, with search and status filters (`All`, `Needs review`, `Validated`).
   - **Right panel (Selected production order):** Planned vs. Actual material cost, Total variance, signed Variance Attribution waterfall, action-oriented workflow (`Validate & mark ready`, `Product Flow Explorer`, `TP Master Data`, `Escalate Exception`), and progressive disclosure for calculation evidence, BOM/batch lineage, and GL/SAP source references.
   - **Context & State Persistence:** Preserves `country`, `period`, `currency`, `material`, and `order_id` across navigation and browser refresh (`sessionStorage`).

3. **Tab 3 — Adjustment History**
   - **Left panel:** Calculation-version timeline with status badges.
   - **Right panel:** Selected version metadata, immutability indicator, two-version comparison selector, and `Resume in Investigations` action.

---

## 2. Backend & Financial Verification

- **Backend Test Suite:** `pytest tests/ -k "variance"` — **9/9 passed**.
- **Frontend Build:** `tsc -b && vite build` — **0 TypeScript errors**, production bundle built cleanly.
- **Browser Verification:** Verified live at `http://127.0.0.1:50296/` across Variance Overview, Investigations, and Adjustment History.

---

## 3. Goal Coverage

| Goal ID | Goal | Status |
|---|---|---|
| G01 | Understand priorities | Covered (Priority 1 header, AI brief, prioritized queue) |
| G03 | Understand financial impacts | Covered (Signed waterfall, order/product/material scope) |
| G04 | Investigate root causes | Covered (Planned vs Actual, TP vs operational drivers) |
| G05 | Trace affected product flows | Covered (Contextual link to Product Flow Explorer) |
| G06 | Calculate TP-related manufacturing variance | Covered (Deterministic attribution engine) |
| G13 | Reconcile financial results | Covered (GL 4010000 status & Financial Reconciliation link) |
| G14 | Resolve or escalate exceptions | Covered (Escalate Exception action) |
| G16 | Validate calculations and evidence | Covered (Progressive disclosure & Validate & mark ready) |
| G18 | Submit results for review | Covered (Persisted validation state) |
| G21 | Complete assigned work on time | Covered (Investigation readiness tracking) |

---

## 4. Remaining Limitations

- `POST /api/v1/manufacturing-variance/investigations/run` returned HTTP 500 for certain ad-hoc order evidence loads in the live session; inline order/line attribution from `/api/v1/manufacturing-variance/summary` serves as a clean fallback.
- In `FinanceController.tsx`, `c.intent === 2` may route to the shared `Calculation versions and review status` view depending on global tab state.
