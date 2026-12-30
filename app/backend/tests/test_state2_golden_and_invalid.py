"""Comprehensive automated verification for UC02 State 2 C1-C8 engines, G01-G15, I01-I12, RBAC, and /api/v1/*."""
from __future__ import annotations

import csv
from decimal import Decimal
import json

from fastapi.testclient import TestClient
import pytest

from app.db.state2_db import DEFAULT_STATE2_ROOT
from app.domains.finance.country_engine import (
    compute_bilateral_tp_profit_shift,
    compute_country_profitability_bridge,
)
from app.domains.finance.variance_engine import (
    compute_period_manufacturing_variance,
    decompose_cost_vs_markup,
    split_price_vs_usage_variance,
)
from app.domains.ingestion.service import (
    evaluate_invalid_fixtures,
    get_data_quality_dashboard,
    ingest_dataset_snapshot,
)
from app.domains.inventory.service import (
    allocate_inventory_layers,
    compute_git_unreceived,
    get_inventory_intelligence,
    split_pnl_vs_closing_stock,
)
from app.domains.lineage.service import explode_bom, trace_batch_genealogy, trace_product_flow
from app.domains.master.service import (
    isolate_affected_transactions,
    propose_tp_rule,
    resolve_tp_rule_precedence,
    review_tp_rule,
)
from app.domains.normalization.cogs_engine import (
    compute_cogs_normalization,
    compute_phase1_acc,
    evaluate_phase_transition,
)
from app.domains.orchestration.service import approve_close_run, execute_close_run
from app.domains.planning.service import compare_state3_routes
from app.domains.reporting.service import answer_grounded_query, generate_export_bytes, get_metric_explainability
from app.main import app

client = TestClient(app)


def test_g01_direct_price_variance() -> None:
    res = split_price_vs_usage_variance(
        planned_qty="10",
        actual_qty="10",
        std_unit_cost="120",
        actual_unit_cost="150",
        basis="actual_qty",
    )
    assert res["total_variance"] == "300.00"
    assert res["price_variance"] == "300.00"
    assert res["usage_variance"] == "0.00"
    assert res["reconciled"] is True


def test_g02_cost_vs_markup_decomposition_all_three_orderings() -> None:
    cf = decompose_cost_vs_markup(c0="100", m0="0.20", c1="120", m1="0.25", qty="1", mode="cost_first")
    assert cf["cost_component"] == "24.00"
    assert cf["markup_component"] == "6.00"
    assert cf["total_delta"] == "30.00"
    assert cf["reconciled"] is True

    mf = decompose_cost_vs_markup(c0="100", m0="0.20", c1="120", m1="0.25", qty="1", mode="markup_first")
    assert mf["cost_component"] == "25.00"
    assert mf["markup_component"] == "5.00"
    assert mf["reconciled"] is True

    sym = decompose_cost_vs_markup(c0="100", m0="0.20", c1="120", m1="0.25", qty="1", mode="symmetric")
    assert sym["cost_component"] == "24.50"
    assert sym["markup_component"] == "5.50"
    assert sym["reconciled"] is True


def test_g03_mixed_inventory_200kg_three_methods() -> None:
    layers = [
        {"layer_id": "L-OLD", "date": "2025-01-10", "qty": "100", "unit_price": "120", "revision_id": "BASE"},
        {"layer_id": "L-NEW", "date": "2025-04-20", "qty": "100", "unit_price": "150", "revision_id": "REV-APR"},
    ]
    fifo = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="FIFO")
    assert fifo["additional_tp_impact"] == "0.00"

    wavg = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="WEIGHTED_AVG")
    assert wavg["additional_tp_impact"] == "1200.00"

    lifo = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="LIFO")
    assert lifo["additional_tp_impact"] == "2400.00"


def test_g04_combined_price_and_usage_variance() -> None:
    act = split_price_vs_usage_variance(
        planned_qty="10", actual_qty="12", std_unit_cost="120", actual_unit_cost="150", basis="actual_qty"
    )
    assert act["total_variance"] == "600.00"
    assert act["price_variance"] == "360.00"
    assert act["usage_variance"] == "240.00"

    pln = split_price_vs_usage_variance(
        planned_qty="10", actual_qty="12", std_unit_cost="120", actual_unit_cost="150", basis="planned_qty"
    )
    assert pln["total_variance"] == "600.00"
    assert pln["price_variance"] == "300.00"
    assert pln["usage_variance"] == "300.00"


def test_g05_bilateral_net_to_zero_invariance() -> None:
    res = compute_bilateral_tp_profit_shift(
        supplying_entity="NL",
        receiving_entity="ID",
        supplying_reported_profit="50",
        receiving_reported_profit="20",
        tp_shift_amount="30",
    )
    assert res["entities"][0]["normalized_profit"] == "20.00"
    assert res["entities"][1]["normalized_profit"] == "50.00"
    assert res["group_reported_profit"] == "70.00"
    assert res["group_normalized_profit"] == "70.00"
    assert res["net_tp_adjustment"] == "0.00"
    assert res["net_to_zero_verified"] is True


