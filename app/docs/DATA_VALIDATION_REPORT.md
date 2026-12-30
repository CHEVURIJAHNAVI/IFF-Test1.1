# Data Validation & Scenario Coverage Report — IFF UC02

## 1. Synthetic Baseline Audit (`data/uc02_state2.db`)
- **Total Database Tables:** `90` tables (`55` canonical datasets + `35` application/auth/workflow tables).
- **Previously Dormant Tables Now Connected in `v1`:** `D05_cost_estimate_component` (`150` rows via CK13N drilldown & R14 shadow), `D14_product_flow_evidence` (`8,610` via knowledge graph & Report 02), `E01_erp_identity_mapping` (`146` via char-ngram resolution), `E05_lineage_evidence` (`8,852`), `X_recognition_link` (`26,556`), `X_forecast_actual_comparison` (`720` via leak-free backtesting), `X_movement_cost_basis` (`17,456`).
- **Remaining Baseline Simplifications (Recorded Transparently):** Baseline CSV postings use `USD` and `KG` only; `E06_review_exception` contains `0` seeded rows (`audit_exceptions` holds runtime exceptions); `D09_goods_in_transit` has `0` rows in `2025-12` (populated on `02/05/08/11` quarter-month cycles).

## 2. Invalid Data Gates & Expanded Multi-CCY / UoM Scenarios
- **Invalid Fixtures (`I01–I12`):** `12 / 12` detected (`test_state2_golden_and_invalid.py`).
- **OOXML `.xlsx` Upload Validation (`ingestion_adapters.py`):** Verified valid row parsing and automatic quarantine of malformed rows into `raw_quarantine`.
- **Multi-CCY, Multi-UoM & Reversal Scenario (`domains/context/scenarios.py`):**
  - Translates `IDR 15,000,000`, `EUR 500`, and `THB 35,000` into `USD` using `D18_fx_rate` (`test_stage7_multi_ccy_uom_reversal_and_infra_readiness`).
  - Converts `15,000 G -> 15.0000 KG` via `E02_uom_conversion` and fails closed on unconfigured UoM pairs (`GAL -> KG`).
  - Verifies return/reversal layer netting (`80 kg` issue minus `20 kg` return = `60 kg` net consumed) across `FIFO ($4,000.00)`, `WEIGHTED_AVG ($2,666.67)`, and `LIFO ($1,000.00)`.
