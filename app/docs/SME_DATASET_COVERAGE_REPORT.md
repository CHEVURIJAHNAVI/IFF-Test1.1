# SME Dataset Coverage & UC x Data Matrix Validation Report (`D01–D31`)

**Source Reference:** `IFF_TP_AI_Solution_Requirements(1).xlsx` — `Data Sets` sheet (`31` rows) & `UC x Data Matrix` sheet.  
**Physical Store Inspected:** `D:\UC-02\uc02-product-flow-explorer\data\uc02_state2.db` (SQLite) + `backend/app/infra/postgres_store.py` (PostgreSQL DDL mirror, externally blocked from runtime verification without live PostgreSQL instance).

---

## 1. Per-Dataset Presence, Row Counts & Honesty Classification (`D01–D31`)

| ID | SME Data Set | Physical Table | Verified DB Rows | Workbook UCs (`UC x Data Matrix`) | Consumed in Backend Modules | Classification | Notes / Limitations |
|---|---|---|---|---|---|---|---|
| `D01` | Manufacturing variance list | `D01_manufacturing_variance` | 5,658 | UC2, UC6 | `variance_engine.py`, `knowledge_graph.py`, `rules_engine.py` | **Fully implemented and verified** | Synthetic ZPR_VARIANCE extract |
| `D02` | GL balances — account 4010000 | `D02_gl_variance` | 180 | UC2, UC6 | `variance_engine.py` | **Fully implemented and verified** | Tie-out tested (`gl_reconciliation_diff` & `computed_vs_gl_diff` exposed) |
| `D03` | Process orders | `D03_process_order_component` | 5,821 | UC2, UC3, UC5 | `variance_engine.py`, `cogs_engine.py`, `lineage/service.py` | **Fully implemented and verified** | COR3 consumption & output order linkage |
| `D04` | Purchase orders & vendor price history | `D04_purchase_price_history` | 5,370 | UC1, UC2, UC3, UC4 | `master/service.py`, `cogs_engine.py`, `variance_engine.py`, `semantic_model.py` | **Fully implemented and verified** | Synthetic ME2N receipts |
| `D05` | Cost estimates (multi-level) | `D05_cost_estimate_component` | 150 | UC2, UC3, UC5, UC6 | `knowledge_graph.py`, `cogs_engine.py` | **Fully implemented and verified** | CK13N multi-level component drilldown |
| `D06` | Bill of materials (BOM) | `D06_bom_edge` | 280 | UC2, UC3, UC5, UC7, UC8 | `lineage/service.py`, `cogs_engine.py` | **Fully implemented and verified** | Effective-dated with alternative BOM & yield/scrap |
| `D07` | Average cost / ACC report | `D07_average_actual_cost` | 720 | UC3, UC6 | `cogs_engine.py`, `semantic_model.py` | **Fully implemented and verified** | Drives Phase 1 ACC proxy (`R10`) |
| `D08` | Stock on hand (SOH) | `D08_stock_on_hand` | 3,766 | UC4, UC6 | `inventory/service.py`, `forecast_engine.py`, `cogs_engine.py` | **Fully implemented and verified** | Closing batch SOH + R19 exception scan |
| `D09` | Goods in transit (GIT) | `D09_goods_in_transit` | 120 | UC4 | `inventory/service.py` | **Fully implemented and verified** | In-transit unreceived check (`R16`) |
| `D10` | MFR13 report | `D10_mfr13_snapshot` | 3,000 | UC2, UC4, UC6 | `trigger_engine.py`, `orchestration/service.py`, `semantic_model.py` | **Fully implemented and verified** | Drives WD1-02 prelim/final gating (`R28`) |
| `D11` | TP accounting table (`SAP ZGTPACC`) | `D11_tp_accounting_raw` | 3,000 | UC1, UC4, UC6 | `ingestion/service.py` | **Implemented (Synthetic placeholder; Wave 0 profiling pending)** | Stores `source_schema_version='SYNTHETIC-V1'`; real ZGTPACC SAP schema must be profiled in Wave 0 |
| `D12` | TP master data (markups) | `D12_tp_markup_version` | 155 | UC1, UC2, UC3, UC4, UC5, UC6, UC7 | `master/service.py`, `cogs_engine.py`, `country_engine.py`, `inventory/service.py` | **Fully implemented and verified** | Effective-dated versions (`US 013`, `NL 0373`) |
| `D13` | Intercompany sales report (IPC) | `D13_intercompany_bill_line` | 3,045 | UC1, UC5, UC6 | `master/service.py`, `country_engine.py`, `lineage/service.py`, `report_suite.py` | **Fully implemented and verified** | Also published via Report #1 (`ic_sales`) |
| `D14` | BW RM-to-FG product-flow data | `D14_product_flow_evidence` | 8,610 | UC1, UC5 | `lineage/service.py`, `knowledge_graph.py`, `report_suite.py` | **Fully implemented and verified** | Used in `compute_trace_coverage_and_value_propagation`; note `2025-12` D14 sample covers 33.33% of D03 TP exposure (`R23`) |
| `D15` | Material master | `D15_material_plant_master` | 195 | All (`UC1–UC8`) | `lineage/service.py`, `master/service.py`, `semantic_model.py` | **Fully implemented and verified** | Plant-level material types & batch flags |
| `D16` | Organisation master | `D16_organization_master` | 8 | All (`UC1–UC8`) | `auth/rbac.py`, `country_engine.py`, `lineage/service.py` | **Fully implemented and verified** | Entity -> Country -> Plant -> Currency mapping |
| `D17` | Partner master (IC flag) | `D17_partner_master` | 28 | UC1, UC5 | `master/service.py`, `cogs_engine.py` | **Fully implemented and verified** | Segregates affiliate vs external third-party partners |
| `D18` | FX rates (PY / CY) | `D18_fx_rate` | 180 | UC3, UC4, UC6, UC7 | `semantic_model.py`, `v1_routes.py`, `report_suite.py` | **Fully implemented and verified** | `USD`, `EUR`, `IDR`, `THB`, `PHP` conversions |
| `D19` | Pre-TP baseline prices | `D19_baseline_price` | 60 | UC2, UC4 | `variance_engine.py`, `master/service.py` | **Fully implemented and verified** | Weighted baseline unit price window |
| `D20` | Sales and billing data (FG) | `D20_sales_billing_line` | 1,420 | UC3, UC5, UC6, UC7 | `cogs_engine.py`, `lineage/service.py`, `forecast_engine.py` | **Fully implemented and verified** | External customer sales & recognized COGS |
| `D21` | Duties, freight & landed cost | `D21_landed_cost_line` | 3,465 | UC1, UC6, UC8 | `country_engine.py`, `optimizer_engine.py`, `semantic_model.py` | **Fully implemented and verified** | Non-eliminable external duties + `extra_tp_duty` |
| `D22` | Material ledger / inventory movements | `D22_inventory_movement` | 17,456 | UC3, UC4 | `inventory/service.py`, `cogs_engine.py`, `forecast_engine.py` | **Fully implemented and verified** | Drives chronological `MOVING_WEIGHTED_AVG` / `FIFO` & DIO |
| `D23` | P&L and GP bridge by country | `D23_financial_reporting` | 1,800 | UC6 | `country_engine.py`, `report_suite.py` | **Fully implemented and verified** | 36-month reporting lines & historical anomaly scan |
| `D24` | Intercompany agreements & policies | `D24_policy_clause` | 85 | UC1, UC6, UC8 | `context/hybrid_rag.py`, `reporting/service.py` | **Fully implemented and verified** | Indexed in hybrid BM25 + TF-IDF + dense vector retriever |
| `D25` | Entity margin policy (e.g. ID 7.4%) | `D25_entity_margin_policy` | 5 | UC5, UC6 | `country_engine.py`, `lineage/service.py` | **Awaiting business methodology approval** | `DEMO-E-ID` 7.4% fixed-margin stored in `DRAFT` / `SCENARIO_ONLY` |
| `D26` | Tax rates, tariffs & treaties | `D26_tax_tariff_assumption` | 15 | UC8 | `optimizer_engine.py`, `workflows/service.py` | **Fully implemented and verified** | Statutory CIT & tariffs for State 3 solver |
| `D27` | Demand forecast & S&OP plan | `D27_demand_plan` | 960 | UC3, UC7, UC8 | `forecast_engine.py`, `optimizer_engine.py` | **Fully implemented and verified** | Regional FG demand outlook |
| `D28` | Supply constraints | `D28_supply_constraint` | 6,345 | UC8 | `optimizer_engine.py`, `rules_engine.py` | **Fully implemented and verified** | Capacity, lead time, service level & qualification gate |
| `D29` | Finance normalization Excel results | `D29_finance_parallel_result` | 720 | UC2–UC6 | `parallel_reconciler.py` | **Fully implemented and verified** | Shows `17/20` matching & `3/20` out-of-tolerance (`0/3` streak) |
| `D30` | Close calendar | `D30_close_calendar` | 540 | UC2, UC6 | `orchestration/service.py`, `trigger_engine.py`, `semantic_model.py` | **Fully implemented and verified** | Milestones `W0-05`, `WD1-02`, `W1-03` |
| `D31` | Audit and approval log | `D31_audit_event` + `audit_events` | 36 (`D31`) + 127+ (`audit_events`) | All (`UC1–UC8`) | `orchestration/service.py`, `auth/rbac.py` | **Fully implemented and verified** | Append-only governance & approval trail |

