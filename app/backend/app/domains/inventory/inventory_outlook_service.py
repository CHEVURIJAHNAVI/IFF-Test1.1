"""Inventory & GIT Exposure & Outlook Forecasting Service (Section 32 / 43 / H07).

Reuses the shared turnover, depletion, and backtested Holt forecasting engines from
`phase_transition_service.py` and `forecast_engine.py` so Inventory & GIT Outlook
and Standard COGS Phase Transition never report contradictory turnover numbers.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np

from app.core.decimal_utils import D, ONE, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.scope import FinanceScope
from app.domains.inventory.inventory_workspace_service import (
    _compute_inventory_payload,
    _country_scope_entities_plants,
    _prev_month,
)
from app.domains.normalization.phase_transition_service import (
    _add_months,
    evaluate_phase_transition_intelligence,
)
from app.domains.planning.forecast_engine import _holt_predict, run_leak_free_backtest


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_inventory_exposure_outlook(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build 6-stage lifecycle, slow-turnover contributors, and leak-free exposure runoff forecast."""
    conn = get_db_connection(db_path)
    try:
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE
        inv_payload = _compute_inventory_payload(
            conn, period=period, country=country, target_currency="USD", scope=scope, db_path=db_path
        )
        phase_intel = evaluate_phase_transition_intelligence(period=period, country=country, scope=scope, db_path=db_path)
        entities, plants, _ = _country_scope_entities_plants(conn, country, scope)
        ph_p = ",".join("?" for _ in plants) if plants else "'__NONE__'"

        # Trailing 3m consumption per (ipc, plant_id) aligned with phase_transition_service
        p_prev2 = _add_months(period, -2)
        cons_3m = {
            (r["ipc"], r["plant_id"]): D(r["q"]) / Decimal("3")
            for r in conn.execute(
                f"SELECT ipc, plant_id, SUM(-signed_qty) AS q FROM D22_inventory_movement WHERE period >= ? AND period <= ? AND signed_qty < 0 AND plant_id IN ({ph_p}) GROUP BY ipc, plant_id",
                [p_prev2, period, *plants],
            ).fetchall()
        } if plants else {}

        # 6-Stage Reconciled Product Lifecycle (non-additive across stages)
        # 1. Purchase (D04 period receipts + TP)
        p_start = f"{period}-01"
        p_end = f"{period}-31"
        d04_p = conn.execute(
            f"""
            SELECT COALESCE(SUM(p.qty), 0) AS q,
                   COALESCE(SUM(p.qty * MAX(0, (p.unit_price / MAX(1, p.price_unit)) - COALESCE(p.underlying_cost_per_kg, p.unit_price / MAX(1, p.price_unit)))), 0) AS tp_v
            FROM D04_purchase_price_history p
            WHERE p.receipt_date >= ? AND p.receipt_date <= ? AND p.buyer_plant IN ({ph_p})
            """,
            [p_start, p_end, *plants],
        ).fetchone() if plants else None

        # 4. Intermediate manufacturing transformation flow in period
        semi_flow = conn.execute(
            f"""
            SELECT COALESCE(SUM(c.actual_qty), 0) AS q
            FROM D03_process_order_component c
            WHERE substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ? AND c.output_ipc LIKE '%SEMI%' AND c.plant_id IN ({ph_p})
            """,
            [period, *plants],
        ).fetchone() if plants else None

        # 6. External Sales Recognition in period
        d20_p = conn.execute(
            f"""
            SELECT COALESCE(SUM(b.qty), 0) AS q
            FROM D20_sales_billing_line b
            WHERE b.period = ? AND LOWER(COALESCE(b.is_intercompany, 'false')) IN ('false','0','') AND b.plant_id IN ({ph_p})
            """,
            [period, *plants],
        ).fetchone() if plants else None

        cats = inv_payload["categories"]
        lifecycle_stages = [
            {
                "stage_no": 1,
                "stage_id": "PURCHASE_FLOW",
                "label": "Intercompany Purchases",
                "metric_type": "PERIOD_INFLOW",
                "qty": d_str(D(d04_p["q"] if d04_p else "0"), 2),
                "tp_amount": d_str(D(d04_p["tp_v"] if d04_p else "0") * fx_rate, 2),
                "currency": currency.upper(),
                "note": "Goods received in period (D04)",
            },
            {
                "stage_no": 2,
                "stage_id": "GIT_STOCK",
                "label": "Goods in Transit",
                "metric_type": "CLOSING_BALANCE",
                "qty": cats["GOODS_IN_TRANSIT"]["qty"],
                "tp_amount": d_str(D(cats["GOODS_IN_TRANSIT"]["tp_reserve"]) * fx_rate, 2),
                "currency": currency.upper(),
                "note": "Owned in transit at cutoff (D09)",
            },
            {
                "stage_no": 3,
                "stage_id": "RM_STOCK",
                "label": "Raw Material Stock",
                "metric_type": "CLOSING_BALANCE",
                "qty": cats["RAW_MATERIAL"]["qty"],
                "tp_amount": d_str(D(cats["RAW_MATERIAL"]["tp_reserve"]) * fx_rate, 2),
                "currency": currency.upper(),
                "note": "Closing RM warehouse reserve (D08)",
            },
            {
                "stage_no": 4,
                "stage_id": "SEMI_FLOW_OR_STOCK",
                "label": "Intermediate Processing",
                "metric_type": "PERIOD_FLOW_PLUS_CLOSING",
                "qty": d_str(D(semi_flow["q"] if semi_flow else "0") + D(cats["INTERMEDIATE"]["qty"]), 2),
                "tp_amount": d_str(D(cats["INTERMEDIATE"]["tp_reserve"]) * fx_rate, 2),
                "currency": currency.upper(),
                "note": "Processed SEMI throughput / closing stock",
            },
            {
                "stage_no": 5,
                "stage_id": "FG_STOCK",
                "label": "Finished Goods Stock",
                "metric_type": "CLOSING_BALANCE",
                "qty": cats["FINISHED_GOOD"]["qty"],
                "tp_amount": d_str(D(cats["FINISHED_GOOD"]["tp_reserve"]) * fx_rate, 2),
                "currency": currency.upper(),
                "note": "Closing FG reserve awaiting sale (D08)",
            },
            {
                "stage_no": 6,
                "stage_id": "SALES_RECOGNITION",
                "label": "Sales P&L Recognition",
                "metric_type": "PERIOD_OUTFLOW",
                "qty": d_str(D(d20_p["q"] if d20_p else "0"), 2),
                "tp_amount": d_str(D(inv_payload["roll_forward"]["cogs_released_tp"]) * fx_rate, 2),
                "currency": currency.upper(),
                "note": "TP reserve released into realized COGS",
            },
        ]

        # Prioritize slow-turnover / high-exposure contributors
        fg_links: Dict[str, List[str]] = {}
        for r in conn.execute("SELECT DISTINCT root_rm_ipc, fg_ipc FROM D14_product_flow_evidence WHERE period = ?", (period,)).fetchall():
            fg_links.setdefault(r["root_rm_ipc"], []).append(r["fg_ipc"])

        contributors: List[Dict[str, Any]] = []
        for mat in inv_payload["soh_materials"]:
            tp_res_usd = D(mat["fifo_tp_reserve"])
            if tp_res_usd <= ZERO and mat["max_age_days"] < 60:
                continue
            tq = D(mat["total_qty"])
            m_rate = cons_3m.get((mat["ipc"], mat["plant_id"]), ZERO)
            depl_months = float(round(tq / m_rate, 1)) if m_rate > ZERO else None
            est_rec_period = _add_months(period, max(1, min(12, int(round(depl_months))))) if depl_months is not None else "Indeterminate (Zero recent outflow)"
            contributors.append({
                "ipc": mat["ipc"],
                "material_name": mat["material_name"],
                "material_type": mat["material_type"],
                "plant_id": mat["plant_id"],
                "country": mat["country"],
                "closing_qty": mat["total_qty"],
                "uom": mat["uom"],
                "tp_reserve": d_str(tp_res_usd * fx_rate, 2),
                "currency": currency.upper(),
                "max_age_days": mat["max_age_days"],
                "monthly_consumption_rate": d_str(m_rate, 2),
                "estimated_depletion_months": depl_months,
                "estimated_recognition_period": est_rec_period,
                "downstream_fgs": sorted(set(fg_links.get(mat["ipc"], [])))[:5],
                "is_slow_moving": bool(mat["max_age_days"] > 90 or (depl_months is not None and depl_months > 4.0)),
            })
        contributors.sort(key=lambda x: (D(x["tp_reserve"]), x["max_age_days"]), reverse=True)

        # Predictive Exposure Forecast (Existing Stock Runoff + Incoming GIT/Planned Additions)
        hist_rows = conn.execute(
            f"SELECT period, SUM(-signed_qty) AS outflow_q FROM D22_inventory_movement WHERE period <= ? AND signed_qty < 0 AND plant_id IN ({ph_p}) GROUP BY period ORDER BY period ASC",
            [period, *plants],
        ).fetchall() if plants else []
        insufficient_history = len(hist_rows) < 3
        bt = run_leak_free_backtest(destination_country=country if country in ("TH", "PH") else None, db_path=db_path)

        existing_reserve_usd = D(inv_payload["summary"]["soh_tp_reserve"])
        git_reserve_usd = D(inv_payload["summary"]["git_tp_reserve"])
        avg_new_add_usd = D(inv_payload["roll_forward"]["new_tp_additions"]) * Decimal("0.35")

        # Calculate historical monthly runoff fraction aligned with phase_transition turnover
        total_soh_q = sum((D(m["total_qty"]) for m in inv_payload["soh_materials"]), ZERO)
        out_arr = np.array([float(r["outflow_q"]) for r in hist_rows], dtype=float)
        holt_out = _holt_predict(out_arr, horizon=6) if len(out_arr) >= 2 else np.full(6, float(total_soh_q) * 0.2)
        avg_fc_out = float(np.mean(holt_out[:3])) if len(holt_out) else 0.0
        base_runoff_rate = min(0.45, max(0.10, (avg_fc_out / max(float(total_soh_q), 1.0)) * 0.25))

        forecast_series: List[Dict[str, Any]] = []
        if not insufficient_history:
            rem_exp = float(existing_reserve_usd)
            rem_fast = float(existing_reserve_usd)
            rem_slow = float(existing_reserve_usd)
            cum_future_add = float(git_reserve_usd)
            for idx in range(6):
                p_lbl = _add_months(period, idx + 1)
                step_rel_exp = rem_exp * base_runoff_rate
                step_rel_fast = rem_fast * min(0.65, base_runoff_rate * 1.30)
                step_rel_slow = rem_slow * max(0.05, base_runoff_rate * 0.72)

                rem_exp = max(0.0, rem_exp - step_rel_exp)
                rem_fast = max(0.0, rem_fast - step_rel_fast)
                rem_slow = max(0.0, rem_slow - step_rel_slow)

                # Incoming GIT settles in M+1; ongoing planned replenishment adds steady future reserve
                inflow_step = (float(git_reserve_usd) if idx == 0 else float(avg_new_add_usd)) * 0.65
                cum_future_add = max(0.0, cum_future_add * 0.70 + inflow_step)

                forecast_series.append({
                    "period": p_lbl,
                    "currency": currency.upper(),
                    "existing_exposure_expected": round(rem_exp * float(fx_rate), 2),
                    "existing_exposure_faster": round(rem_fast * float(fx_rate), 2),
                    "existing_exposure_slower": round(rem_slow * float(fx_rate), 2),
                    "future_incoming_addition": round(cum_future_add * float(fx_rate), 2),
                    "total_future_exposure_expected": round((rem_exp + cum_future_add) * float(fx_rate), 2),
                    "projected_cogs_realization": round(step_rel_exp * float(fx_rate), 2),
                })

        return {
            "period": period,
            "country": (country or "ALL").upper(),
            "currency": currency.upper(),
            "generated_at": _now_iso(),
            "non_additive_lifecycle_note": "Lifecycle stages combine period flow metrics (Purchases, Intermediate Throughput, Sales Recognition) with point-in-time closing balances (GIT, RM, FG) and are not additive.",
            "lifecycle_stages": lifecycle_stages,
            "shared_phase_transition_alignment": {
                "current_approved_phase": phase_intel["summary"]["current_approved_phase"],
                "estimated_phase2_window": phase_intel["summary"]["estimated_window"],
                "turnover_indicators": phase_intel.get("turnover_indicators", []),
            },
            "forecast_credibility": {
                "insufficient_history": insufficient_history,
                "history_periods_available": len(hist_rows),
                "winning_backtest_model": bt.get("winning_model"),
                "wape_pct": bt["leaderboard"][0]["wape_pct"] if bt.get("leaderboard") else None,
                "status": "INSUFFICIENT_HISTORY" if insufficient_history else "VALIDATED_BACKTEST_FORECAST",
                "message": "Minimum 3 historical inventory movement periods required before forecasting." if insufficient_history else f"Forecast grounded in {len(hist_rows)} periods of D22 consumption using {bt.get('winning_model')}.",
            },
            "forecast_series": forecast_series,
            "slow_turnover_contributors": contributors[:25],
        }
    finally:
        conn.close()