def test_g06_overlapping_revisions_200kg() -> None:
    layers = [
        {"layer_id": "L-JAN", "date": "2025-01-10", "qty": "50", "unit_price": "120", "revision_id": "JAN"},
        {"layer_id": "L-APR", "date": "2025-04-10", "qty": "100", "unit_price": "150", "revision_id": "APR"},
        {"layer_id": "L-JUL", "date": "2025-07-10", "qty": "50", "unit_price": "170", "revision_id": "JUL"},
    ]
    fifo = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="FIFO")
    assert fifo["additional_tp_impact"] == "900.00"

    wavg = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="WEIGHTED_AVG")
    assert wavg["additional_tp_impact"] == "2200.00"
    assert wavg["revision_attribution"]["APR"] == "1800.00"
    assert wavg["revision_attribution"]["JUL"] == "400.00"

    lifo = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="LIFO")
    assert lifo["additional_tp_impact"] == "3400.00"


def test_g07_git_unreceived_partial_delivery() -> None:
    res = compute_git_unreceived(shipped_qty="50", received_qty="20", unit_tp_premium="30")
    assert res["unreceived_git_qty"] == "30.0000"
    assert res["already_in_soh_qty"] == "20.0000"
    assert res["git_tp_exposure"] == "900.00"


def test_g08_pnl_vs_closing_stock_split() -> None:
    res = split_pnl_vs_closing_stock(received_qty="100", sold_qty="60", unit_tp_premium="30")
    assert res["recognized_pnl_qty"] == "60.0000"
    assert res["closing_stock_qty"] == "40.0000"
    assert res["recognized_pnl_amount"] == "1800.00"
    assert res["unrealized_closing_stock_amount"] == "1200.00"


def test_g09_and_g13_country_bridge_net_zero_and_elimination() -> None:
    bridge = compute_country_profitability_bridge(period="2025-12", persist=False)
    assert bridge["group_totals"]["net_to_zero_verified"] is True
    assert Decimal(bridge["group_totals"]["total_reported_profit"]) == Decimal(bridge["group_totals"]["total_normalized_profit"])
    # Check consolidation tie-out difference from X_group_consolidation
    assert abs(Decimal(bridge["group_consolidation"]["reconciliation_difference"])) < Decimal("0.01")


def test_g10_and_g15_state3_route_comparison_and_feasibility() -> None:
    res = compare_state3_routes(
        routes=[
            {"route_name": "Route A", "revenue": "100000", "mfg_cost": "68000", "logistics_duties": "7000", "tax_rate_pct": "17", "qualified": True, "tax_compliant": True},
            {"route_name": "Route B", "revenue": "100000", "mfg_cost": "66000", "logistics_duties": "11000", "tax_rate_pct": "22", "qualified": True, "tax_compliant": True},
            {"route_name": "Route C Unqualified", "revenue": "100000", "mfg_cost": "50000", "logistics_duties": "2000", "tax_rate_pct": "10", "qualified": False, "tax_compliant": True},
        ],
        persist=False,
    )
    assert res["is_state3_simulation"] is True
    assert res["routes"][0]["after_tax_profit"] == "20750.00"
    assert res["routes"][1]["after_tax_profit"] == "17940.00"
    assert res["routes"][2]["feasible"] is False
    assert res["recommended_feasible_route"] == "Route A"


def test_g11_supplier_isolation() -> None:
    txs = [
        {"po_id": "PO-NL", "ipc": "RM-1042", "seller_entity": "NL", "intercompany": True, "markup_version_id": "MV-NL-01"},
        {"po_id": "PO-US", "ipc": "RM-1042", "seller_entity": "US", "intercompany": True, "markup_version_id": "MV-US-01"},
        {"po_id": "PO-EXT", "ipc": "RM-1042", "seller_entity": "EXT", "intercompany": False, "markup_version_id": "NONE"},
    ]
    iso = isolate_affected_transactions(
        revised_seller_entity="NL",
        material_id="RM-1042",
        revised_markup_version_id="MV-NL-01",
        transactions=txs,
    )
    assert iso["affected_count"] == 1
    assert iso["affected_transactions"][0]["po_id"] == "PO-NL"
    assert iso["unaffected_count"] == 2


