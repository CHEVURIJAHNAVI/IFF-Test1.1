# Data Dictionary & ER Model — IFF UC02 State 2 (`55` Canonical Tables)

Authoritative synthetic source: `IFF_UC02_State2_Synthetic_Data/data/csv/` (`274,443` rows across `2023-01`–`2025-12` actuals and `2026-01`–`2026-12` planning, USD/KG canonical pilot basis). Isolated scenarios (`scenarios/*.csv`) and invalid fixtures (`invalid_fixtures/invalid_cases.json`) are kept strictly outside operational tables.

## 1. Entity-Relationship Diagram (Logical Domains)

```mermaid
erDiagram
    D16_organization_master ||--o{ D15_material_plant_master : "owns plant"
    D16_organization_master ||--o{ D17_partner_master : "maps partner"
    D15_material_plant_master ||--o{ D06_bom_edge : "parent/child IPC"
    D12_tp_markup_version ||--o{ D13_intercompany_bill_line : "governs price"
    D12_tp_markup_version ||--o{ D04_purchase_price_history : "prices receipt"
    D04_purchase_price_history ||--o{ D22_inventory_movement : "posts receipt"
    D03_process_order_component ||--o{ D01_manufacturing_variance : "drives variance"
    D01_manufacturing_variance }o--|| D02_gl_variance : "reconciles GL 4010000"
    D14_product_flow_evidence }o--|| D20_sales_billing_line : "delivers FG sale"
    D08_stock_on_hand ||--o{ X_batch_tp_cost_slice : "holds TP slice"
    D23_financial_reporting }o--|| X_group_consolidation : "eliminates to group"
    E03_run_manifest ||--o{ E04_normalization_ledger : "versions run"
    E03_run_manifest ||--o{ E06_review_exception : "gates approval"
    E03_run_manifest ||--o{ D31_audit_event : "audits actions"
```

## 2. Database Logical Boundaries (`raw`, `canonical`, `semantic`, `finance`, `planning`, `audit`)

| Logical Schema | Purpose | Key Tables |
|---|---|---|
| `raw` | Immutable snapshot ingestion, payload staging & quarantine | `D11_tp_accounting_raw`, `raw_imports`, `raw_quarantine`, `X_source_record_manifest` |
| `canonical` | Conformed master, IC bills, POs, BOMs, orders, movements | `D03`–`D06`, `D08`, `D09`, `D12`, `D13`, `D15`–`D19`, `D22`, `E01`, `E02` |
| `semantic` | Product-flow graph paths, policies, governed metrics registry | `D14_product_flow_evidence`, `D24_policy_clause`, `D25_entity_margin_policy`, `X_path_registry`, `semantic_terms` |
| `finance` | Variance, COGS normalization, SOH/GIT attribution, country P&L | `D01`, `D02`, `D07`, `D10`, `D20`, `D21`, `D23`, `D29`, `E04`, `E07`, `X_group_consolidation`, `calc_*` |
| `planning` | Demand forecasts, lanes, capacities, tax/tariff scenarios (State 3) | `D26_tax_tariff_assumption`, `D27_demand_plan`, `D28_supply_constraint`, `E15_route_lane`, `X_forecast_actual_comparison` |
| `audit` | Close calendar, run manifests, exceptions, approvals, audit log | `D30_close_calendar`, `D31_audit_event`, `E03_run_manifest`, `E05_lineage_evidence`, `E06_review_exception`, `audit_*` |

## 3. Complete 55 Canonical Table Inventory (`table_index.csv`)

- **D-Series (`D01`–`D31`, 31 tables):**
  - `D01_manufacturing_variance` (5,658), `D02_gl_variance` (180), `D03_process_order_component` (5,821), `D04_purchase_price_history` (5,370), `D05_cost_estimate_component` (150), `D06_bom_edge` (280), `D07_average_actual_cost` (720), `D08_stock_on_hand` (3,766), `D09_goods_in_transit` (120), `D10_mfr13_snapshot` (3,000), `D11_tp_accounting_raw` (3,000), `D12_tp_markup_version` (155), `D13_intercompany_bill_line` (3,045), `D14_product_flow_evidence` (8,610), `D15_material_plant_master` (195), `D16_organization_master` (8), `D17_partner_master` (28), `D18_fx_rate` (180), `D19_baseline_price` (60), `D20_sales_billing_line` (1,420), `D21_landed_cost_line` (3,465), `D22_inventory_movement` (17,456), `D23_financial_reporting` (1,800), `D24_policy_clause` (85), `D25_entity_margin_policy` (5), `D26_tax_tariff_assumption` (15), `D27_demand_plan` (960), `D28_supply_constraint` (6,345), `D29_finance_parallel_result` (720), `D30_close_calendar` (540), `D31_audit_event` (36).
- **E-Series (`E01`–`E07`, `E15`, 8 tables):**
  - `E01_erp_identity_mapping` (146), `E02_uom_conversion` (110), `E03_run_manifest` (36), `E04_normalization_ledger` (8,852), `E05_lineage_evidence` (8,852), `E06_review_exception` (0), `E07_phase_decision` (510), `E15_route_lane` (10).
- **X-Series Evidence Tables (`X_*`, 16 tables):**
  - `X_batch_lineage` (8,866), `X_batch_master` (7,170), `X_batch_rm_genealogy` (17,760), `X_batch_tp_cost_slice` (5,484), `X_movement_cost_basis` (17,456), `X_production_output` (1,800), `X_sales_actual_cost` (1,420), `X_source_record_manifest` (73,193), `X_workcentre_activity` (1,800), `X_group_consolidation` (36), `X_path_registry` (9,645), `X_recognition_link` (26,556), `X_source_snapshot_membership` (972), `X_shipment_event` (6,090), `X_inventory_aging` (3,766), `X_forecast_actual_comparison` (720).

*(Full column contracts and `DECIMAL(24,8)` SQL types are defined programmatically in `IFF_UC02_State2_Synthetic_Data/schema.json` and `backend/migrations/versions/0001_state2_schemas.py`.)*
