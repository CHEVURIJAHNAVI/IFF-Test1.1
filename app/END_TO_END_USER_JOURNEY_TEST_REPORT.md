# Journey verification

The 20 rows below distinguish API checks, calculation tests and manual acceptance. No complete browser walkthrough was observed. Edge listed the application but desktop access timed out.

| ID | Required path | Result |
| --- | --- | --- |
| E2E-01 | New TP revision → policy validation → affected product tracing | Partial. Identity and graph suites passed independently. New revision through UI unverified. |
| E2E-02 | No new TP change → investigate earlier revisions still financially active | API evidence. December ID returned zero invoice changes and 17 prior-period stock records. |
| E2E-03 | Missing markup → correction request → approval → recalculation | Partial. Correction handoff persisted. Policy activation and recalculation not tested. |
| E2E-04 | Affected process order → variance investigation → GL reconciliation | Engine coverage. Manufacturing and GL fixtures passed. No complete UI walkthrough. |
| E2E-05 | Eligible finished goods → Phase 1 normalization → validation | Engine coverage. ACC eligibility and blocked missing inputs tested. |
| E2E-06 | Phase-transition recommendation → approval → effective-period recalculation | Partial. Phase workflow and future effective dates tested. No external authorization. |
| E2E-07 | Phase 2 calculation and approved BOM override | Partial. Phase 2 and BOM shadow calculation covered. Production override authorization open. |
| E2E-08 | Mixed-supplier inventory → actual lot consumption and cost attribution | Engine coverage. Mixed lots, partial fulfillment and genealogy conservation tested. |
| E2E-09 | MFR13 unavailable → preliminary results → source arrival → refreshed results | Partial. Changed snapshot triggered recalculation. First arrival from empty source not exercised. |
| E2E-10 | Finished product selection → country profitability and bearing-entity allocation | Partial. D25 bearing tested. Product-specific normalized margin remains open. |
| E2E-11 | Reconciliation failure → resolve exception → revalidate | Partial. Blocking critical exception prevented submission. Test fixture cleared it directly. |
| E2E-12 | Finance Excel parallel comparison | Engine coverage. D29 reference comparisons exercised. Client workbook unavailable. |
| E2E-13 | Submit package → controller requests changes → resubmit → approve | API pass. Submitted, requested changes, blocked old version, calculated and approved a new run. |
| E2E-14 | Approved report generation and verified authorized handover | API pass for internal handover. Seven catalog entries, XLSX response and recipient acknowledgment. No SAP delivery. |
| E2E-15 | Source change after validation → stale status → recalculation | API pass. A change to D10 blocked submission. Automatic recalculation covers inventory only. |
| E2E-16 | Forecast → scenario simulation → save and retrieve scenario | API pass. Simulation saved and retrieved with inputs, source version and result. |
| E2E-17 | Optimize product flow → compare candidates → stakeholder review | Partial. Saved optimizer result tested. Stakeholder review not completed. |
| E2E-18 | No feasible or beneficial optimization alternative | Engine coverage. Capacity and infeasibility tested. Browser messaging unverified. |
| E2E-19 | Unauthorized access and attempted self-approval rejection | API pass for analyst denial and repeat approval. Separate phase workflow tests cover separation of duties. |
| E2E-20 | Browser refresh and navigation preserve persisted workflow state | Partial. Backend retrieval tested. Session restoration after a real browser refresh unverified. |

## Reproduction and evidence

- retest.log records 91 passed tests across ten backend modules. The first run failed because a noisy material identifier ranked a semi-finished product above its raw material. The matcher now considers ID similarity separately from description similarity. Human review remains required.
- frontend/test.log records 29 Vitest checks, including 13 contract and sidebar rendering checks. frontend/build.log records the production build and bundle size warning.
- desk-test.log records the FastAPI integration run. From backend, copy the demo database to an isolated desk-test.db, set UC02_STATE2_DB_PATH to that copy and run verify_desk.py using the project environment. The script mutates synthetic snapshots and exception status. Never use a live database.
- The integration test runs approval and inventory operations using distinct demo tokens. The XLSX assertion checks its ZIP signature and the report catalog count. Individual spreadsheet values were not independently audited.