def test_g12_phase_transition_and_cogs_engine() -> None:
    p1 = compute_phase1_acc(acc_post="14.50", acc_pre="12.00", sales_volume="100", acc_uom="KG", sales_uom="KG")
    assert p1["adjustment_amount"] == "250.00"
    with pytest.raises(ValueError):
        compute_phase1_acc(acc_post="14.50", acc_pre="12.00", sales_volume="100", acc_uom="KG", sales_uom="LB", uom_factor="0")

    t1 = evaluate_phase_transition(old_stock_share="0.30", turnover_days="45", threshold_old_share="0.15")
    assert t1["recommended_phase"] == "PHASE_1"
    t2 = evaluate_phase_transition(old_stock_share="0.10", turnover_days="20", threshold_old_share="0.15")
    assert t2["recommended_phase"] == "PHASE_2"


def test_c2_rule_precedence_and_ambiguity() -> None:
    candidates = [
        {"rule_id": "R-FALLBACK", "precedence_level": 3, "material_id": None, "material_group": None, "supplying_entity": "E01", "receiving_entity": "E02", "approval_status": "APPROVED", "effective_from": "2025-01-01", "effective_to": "2025-12-31"},
        {"rule_id": "R-GROUP", "precedence_level": 2, "material_id": None, "material_group": "GRP-CITRUS", "supplying_entity": "E01", "receiving_entity": "E02", "approval_status": "APPROVED", "effective_from": "2025-01-01", "effective_to": "2025-12-31"},
        {"rule_id": "R-MAT", "precedence_level": 1, "material_id": "DEMO-RM-001", "material_group": "GRP-CITRUS", "supplying_entity": "E01", "receiving_entity": "E02", "approval_status": "APPROVED", "effective_from": "2025-01-01", "effective_to": "2025-12-31"},
    ]
    res = resolve_tp_rule_precedence(
        material_id="DEMO-RM-001",
        material_group="GRP-CITRUS",
        supplying_entity="E01",
        receiving_entity="E02",
        as_of_date="2025-06-15",
        candidates=candidates,
    )
    assert res["status"] == "RESOLVED"
    assert res["selected_rule"]["rule_id"] == "R-MAT"

    # Ambiguous tie at precedence 2
    amb = resolve_tp_rule_precedence(
        material_id="OTHER-RM",
        material_group="GRP-CITRUS",
        supplying_entity="E01",
        receiving_entity="E02",
        as_of_date="2025-06-15",
        candidates=candidates + [{**candidates[1], "rule_id": "R-GROUP-DUP"}],
    )
    assert amb["status"] == "AMBIGUOUS_REVIEW"
    assert amb["ambiguous"] is True


def test_c3_bom_explosion_and_cycle_guard() -> None:
    bom = [
        {"bom_id": "B1", "revision": "R1", "plant_id": "P1", "parent_ipc": "FG-1", "child_ipc": "SEMI-1", "parent_batch_qty": "10", "parent_uom": "KG", "child_qty": "5", "child_uom": "KG", "yield_fraction": "0.9", "scrap_fraction": "0.1"},
        {"bom_id": "B2", "revision": "R1", "plant_id": "P1", "parent_ipc": "SEMI-1", "child_ipc": "RM-1", "parent_batch_qty": "1", "parent_uom": "KG", "child_qty": "2", "child_uom": "KG", "yield_fraction": "1", "scrap_fraction": "0"},
    ]
    exp = explode_bom(parent_ipc="FG-1", plant_id="P1", target_qty="10", bom_rows_override=bom, uom_factors_override={})
    assert "RM-1" in exp["leaf_rm_requirements"]
    assert Decimal(exp["leaf_rm_requirements"]["RM-1"]) > Decimal("10")

    # Cycle guard (I06)
    cyc_bom = bom + [
        {"bom_id": "B3", "revision": "R1", "plant_id": "P1", "parent_ipc": "RM-1", "child_ipc": "FG-1", "parent_batch_qty": "1", "parent_uom": "KG", "child_qty": "1", "child_uom": "KG", "yield_fraction": "1", "scrap_fraction": "0"}
    ]
    with pytest.raises(ValueError, match="BOM cycle detected"):
        explode_bom(parent_ipc="FG-1", plant_id="P1", target_qty="10", bom_rows_override=cyc_bom, uom_factors_override={})


def test_all_12_invalid_fixtures_detected() -> None:
    res = evaluate_invalid_fixtures()
    assert res["total"] == 12
    assert res["detected"] == 12
    for c in res["cases"]:
        assert c["detected"] is True, f"Invalid case {c['case_id']} failed detection"


def test_c1_idempotent_checksum_import() -> None:
    import uuid

    tag = uuid.uuid4().hex[:8]
    sample_csv = f"billing_id,line_no,ipc\nIDEM-{tag},1,DEMO-RM-001\n"
    first = ingest_dataset_snapshot(dataset_name="D13_intercompany_bill_line", csv_content=sample_csv, actor_id="steward.test")
    second = ingest_dataset_snapshot(dataset_name="D13_intercompany_bill_line", csv_content=sample_csv, actor_id="steward.test")
    assert first["idempotent_skip"] is False
    assert second["idempotent_skip"] is True
    assert second["snapshot_id"] == first["snapshot_id"]


