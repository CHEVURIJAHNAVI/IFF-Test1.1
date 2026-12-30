# Financial Validation Report — IFF UC02 (Post-Remediation)

**Verification Scope:** Deterministic `Decimal` financial engines verified against `data/uc02_state2.db` (`2025-12` & multi-period history), `E04_normalization_ledger`, `D01/D02 GL 4010000`, `D22_inventory_movement`, `D23_financial_reporting`, and `D29_finance_parallel_result`.

## 1. Verified Financial Calculations (`2025-12` & Chronological Multi-Period)
| Domain Engine | Metric / Capability | Remediated Verified Result | Provenance / Verification Proof |
|---|---|---|---|
| **Variance (`C4`)** | Computed Mfg Variance & GL Tie-Out | **`$255,872.42`** (`D01 = $255,872.39`, `GL = $255,872.39`, `diff = $0.03`) | Transparently reconciled within `$1.00` tolerance (`R23`) |
| **COGS Phase 1 (`C5`)** | `R10` ACC Proxy vs Ref Window (`2025-07..09`) | **`$6,601.59`** across `20 / 20` SKUs | Missing reference periods emit `baseline=None` & exception (zero `$0.00` fabrication) |
| **COGS Phase 2 (`C5`)** | `R11` RM Step-Delta vs SEMI Cumulative Slice (`REM-04`) | **`$142,447.63`** explicitly decomposed (`phase2_prior_rm_delta_component + phase2_semi_fallback_component == phase2_consumption_total`) | Strict separation from D03 Embedded (`$223,600.19`), D20 Sold COGS (`$73,295.35 == E04`), and D08 SOH (`$53,590.25`) |
| **Inventory Chronological Moving-Weighted-Avg (`C6`, `REM-03`)** | Transaction-by-transaction `MOVING_WEIGHTED_AVG` alongside `FIFO`, Periodic `WEIGHTED_AVG`, Analytical `LIFO` | Multi-period receipt/transfer/consumption/return test: Moving WAVG **`$3,333.33`** closing (`$4,666.67` released) vs Static Period Avg **`$2,857.14`** + strict negative-inventory ValueError guard | Preserves static cumulative `$16,293.93` alongside chronological `MOVING_WEIGHTED_AVG` over `D22` |
| **Parallel Benchmark (`R35`, `REM-05`)** | `D29_finance_parallel_result` Reconciliation | **`20`** entity-component comparisons in `2025-12` (`VARIANCE`, `STOCK_VALUE`, `GIT_VALUE`, `GROSS_PROFIT`) via `/api/v1/reconciliation/parallel` | Strictly scope-filtered for `controller.id` (`DEMO-E-ID` only) |
| **Country Bridge & FX (`C7`, `REM-11`)** | Net-to-Zero, `D25` 7.4% Fixed Margin, & Multi-Currency | Net = **`$0.00`**; Group EBIT `$243,557.60` (`USD`) = `EUR 232,491.07` = `IDR 3,923,286,082.55` via `D18_fx_rate` | Verified in `/api/v1/country/bridge`, 3-page PDF, 7-sheet XLSX & Chromium |

## 2. Export Reconciliation (`REM-02`)
Fixed `report_suite.py` key mismatch (`lines` vs missing `normalized_lines`) and `convert_currency` `"rate"` lookup; all `7` XLSX worksheets (`01 IC Sales`..`07 Forecast Hist`) and `3`-page PyMuPDF PDF packs are populated and scope-isolated.
