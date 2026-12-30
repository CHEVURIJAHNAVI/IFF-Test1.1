# UC02 Intercompany Transfer Pricing Intelligence — Implementation Tracker

**Branch:** `feat/enterprise-complete-implementation`  
**Baseline Snapshot:** `backups/uc02_state2_baseline_backup.db` + `scratch/phase0_baseline_outputs.json`  
**Limitation Recorded:** Standalone `IFF TP AI Solution Requirements.xlsx` is unavailable in the workspace; Appendix C of `IFF_UC02_State_2_Solution_Blueprint.docx` (`UC1/1..UC8/4`, `R01–R36`, `SL-01–SL-23`) serves as the provisional SME traceability baseline alongside the March 2020 IFF Client Deck and Srividya's 7-page `IFF_Transfer_Pricing_AsIs_ToBe_AI_Solution.pdf`.

---

## Baseline Metrics (Phase 0 Before Changes)
- **Automated Tests:** Backend `87 passed`; Frontend `16 passed`
- **Strict Verified UC Completion:** `14 / 40` (`35.0%`) | Partial: `19 / 40` (`47.5%`) | Not Implemented: `7 / 40` (`17.5%`)
- **Active Baseline Outputs (`2025-12`):**
  - Manufacturing Variance (`C4`): `$255,872.42` computed vs `$255,872.39` D01/GL (`$0.03` diff masked in `gl_reconciliation_diff: "0.00"`)
  - COGS Phase 1 (`C5`): `$0.00` (FG-to-RM join bug)
  - COGS Phase 2 (`C5`): `$223,600.19` (duplicated C4 PO consumption; `$223,600.19` diff vs `E04`)
  - COGS R13 (`C5`): `phase_transition_eval = []` (`E07` RM IPC vs output IPC mismatch; hardcoded 28 turnover days)
  - BOM Explode (`C3` `DEMO-FG-001` 100 kg): `122` lines / `1,800.00 kg` RM (`R1` + `R2` exploded simultaneously)
  - Inventory (`C6`): Live `FIFO == WEIGHTED_AVG == $53,590.25` (ignores method switch)
  - Country Bridge (`C7`): Ignores `D25` 7.4% fixed margin pass-through (`VARIABLE` shown)
  - Master Precedence (`C2`): Level 2 `pricing_group='05'` fallback returns `NO_MATCH` (`1 AS precedence_level` hardcoded)

---

## Stage Execution & Requirement Matrix

