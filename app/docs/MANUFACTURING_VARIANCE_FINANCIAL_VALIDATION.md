# Manufacturing Variance Intelligence — Financial Validation Report

**Engine Modules Verified:**
- `backend/app/domains/finance/variance_attribution_engine.py`
- `backend/app/domains/finance/variance_engine.py`
- `backend/app/domains/finance/parallel_reconciler.py`

**Test Suite:** `backend/tests/test_mv_financial_suite.py` (`17` test functions covering all `20` Section 41 test scenarios — all `PASSED`).

---

## 1. Mandatory Numerical Validation Fixture (`Cost-First` / `Markup-First` / `Symmetric`)

Inputs: `c0 = $100`, `c1 = $110`, `m0 = 20%`, `m1 = 50%`, `p0 = $120`, `p1 = $165`, `planned_qty = 1000 kg`, `actual_qty = 1100 kg`, `std_unit_cost = $120`.

| Metric | Cost First (Official) | Markup First (Sim) | Symmetric Midpoint (Sim) |
|---|---|---|---|
| **TP Markup Variance** | **$36,300.00** (`0.30 * 110 * 1100`) | **$33,000.00** (`0.30 * 100 * 1100`) | **$34,650.00** |
| **Underlying Cost Variance** | **$13,200.00** (`10 * 1.20 * 1100`) | **$16,500.00** (`10 * 1.50 * 1100`) | **$14,850.00** |
| **Material Consumption Variance** | **$12,000.00** (`(1100 - 1000) * 120`) | **$12,000.00** | **$12,000.00** |
| **Total Non-TP Variance** | **$25,200.00** | **$28,500.00** | **$26,850.00** |
| **Unexplained Variance** | **$0.00** | **$0.00** | **$0.00** |
| **Total Manufacturing Variance** | **$61,500.00** | **$61,500.00** | **$61,500.00** |

---

## 2. Live Synthetic Dataset Reconciliation (`2025-12`, Global Scope, `cost_first`)

Verified directly from `data/uc02_state2.db` (`D01`, `D02`, `D03`, `D04`, `D12`, `X_batch_tp_cost_slice`, `X_batch_lineage`):
- **Computed Total Manufacturing Variance:** `$255,872.42` (`50` distinct process orders, `171` component lines)
- **D01 Recorded Variance (`ZPR_VARIANCE`):** `$255,872.39` (`RM_PRICE = $253,462.79`, `RM_USAGE = $2,409.60`, `WORK_CENTRE = $0.00`)
- **D02 GL Account 4010000 Balance:** `$255,872.39` (`gl_difference = $0.00`, `computed_vs_gl_difference = $0.03 <= $1.00 tolerance`, `gl_reconciled = True`)
- **Attribution Breakdown:**
  - `TP Markup Variance`: `$223,600.22` (`87.4%`)
  - `Underlying Supplier Cost Variance`: `$29,862.59`
  - `Consumption / Yield Variance`: `$2,409.61`
  - `Work-Centre / FX / Other / Unexplained`: `$0.00` each (`Non-TP = $32,272.20` / `12.6%`)
- **Multi-Level Finished-Product Non-Double-Counting Tie-Out:**
  - `SUM(20 affected FG products) = $255,872.42` + `$0.00 unallocated SEMI stock = $255,872.42` (`product_tieout_verified = True`).
  - Example: `DEMO-FG-019` filtered single-product KPI (`$19,305.15`) matches its apportioned share (`$6,493.55` direct FG + `$12,811.60` apportioned upstream SEMI) without counting shared intermediates twice.

## 3. Parallel-Run Benchmark Remediation (`parallel_reconciler.py`)

- Fixed `reconcile_parallel_benchmark()` reading `price_variance + usage_variance + work_centres` rather than non-existent `total_variance` key.
- Verified `2025-12` D29 benchmark: **20/20** entity components matched within tolerance (`0` out of tolerance).
- Verified multi-close streak (`evaluate_consecutive_parallel_closes`): **6/6** consecutive months passed (`2025-07` through `2025-12`).
