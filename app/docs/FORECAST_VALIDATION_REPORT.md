# Forecast Validation Report (`UC7`) — IFF UC02

## 1. Methodology (`backend/app/domains/planning/forecast_engine.py`)
- **Historical Training Dataset:** `X_forecast_actual_comparison` (`720` rows across `2023-01..2025-12`) + `D27_demand_plan` (`960` rows) + `D20_sales_billing_line` & `D08_stock_on_hand`.
- **Candidate Models Benchmarked:**
  1. `HOLT_TREND`: Double exponential smoothing (`alpha=0.45`, `beta=0.15`) capturing level and linear demand drift.
  2. `RIDGE_DRIVER`: Closed-form L2-regularized regression over `lag1`, `lag2`, trailing 3-month mean, and 12-month Fourier (`sin`/`cos`) seasonality terms.
  3. `SEASONAL_NAIVE`: 12-month prior-year seasonal baseline.
- **Zero-Leakage Backtest Rule (`R29`):** Expanding-window origin starting after `min_train_months = 12`; for every evaluation month `t`, models are fit exclusively on `< t`.

## 2. Verification & Frontend Integration
- **Backend Tests (`tests/test_stage5_planning.py`):**
  - Verified expanding-window backtesting produces non-negative `MAE`, `RMSE`, `WAPE %`, and ordered empirical conformal intervals (`pi95_halfwidth >= pi80_halfwidth`).
  - Verified scenario sensitivity: `+20% TP shock` with `1.2x` demand multiplier strictly raises projected COGS TP exposure and SOH release vs base.
- **Frontend UI (`ForecastAndAuditScreens.tsx`):** Hardcoded `0.7 / 0.35 / 0.15` multipliers have been completely removed and replaced with live `/api/v1/planning/forecast/run` calls, interactive TP shock & demand sliders, empirical 95% confidence bounds, and the model leaderboard table.