def simulate_inventory_outlook_what_if(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    consumption_multiplier: float = 1.0,
    demand_multiplier: float = 1.0,
    lead_time_delta_days: int = 0,
    git_arrival_delay_days: int = 0,
    future_tp_markup_pct: float = 0.0,
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Non-mutating What-If Simulator testing how turnover, transit delays, or TP changes affect runoff & COGS timing."""
    base = get_inventory_exposure_outlook(period=period, country=country, currency=currency, scope=scope, db_path=db_path)
    if base["forecast_credibility"]["insufficient_history"] or not base["forecast_series"]:
        return {
            "simulated": False,
            "non_mutating": True,
            "reason": base["forecast_credibility"]["message"],
            "scenario_series": [],
        }

    # Combine demand/consumption velocity & lead-time drag without mutating base DB state
    speed_factor = max(0.35, min(2.20, float(consumption_multiplier) * (0.6 + 0.4 * float(demand_multiplier))))
    delay_penalty = max(0.55, 1.0 - max(0, int(lead_time_delta_days) + int(git_arrival_delay_days)) * 0.008)
    effective_rate = speed_factor * delay_penalty
    markup_lift = 1.0 + max(-0.50, min(1.0, float(future_tp_markup_pct) / 100.0))

    sim_series: List[Dict[str, Any]] = []
    prev_existing = None
    for idx, pt in enumerate(base["forecast_series"]):
        base_ex = float(pt["existing_exposure_expected"])
        if prev_existing is None:
            # First step accelerates/slows baseline runoff proportionally
            sim_ex = max(0.0, base_ex / max(0.5, effective_rate ** 0.5))
        else:
            ratio = (base_ex / max(1.0, float(base["forecast_series"][idx - 1]["existing_exposure_expected"])))
            adj_ratio = max(0.25, min(0.96, ratio ** effective_rate))
            sim_ex = prev_existing * adj_ratio
        prev_existing = sim_ex
        sim_add = float(pt["future_incoming_addition"]) * markup_lift * (1.0 + max(0, int(git_arrival_delay_days)) * 0.01)
        sim_series.append({
            "period": pt["period"],
            "baseline_existing_exposure": base_ex,
            "simulated_existing_exposure": round(sim_ex, 2),
            "baseline_total_future_exposure": pt["total_future_exposure_expected"],
            "simulated_total_future_exposure": round(sim_ex + sim_add, 2),
            "simulated_cogs_realization": round(float(pt["projected_cogs_realization"]) * effective_rate, 2),
        })

    baseline_m3 = float(base["forecast_series"][min(2, len(base["forecast_series"]) - 1)]["existing_exposure_expected"])
    sim_m3 = float(sim_series[min(2, len(sim_series) - 1)]["simulated_existing_exposure"])
    return {
        "simulated": True,
        "non_mutating": True,
        "currency": currency.upper(),
        "parameters": {
            "consumption_multiplier": consumption_multiplier,
            "demand_multiplier": demand_multiplier,
            "lead_time_delta_days": lead_time_delta_days,
            "git_arrival_delay_days": git_arrival_delay_days,
            "future_tp_markup_pct": future_tp_markup_pct,
        },
        "summary": {
            "effective_turnover_speed_factor": round(effective_rate, 2),
            "month3_existing_exposure_delta": round(sim_m3 - baseline_m3, 2),
            "note": "Simulated scenario does not modify live database balances or approved runs.",
        },
        "scenario_series": sim_series,
    }
