"""Stage 2 Verification Tests: TP Precedence L1>L2>L3, Dynamic FIFO/WAVG/LIFO Inventory, R13/R14 COGS, and D25 Fixed-Margin Bearing Attribution."""
from __future__ import annotations

from decimal import Decimal
from fastapi.testclient import TestClient

from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.master.service import resolve_tp_rule_precedence
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.main import app

client = TestClient(app)


def _login_hdr(uid: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": uid})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_stage2_master_precedence_l1_l2_l3_and_conflicts() -> None:
    # Level 1 exact IPC match in D12 (clean effective window 2026-06-15 without overlapping test canonical rules)
    l1 = resolve_tp_rule_precedence(
        material_id="DEMO-RM-001",
        material_group="05",
        supplying_entity="DEMO-E-NL",
        receiving_entity="DEMO-E-ID",
        as_of_date="2026-06-15",
        sales_org="0373",
    )
    assert l1["status"] == "RESOLVED"
    assert l1["precedence_level"] == 1
    assert Decimal(str(l1["selected_rule"]["markup_pct"])) == Decimal("0.7")

    # Level 2 Pricing Group consensus fallback on US->ID pricing_group='06' when IPC is new/unlisted
    l2_ok = resolve_tp_rule_precedence(
        material_id="DEMO-RM-NEW-999",
        material_group="06",
        supplying_entity="DEMO-E-US",
        receiving_entity="DEMO-E-ID",
        as_of_date="2025-12-15",
        sales_org="013",
    )
    assert l2_ok["status"] == "RESOLVED"
    assert l2_ok["precedence_level"] == 2
    assert Decimal(str(l2_ok["selected_rule"]["markup_pct"])) == Decimal("0.2")
    assert l2_ok["selected_rule"]["resolved_via"] == "D12_PRICING_GROUP_CONSENSUS"

    # Level 2 conflicting markups in same pricing_group ('05' on NL->ID has 0.2, 0.25, 0.7) -> AMBIGUOUS_REVIEW
    l2_conflict = resolve_tp_rule_precedence(
        material_id="DEMO-RM-NEW-999",
        material_group="05",
        supplying_entity="DEMO-E-NL",
        receiving_entity="DEMO-E-ID",
        as_of_date="2025-12-15",
        sales_org="0373",
    )
    assert l2_conflict["status"] == "AMBIGUOUS_REVIEW"
    assert l2_conflict["ambiguous"] is True
    assert l2_conflict["matched_count"] >= 2

    # Unmatched route -> NO_MATCH with explicit missing_policy_flag (never silent 0.0%)
    no_match = resolve_tp_rule_precedence(
        material_id="DEMO-RM-NONE",
        material_group="99",
        supplying_entity="DEMO-E-TH",
        receiving_entity="DEMO-E-US",
        as_of_date="2025-12-15",
    )
    assert no_match["status"] == "NO_MATCH"
    assert no_match["missing_policy_flag"] is True


def test_stage2_inventory_dynamic_fifo_vs_wavg_vs_lifo() -> None:
    fifo = get_inventory_intelligence(period="2025-12", method="FIFO", persist=False)
    wavg = get_inventory_intelligence(period="2025-12", method="WEIGHTED_AVG", persist=False)
    lifo = get_inventory_intelligence(period="2025-12", method="LIFO", persist=False)

    assert Decimal(fifo["soh_tp_premium_reserve"]) == Decimal("53590.25")
    assert Decimal(wavg["soh_tp_premium_reserve"]) == Decimal("16293.93")
    assert Decimal(lifo["soh_tp_premium_reserve"]) == Decimal("0.00")

    # Distinct reserves across methods & LIFO labeled analytical only
    assert Decimal(fifo["soh_tp_premium_reserve"]) > Decimal(wavg["soh_tp_premium_reserve"]) > Decimal(lifo["soh_tp_premium_reserve"])
    assert fifo["statutory_status"] == "IFRS_STATUTORY_ELIGIBLE"
    assert lifo["statutory_status"] == "ANALYTICAL_SENSITIVITY_ONLY"
    assert "LIFO" in (lifo["method_warning"] or "")
    assert "RECEIPT" in fifo["movement_type_summary"]
    assert "CONSUMPTION" in fifo["movement_type_summary"]

    # Layer sums under WAVG reconcile cleanly back to pool total
    wavg_layer_sum = sum(Decimal(r["tp_premium_amount"]) for r in wavg["soh_layers"])
    assert abs(wavg_layer_sum - Decimal(wavg["soh_tp_premium_reserve"])) <= Decimal("0.10")


def test_stage2_cogs_r13_live_metrics_and_r14_dollar_bom_shadow() -> None:
    cogs = compute_cogs_normalization(period="2025-12", persist=False, enable_bom_shadow=True)
    evals = cogs["phase_transition_eval"]
    assert len(evals) > 0
    # Live purchase stabilization & turnover metrics populated from D04/D08/D22
    assert any(e.get("live_old_stock_share") is not None and e.get("live_turnover_days") is not None for e in evals)

    shadows = cogs["bom_shadow_samples"]
    assert len(shadows) > 0
    for s in shadows:
        assert Decimal(s["baseline_bom_cost_100kg"]) > Decimal("0")
        assert Decimal(s["rolled_tp_uplift_100kg"]) >= Decimal("0")
        assert Decimal(s["shadow_tp_cost_100kg"]) == Decimal(s["baseline_bom_cost_100kg"]) + Decimal(s["rolled_tp_uplift_100kg"])
        assert s["r14_override_status"] == "SHADOW_VALIDATION_ACTIVE"


def test_stage2_country_bridge_d25_fixed_margin_bearing_attribution() -> None:
    official = compute_country_profitability_bridge(period="2025-12", allocation_mode="OFFICIAL", persist=False)
    hist_fm = compute_country_profitability_bridge(period="2025-12", allocation_mode="HISTORICAL_FIXED_MARGIN", persist=False)
    prop_sc = compute_country_profitability_bridge(period="2025-12", allocation_mode="PROPOSED_FIXED_MARGIN_SCENARIO", persist=False)

    # All modes preserve strict global Net-to-Zero invariance
    for res in (official, hist_fm, prop_sc):
        assert res["group_totals"]["net_to_zero_verified"] is True
        assert res["group_totals"]["net_tp_adjustment"] == "0.00"
        assert len(res["bearing_attributions"]) == 1

    id_off = next(r for r in official["country_rows"] if r["entity_id"] == "DEMO-E-ID")
    id_hist = next(r for r in hist_fm["country_rows"] if r["entity_id"] == "DEMO-E-ID")
    id_prop = next(r for r in prop_sc["country_rows"] if r["entity_id"] == "DEMO-E-ID")
    nl_prop = next(r for r in prop_sc["country_rows"] if r["entity_id"] == "DEMO-E-NL")

    # Under OFFICIAL, D25 DRAFT rule is excluded; ID adjustment stays +$29,530.25
    assert id_off["tp_adjustment"] == "29530.25"
    # Under HISTORICAL_FIXED_MARGIN, ID normalized profit = 7.4% of $574,287.20 internal net sales = $42,497.25
    assert Decimal(id_hist["normalized_profit"]) == Decimal("42497.25")
    # Under PROPOSED_FIXED_MARGIN_SCENARIO, ID's $29,530.25 uplift is passed through to NL (originating ID=0.00, bearing NL=+15,319.28)
    assert id_prop["tp_adjustment"] == "0.00"
    assert nl_prop["tp_adjustment"] == "15319.28"

    # API route check for CFO/FC with allocation_mode
    cfo_h = _login_hdr("cfo.global")
    r_api = client.get("/api/v1/country/bridge?period=2025-12&allocation_mode=PROPOSED_FIXED_MARGIN_SCENARIO", headers=cfo_h)
    assert r_api.status_code == 200
    assert r_api.json()["allocation_mode"] == "PROPOSED_FIXED_MARGIN_SCENARIO"
    assert r_api.json()["group_totals"]["net_to_zero_verified"] is True
