"""Stage 5 Verification Tests: Leak-Free Backtest, Predictive Forecast, and Constrained After-Tax Route Optimizer."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.domains.planning.forecast_engine import generate_tp_impact_forecast, run_leak_free_backtest
from app.domains.planning.optimizer_engine import solve_after_tax_route_optimization
from app.main import app

client = TestClient(app)


def _login_hdr(uid: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": uid})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_stage5_leak_free_forecast_and_backtest() -> None:
    bt = run_leak_free_backtest(min_train_months=12)
    assert bt["leak_free_verified"] is True
    assert bt["backtest_windows"] >= 10
    assert len(bt["leaderboard"]) == 3
    for row in bt["leaderboard"]:
        assert row["wape_pct"] >= 0.0
        assert row["mae"] >= 0.0
        assert row["pi95_halfwidth"] >= row["pi80_halfwidth"]

    base = generate_tp_impact_forecast(period="2025-12", tp_shock_pct=0.0, demand_multiplier=1.0, horizon_months=3)
    shocked = generate_tp_impact_forecast(period="2025-12", tp_shock_pct=20.0, demand_multiplier=1.2, horizon_months=3)
    assert len(base["forecast_horizon"]) == 3
    # Shocked scenario (+20% TP, 1.2x volume) must increase projected COGS TP exposure strictly
    assert shocked["forecast_horizon"][0]["projected_cogs_tp_impact_usd"] > base["forecast_horizon"][0]["projected_cogs_tp_impact_usd"]


def test_stage5_constrained_after_tax_optimizer() -> None:
    opt = solve_after_tax_route_optimization(period="2025-12", demand_scale=1.0, enforce_qualification=True)
    assert opt["solver_status"] == "OPTIMAL"
    assert opt["unmet_demand_kg"] == 0.0
    assert opt["optimal_financials"]["after_tax_profit_usd"] >= opt["baseline_financials"]["after_tax_profit_usd"]
    assert len(opt["feasible_routes"]) > 0

    # Sensitivity: higher Thailand CIT must reduce optimal after-tax profit
    low_tax = solve_after_tax_route_optimization(period="2025-12", thailand_tax_override_pct=15.0)
    high_tax = solve_after_tax_route_optimization(period="2025-12", thailand_tax_override_pct=25.0)
    assert low_tax["optimal_financials"]["after_tax_profit_usd"] > high_tax["optimal_financials"]["after_tax_profit_usd"]

    cfo_h = _login_hdr("cfo.global")
    r_fc = client.post("/api/v1/planning/forecast/run", json={"period": "2025-12", "tp_shock_pct": 10.0}, headers=cfo_h)
    assert r_fc.status_code == 200
    assert r_fc.json()["backtest_summary"]["leak_free_verified"] is True

    r_opt = client.post("/api/v1/planning/optimizer/solve", json={"period": "2025-12"}, headers=cfo_h)
    assert r_opt.status_code == 200
    assert r_opt.json()["solver_status"] == "OPTIMAL"
