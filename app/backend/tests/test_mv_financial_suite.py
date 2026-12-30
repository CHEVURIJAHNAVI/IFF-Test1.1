"""20-case deterministic financial validation suite for Manufacturing Variance & TP Attribution Engine."""
from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest

from app.db.state2_db import build_state2_database
from app.domains.finance.parallel_reconciler import (
    evaluate_consecutive_parallel_closes,
    reconcile_parallel_benchmark,
)
from app.domains.finance.variance_attribution_engine import (
    build_period_variance_attribution,
    compute_allowed_standard_qty,
    compute_variance_trend,
    decompose_variance_line,
)


@pytest.fixture(scope="module")
def ledger(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("mv_fin") / "synthetic.db"
    build_state2_database(db_path=path)
    return path


def test_01_pure_tp_markup_increase():
    res = decompose_variance_line(
        planned_qty=100, actual_qty=100, std_unit_cost=120, actual_unit_cost=150,
        c0=100, c1=100, m0=0.20, m1=0.50, p0=120, p1=150,
    )
    assert res["tp_markup_variance"] == "3000.00"
    assert res["underlying_cost_variance"] == "0.00"
    assert res["consumption_variance"] == "0.00"
    assert res["unexplained_variance"] == "0.00"
    assert res["total_variance"] == "3000.00"
    assert res["reconciled"] is True


def test_02_pure_underlying_cost_increase():
    res = decompose_variance_line(
        planned_qty=100, actual_qty=100, std_unit_cost=120, actual_unit_cost=144,
        c0=100, c1=120, m0=0.20, m1=0.20, p0=120, p1=144,
    )
    assert res["tp_markup_variance"] == "0.00"
    assert res["underlying_cost_variance"] == "2400.00"
    assert res["consumption_variance"] == "0.00"
    assert res["total_variance"] == "2400.00"
    assert res["reconciled"] is True


def test_03_mandatory_61500_combined_tp_cost_consumption_cost_first():
    """Mandatory prompt Section 20 & 41 numerical test fixture ($61,500 exact reconciliation)."""
    res = decompose_variance_line(
        planned_qty=1000, actual_qty=1100,
        std_unit_cost=120, actual_unit_cost=165,
        c0=100, c1=110, m0=0.20, m1=0.50, p0=120, p1=165,
        decomposition_mode="cost_first", variance_basis="actual_qty",
    )
    assert res["underlying_cost_variance"] == "13200.00"
    assert res["tp_markup_variance"] == "36300.00"
    assert res["consumption_variance"] == "12000.00"
    assert res["non_tp_variance"] == "25200.00"
    assert res["unexplained_variance"] == "0.00"
    assert res["total_variance"] == "61500.00"
    assert res["reconciled"] is True


def test_04_yield_adjusted_standard_allowed_consumption():
    # Planned output 100kg used 50kg; actual output 120kg => std allowed = 60kg; actual used = 65kg
    allowed = compute_allowed_standard_qty(planned_qty=50, planned_output_qty=100, actual_output_qty=120)
    assert allowed == Decimal("60")
    res = decompose_variance_line(
        planned_qty=50, actual_qty=65, planned_output_qty=100, actual_output_qty=120,
        std_unit_cost=100, actual_unit_cost=100,
    )
    assert res["std_qty_allowed"] == "60.0000"
    assert res["consumption_variance"] == "500.00"
    assert res["price_variance"] == "0.00"


def test_05_favorable_negative_variances():
    res = decompose_variance_line(
        planned_qty=100, actual_qty=90, std_unit_cost=120, actual_unit_cost=110,
        c0=100, c1=100, m0=0.20, m1=0.10, p0=120, p1=110,
    )
    assert res["tp_markup_variance"] == "-900.00"
    assert res["consumption_variance"] == "-1200.00"
    assert res["total_variance"] == "-2100.00"
    assert res["reconciled"] is True


def test_06_std_cost_vs_historical_p0_mismatch_isolated():
    res = decompose_variance_line(
        planned_qty=100, actual_qty=100, std_unit_cost=120, actual_unit_cost=165,
        c0=95.833333, c1=110, m0=0.20, m1=0.50, p0=115, p1=165,
    )
    # p0=115 vs std=120 gives -$500 in other/std_gap rather than distorting TP markup
    assert res["other_variance"] == "-500.00"
    assert Decimal(res["tp_markup_variance"]) + Decimal(res["non_tp_variance"]) + Decimal(res["unexplained_variance"]) == Decimal("4500.00")


def test_07_and_08_multi_level_bom_and_branching_no_double_counting(ledger):
    mv = build_period_variance_attribution(period="2025-12", db_path=ledger)
    # Sum of all affected FGs + unallocated SEMI stock == exact period total variance
    fg_sum = sum(Decimal(p["total_variance"]) for p in mv["affected_products"])
    unalloc = Decimal(mv["reconciliation"]["unallocated_semi_stock"])
    assert fg_sum + unalloc == Decimal(mv["summary"]["total_variance"])
    assert mv["reconciliation"]["product_tieout_verified"] is True
    # Check shared branching intermediate DEMO-SEMI-030 feeds both FG-019 and FG-020 without double counting
    fg19 = next(p for p in mv["affected_products"] if p["product_ipc"] == "DEMO-FG-019")
    fg20 = next(p for p in mv["affected_products"] if p["product_ipc"] == "DEMO-FG-020")
    assert Decimal(fg19["allocated_upstream_semi_variance"]) > ZERO if "ZERO" in globals() else Decimal(fg19["allocated_upstream_semi_variance"]) > Decimal("0")
    assert "DEMO-ORD-0001798" in fg19["upstream_orders"] and "DEMO-ORD-0001798" in fg20["upstream_orders"]


def test_09_multiple_batches_same_material(ledger):
    mv = build_period_variance_attribution(period="2025-12", material_ipc="DEMO-RM-055", db_path=ledger)
    batches = {ln["input_batch_id"] for ln in mv["lines"]}
    assert len(batches) >= 2
    assert mv["reconciliation"]["total_identity_verified"] is True


def test_10_and_11_soh_git_and_period_boundary(ledger):
    mv = build_period_variance_attribution(period="2025-12", db_path=ledger)
    # Production variance matches D01/GL 4010000 and does NOT double-count ending SOH/GIT reserves
    assert mv["summary"]["total_variance"] == "255872.42"
    assert mv["reconciliation"]["d01_recorded_total"] == "255872.39"
    assert mv["reconciliation"]["gl_reconciled"] is True


def test_12_fx_rate_isolation():
    res = decompose_variance_line(
        planned_qty=100, actual_qty=100, std_unit_cost=100, actual_unit_cost=120,
        c0=100, c1=100, m0=0.0, m1=0.0, p0=100, p1=100,
        fx0=1.0, fx1=1.2, local_unit_price_1=100,
    )
    assert res["fx_variance"] == "2000.00"
    assert res["tp_markup_variance"] == "0.00"
    assert res["total_variance"] == "2000.00"


def test_13_work_centre_and_other_variance():
    res = decompose_variance_line(
        planned_qty=10, actual_qty=10, std_unit_cost=50, actual_unit_cost=50,
        work_centre_variance=350, other_variance=150,
    )
    assert res["work_centre_variance"] == "350.00"
    assert res["other_variance"] == "150.00"
    assert res["non_tp_variance"] == "500.00"
    assert res["total_variance"] == "500.00"


def test_14_missing_pricing_evidence_is_strictly_unexplained():
    res = decompose_variance_line(
        planned_qty=100, actual_qty=100, std_unit_cost=100, actual_unit_cost=140,
        has_pricing_evidence=False,
    )
    assert res["tp_markup_variance"] == "0.00"
    assert res["underlying_cost_variance"] == "0.00"
    assert res["unexplained_variance"] == "4000.00"
    assert res["evidence_status"] == "MISSING_PRICING_EVIDENCE"


def test_15_unapproved_or_partial_cost_slice_flagged():
    res = decompose_variance_line(
        planned_qty=100, actual_qty=100, std_unit_cost=100, actual_unit_cost=140,
        batch_tp_uplift_per_kg=15, has_pricing_evidence=False,
    )
    assert res["tp_markup_variance"] == "1500.00"
    assert res["unexplained_variance"] == "2500.00"
    assert res["evidence_status"] == "PARTIAL_UPSTREAM_COST_UNVERIFIED"


def test_16_gl_discrepancy_flows_into_unexplained(ledger, tmp_path):
    bad_db = tmp_path / "gl_mismatch.db"
    with sqlite3.connect(ledger) as src, sqlite3.connect(bad_db) as dst:
        src.backup(dst)
        dst.execute(
            "UPDATE D02_gl_variance SET net_amount = net_amount + 2500.00 WHERE rowid = (SELECT MIN(rowid) FROM D02_gl_variance WHERE period='2025-12' AND account_code='4010000')"
        )
    mv = build_period_variance_attribution(period="2025-12", db_path=bad_db)
    assert mv["reconciliation"]["gl_reconciled"] is False
    assert Decimal(mv["summary"]["unexplained_variance"]) == Decimal("-2499.97")


def test_17_and_18_zero_variance_and_rounding_conservation():
    z = decompose_variance_line(planned_qty=50, actual_qty=50, std_unit_cost=100, actual_unit_cost=100)
    assert z["total_variance"] == "0.00" and z["reconciled"] is True
    r = decompose_variance_line(
        planned_qty="33.333", actual_qty="33.337", std_unit_cost="10.001", actual_unit_cost="12.345",
        c0="8.334", c1="8.230", m0="0.20", m1="0.50", p0="10.001", p1="12.345",
    )
    assert r["reconciled"] is True
    assert Decimal(r["tp_markup_variance"]) + Decimal(r["non_tp_variance"]) + Decimal(r["unexplained_variance"]) == Decimal(r["total_variance"])


def test_19_convention_comparison_and_simulation_governance(ledger):
    cf = decompose_variance_line(
        planned_qty=1000, actual_qty=1100, std_unit_cost=120, actual_unit_cost=165,
        c0=100, c1=110, m0=0.20, m1=0.50, decomposition_mode="cost_first",
    )
    mf = decompose_variance_line(
        planned_qty=1000, actual_qty=1100, std_unit_cost=120, actual_unit_cost=165,
        c0=100, c1=110, m0=0.20, m1=0.50, decomposition_mode="markup_first",
    )
    sym = decompose_variance_line(
        planned_qty=1000, actual_qty=1100, std_unit_cost=120, actual_unit_cost=165,
        c0=100, c1=110, m0=0.20, m1=0.50, decomposition_mode="symmetric",
    )
    assert cf["tp_markup_variance"] == "36300.00"
    assert mf["tp_markup_variance"] == "33000.00"
    assert sym["tp_markup_variance"] == "34650.00"
    assert cf["total_variance"] == mf["total_variance"] == sym["total_variance"] == "61500.00"
    # Live DB governance check: markup_first must be flagged as non-official simulation
    mv_sim = build_period_variance_attribution(period="2025-12", decomposition_mode="markup_first", db_path=ledger)
    assert mv_sim["governance"]["official_decomposition_mode"] == "cost_first"
    assert mv_sim["governance"]["is_simulation_mode"] is True


def test_20_parallel_reconciler_d29_20_of_20_and_trend(ledger):
    rec = reconcile_parallel_benchmark(period="2025-12", db_path=ledger)
    assert rec["matched_within_tolerance"] == 20
    assert rec["out_of_tolerance_count"] == 0
    assert rec["all_reconciled"] is True
    streak = evaluate_consecutive_parallel_closes(anchor_period="2025-12", db_path=ledger)
    assert streak["current_consecutive_streak"] >= 6
    assert streak["cutover_eligible"] is True
    trend = compute_variance_trend(anchor_period="2025-12", months=6, db_path=ledger)
    assert len(trend["series"]) == 6
    assert any(e["effective_month"] == "2025-07" for e in trend["tp_events"])
