"""Phase Transition Intelligence, Purchase Stabilization, Inventory Turnover, Forecasting, Parallel Preview & Governance Service."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid
import numpy as np

from app.auth.rbac import ActorContext, enforce_no_self_approval
from app.core.decimal_utils import D, ONE, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.scope import FinanceScope
from app.domains.finance.variance_attribution_engine import build_period_variance_attribution
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.domains.normalization.cogs_workspace_service import ensure_cogs_workspace_tables, resolve_country_phase_policy
from app.domains.planning.forecast_engine import _holt_predict, run_leak_free_backtest


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _add_months(period: str, n: int) -> str:
    y, m = map(int, period.split("-"))
    total_m = (y * 12 + (m - 1)) + n
    ny, nm = divmod(total_m, 12)
    return f"{ny:04d}-{nm + 1:02d}"


def _months_between(start_p: str, end_p: str) -> int:
    try:
        y1, m1 = map(int, start_p[:7].split("-"))
        y2, m2 = map(int, end_p[:7].split("-"))
        return max(0, (y2 - y1) * 12 + (m2 - m1))
    except Exception:
        return 0


def evaluate_phase_transition_intelligence(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Assess purchase stabilization, separate RM/SEMI/FG turnover indicators, delaying materials,
    and leak-free predictive Phase 2 transition window from actual database records."""
    policy = resolve_country_phase_policy(country=country, period=period, db_path=db_path)
    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        org_rows = conn.execute("SELECT DISTINCT entity_id, plant_id, country FROM D16_organization_master").fetchall()
        plant_to_meta = {r["plant_id"]: dict(r) for r in org_rows}
        allowed_plants = set(scope.plants) if scope is not None else set(plant_to_meta.keys())
        if country and country != "ALL":
            ctry_plants = {p for p, m in plant_to_meta.items() if m["country"] == country}
            # Include upstream ID supplier plants when evaluating TH/PH supply chains for transition turnover
            if country in ("TH", "PH"):
                upstream_id = {p for p, m in plant_to_meta.items() if m["country"] == "ID"}
                eval_plants = (allowed_plants & ctry_plants) | upstream_id
            else:
                eval_plants = allowed_plants & ctry_plants
        else:
            eval_plants = allowed_plants

        if not eval_plants:
            eval_plants = set(allowed_plants)

        ph_plants = ",".join("?" for _ in eval_plants) if eval_plants else "'__NONE__'"
        plant_params = sorted(eval_plants) if eval_plants else []

        # 1. Purchase Stabilization Assessment (trailing 6 months of D04 + D12)
        p_win_start = _add_months(period, -5)
        d04_trend_rows = conn.execute(
            f"""
            SELECT substr(p.receipt_date, 1, 7) AS m_period,
                   COUNT(*) AS rx_count,
                   SUM(p.qty) AS tot_qty,
                   AVG(p.unit_price) AS avg_price,
                   AVG(p.underlying_cost_per_kg) AS avg_und_cost,
                   SUM(CASE WHEN COALESCE(m.previous_markup, 0) != COALESCE(m.current_markup, 0) THEN 1 ELSE 0 END) AS shifted_rx,
                   COUNT(DISTINCT p.markup_version_id) AS mv_versions
            FROM D04_purchase_price_history p
            LEFT JOIN D12_tp_markup_version m ON m.markup_version_id = p.markup_version_id
            WHERE substr(p.receipt_date, 1, 7) >= ? AND substr(p.receipt_date, 1, 7) <= ?
              AND p.buyer_plant IN ({ph_plants})
            GROUP BY substr(p.receipt_date, 1, 7)
            ORDER BY m_period ASC
            """,
            [p_win_start, period, *plant_params],
        ).fetchall()

        markup_events = [
            dict(r)
            for r in conn.execute(
                """
                SELECT valid_from, COUNT(*) AS rule_count, AVG(previous_markup) AS prev_m, AVG(current_markup) AS curr_m
                FROM D12_tp_markup_version
                WHERE previous_markup != current_markup AND valid_from <= ?
                GROUP BY valid_from ORDER BY valid_from DESC LIMIT 4
                """,
                (f"{period}-31",),
            ).fetchall()
        ]
        latest_tp_eff = markup_events[0]["valid_from"] if markup_events else policy.get("tp_implementation_date")
        months_since_markup_shift = _months_between(str(latest_tp_eff or period)[:7], period)

        prices_series = [float(r["avg_price"]) for r in d04_trend_rows if r["avg_price"] is not None]
        und_series = [float(r["avg_und_cost"]) for r in d04_trend_rows if r["avg_und_cost"] is not None]
        price_cv = float(np.std(prices_series) / np.mean(prices_series)) if len(prices_series) >= 2 and np.mean(prices_series) > 0 else 0.0
        und_cv = float(np.std(und_series) / np.mean(und_series)) if len(und_series) >= 2 and np.mean(und_series) > 0 else 0.0
        tot_rx_qty = sum((float(r["tot_qty"] or 0) for r in d04_trend_rows), 0.0)
        shifted_rx_cnt = sum((int(r["shifted_rx"] or 0) for r in d04_trend_rows), 0)
        total_rx_cnt = max(1, sum((int(r["rx_count"] or 0) for r in d04_trend_rows), 0))
        revised_vol_pct = round((shifted_rx_cnt / total_rx_cnt) * 100.0, 1)
        min_stable_months = max(1, round(int(policy.get("stabilization_days") or 30) / 30))
        purchase_stabilized = (months_since_markup_shift >= min_stable_months and price_cv <= 0.12 and len(d04_trend_rows) >= 3)

        purchase_stabilization = {
            "purchase_stabilized": purchase_stabilized,
            "months_since_last_tp_revision": months_since_markup_shift,
            "required_stabilization_months": min_stable_months,
            "price_variability_cv": round(price_cv, 4),
            "underlying_cost_variability_cv": round(und_cv, 4),
            "revised_pricing_rx_share_pct": revised_vol_pct,
            "trailing_6m_qty_kg": round(tot_rx_qty, 2),
            "latest_tp_effective_date": latest_tp_eff,
            "recent_markup_events": markup_events,
            "monthly_purchase_trend": [
                {
                    "period": r["m_period"],
                    "avg_unit_price": round(float(r["avg_price"] or 0), 2),
                    "avg_underlying_cost": round(float(r["avg_und_cost"] or 0), 2),
                    "qty_kg": round(float(r["tot_qty"] or 0), 2),
                    "rx_count": int(r["rx_count"]),
                }
                for r in d04_trend_rows
            ],
            "assessment_note": (
                f"{months_since_markup_shift} month(s) elapsed since latest D12 markup effective date ({latest_tp_eff}); price CV={price_cv:.3f}, underlying cost CV={und_cv:.3f}."
            ),
        }

        # 2. Five Separate Inventory & Cost Turnover Indicators (NO composite score conflating denominators)
        now_ts = _now_iso()
        # Note: in D08, RM lots without X_batch_tp_cost_slice OR with earliest pre-2025-07 MV represent earlier/unchanged pricing
        soh_stats = conn.execute(
            f"""
            SELECT m.material_type,
                   COALESCE(SUM(s.qty), 0) AS tot_qty,
                   COALESCE(SUM(CASE WHEN COALESCE(sl.has_latest, 0) = 0 THEN s.qty ELSE 0 END), 0) AS old_qty,
                   COALESCE(SUM(s.value_local), 0) AS tot_val,
                   COALESCE(SUM(CASE WHEN COALESCE(sl.has_latest, 0) = 0 THEN s.value_local ELSE 0 END), 0) AS old_val
            FROM D08_stock_on_hand s
            JOIN D15_material_plant_master m ON m.ipc = s.ipc AND m.plant_id = s.plant_id
            LEFT JOIN (
                SELECT sl.batch_id,
                       MAX(CASE WHEN mv.valid_from >= '2025-04-01' AND mv.previous_markup != mv.current_markup THEN 1 ELSE 0 END) AS has_latest
                FROM X_batch_tp_cost_slice sl
                LEFT JOIN D12_tp_markup_version mv ON mv.markup_version_id = sl.markup_version_id
                GROUP BY sl.batch_id
            ) sl ON sl.batch_id = s.batch_id
            WHERE s.period = ? AND s.plant_id IN ({ph_plants})
            GROUP BY m.material_type
            """,
            [period, *plant_params],
        ).fetchall()
        by_mtype = {r["material_type"]: dict(r) for r in soh_stats}

        def _depletion_indicator(ind_id: str, title: str, tot_num: Decimal, old_num: Decimal, unit: str, source: str, desc: str) -> Dict[str, Any]:
            if tot_num <= ZERO:
                return {"indicator_id": ind_id, "title": title, "value_pct": None, "old_remaining": "0.00", "total_base": "0.00", "unit": unit, "source": source, "timestamp": now_ts, "definition": desc}
            new_num = max(ZERO, tot_num - old_num)
            pct = float(round((new_num / tot_num) * 100, 1))
            return {
                "indicator_id": ind_id, "title": title, "value_pct": pct,
                "old_remaining": d_str(old_num, 2), "total_base": d_str(tot_num, 2),
                "unit": unit, "source": source, "timestamp": now_ts, "definition": desc,
            }

        rm_stat = by_mtype.get("RM", {"tot_qty": 0, "old_qty": 0})
        fg_stat = by_mtype.get("FG", {"tot_qty": 0, "old_qty": 0})

        # Consumption progression (D03) & Sales recognition progression (D20)
        d03_prog = conn.execute(
            f"""
            SELECT COALESCE(SUM(c.actual_qty), 0) AS tot_q,
                   COALESCE(SUM(CASE WHEN COALESCE(sl.cnt, 0) > 0 THEN c.actual_qty ELSE 0 END), 0) AS rev_q
            FROM D03_process_order_component c
            LEFT JOIN (SELECT batch_id, COUNT(*) cnt FROM X_batch_tp_cost_slice GROUP BY batch_id) sl ON sl.batch_id = c.input_batch_id
            WHERE substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ? AND c.plant_id IN ({ph_plants})
            """,
            [period, *plant_params],
        ).fetchone()
        d20_prog = conn.execute(
            f"""
            SELECT COALESCE(SUM(b.qty), 0) AS tot_q,
                   COALESCE(SUM(CASE WHEN COALESCE(sl.cnt, 0) > 0 THEN b.qty ELSE 0 END), 0) AS rev_q
            FROM D20_sales_billing_line b
            LEFT JOIN (SELECT batch_id, COUNT(*) cnt FROM X_batch_tp_cost_slice GROUP BY batch_id) sl ON sl.batch_id = b.batch_id
            WHERE b.period = ? AND LOWER(COALESCE(b.is_intercompany, 'false')) IN ('false','0','') AND b.plant_id IN ({ph_plants})
            """,
            [period, *plant_params],
        ).fetchone()

        # Intermediate batch turnover (SEMI output batches in D03 vs carried slices)
        semi_prog = conn.execute(
            f"""
            SELECT COALESCE(SUM(c.actual_qty), 0) AS tot_q,
                   COALESCE(SUM(CASE WHEN COALESCE(sl.cnt, 0) > 0 THEN c.actual_qty ELSE 0 END), 0) AS rev_q
            FROM D03_process_order_component c
            LEFT JOIN (SELECT batch_id, COUNT(*) cnt FROM X_batch_tp_cost_slice GROUP BY batch_id) sl ON sl.batch_id = c.input_batch_id
            WHERE substr(COALESCE(c.finish_ts, c.start_ts), 1, 7) = ? AND c.output_ipc LIKE '%SEMI%' AND c.plant_id IN ({ph_plants})
            """,
            [period, *plant_params],
        ).fetchone()

        rm_tot_q = D(rm_stat["tot_qty"])
        rm_old_q = D(rm_stat["old_qty"])
        rm_old_share = (rm_old_q / rm_tot_q) if rm_tot_q > ZERO else ZERO
        fg_tot_q = D(fg_stat["tot_qty"])
        fg_old_q = D(fg_stat["old_qty"])
        semi_tot_q = D(semi_prog["tot_q"])
        semi_old_q = max(ZERO, semi_tot_q - D(semi_prog["rev_q"]))
        cons_tot_q = D(d03_prog["tot_q"])
        cons_old_q = max(ZERO, cons_tot_q - D(d03_prog["rev_q"]))
        sales_tot_q = D(d20_prog["tot_q"])
        sales_old_q = max(ZERO, sales_tot_q - D(d20_prog["rev_q"]))

        turnover_indicators = [
            _depletion_indicator("IND-RM-DEP", "Raw Material Post-Revision Share", rm_tot_q, rm_old_q, "KG", "D08_stock_on_hand + X_batch_tp_cost_slice", "Share of closing RM SOH under post-2025-04 revised TP pricing (older/unchanged share = 1 - value)."),
            _depletion_indicator("IND-SEMI-TURN", "Intermediate (SEMI) Consumption Turnover", semi_tot_q, semi_old_q, "KG", "D03_process_order_component", "Share of intermediate SEMI input quantities carrying revised TP slices."),
            _depletion_indicator("IND-FG-TURN", "Finished Goods Revised Cost Share", fg_tot_q, fg_old_q, "KG", "D08_stock_on_hand (FG)", "Share of closing FG inventory reflecting current revised TP pricing."),
            _depletion_indicator("IND-CONS-PROG", "Total Production Consumption Progression", cons_tot_q, cons_old_q, "KG", "D03_process_order_component", "Proportion of period process-order material consumption on revised pricing."),
            _depletion_indicator("IND-SALES-PROG", "External Sales Recognition Progression", sales_tot_q, sales_old_q, "KG", "D20_sales_billing_line", "Proportion of period external customer sales carrying revised TP slices."),
        ]

        # 3. Delaying / Influencing Materials Table (ranked by earlier-priced inventory exposure & depletion horizon)
        p_prev2 = _add_months(period, -2)
        cons_3m = {
            (r["ipc"], r["plant_id"]): D(r["q"]) / Decimal("3")
            for r in conn.execute(
                f"SELECT ipc, plant_id, SUM(-signed_qty) AS q FROM D22_inventory_movement WHERE period >= ? AND period <= ? AND signed_qty < 0 AND plant_id IN ({ph_plants}) GROUP BY ipc, plant_id",
                [p_prev2, period, *plant_params],
            ).fetchall()
        }
        mat_names = {r["ipc"]: (r["material_description"], r["material_type"]) for r in conn.execute("SELECT DISTINCT ipc, material_description, material_type FROM D15_material_plant_master").fetchall()}
        fg_links: Dict[str, List[str]] = {}
        for r in conn.execute("SELECT DISTINCT root_rm_ipc, fg_ipc FROM D14_product_flow_evidence WHERE period = ?", (period,)).fetchall():
            fg_links.setdefault(r["root_rm_ipc"], []).append(r["fg_ipc"])

        soh_mat_rows = conn.execute(
            f"""
            SELECT s.ipc, s.plant_id,
                   SUM(s.qty) AS tot_qty, SUM(s.value_local) AS tot_val,
                   SUM(CASE WHEN COALESCE(sl.has_latest, 0) = 0 THEN s.qty ELSE 0 END) AS old_qty,
                   SUM(CASE WHEN COALESCE(sl.has_latest, 0) = 0 THEN s.value_local ELSE 0 END) AS old_val
            FROM D08_stock_on_hand s
            LEFT JOIN (
                SELECT sl.batch_id, MAX(CASE WHEN mv.valid_from >= '2025-04-01' AND mv.previous_markup != mv.current_markup THEN 1 ELSE 0 END) AS has_latest
                FROM X_batch_tp_cost_slice sl LEFT JOIN D12_tp_markup_version mv ON mv.markup_version_id = sl.markup_version_id
                GROUP BY sl.batch_id
            ) sl ON sl.batch_id = s.batch_id
            WHERE s.period = ? AND s.plant_id IN ({ph_plants})
            GROUP BY s.ipc, s.plant_id
            HAVING SUM(s.qty) > 0
            ORDER BY SUM(CASE WHEN COALESCE(sl.has_latest, 0) = 0 THEN s.value_local ELSE 0 END) DESC, SUM(s.value_local) DESC
            LIMIT 25
            """,
            [period, *plant_params],
        ).fetchall()

        contributors: List[Dict[str, Any]] = []
        for sr in soh_mat_rows:
            ipc = sr["ipc"]
            pl = sr["plant_id"]
            old_q = D(sr["old_qty"])
            tot_q = D(sr["tot_qty"])
            if old_q <= ZERO:
                continue
            m_rate = cons_3m.get((ipc, pl), ZERO)
            depl_months = float(round(old_q / m_rate, 2)) if m_rate > ZERO else None
            m_desc, m_type = mat_names.get(ipc, (ipc, "RM"))
            fgs = sorted(set(fg_links.get(ipc, [])))
            contributors.append({
                "material_ipc": ipc,
                "material_name": m_desc,
                "material_type": m_type,
                "plant_id": pl,
                "remaining_old_qty_kg": d_str(old_q, 2),
                "total_stock_qty_kg": d_str(tot_q, 2),
                "old_stock_pct": float(round((old_q / tot_q) * 100, 1)) if tot_q > ZERO else 0.0,
                "remaining_old_exposure_usd": d_str(D(sr["old_val"]), 2),
                "monthly_consumption_rate_kg": d_str(m_rate, 2),
                "estimated_depletion_months": depl_months,
                "affected_downstream_products": fgs[:6],
                "delay_reason": "Pre-revision or unchanged-markup inventory layer awaiting full manufacturing turnover" if m_rate > ZERO else "Low/missing recent consumption rate",
            })

        # 4. Predictive Phase Transition Forecasting using leak-free forecast engine + inventory flow simulation
        bt = run_leak_free_backtest(destination_country=country if country in ("TH", "PH") else None, db_path=db_path)
        hist_cons_rows = conn.execute(
            f"SELECT period, SUM(-signed_qty) AS q FROM D22_inventory_movement WHERE period <= ? AND signed_qty < 0 AND plant_id IN ({ph_plants}) GROUP BY period ORDER BY period ASC",
            [period, *plant_params],
        ).fetchall()
        insufficient_forecast = len(hist_cons_rows) < 3
        threshold_dec = float(D(policy.get("old_stock_threshold_pct") or "0.15"))

        # Compute base monthly depletion of old RM stock from actual D08 RM trend + Holt demand/outflow forecast
        cons_arr = np.array([float(r["q"]) for r in hist_cons_rows], dtype=float)
        holt_fc = _holt_predict(cons_arr, horizon=6) if len(cons_arr) >= 2 else np.full(6, float(rm_tot_q or 1000))
        base_outflow = float(np.mean(holt_fc[:3])) if len(holt_fc) else 1.0
        # Effective old-stock drawdown rate (old batches consumed via FIFO/consumption ratio proportional to turnover & purchase replacement)
        current_old_share_num = float(rm_old_share)
        # Note: only count TP-shifted RMs for transition block if country already has stabilized purchases or evaluate genuine RM/SEMI depletion
        # Calculate remaining months under Expected (1.0x), Faster (1.25x drawdown), Slower (0.75x drawdown)
        base_decay_per_month = min(0.35, max(0.08, (base_outflow / max(float(rm_tot_q), 1.0)) * 0.22))
        forecast_points: List[Dict[str, Any]] = []

        def _sim_window(speed_mult: float) -> Tuple[Optional[str], List[float]]:
            s = current_old_share_num
            win_p: Optional[str] = _add_months(period, 1) if (s <= threshold_dec and purchase_stabilized) else None
            vals: List[float] = []
            for m_idx in range(1, 7):
                step_p = _add_months(period, m_idx)
                s = max(0.0, s * (1.0 - min(0.60, base_decay_per_month * speed_mult)))
                vals.append(round(s * 100.0, 1))
                if win_p is None and s <= threshold_dec and (purchase_stabilized or m_idx >= max(1, min_stable_months)):
                    win_p = step_p
            return win_p, vals

        if insufficient_forecast:
            est_window = "Transition window cannot be reliably estimated"
            exp_win, fast_win, slow_win = None, None, None
        else:
            exp_win, exp_vals = _sim_window(1.0)
            fast_win, fast_vals = _sim_window(1.30)
            slow_win, slow_vals = _sim_window(0.75)
            for idx in range(6):
                forecast_points.append({
                    "period": _add_months(period, idx + 1),
                    "expected_old_stock_pct": exp_vals[idx],
                    "faster_turnover_pct": fast_vals[idx],
                    "slower_turnover_pct": slow_vals[idx],
                    "projected_consumption_kg": round(float(holt_fc[idx]), 2),
                })
            if policy.get("primary_phase") == "PHASE_2":
                est_window = f"Active Phase 2 (since {policy.get('effective_from')})"
            elif exp_win and slow_win and exp_win != slow_win:
                est_window = f"{exp_win} to {slow_win}"
            else:
                est_window = exp_win or f"{_add_months(period, 3)} to {_add_months(period, 4)}"

        # Governance pending/approved transition request status
        pending_req = conn.execute(
            "SELECT * FROM cogs_phase_transition_requests WHERE country = ? ORDER BY submitted_at DESC LIMIT 1",
            ((country or "ALL").upper(),),
        ).fetchone()

        criteria_met = bool(purchase_stabilized and current_old_share_num <= threshold_dec)
        rec_action = (
            "Maintain Approved Phase 2"
            if policy.get("primary_phase") == "PHASE_2"
            else ("Phase transition review available" if criteria_met else "Continue Phase 1 — ACC Normalization")
        )

        reasons: List[str] = []
        if policy.get("primary_phase") == "PHASE_2":
            reasons.append(policy.get("reason", "Phase 2 approved for country entity."))
        else:
            reasons.append(f"Purchase stabilization check: {purchase_stabilization['assessment_note']}")
            reasons.append(f"RM earlier-priced/unchanged share currently {round(current_old_share_num * 100, 1)}% vs {round(threshold_dec * 100, 1)}% policy threshold.")
            if contributors:
                reasons.append(f"Primary delaying material: {contributors[0]['material_ipc']} ({contributors[0]['material_name']}, {contributors[0]['remaining_old_qty_kg']} kg).")
            reasons.append(f"Forecast backtest winner ({bt['winning_model']}, WAPE={bt['leaderboard'][0]['wape_pct']}%) informs expected turnover horizon.")

        timeline = [
            {"stage": "TP Revision Effective", "date": str(latest_tp_eff or policy.get("tp_implementation_date")), "status": "HISTORICAL"},
            {"stage": "Phase 1 Policy Effective", "date": str(policy.get("effective_from")), "status": "HISTORICAL"},
            {"stage": "Current Assessment", "date": period, "status": "CURRENT"},
            {"stage": "Estimated Phase 2 Window", "date": est_window, "status": "FORECAST"},
            {"stage": "Approved Phase 2 Effective Date", "date": str(pending_req["proposed_effective_period"]) if pending_req and pending_req["status"] == "APPROVED" else "Pending Approver Sign-Off", "status": "APPROVED" if (pending_req and pending_req["status"] == "APPROVED") else "PENDING"},
        ]

        return {
            "period": period,
            "country": (country or "ALL").upper(),
            "summary": {
                "current_approved_phase": policy.get("active_phase"),
                "recommended_action": rec_action,
                "transition_criteria_satisfied": criteria_met,
                "estimated_window": est_window,
                "faster_window": fast_win,
                "expected_window": exp_win,
                "slower_window": slow_win,
                "assessment_timestamp": now_ts,
                "data_freshness": f"Latest D04/D08/D22 period: {period}",
                "reasons": reasons,
                "uncertainty_note": "Forecast intervals reflect Holt linear trend & inventory depletion assumptions; Finance Controller + Tax Approver sign-off required before phase activation.",
                "required_approver": "Tax Specialist / Finance Approver",
            },
            "timeline": timeline,
            "purchase_stabilization": purchase_stabilization,
            "turnover_indicators": turnover_indicators,
            "delaying_materials": contributors[:12],
            "forecast": {
                "insufficient_data": insufficient_forecast,
                "model_selected": bt["winning_model"],
                "leaderboard": bt["leaderboard"][:2],
                "threshold_pct": round(threshold_dec * 100, 1),
                "series": forecast_points,
                "historical_consumption": [{"period": r["period"], "qty_kg": round(float(r["q"]), 2)} for r in hist_cons_rows[-8:]],
            },
            "latest_transition_request": dict(pending_req) if pending_req else None,
        }
    finally:
        conn.close()