| Req ID | Source Reference | Phase 0 Status | Planned Stage & Fix | Current Status | Code Evidence | Test Evidence | Dependency / Note |
|---|---|---|---|---|---|---|---|
| `UC1/1` | Client p.20, Srividya §3.3 | Partial | Stage 3/4: SAP/CSV/Excel adapters + dynamic IC scan | Partial (External SAP RFC/BW Blocked) | `ingestion_adapters.py`, `v1_routes.py` | `test_stage3_hybrid_rag_rbac_and_xlsx_csv_ingestion` | CSV & OOXML `.xlsx` working locally; live SAP RFC/BW remains contract |
| `UC1/2` | Srividya §3.3, E01 | Not Impl | Stage 4: E01 statistical/ML entity resolution + review | Completed & Verified | `master/service.py` | `test_stage4_e01_entity_resolution_and_dynamic_ic_scan` | Char-ngram cosine candidate resolution w/ human review |
| `UC1/3` | Client p.18, R05 | Partial | Stage 2: Fix `D12` L1>L2>L3 precedence & conflict check | Completed & Verified | `master/service.py` | `test_stage2_master_precedence_l1_l2_l3_and_conflicts` | L1 exact, L2 pricing-group consensus & conflict review |
| `UC1/4` | Client p.22, R06/R07 | Partial | Stage 4: Auto new-IPC/supplier detection + draft rules | Completed & Verified | `master/service.py` | `test_stage4_e01_entity_resolution_and_dynamic_ic_scan` | Live D04/D13 scan flags unmapped/changed IC lanes |
| `UC1/5` | Client p.22, Srividya §3.3 | Partial | Stage 4: Monthly IC Sales Report + affiliate SoD | Completed & Verified | `report_suite.py`, `v1_routes.py` | `test_stage4_comprehensive_triggers_seven_reports_and_pdf_export` | All 7 enterprise reports + PDF/XLSX/CSV export |
| `UC2/1` | Client p.6-10, R23 | Verified | Stage 1: Expose real `$0.03` computed vs GL diff | Completed & Verified | `variance_engine.py` | `test_stage1_variance_retains_computed_vs_gl_diff` | Keep `gl_vs_d01_diff` separate |
| `UC2/2` | Client p.7, COR3/ME2N | Verified | Preserve + connect D05 CK13N drilldown | Completed & Verified | `variance_engine.py`, `knowledge_graph.py` | `test_stage3_rules_r27_guard_and_knowledge_graph_ck13n` | Preserved COR3/ME2N traceability + CK13N drill |
| `UC2/3` | Srividya §3.3 | Not Impl | Stage 4: Statistical + IsolationForest variance anomaly | Completed & Verified | `variance_engine.py` | `test_stage4_variance_statistical_anomaly_detector` | Robust-MAD Multivariate Z-Score outlier ranking |
| `UC2/4` | Client p.8, CK13N/D05 | Not Impl | Stage 3/4: Multi-level D05 CK13N & BOM variance drill | Completed & Verified | `context/knowledge_graph.py` | `test_stage3_rules_r27_guard_and_knowledge_graph_ck13n` | Recursive D05 CK13N drill + D01 variance compare |
| `UC2/5` | R04, R08 | Verified | Preserve + multi-period decomposition | Completed & Verified | `variance_engine.py` | `test_state2_golden_and_invalid.py`, `pytest -q` | G01/G02/G04 preserved across periods |
| `UC2/6` | Srividya §3.3 | Partial | Stage 6: Variance Investigation Agent + evidence | Completed & Verified | `orchestrator.py` | `test_stage6_ai_tool_orchestrator_and_rbac_enforcement` | Variance Specialist AI + tool calls verified |
| `UC3/1` | Client p.12, R10 | Partial | Stage 1: Fix Phase 1 D07 ACC vs configurable ref period | Completed & Verified | `cogs_engine.py` | `test_stage1_cogs_phase1_phase2_lifecycle_separation` | Configurable `2025-07..09` ref window (`$6,601.59`) |
| `UC3/2` | Client p.13, R11 | Partial | Stage 1: Fix Phase 2 prior-mo RM delta * qty + 5-stage split | Completed & Verified | `cogs_engine.py` | `test_stage1_cogs_phase1_phase2_lifecycle_separation` | P2=`$142,447.63` vs D03=`$223,600.19` vs Sold=`$73,295.35` |
| `UC3/3` | Client p.14, R13 | Partial | Stage 2: Data-driven R13 transition model (purchase/turnover/lag) | Completed & Verified | `cogs_engine.py` | `test_stage2_cogs_r13_live_metrics_and_r14_dollar_bom_shadow` | Live D04/D08/D22 stabilization & turnover days |
| `UC3/4` | Srividya §3.3, R14 | Partial | Stage 2: Dollar-rolled BOM shadow override vs ACC/P2 | Completed & Verified | `cogs_engine.py` | `test_stage2_cogs_r13_live_metrics_and_r14_dollar_bom_shadow` | D05 unit costs + D04/X_batch TP rollup per 100kg |
| `UC3/5` | Client p.15, R12 | Verified | Preserve + verify against returns/multiple revisions | Completed & Verified | `cogs_engine.py` | `test_stage1_cogs_phase1_phase2_lifecycle_separation` | R12 pre-revision exclusions preserved |
| `UC3/6` | E04, R10-R14 | Partial | Stage 1/2: Explicit P2 vs sold-COGS vs E04 tie-out | Completed & Verified | `cogs_engine.py` | `test_stage1_cogs_phase1_phase2_lifecycle_separation` | Sold COGS `$73,295.35` ties `$0.00` to E04 buyer |
| `UC4/1` | Client p.16-19 | Partial | Stage 2/6: Multi-CCY/UoM + GIT movements & receipts | Completed & Verified | `inventory/service.py`, `context/scenarios.py` | `test_stage7_multi_ccy_uom_reversal_and_infra_readiness` | D22 movement types, GIT & EUR/IDR/THB/G->KG verified |
| `UC4/2` | Client p.19, R15 | Partial | Stage 2: Dynamic live SOH FIFO vs Weighted Avg & analytical LIFO | Completed & Verified | `inventory/service.py` | `test_stage2_inventory_dynamic_fifo_vs_wavg_vs_lifo` | FIFO `$53,590.25` vs WAVG `$16,293.93` vs LIFO `$0.00` |
| `UC4/3` | R15, X_inventory_aging | Verified | Preserve + movement-level layer reconstruction | Completed & Verified | `inventory/service.py` | `test_finance_controller.py`, `test_stage2_normalization.py` | D22 layer allocation + aging buckets verified |
| `UC4/4` | G07, G08, R16, R17 | Verified | Preserve + link to COGS 5-stage reconciliation | Completed & Verified | `inventory/service.py`, `cogs_engine.py` | `test_state2_golden_and_invalid.py` | G07/G08 & lifecycle split preserved |
| `UC4/5` | Client p.21, R19, R20 | Partial | Stage 4: Configurable close calendar & MFR13 trigger | Partial (Live SAP MFR13 Blocked) | `trigger_engine.py`, `orchestration/service.py` | `test_stage4_comprehensive_triggers_seven_reports_and_pdf_export` | Trigger & calendar gates active; MFR13 SAP live extract offline |
| `UC5/1` | R09, I06, D06 | Partial | Stage 1: Fix effective-dated BOM revision selection | Completed & Verified | `lineage/service.py` | `test_stage1_bom_single_effective_revision_and_alternative` | 100 kg FG-001 = 9 lines (`R2`/`A`) |
| `UC5/2` | Srividya §3.2 | Verified | Preserve + attach financial exposure propagation | Completed & Verified | `lineage/service.py` | `test_state2_golden_and_invalid.py` | NetworkX trace & max mfg stage depth preserved |
| `UC5/3` | Blueprint C3 | Verified | Preserve batch vs location granularity | Completed & Verified | `lineage/service.py` | `test_state2_golden_and_invalid.py` | Granularity markers preserved |
| `UC5/4` | G11, Blueprint C2/C3 | Verified | Preserve supplier-lot isolation | Completed & Verified | `master/service.py` | `test_state2_golden_and_invalid.py` | G11 supplier isolation preserved |
| `UC5/5` | D05, D14, E05 | Partial | Stage 3: Connect D14/E05/X_recognition to finance | Completed & Verified | `context/knowledge_graph.py` | `test_stage3_rules_r27_guard_and_knowledge_graph_ck13n` | Unified MultiDiGraph over 8k+ E05 & 26k+ X_rec links |
| `UC6/1` | Client p.24, D23 | Verified | Preserve + integrate Country-Bearing allocation | Completed & Verified | `country_engine.py` | `test_stage2_country_bridge_d25_fixed_margin_bearing_attribution` | Country P&L bridge + bearing attribution verified |
| `UC6/2` | G05, R26 | Verified | Preserve Net-to-Zero verification | Completed & Verified | `country_engine.py` | `test_stage2_country_bridge_d25_fixed_margin_bearing_attribution` | Group Net-to-Zero `$0.00` verified across all modes |
| `UC6/3` | Client p.4, D21, R24 | Verified | Preserve non-eliminable duty tracking | Completed & Verified | `country_engine.py` | `test_state2_golden_and_invalid.py` | `$2,093.17` external duties preserved |
| `UC6/4` | Client p.22, D25, R22 | Not Impl | Stage 2: Governed D25 fixed-margin 7.4% pass-through scenarios | Completed & Verified | `country_engine.py` | `test_stage2_country_bridge_d25_fixed_margin_bearing_attribution` | `OFFICIAL` vs `HISTORICAL_FIXED_MARGIN` vs `PROPOSED` |
| `UC6/5` | X_group_consolidation | Verified | Preserve + Monthly Performance GP Bridge report | Completed & Verified | `report_suite.py`, `reporting/service.py` | `test_stage4_comprehensive_triggers_seven_reports_and_pdf_export` | 7 reports + PDF/XLSX/CSV export verified |
| `UC7/1` | Srividya §3.3 | Partial | Stage 5: Replace hardcoded UI multipliers w/ model | Completed & Verified | `forecast_engine.py`, `ForecastAndAuditScreens.tsx` | `test_stage5_leak_free_forecast_and_backtest` | Removed `0.7/0.35/0.15`; live WAPE/MAE/CI API |
| `UC7/2` | Srividya §3.3, D27, X_forecast | Not Impl | Stage 5: Time-series/driver-based forecast pipeline | Completed & Verified | `forecast_engine.py` | `test_stage5_leak_free_forecast_and_backtest` | Holt-Winters, Ridge Driver Regression & Seasonal Naive |
| `UC7/3` | Blueprint G14, §14 | Not Impl | Stage 5: Rolling backtesting MAE/WAPE/bias & CIs | Completed & Verified | `forecast_engine.py` | `test_stage5_leak_free_forecast_and_backtest` | Leak-free expanding window + 80%/95% empirical CIs |
| `UC7/4` | Blueprint §14 | Partial | Stage 5: Interactive segregated scenario comparator | Completed & Verified | `ForecastAndAuditScreens.tsx` | `test_stage5_leak_free_forecast_and_backtest` | Interactive TP shock & volume multiplier UI |
| `UC8/1` | Srividya §3.3, D26, E15 | Partial | Stage 5: Connect E15/D26 directly to solver | Completed & Verified | `optimizer_engine.py` | `test_stage5_constrained_after_tax_optimizer` | Reads E15 lanes, D26 CIT/tariffs, D27 demand, D20 unit econ |
| `UC8/2` | D28, §15 | Partial | Stage 5: Enforce D28 capacity/qualification constraints | Completed & Verified | `optimizer_engine.py` | `test_stage5_constrained_after_tax_optimizer` | Blocks unqualified/non-compliant routes & tracks cap bounds |
| `UC8/3` | §15, Blueprint | Not Impl | Stage 5: Constrained LP/MIP after-tax optimizer | Completed & Verified | `optimizer_engine.py`, `ForecastAndAuditScreens.tsx` | `test_stage5_constrained_after_tax_optimizer` | Replaced hardcoded Route A/B/C JSON with live solver |
| `UC8/4` | §20 Workflow C | Verified | Preserve cross-role Tax+SC+Fin -> CFO approval | Completed & Verified | `workflows/service.py`, `CfoWorkspaceScreens.tsx` | `test_rbac_and_intelligence.py` | Cross-role gates + SoD preserved |
| `SEC-01..03` | Audit §7, §6.9 | Defective | Stage 1: Fix `/inventory/summary`, `/cfo/*`, `/tax/*`, `/supply-chain/*` RBAC + redaction | Completed & Verified | `v1_routes.py` | `test_stage1_api_workspace_and_inventory_rbac_hardening` | All 5 routes enforce strict role scopes; full suite `91 passed` |
| `CTX-01..07` | Srividya §3.2, SL-01..23 | Partial | Stage 3: Semantic Model, Governed Query, Rules Registry, Hybrid BM25+Vector+Graph RAG (`D24`), Ingestion XLSX/CSV | Completed & Verified | `domains/context/*`, `v1_routes.py` | `test_stage3_context_foundation.py` | 40 semantic entities, R27 guard, RBAC RAG, OOXML XLSX parser |
| `AI-01..06` | §16, §17 | Partial | Stage 6: Unified Tool-Calling Intelligence Orchestrator + Proactive Trigger Engine (`cross_role_workflows` & `audit_exceptions`) | Completed & Verified | `orchestrator.py`, `trigger_engine.py`, `intelligence/service.py` | `test_stage6_ai_tool_orchestrator_and_rbac_enforcement` | 12 RBAC-checked tools, Gemini loop + deterministic fallback, 11+ triggers |
| `INF-01..04` | §21, §24 | Partial | Stage 6/7: Multi-CCY/UoM synthetic scenarios, SQLAlchemy/Postgres/Alembic/Redis adapter, OIDC config | Completed & Verified | `context/scenarios.py`, `infra/adapters.py` | `test_stage7_multi_ccy_uom_reversal_and_infra_readiness` | EUR/IDR/THB/G->KG verified; SQLite local fallback preserved |
