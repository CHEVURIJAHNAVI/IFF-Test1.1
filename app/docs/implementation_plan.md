# State 2 Implementation Plan — IFF UC02 Enterprise Platform

## Execution Phases (0–12)

- **Phase 0:** Source analysis across blueprint, As-Is/To-Be doc, SME XLSX (`40` steps, `36` rules, `23` semantic terms), and `55` v2 CSVs + `G01–G15` + `I01–I12` + `16` scenario fixtures. *(Completed)*
- **Phase 1:** Logical schema separation (`raw`, `canonical`, `semantic`, `finance`, `planning`, `audit`), Alembic PostgreSQL DDL (`0001_state2_schemas.py`), Docker Compose (`postgres`, `redis`, `api`, `worker`, `frontend`), and C1 CSV ingestion/quarantine/checksum adapter.
- **Phase 2:** C2 Dynamic IC Master with effective dates, rule precedence (`material > group > fallback`), lane isolation, and draft/approve workflow.
- **Phase 3:** C3 NetworkX `MultiDiGraph` product-flow engine (BOM DAG validation, cycle rejection, forward/backward trace, confirmed vs potential vs estimated lineage, DB path persistence).
- **Phase 4:** C4 Deterministic `Decimal` Manufacturing Variance engine (`RM_PRICE`, `RM_USAGE`, `WORK_CENTRE`, simultaneous cost+markup decomposition, GL 4010000 reconciliation).
- **Phase 5:** C5 Two-Phase COGS Normalization (Phase 1 proxy, Phase 2 consumption + old price recovery, rule-based Phase recommendation + shadow BOM calculation).
- **Phase 6:** C6 Mixed Inventory (`SOH` & partial-receipt `GIT`, FIFO / Weighted Avg / LIFO layering, overlapping revision slices, recognized vs closing exposure).
- **Phase 7:** C7 Country Profitability & Elimination (`D25` bearing-entity allocation, net-to-zero verification, external duty separation, oracle tie-out vs `X_group_consolidation` / `D29`).
- **Phase 8:** C8 Close Orchestration (14-step DAG, `MFR13` prelim/final gating, immutable `E03` run manifests, RBAC non-self-approval, background worker).
- **Phase 9:** Complete `/api/v1/*` REST endpoints with pagination, sorting, filtering, Decimal strings, correlation IDs, explainability, and CSV/XLSX export.
- **Phase 10:** 12-Screen Enterprise React/TypeScript workspace + RBAC persona switcher + "Show calculation & evidence" inspector.
- **Phase 11–12:** Comprehensive Pytest suite (`G01–G15`, `I01–I12`, scenarios, RBAC, idempotency), frontend build/tests, live browser verification, and final implementation report.