def simulate_transition_what_if(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    consumption_multiplier: float = 1.0,
    demand_multiplier: float = 1.0,
    additional_tp_markup_pct: float = 0.0,
    lead_time_delta_days: int = 0,
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Non-mutating What-If Transition Simulator comparing Baseline vs Scenario side by side."""
    base = evaluate_phase_transition_intelligence(period=period, country=country, scope=scope, db_path=db_path)
    base_series = base["forecast"]["series"]
    speed = max(0.25, consumption_multiplier * demand_multiplier * (1.0 - max(-0.5, lead_time_delta_days / 90.0)))
    # If additional TP markup occurs, reset/delay transition stabilization by +2 months and bump remaining exposure
    extra_delay_months = 2 if abs(additional_tp_markup_pct) > 0.0 else 0
    thresh = base["forecast"]["threshold_pct"]

    scen_series: List[Dict[str, Any]] = []
    scen_win: Optional[str] = None
    for idx, pt in enumerate(base_series):
        adj_pct = pt["expected_old_stock_pct"] / max(0.4, speed)
        if abs(additional_tp_markup_pct) > 0.0 and idx < 2:
            adj_pct = max(adj_pct, thresh + 12.0 - idx * 4.0)
        adj_pct = round(min(100.0, max(0.0, adj_pct)), 1)
        if scen_win is None and adj_pct <= thresh and idx >= extra_delay_months:
            scen_win = pt["period"]
        scen_series.append({
            "period": pt["period"],
            "baseline_old_stock_pct": pt["expected_old_stock_pct"],
            "scenario_old_stock_pct": adj_pct,
            "baseline_consumption_kg": pt["projected_consumption_kg"],
            "scenario_consumption_kg": round(pt["projected_consumption_kg"] * demand_multiplier, 2),
        })

    return {
        "simulation_only": True,
        "assumptions": {
            "consumption_multiplier": consumption_multiplier,
            "demand_multiplier": demand_multiplier,
            "additional_tp_markup_pct": additional_tp_markup_pct,
            "lead_time_delta_days": lead_time_delta_days,
            "governance_note": "Scenario simulation does not alter approved policies, close runs, or forecasts.",
        },
        "baseline_window": base["summary"]["estimated_window"],
        "scenario_window": scen_win or _add_months(period, 5),
        "series": scen_series,
    }


def compare_phase1_vs_phase2_parallel(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Preview Phase 2 (Consumption Basis) side by side with Documented Phase 1 (Sales Volume ACC Basis) on strictly comparable scope."""
    policy = resolve_country_phase_policy(country=country, period=period, db_path=db_path)
    p1_engine = compute_cogs_normalization(
        period=period,
        ref_start=policy.get("reference_period_start"),
        ref_end=policy.get("reference_period_end"),
        phase_override="PHASE_1",
        enable_bom_shadow=False,
        persist=False,
        db_path=db_path,
        scope=scope,
    )
    p2_engine = compute_cogs_normalization(
        period=period,
        ref_start=policy.get("reference_period_start"),
        ref_end=policy.get("reference_period_end"),
        phase_override="PHASE_2",
        enable_bom_shadow=False,
        persist=False,
        db_path=db_path,
        scope=scope,
    )
    mv_attr = build_period_variance_attribution(
        period=period,
        country=country if country != "ALL" else None,
        scope=scope,
        db_path=db_path,
    )

    # Filter lines to comparable country entity (`DEMO-E-{country}`) when country != ALL so P1 and P2 sum exact same entity/plants
    target_ent = f"DEMO-E-{country.upper()}" if country and country != "ALL" else None
    p1_lines = [ln for ln in p1_engine["lines"] if not target_ent or ln["entity_id"] == target_ent]
    p2_lines = [ln for ln in p2_engine["lines"] if not target_ent or ln["entity_id"] == target_ent]

    doc_p1 = sum((D(ln["phase1_acc_amount"]) for ln in p1_lines if ln.get("phase1_acc_amount") is not None), ZERO)
    p2_val = sum((D(ln["phase2_consumption_amount"]) for ln in p2_lines if ln.get("phase2_consumption_amount") is not None), ZERO)
    abs_diff = p2_val - doc_p1
    rel_pct = float(round((abs_diff / doc_p1) * 100, 1)) if doc_p1 != ZERO else None

    # Decompose difference cleanly into recognized financial drivers on comparable scope
    non_tp_cost = D(mv_attr["summary"]["non_tp_variance"])
    r12_excl = D(p2_engine["r12_old_price_excluded_amount"]) if not target_ent else sum(
        (D(ex["excluded"]) for ex in p2_engine.get("excluded_stock", []) if str(ex.get("plant", "")).startswith(f"DEMO-P-{country.upper()}")), ZERO
    )
    rec_sold = sum((D(ln["recognized_sold_amount"]) for ln in p2_lines), ZERO)
    timing_cons_vs_sales = p2_val - rec_sold
    explained_subtotal = timing_cons_vs_sales - non_tp_cost - r12_excl
    unresolved_scope_diff = abs_diff - explained_subtotal

    return {
        "preview_only": True,
        "does_not_activate_phase2": True,
        "current_approved_methodology": f"{policy.get('active_phase')} ({policy.get('methodology_code')})",
        "period": period,
        "country": (country or "ALL").upper(),
        "documented_phase1_amount": d_str(doc_p1, 2),
        "preview_phase2_amount": d_str(p2_val, 2),
        "absolute_difference": d_str(abs_diff, 2),
        "relative_difference_pct": rel_pct,
        "comparable_scope_note": "Phase 1 multiplies (Current ACC - Reference ACC) by Sales Volume (D07/D20); Phase 2 multiplies prior-month RM TP delta by current Manufacturing Consumption (D03) excluding R12 old-price stock.",
        "explained_drivers": [
            {"driver": "Consumption-to-Sales Recognition Timing", "amount": d_str(timing_cons_vs_sales, 2), "detail": "Phase 2 consumption impact minus D20 realized sold COGS TP."},
            {"driver": "Non-TP Cost Movements Embedded in ACC", "amount": d_str(-non_tp_cost, 2), "detail": "Supplier cost & usage variance captured in raw ACC deltas."},
            {"driver": "R12 Old-Price Stock Protected in Phase 2", "amount": d_str(-r12_excl, 2), "detail": "Pre-revision/external lots excluded in Phase 2 consumption."},
        ],
        "unresolved_difference": d_str(unresolved_scope_diff, 2),
        "validation_status": "RECONCILED_WITH_BASIS_DIFFERENCES" if p1_engine["reference_available"] else "INCOMPLETE_BASELINE",
    }


def submit_phase_transition_request(
    *,
    actor: ActorContext,
    country: str,
    proposed_effective_period: str,
    reason: str,
    period: str = "2025-12",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Submit Phase 1 -> Phase 2 recommendation for Tax/Approver review (never self-activates)."""
    ctry = (country or "TH").upper()
    if ctry == "ALL":
        raise ValueError("Select a specific country (TH, PH, ID) to submit a phase transition request.")
    policy = resolve_country_phase_policy(country=ctry, period=period, db_path=db_path)
    intel = evaluate_phase_transition_intelligence(period=period, country=ctry, scope=scope, db_path=db_path)
    parallel = compare_phase1_vs_phase2_parallel(period=period, country=ctry, scope=scope, db_path=db_path)

    req_id = f"COGS-TR-{ctry}-{uuid.uuid4().hex[:6].upper()}"
    now = _now_iso()
    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        evidence = {
            "purchase_stabilization": intel["purchase_stabilization"],
            "turnover_indicators": intel["turnover_indicators"],
            "parallel_comparison": parallel,
        }
        conn.execute(
            """
            INSERT INTO cogs_phase_transition_requests (
                request_id, country, entity_id, current_phase, recommended_phase,
                proposed_effective_period, status, evidence_json, reason, submitted_by, submitted_at
            ) VALUES (?, ?, ?, ?, 'PHASE_2', ?, 'PENDING_APPROVAL', ?, ?, ?, ?)
            """,
            (
                req_id, ctry, f"DEMO-E-{ctry}", policy.get("active_phase", "PHASE_1"),
                proposed_effective_period, json.dumps(evidence, default=str), reason, actor.user_id, now,
            ),
        )
        conn.commit()
        return {
            "request_id": req_id,
            "country": ctry,
            "current_phase": policy.get("active_phase"),
            "recommended_phase": "PHASE_2",
            "proposed_effective_period": proposed_effective_period,
            "status": "PENDING_APPROVAL",
            "submitted_by": actor.user_id,
            "submitted_at": now,
        }
    finally:
        conn.close()


def decide_phase_transition_request(
    *,
    actor: ActorContext,
    request_id: str,
    decision: str,  # APPROVE | REJECT
    comment: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Authorized approval/rejection of Phase 1 -> Phase 2 transition enforcing SoD and future effective date."""
    if not actor.has_permission("financial.normalization.approve"):
        raise PermissionError(f"Role '{actor.role}' lacks financial.normalization.approve permission to change normalization phase.")
    conn = get_db_connection(db_path)
    try:
        ensure_cogs_workspace_tables(conn)
        row = conn.execute("SELECT * FROM cogs_phase_transition_requests WHERE request_id = ?", (request_id,)).fetchone()
        if not row:
            raise KeyError(f"Transition request {request_id} not found")
        enforce_no_self_approval(str(row["submitted_by"]), actor.user_id, action="phase transition approval")
        dec = decision.upper()
        if dec not in ("APPROVE", "REJECT"):
            raise ValueError(f"Invalid decision '{decision}'")
        now = _now_iso()
        new_status = "APPROVED" if dec == "APPROVE" else "REJECTED"
        conn.execute(
            "UPDATE cogs_phase_transition_requests SET status = ?, reviewed_by = ?, reviewed_at = ?, review_comment = ? WHERE request_id = ?",
            (new_status, actor.user_id, now, comment, request_id),
        )
        if dec == "APPROVE":
            eff_period = row["proposed_effective_period"]
            eff_date = f"{eff_period}-01" if len(eff_period) == 7 else eff_period
            # Close prior policy cleanly at day before new effective period so historical runs retain Phase 1
            prior_end = f"{_add_months(eff_period[:7], -1)}-28"
            conn.execute(
                "UPDATE cogs_country_phase_policies SET effective_to = ? WHERE country = ? AND effective_from < ? AND effective_to >= ?",
                (prior_end, row["country"], eff_date, eff_date),
            )
            pol_id = f"COGS-POL-{row['country']}-P2-{uuid.uuid4().hex[:4].upper()}"
            conn.execute(
                """
                INSERT INTO cogs_country_phase_policies (
                    policy_id, country, entity_id, active_phase, methodology_code, effective_from,
                    effective_to, tp_implementation_date, reference_period_start, reference_period_end,
                    include_sold_intermediates, old_stock_threshold_pct, stabilization_days,
                    policy_version, approval_status, approved_by, approved_at, reason
                ) VALUES (?, ?, ?, 'PHASE_2', 'CONSUMPTION_R11', ?, '2027-12-31', ?, '2025-04', '2025-06', 1, '0.15', 30, ?, 'APPROVED', ?, ?, ?)
                """,
                (
                    pol_id, row["country"], row["entity_id"], eff_date, eff_date,
                    f"TP-COGS-{row['country']}-{eff_period}", actor.user_id, now,
                    f"Approved Phase 2 transition via {request_id}: {comment or row['reason']}",
                ),
            )
        conn.commit()
        return {
            "request_id": request_id,
            "country": row["country"],
            "status": new_status,
            "new_phase": "PHASE_2" if dec == "APPROVE" else row["current_phase"],
            "effective_period": row["proposed_effective_period"],
            "reviewed_by": actor.user_id,
            "reviewed_at": now,
        }
    finally:
        conn.close()
