# Functional & Authorization Test Report — IFF UC02 Enterprise Platform

> **Disclaimer:** Executed against synthetic `IFF_UC02_State2_Synthetic_Data` (55 canonical SQLite tables, 274,443 rows) and proposed solution-design RBAC personas. Results do not represent production IFF data or organizational titles.

## 1. Automated Verification Summary

| Suite | Command | Scope | Result |
|---|---|---|---|
| **Backend Functional + Engine + RBAC Security Suite** | `pytest -q` (in `backend/`) | C1–C8 engines, G01–G15 golden tests, I01–I12 invalid gates, NetworkX tracing, 9 personas RBAC, country/plant scope enforcement, AI boundary checks | **70 passed (0 failed)** |
| **Frontend TypeScript + Vite Build** | `npm run build` (`tsc -b && vite build`) | Strict TypeScript typechecking + production bundle (`frontend/dist`) | **Passed (0 errors)** |
| **Frontend Unit Tests** | `npm test` (`vitest run`) | Utility formatters + module config | **6 passed (2 test files)** |
| **Live Browser End-to-End Verification** | `http://127.0.0.1:8011/` | CFO Overview, AI Decision Copilot 6-part response, Indonesia Controller country isolation, Data Administrator P&L restriction + Graph Diagnostics, System Administrator IAM | **Verified with 0 console / HTTP >=400 errors** |

---

## 2. Security & Authorization Controls Verified (`test_rbac_and_intelligence.py`)

1. **Privilege Escalation Prevention:** Passing an unassigned `X-User-Role` header (`Chief Financial Officer (CFO)` on user `controller.id`) or switching workspace to an unassigned role returns `403 Forbidden`.
2. **Confidentiality Isolation (Admin vs. Finance):** `data.admin` and `sys.admin` receive `403 Forbidden` on `/api/v1/country/bridge`, `/api/v1/reports/export`, and `/api/v1/close/runs/{run_id}/approve`, while maintaining full access to Data Quality / Graph Diagnostics (`data.admin`) and IAM User/Role/Scope management (`sys.admin`).
3. **Read-Only Audit Enforcement:** `auditor.compliance` can inspect historical runs, formula provenance, and audit trails (`200 OK`), while mutations (`/api/v1/close/runs`, `/api/v1/exceptions`) return `403 Forbidden`.
4. **Country & Plant Data-Level Scoping:**
   - `controller.id` (`ID` / `DEMO-E-ID`) sees only Indonesia in `/api/v1/country/bridge` and CSV exports, and querying `?country=NL` or `?entity_id=DEMO-E-NL` returns `403 Forbidden`.
   - `plant.id1` (`DEMO-P-ID1`, `DEMO-P-ID2`) receives `403 Forbidden` on `?plant_id=DEMO-P-TH1` and `200 OK` on `?plant_id=DEMO-P-ID1`.
5. **AI Permission & Territory Enforcement:** Asking `/api/v1/intelligence/ask` about Netherlands profit while signed in as `controller.id` triggers `mode: "RBAC_BLOCKED"` before retrieving out-of-scope figures.
6. **Segregation of Duties (SoD) & Run Immutability:** `alice.analyst` cannot approve their own TP rule or close run (`403`); distinct approver (`diana.approver` / `bob.tax`) locks the run as immutable (`409` on duplicate approve).

---

## 3. Core Financial Integrity Preserved

- **Non-Double-Counting Separation:** Manufacturing Variance (`$255,872.42`), COGS Normalization (`$223,600.19`), and SOH TP Reserve (`$40,263.03`) remain clearly separated across balance sheet and income statement timing stages.
- **Net-to-Zero Group Elimination:** Bilateral & Group internal TP adjustments (`$0.00` net) verified in Dec 2025 Country Bridge, with external customs duties (`D21_landed_cost_line`) tracked separately.
- **GL 4010000 Tie-Out:** Automated variance tie-out confirmed against `D02_gl_variance`.
