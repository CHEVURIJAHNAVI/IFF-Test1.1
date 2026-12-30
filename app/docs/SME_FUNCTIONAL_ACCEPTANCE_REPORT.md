# SME Functional Acceptance Report — Verification & Runtime Evidence

**Verification Date:** December 2026  
**Target System:** `D:\UC-02\uc02-product-flow-explorer` (`http://127.0.0.1:8011/`)  
**Automated Regression Evidence:**
- **Backend (`pytest -q`):** `135 passed in 193.39s` (`0` failed, `0` skipped), including `tests/test_sme_requirements_alignment.py` (`7` new end-to-end tests) & `tests/test_stage3_context_foundation.py` (`3` tests).
- **Frontend Unit Tests (`vitest run --run`):** `16 passed (3 files)` (`0` failed).
- **Frontend Production Build (`tsc -b && vite build`):** Passed cleanly (`dist/assets/index-Bjsq9PqB.js 462.10 kB`, exit code `0`).
- **4-Role Chromium E2E Audit (`http://127.0.0.1:8011/`):** `0` console errors, `0` failed API calls (`>= 400`).

---

## 1. Use Case Acceptance Summary (`UC1–UC8`, `40` AI Steps)

| Use Case | Steps | Verified Highlights & Live Observed Outputs (`2025-12`) | Remaining Limitations / Approvals |
|---|---|---|---|
| **UC1 — Dynamic TP Material & Transaction Identification** | `UC1/1..5` (`5`) | ML classifier (`classify_tp_relevant_materials`) scored `195` material-plant pairs -> `155` TP-relevant (`60` auto-identified = `38.71%` rate; `95` routed to `E06_review_exception` via `R36`); `detect_dynamic_ic_changes` surfaced `30` D12 markup shifts and `40` R07 `>=10%` IC price-step anomalies; Report #1 `ic_sales` active. | Live SAP billing/ME2N RFC feeds externally blocked; R05 pricing groups & R07 threshold configurable pending Finance confirmation. |
| **UC2 — Manufacturing Cost Variance Attribution** | `UC2/1..6` (`6`) | GL 4010000 reconciliation (`$255,872.42` period total, `computed_vs_gl_diff` exposed), RM vs work-centre segregation (`R02`), Robust-MAD anomaly ranking (`UC2/3`), CK13N `D05` recursive drill-down (`UC2/4`), cost-vs-markup decomposition (`UC2/5`). | GL materiality tolerance (`R01`) configurable pending Finance sign-off; live Gemini key optional for `UC2/6`. |
| **UC3 — COGS Impact Analysis & Normalization** | `UC3/1..6` (`6`) | Phase 1 ACC (`$6,601.59`), Phase 2 consumption (`$142,447.63`) split cleanly into prior-month RM delta + SEMI slice, `R12` old-price recovery, `R14` BOM shadow override comparison, and `E07` phase recommendation with live turnover days & old-stock share. | Phase 1->2 cut thresholds & ref window (`R10`, `R13`) **Awaiting business methodology approval**. |
| **UC4 — Inventory Valuation Impact & Normalization** | `UC4/1..5` (`5`) | FIFO (`$53,590.25`) vs chronological `MOVING_WEIGHTED_AVG` vs periodic `WEIGHTED_AVG` vs `LIFO` (`ANALYTICAL_SENSITIVITY_ONLY`), separate GIT (`R16`), `price_per_kg`, and `R19` statistical/rule SOH exception scanner (`52 / 124` missing-markup rows flagged into `E06`). | Plant costing convention (`R18`) **Awaiting business methodology approval**; `D11` ZGTPACC synthetic placeholder awaiting Wave 0 profiling. |
| **UC5 — Multi-Level Product Flow & Cross-Country Traceability** | `UC5/1..5` (`5`) | NetworkX `MultiDiGraph` bidirectional flow tracing (`CONFIRMED` vs `POTENTIAL` vs `INFERRED_PRICING`), BOM explosion (`yield`/`scrap`/`E02` UoM), and new `R23` `compute_trace_coverage_and_value_propagation()`: **`33.33%` traced** (`$74,533.40` of `$223,600.19`), transparently surfacing **`$149,066.79` unexplained remainder** against `95%` configurable target across `60` root RMs and `DEMO-E-PH` / `DEMO-E-TH` destinations. | Value-propagation basis (`R21`: cost vs qty) & bearing policy (`R22`: `D25` 7.4% ID `DRAFT`) **Awaiting business methodology approval**. |
| **UC6 — Country-Level Profitability Normalization & Reconciliation** | `UC6/1..5` (`5`) | Net-to-zero (`$0.00`) global elimination across `ID/NL/PH/TH/US`, `D21` non-eliminable duties segregated (`$2,093.17` group), `X_group_consolidation` (`$0.0000` diff), **new `UC6/4` 36-month historical MAD + cross-country peer z-score anomaly detector** (`0` outliers above `z=2.0`), and **new `R35` N-consecutive-close parallel streak** (`17/20` rows match, `3/20` fail -> `0/3` streak -> cut-over disabled). | `R26`/`R35` close tolerance & `N` closes await Finance sign-off. |
| **UC7 — Predictive TP Impact & Scenario Planning** | `UC7/1..4` (`4`) | Strictly leak-free backtest (`HOLT_TREND` `5.25%` WAPE), empirical 80%/95% prediction intervals, driver-based TP shock simulation (`R29`), and **new `UC7/2` Markup Flow-Through Timing Curve**: DIO `3.5 days`, `85.0%` COGS realization in `2026-01`, `97.71%` by `2026-02`, `100.0%` by `2026-06` (`90%` confidence). | Wave 3 forecast error target to be confirmed with Planning/Finance. |
| **UC8 — Tax-Efficient Product Flow Optimization** | `UC8/1..4` (`4`) | Genuine `scipy.optimize.milp` (HiGHS) constrained after-tax profit optimizer respecting `D28` plant capacities, qualification (`enforce_qualification`), lead times, `D26` CIT rates, and `D21` duties (`+$2,810` base optimal uplift), gated by Tax/Finance/SupplyChain compliance workflows (`R30`). | Live tax-structure workshop (`UC8/1`) requires external IFF Tax input. |

