# Manufacturing Variance Intelligence — Final Acceptance Report

**Repository:** `D:\UC-02\uc02-product-flow-explorer`  
**Audit Date:** 2026-12-23  
**Scope:** End-to-End Manufacturing Variance Intelligence (`Detect -> Understand -> Investigate -> Validate -> Act`) within Finance Controller workspace.

---

## 1. Automated & Live Verification Evidence (Post-Final-Edit)

| Check | Command / Target | Exact Result |
|---|---|---|
| Full Backend Suite | `pytest -q` (`backend`) | **160 passed in 147.09s** (`0` failed, `0` skipped) |
| MV Financial & Agent Suites | `pytest tests/test_mv_financial_suite.py tests/test_mv_agents_api_and_security.py -q` | **25 passed in 82.81s** (`0` failed, `0` skipped) |
| Frontend Unit Tests | `npm test -- --run` (`frontend`) | **16 passed across 3 files** (`pilotData.test.ts`, `formatters.test.ts`, `finance.test.ts`) |
| TypeScript & Bundle Build | `tsc -b && vite build` (`frontend`) | **Exit 0** (`1607 modules transformed`, `dist/assets/index-BY2kfg0o.js 496.18 kB`) |
| Live Browser E2E Verification | `http://127.0.0.1:8011` (`1440x900` & `390x844`) | **0 console errors, 0 failed HTTP requests (>= 400)** across `controller.global` and `controller.id` |

---

## 2. Requirements & Problem Coverage

- **P01 (Automatic Attribution):** Deterministically separates `TP Markup Variance` (`$223,600.22` / `87.4%` in `2025-12`), `Underlying Material Cost` (`$29,862.59`), `Material Consumption` (`$2,409.61`), `Work-Centre`, `FX`, `Other`, and `Unexplained Variance` (`$0.00`), reconciling `100%` to `$255,872.42` (`D01 = $255,872.39`, `GL 4010000 = $255,872.39`, diff `$0.03`).
- **P02 (Automated Cross-SAP Investigation):** Automates correlation across `D01` (`ZPR_VARIANCE`), `D02` (`GL 4010000`), `D03` (`COR3`), `D04` (`ME2N`), `D05` (`CK13N`), `D06` (`BOM`), `D12`, `D19`, and `X_batch_*` into persisted 8-section investigations (`mv_investigations`) via NetworkX `MultiDiGraph` and 5 logical specialist agents.
- **P04 (TP Markup vs Underlying Cost Separation):** Implements governed `cost_first` (official policy `TP-POL-2025.01`) with `markup_first` and `symmetric` simulation warnings (`Simulation Only — Non-Official Convention`), verified against the mandatory `$61,500` fixture (`$36,300 TP + $13,200 Cost + $12,000 Consumption`).
- **Pre-Existing Audit Defects Resolved (`D1`–`D4`):** Fixed `parallel_reconciler.py` (`20/20` D29 pass, `6`-close streak), `lineage/service.py` `D14` fanout normalization, `orchestrator.py` `max_mfg_stages` reporting, and `/master/ic-changes` + `/lineage/coverage` horizontal scope filtering.

---

## 3. External Dependencies & Scope Boundaries

- **Synthetic Data Scope:** Financial totals and batch/order relationships come from the supplied synthetic SQLite database (`data/uc02_state2.db`), not live SAP ERP tables (`ZPR_VARIANCE`, `COR3`, `ME2N`, `CK13N` are modeled tables `D01`–`D19` and `X_*`).
- **Preserved Screens:** `Overview`, `Standard COGS Normalization`, `Inventory & GIT`, `GL Reconciliation`, `Exceptions & Reviews`, and CFO/Tax/Supply Chain workspaces remain intact and verified without regression.
- **AI Execution Modes:** Supports live Gemini function calling when `GEMINI_API_KEY` is configured (`GEMINI_TOOL_CALLING` verified in browser) and deterministic offline grounded tool execution when credentials are absent.