---

## 2. Auxiliary & Platform State Tables Verified

- **Extension / Resolution / Exception Tables:** `E01_erp_identity_mapping` (`146`), `E02_uom_conversion` (`110`), `E03_run_manifest` (`36`), `E04_normalization_ledger` (`8,852`), `E05_lineage_evidence` (`8,852`), `E06_review_exception` (`120` active rows populated by `R36` & `R19` detectors — previously `0`), `E07_phase_decision` (`510`), `E15_route_lane` (`10`), `semantic_terms` (`23` governed SME terms — previously `0`).
- **Batch Genealogy & Optimization Support (`X_*`):** `X_batch_lineage` (`8,866`), `X_batch_master` (`7,170`), `X_batch_rm_genealogy` (`17,760`), `X_batch_tp_cost_slice` (`5,484`), `X_forecast_actual_comparison` (`720`), `X_group_consolidation` (`36`), `X_inventory_aging` (`3,766`), `X_movement_cost_basis` (`17,456`), `X_recognition_link` (`26,556`), `X_workcentre_activity` (`1,800`), etc.
- **External SAP/BW Integration Blockers:** Live SAP extractors (`SAP_ZPR_VARIANCE`, `SAP_GL_4010000`, `SAP_COR3`, `SAP_ME2N`, `SAP_CK13N`, `SAP_ZGTPACC`, `SAP_MFR13`, `SAP_BW_FLOW`) exist as schema-validated CSV/XLSX adapters (`ingestion_adapters.py`), while live SAP RFC/OData/BW connections remain **Implemented but externally blocked from runtime verification** without customer SAP credentials.
