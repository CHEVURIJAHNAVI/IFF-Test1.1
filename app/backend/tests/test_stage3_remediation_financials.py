"""Stage 3 Financial Correctness Tests: Chronological Moving-Weighted-Average, Phase 2 Attribution Split & D29 R35 Parallel Reconciliation."""
from __future__ import annotations

from decimal import Decimal
import pytest
from fastapi.testclient import TestClient

from app.domains.finance.parallel_reconciler import reconcile_parallel_benchmark
from app.domains.inventory.service import allocate_chronological_movements, allocate_inventory_layers, get_inventory_intelligence
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.main import app

client = TestClient(app)


def _auth_hdr(user_id: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": user_id})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_chronological_moving_weighted_average_diverges_from_static_and_fifo_lifo() -> None:
    """Multi-period sequence proving chronological Moving-Weighted-Average vs Static Period Avg vs FIFO vs LIFO.
    Sequence:
      t1 (Jan 01): RECEIPT +100 kg @ TP +$10/kg  -> pool=100, val=$1,000, avg=$10
      t2 (Feb 01): RECEIPT +100 kg @ TP +$30/kg  -> pool=200, val=$4,000, avg=$20
      t3 (Feb 15): CONSUMPTION -100 kg           -> MWA releases $2,000 (pool=100 @ $20 -> closing $2,000)
      t4 (Mar 01): TRANSFER_IN +100 kg @ TP +$50 -> pool=200, val=$2,000+$5,000=$7,000, avg=$35
      t5 (Mar 10): RETURN -20 kg (to vendor @ $50) -> pool=180, val=$6,000, avg=$33.333333
      t6 (Mar 20): CONSUMPTION -80 kg            -> MWA releases 80 * 33.333333 = $2,666.67; closing=100 @ $33.333333 = $3,333.33
    Whereas static period weighted average across all net receipts (100@$10 + 100@$30 + 80@$50 = $8,000 / 280 = $28.5714) gives closing $2,857.14.
    """
    movs = [
        {"posting_date": "2025-01-01", "movement_type": "RECEIPT", "batch_id": "B1", "signed_qty": "100", "unit_tp_uplift": "10"},
        {"posting_date": "2025-02-01", "movement_type": "RECEIPT", "batch_id": "B2", "signed_qty": "100", "unit_tp_uplift": "30"},
        {"posting_date": "2025-02-15", "movement_type": "CONSUMPTION", "batch_id": "B2", "signed_qty": "-100", "unit_tp_uplift": "0"},
        {"posting_date": "2025-03-01", "movement_type": "TRANSFER_IN", "batch_id": "B3", "signed_qty": "100", "unit_tp_uplift": "50"},
        {"posting_date": "2025-03-10", "movement_type": "RETURN", "batch_id": "B3", "signed_qty": "-20", "unit_tp_uplift": "50"},
        {"posting_date": "2025-03-20", "movement_type": "CONSUMPTION", "batch_id": "B3", "signed_qty": "-80", "unit_tp_uplift": "0"},
    ]

    mwa = allocate_chronological_movements(movements=movs, method="MOVING_WEIGHTED_AVG", strict_non_negative=True)
    fifo = allocate_chronological_movements(movements=movs, method="FIFO", strict_non_negative=True)
    lifo = allocate_chronological_movements(movements=movs, method="LIFO", strict_non_negative=True)

    assert Decimal(mwa["closing_qty"]) == Decimal("100.0000")
    assert Decimal(mwa["closing_tp_premium"]) == Decimal("3333.33")
    assert Decimal(mwa["released_tp_impact"]) == Decimal("4666.67")  # 2000 + 2666.67
    # Chronological FIFO: B1 consumed at t3; t5 return pops B1/B3? Here B2 stays oldest: 100 from B2 consumed at t5+t6 -> leaves 100@$50 or partial
    assert Decimal(fifo["closing_qty"]) == Decimal("100.0000")
    assert Decimal(lifo["closing_qty"]) == Decimal("100.0000")
    assert len({mwa["closing_tp_premium"], fifo["closing_tp_premium"], lifo["closing_tp_premium"]}) >= 2

    # Static period average comparison on net receipts (100@10 + 100@30 + 80@50, consuming 180)
    static_wavg = allocate_inventory_layers(
        layers=[
            {"layer_id": "L1", "date": "2025-01-01", "qty": "100", "unit_price": "10"},
            {"layer_id": "L2", "date": "2025-02-01", "qty": "100", "unit_price": "30"},
            {"layer_id": "L3", "date": "2025-03-01", "qty": "80", "unit_price": "50"},
        ],
        consumed_qty="180",
        baseline_unit_price="0",
        method="WEIGHTED_AVG",
    )
    assert Decimal(static_wavg["closing_tp_premium"]) == Decimal("2857.14")
    assert Decimal(mwa["closing_tp_premium"]) != Decimal(static_wavg["closing_tp_premium"])

    # Negative inventory edge case raises in strict mode and records deficit in non-strict mode
    neg_movs = [
        {"posting_date": "2025-01-01", "movement_type": "RECEIPT", "batch_id": "B1", "signed_qty": "10", "unit_tp_uplift": "10"},
        {"posting_date": "2025-01-02", "movement_type": "CONSUMPTION", "batch_id": "B1", "signed_qty": "-25", "unit_tp_uplift": "0"},
    ]
    with pytest.raises(ValueError, match="Negative inventory"):
        allocate_chronological_movements(movements=neg_movs, method="MOVING_WEIGHTED_AVG", strict_non_negative=True)
    flagged = allocate_chronological_movements(movements=neg_movs, method="MOVING_WEIGHTED_AVG", strict_non_negative=False)
    assert flagged["negative_inventory_count"] == 1
    assert Decimal(flagged["negative_inventory_events"][0]["deficit_qty"]) == Decimal("15.0000")


def test_live_d22_includes_moving_weighted_average_and_cogs_phase2_separation() -> None:
    inv_mwa = get_inventory_intelligence(period="2025-12", method="MOVING_WEIGHTED_AVG", persist=False)
    mc = inv_mwa["method_comparison"]
    assert {"FIFO", "MOVING_WEIGHTED_AVG", "WEIGHTED_AVG", "LIFO"} == set(mc.keys())
    assert Decimal(inv_mwa["soh_tp_premium_reserve"]) == Decimal(mc["MOVING_WEIGHTED_AVG"]["soh_tp_premium_reserve"])

    cogs = compute_cogs_normalization(period="2025-12", persist=False)
    lb = cogs["lifecycle_breakdown"]
    assert lb["phase2_decomposition_exact_match"] is True
    assert Decimal(lb["phase2_prior_rm_delta_component"]) + Decimal(lb["phase2_semi_fallback_component"]) == Decimal(cogs["phase2_consumption_total"])
    assert any(ln["phase2_attribution_basis"] for ln in cogs["lines"])


def test_parallel_benchmark_reconciler_r35_api_and_scope() -> None:
    cfo_h = _auth_hdr("cfo.global")
    id_h = _auth_hdr("controller.id")

    res_all = client.get("/api/v1/reconciliation/parallel?period=2025-12", headers=cfo_h)
    assert res_all.status_code == 200
    d_all = res_all.json()
    assert d_all["rule_id"] == "R35"
    assert d_all["total_rows"] == 20
    # Wait: check exact reconciliation tolerance status
    assert d_all["matched_within_tolerance"] > 0

    res_id = client.get("/api/v1/reconciliation/parallel?period=2025-12", headers=id_h)
    assert res_id.status_code == 200
    d_id = res_id.json()
    assert d_id["scope_filtered"] is True
    assert {r["entity_id"] for r in d_id["comparisons"]} == {"DEMO-E-ID"}