---

## 2. Live Browser E2E Verification Results (`http://127.0.0.1:8011/`)

Verified via automated browser inspection across all four consolidated roles:
1. **Chief Financial Officer (`Elena Vance`):** Verified Executive Command Center assurance drawer shows `Parallel Run Streak vs Finance Excel (Rule R35 · D29): 0 / 3 Consecutive Closes (Parallel Active)` and `Country Adjustment Anomaly Scan (UC6/4 · 36m history): No statistical outliers vs historical & peer baseline`. Verified `Forecast & Scenarios` renders the `Markup Flow-Through Timing Curve (UC7/2 — When Markup Enters COGS)` with `Estimated DIO: 3.5 days`, `50% Realized by: 2026-01`, `80% Realized by: 2026-01`, `Confidence: 90%`, and `M+1..M+6` horizontal bars.
2. **Transfer Pricing & Tax Specialist (`Priya Nair`):** Verified `Pricing Master & Markups` renders the `UC1/2 & R05–R08 Automated TP Classification & Change Monitor` strip (`Auto-ID Rate: 38.71%`, `TP-Relevant: 155 / 195`, `R36 Review Queue: 95`, `R07 Price Steps: 40`).
3. **Supply Chain Manager (`Liam O'Connor`):** Verified `Material & BOM Traceability` renders the `R23 End-to-End Traceability Coverage: 33.33% (Target 95%)` strip (`Traced TP Value: $74,533.4`, `Unexplained Remainder: $149,066.79`, `Root RMs Traced: 60`).
4. **Finance Controller (`Budi Santoso`):** Verified existing Finance Controller screens remain completely intact (`$170,462.82` variance, `$74,855.58` COGS adjustment, `$46,136.92` inventory reserve, `$0.00` GL difference) with zero regressions and `0` console errors.
