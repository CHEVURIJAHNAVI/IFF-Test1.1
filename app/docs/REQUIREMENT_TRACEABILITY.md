# Requirement Traceability Matrix — IFF UC02 State 2

Maps all ten State 2 business problems (`P01–P10`), components (`C1–C8`), governed business rules (`R01–R36`), semantic capabilities (`SL-01..SL-23`), and golden/invalid fixtures (`G01–G15`, `I01–I12`) to backend domain services, datasets, `/api/v1/*` endpoints, UI screens, and automated tests.

## 1. Problems P01–P10 Coverage

| Problem ID | Problem Statement | Component | Backend Domain Module | API Endpoint(s) | UI Screen(s) | Automated Test Case(s) |
|---|---|---|---|---|---|---|
| **P01** | Dependency on IT teams for data extraction | C1, C8 | `domains/ingestion/`, `domains/orchestration/` | `POST /api/v1/imports`, `GET /api/v1/datasets`, `POST /api/v1/runs` | Data Readiness Centre, Close Cockpit | `test_c1_ingestion_idempotency`, `test_c8_close_orchestration` |
| **P02** | Changing intercompany trading relationships | C2 | `domains/master/` | `GET /api/v1/tp-master`, `GET /api/v1/tp-changes`, `POST /api/v1/reviews/{id}` | Transfer Pricing Intelligence | `test_c2_lane_isolation`, `test_c2_rule_precedence` |
| **P03** | Lack of consolidated financial & operational visibility | C7 | `domains/finance/country.py` | `GET /api/v1/country-profitability`, `GET /api/v1/impacts` | Executive Command Centre, Country Profitability | `test_g05_country_attribution`, `test_c7_group_elimination` |
| **P04** | Complex investigation across SAP transactions | C1, C3, C4 | `domains/lineage/`, `domains/finance/variance.py` | `GET /api/v1/trace`, `GET /api/v1/variance`, `GET /api/v1/explain` | Product-Flow Explorer, Manufacturing Variance | `test_c4_gl_reconciliation`, `test_c3_backward_root_cause` |
| **P05** | Difficulty tracing multi-level BOMs | C3, C5 | `domains/lineage/graph_engine.py` | `GET /api/v1/trace` | Product-Flow Explorer | `test_c3_multilevel_bom`, `test_i06_bom_cycle_rejected` |
| **P06** | Difficulty determining normalization phase transition | C5 | `domains/normalization/cogs.py` | `GET /api/v1/cogs-normalization`, `GET /api/v1/phase-recommendations` | COGS Normalization | `test_c5_phase1_phase2`, `test_c5_phase_recommendation` |
| **P07** | Inventory containing materials purchased at different prices | C6 | `domains/inventory/soh_git.py` | `GET /api/v1/inventory`, `GET /api/v1/goods-in-transit` | Inventory Intelligence | `test_g03_mixed_layers`, `test_g06_overlapping_revisions`, `test_g07_git_partial` |
| **P08** | Manual calculations and Excel dependency | C4–C8 | All `Decimal` engines + `domains/reporting/` | `GET /api/v1/exports/{id}`, `GET /api/v1/variance`, `GET /api/v1/cogs-normalization` | Variance, COGS, Inventory, Reports & Audit | `test_g01`–`test_g10`, `test_export_draft_watermark` |
| **P09** | Difficulty determining bearing entity | C7 | `domains/finance/country.py` | `GET /api/v1/country-profitability`, `POST /api/v1/config` | Country Profitability, Configuration | `test_g05_country_attribution`, `test_c7_fixed_margin_policy` |
| **P10** | Completing normalization within financial close deadlines | C8 | `domains/orchestration/close_engine.py` | `POST /api/v1/runs`, `GET /api/v1/runs/{id}`, `GET /api/v1/exceptions` | Close Cockpit, Exceptions & Approvals | `test_c8_mfr13_prelim_vs_final`, `test_c8_blocking_exceptions` |

## 2. Semantic Layer Requirements (`SL-01`..`SL-23`)

| Semantic ID | Requirement | Implementation | Verification |
|---|---|---|---|
| `SL-01`..`SL-03` | Central ingestion, checksum snapshot, DQ gating | `domains/ingestion/engine.py`, `raw.*` + `canonical.*` tables | `test_c1_ingestion_and_invalid_fixtures` |
| `SL-04`..`SL-06` | Single governed business term registry; no raw free SQL by LLM | `domains/reporting/semantic_terms.py` + `explain.py` | `test_semantic_terms_and_explainability` |
| `SL-07`..`SL-10` | Multi-level temporal NetworkX graph (`RM → SEMI → FG → Plant → Entity`) | `domains/lineage/graph_engine.py` | `test_g11_temporal_validity`, `test_c3_graph_guarantees` |
| `SL-11` | Hybrid policy retrieval (`D24_policy_clause`) with citations | `domains/master/` + `explain.py` | `test_policy_citation_lookup` |
| `SL-12`..`SL-14` | Deterministic `Decimal` rules engine, tolerance config, immutable run manifest | `domains/finance/`, `domains/normalization/`, `E03` + `audit.*` | `test_golden_g01_to_g10`, `test_run_immutability` |
| `SL-15` | Cross-system ERP identity harmonization (`E01`, `D15`, `D16`, `D17`) | `domains/master/master_engine.py` | `test_erp_identity_resolution` |
| `SL-16`..`SL-18` | Confidence thresholds, grounded read-only explanation, proactive exceptions | `domains/orchestration/`, `/api/v1/explain`, `/api/v1/exceptions` | `test_rbac_and_explainability` |
| `SL-19`..`SL-20` | RBAC, entity scope, no self-approval, append-only audit | `app/auth/rbac.py`, `POST /api/v1/reviews/{id}` | `test_rbac_prevents_self_approval` |
| `SL-21`..`SL-23` | Fast close refresh, parallel-run tie-out vs `D29`/`E04`, pilot scope | `domains/finance/country.py`, `test_state2_pilot_tieout` | `test_pilot_reconciliation` |

## 3. Business Rules (`R01–R36`) Summary Mapping

- **Variance & GL (`R01–R04`):** `domains/finance/variance.py` (`D01`, `D02`, `D03`, `D04`, `D05`, `D06`, `D19`)
- **IC Master & Detection (`R05–R09`):** `domains/master/master_engine.py` (`D12`, `D13`, `D17`, `D24`, `E01`)
- **Two-Phase COGS (`R10–R14`):** `domains/normalization/cogs.py` (`D07`, `D20`, `D03`, `D04`, `D08`, `D22`, `E07`)
- **SOH & GIT (`R15–R19`):** `domains/inventory/soh_git.py` (`D08`, `D09`, `D10`, `D15`, `D18`, `D22`)
- **Product Flow & Country (`R20–R27`):** `domains/lineage/graph_engine.py` + `domains/finance/country.py` (`D06`, `D14`, `D21`, `D23`, `D25`, `D29`)
- **Governance, Orchestration & State 3 (`R28–R36`):** `domains/orchestration/`, `domains/planning/`, `app/auth/rbac.py` (`D10`, `D26`, `D27`, `D28`, `D30`, `D31`)
