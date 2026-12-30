# Testing & Verification Report — UC02 P02 Product Flow Explorer

**Date:** 2026-12-10  
**Environment:** Windows, Python 3.14.7, Node v24.21.0, npm 11.19.0

---

## 1. Backend Automated Tests (`pytest`)

Command: `.\.venv\Scripts\python.exe -m pytest -v` (in `backend/`)  
Result: **19 passed in 12.94s** (after final code edit)

| Test Suite | Tests | Scope Verified |
|---|---|---|
| `tests/test_data_ingestion.py` | 3 | `demo` and `extended` 23-CSV validation (`critical_error_count == 0`, non-blocking warnings surfaced); negative test with `invalid_fixtures/incorrect_transfer_price.csv` catching invalid `unit_transfer_price=999` on `IC000001`. |
| `tests/test_graph_and_tracing.py` | 7 | Composite `(material_id, entity_id, plant_id)` node separation; `RM001` forward trace excluding co-inputs (`RM002..RM006`) and `FG003`; `FG001` backward trace; `IM001` bidirectional trace; reporting period filtering; strict ambiguity detection; cycle-safe traversal on synthetic cyclic graph. |
| `tests/test_impact_analysis.py` | 2 | `TP000002` (`RM001`, eff. `2026-04-01`) excluding pre-change Q1 records and unrelated `FG003`; `TP000003` (`2026-07-01`) showing `planned_only` in 6-month `demo` vs `batch_linked` in 12-month `extended`. |
| `tests/test_api_and_claude.py` | 7 | `/api/health`, `/api/overview`, `/api/materials`, `/api/materials/RM001`, `/api/transactions/IC000001`, `/api/process-orders/PO000001`, `/api/trace/*`, `/api/impact-analysis`, `/api/data-quality`, `/api/data-sources/*/preview`, 404/400 error cases, fallback when `ANTHROPIC_API_KEY` is unset, mocked live Claude tool calling (`trace_forward`), and graceful fallback on API errors/rate limits. |

> **Claude Verification Note:** Live Anthropic API calls were **not** executed because `ANTHROPIC_API_KEY` is not set in the local environment. Live Claude tool selection, argument handling, and response grounding were verified using a mocked `Anthropic` client in `test_assistant_mocked_claude_tool_calling`, and the deterministic tool-backed fallback was verified both in unit tests and live in the browser UI.

---

## 2. Frontend Automated Tests & Production Build

Commands (in `frontend/`):
- `npm test` (`vitest run`): **3 passed** (`src/utils/formatters.test.ts`)
- `npm run build` (`tsc -b && vite build`): **Passed** (`1587 modules transformed`, built in `4.69s`)

---

## 3. Measured Backend Performance (Local Windows)

| Dataset Mode | CSV Load | Data Validation | Graph Build | Forward Trace (`RM001`) | Backward Trace (`FG001`) | Impact Analysis (`TP000002`) |
|---|---|---|---|---|---|---|
| `demo` (23 CSVs, 15 active/master graph nodes) | `279.0 ms` | `9.4 ms` | `3.9 ms` | `2.33 ms` | `5.00 ms` | `5.25 ms` |
| `extended` (23 CSVs, 18,600 movements, 3,000 orders) | `1,292.1 ms` | `138.0 ms` | `130.6 ms` | `44.71 ms` | `62.20 ms` | `8.87 ms` |

---

## 4. End-to-End Browser Verification (`http://127.0.0.1:5173`)

Verified at `1440×900` desktop viewport with **0 console errors** and **0 failed network requests**:

1. **Product Flow Explorer (Forward Trace):** Loaded `RM001` forward trace (`4 Countries | 4 Entities | 4 Plants | 1 Raw materials | 2 Intermediates | 2 Finished products | 6 Mfg. levels`), country boxes, color-coded nodes, solid/dashed edges, and legend.
2. **Node, Edge & Source Record Verification:** Clicked `RM001 (P01)` node drawer, clicked `IC transfer` edge drawer, opened `IC000001` Source Record Verification modal (`B000001 -> B000002`, `TP000001`, `LC000001`).
3. **Backward Trace (`FG001`):** Verified `10 nodes, 15 relationships` covering `RM001..RM004`, `IM001`, `IM002` and excluding `FG002` and `FG003`.
4. **Filters:** Switched to `Actual historical flow` (removed 6 `Planned BOM` edges) and back to `Historical + planned BOM`.
5. **Overview:** Verified 6 KPI cards (`7 countries`, `9 entities`, `12 plants`, `24 materials`), SVG country network, donut chart, and transfer-price change table.
6. **Material Details:** Verified hero card, stats, locations, and `Transfer-Price History` tab (`TP000001..TP000003` for `RM001`).
7. **Impact Analysis:** Ran `TP000002` (`RM001` `100 -> 120`, eff. `01 Apr 2026`), verified dark navy summary bar, highlighted graph, 6-row table (`Batch-linked` / `Batch-linked + BOM`), and `View path` on `FG001`.
8. **Data Sources:** Verified `23` datasets, `4` non-blocking warnings, `0` critical errors, `intercompany_transactions.csv` preview (`15 of 72 rows`), `Data dictionary (18)`, and `Quality checks (66)`.
9. **Claude Assistant & View in Graph:** Asked `"Which finished products depend on RM001?"`, verified `Deterministic Tool-Backed Fallback` label, formatted bold stats citing both `FG001 (Singapore)` and `FG002 (Thailand)` with 2 distinct paths, source record chips, and `View in graph` navigation/highlighting.

### Issues Found & Fixed During E2E Testing
1. **Sticky topbar vs. graph detail drawer z-index overlap:** Fixed by elevating topbar to `z-30` and lowering graph drawers to `z-10`.
2. **Duplicate dependency paths in fallback narrative:** Deduplicated `DependencyPath` chains in `TracingEngine` and added explicit finished-product listing in `ClaudeService._deterministic_fallback`.
3. **Unparsed `**bold**` markdown in assistant bubbles:** Added safe inline `**bold**` and `` `code` `` renderer in `ClaudeDrawer.tsx`.
4. **Topbar & Data Sources table crowding with open assistant drawer:** Adjusted responsive breakpoints on dataset toggle and table cell spacing.