def _auth_hdr(user_id: str, role: str | None = None) -> dict[str, str]:
    payload = {"user_id": user_id}
    if role:
        payload["requested_role"] = role
    res = client.post("/api/v1/auth/demo-login", json=payload)
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['session_token']}"}


def test_rbac_no_self_approval_and_run_immutability() -> None:
    # Propose a rule via analyst using real signed session token
    alice_h = _auth_hdr("alice.analyst", "Finance Analyst")
    r_prop = client.post(
        "/api/v1/master/rules",
        headers=alice_h,
        json={
            "precedence_level": 1,
            "material_id": "DEMO-RM-001",
            "supplying_entity": "DEMO-E-NL",
            "receiving_entity": "DEMO-E-ID",
            "supplying_plant": "DEMO-P-NL1",
            "receiving_plant": "DEMO-P-ID1",
            "markup_pct": "0.25",
            "unit_price": "150.00",
            "effective_from": "2025-07-01",
            "effective_to": "2025-12-31",
        },
    )
    assert r_prop.status_code == 200
    rule_id = r_prop.json()["rule_id"]

    # Self-approval attempt even with Tax Approver role spoof must fail with 403
    r_self = client.post(
        f"/api/v1/master/rules/{rule_id}/review",
        headers={**alice_h, "X-User-Role": "Tax Approver"},
        json={"decision": "APPROVED"},
    )
    assert r_self.status_code == 403

    # Distinct approver succeeds
    bob_h = _auth_hdr("bob.tax", "Tax Approver")
    r_ok = client.post(
        f"/api/v1/master/rules/{rule_id}/review",
        headers=bob_h,
        json={"decision": "APPROVED"},
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["approval_status"] == "APPROVED"

    # Execute & approve close run with distinct approver -> becomes immutable
    run_res = client.post(
        "/api/v1/close/runs",
        headers=alice_h,
        json={"period": "2025-12", "run_mode": "PRELIMINARY", "sync": True},
    )
    assert run_res.status_code == 200
    run_id = run_res.json()["run_id"]

    # Auditor cannot approve
    carl_h = _auth_hdr("carl.auditor", "Auditor")
    r_aud = client.post(
        f"/api/v1/close/runs/{run_id}/approve",
        headers=carl_h,
    )
    assert r_aud.status_code == 403

    # Finance Approver approves -> immutable
    diana_h = _auth_hdr("diana.approver", "Finance Approver")
    r_app = client.post(
        f"/api/v1/close/runs/{run_id}/approve",
        headers=diana_h,
    )
    assert r_app.status_code == 200
    assert r_app.json()["is_immutable"] is True

    # Re-approving immutable run returns 409
    r_re = client.post(
        f"/api/v1/close/runs/{run_id}/approve",
        headers=diana_h,
    )
    assert r_re.status_code == 409


def test_scenario_csv_fixtures_readable_and_valid() -> None:
    scen_files = list((DEFAULT_STATE2_ROOT / "scenarios").glob("*.csv"))
    assert len(scen_files) == 16
    for sf in scen_files:
        with sf.open("r", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        assert len(rows) > 0


def test_api_v1_end_to_end_and_exports() -> None:
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/command-centre?period=2025-12").status_code == 401
    cfo_h = _auth_hdr("cfo.global")
    cc = client.get("/api/v1/command-centre?period=2025-12", headers=cfo_h).json()
    assert cc["net_to_zero_verified"] is True
    assert "amount" in cc["kpis"]["total_variance"]

    tr = client.post("/api/v1/lineage/trace", headers=cfo_h, json={"material_id": "DEMO-RM-001", "direction": "forward"}).json()
    assert tr["summary"]["total_nodes"] > 0

    exp = client.get("/api/v1/explain/manufacturing_variance?period=2025-12", headers=cfo_h).json()
    assert "formula" in exp and len(exp["policy_clauses"]) > 0

    ai = client.post("/api/v1/assistant/query", headers=cfo_h, json={"question": "Explain variance and country EBIT", "period": "2025-12"}).json()
    assert ai["mode"] == "READ_ONLY_DETERMINISTIC_GROUNDED"

    csv_exp = client.get("/api/v1/reports/export?period=2025-12&fmt=csv", headers=cfo_h)
    assert csv_exp.status_code == 200
    assert "DRAFT - UNAPPROVED" in csv_exp.text

    xlsx_exp = client.get("/api/v1/reports/export?period=2025-12&fmt=xlsx", headers=cfo_h)
    assert xlsx_exp.status_code == 200
    assert len(xlsx_exp.content) > 500
