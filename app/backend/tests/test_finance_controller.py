"""Finance controller regressions using a private copy of the synthetic ledger."""
from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest

from app.auth.rbac import _load_actor_from_db, build_navigation_for_actor
from app.db.state2_db import build_state2_database
from app.domains.finance.scope import financial_scope
from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.intelligence.service import build_role_workspace_intelligence
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.domains.orchestration.service import create_exception, list_exceptions, get_audit_trail
from app.domains.reporting.service import get_metric_explainability

PERIOD = "2025-12"


@pytest.fixture(scope="module")
def ledger(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("finance") / "synthetic.db"
    build_state2_database(db_path=path)
    return path


def controller(path, region="global"):
    return _load_actor_from_db(user_id=f"controller.{region}", requested_role_name=None,
                               acting_mode="DEMO", correlation_id="test", db_path=path)


def test_controller_grants_and_navigation(ledger):
    actor = controller(ledger)
    assert {row["page_id"] for row in build_navigation_for_actor(actor)} == {
        "overview", "variance", "cogs", "inventory", "exceptions", "reconciliation",
        "country", "impact", "policies", "close", "reports",
    }
    assert actor.has_permission("financial.exception.assign")
    assert not actor.has_permission("financial.exception.resolve")
    assert not actor.has_permission("financial.normalization.approve")


@pytest.mark.parametrize("region", ["global", "id"])
def test_headline_uses_full_scoped_total_once(ledger, region):
    actor = controller(ledger, region)
    scope = financial_scope(actor, db_path=ledger)
    variance = compute_period_manufacturing_variance(period=PERIOD, scope=scope, db_path=ledger, persist=False)
    workspace = build_role_workspace_intelligence(actor=actor, period=PERIOD, db_path=ledger)
    expected = sum(Decimal(variance["categories"][key]) for key in ("RM_PRICE", "RM_USAGE", "WORK_CENTRE", "OTHER"))
    expected += Decimal(variance["unresolved_before_gl"])
    assert Decimal(workspace["finance"]["variance"]) == expected
    first = workspace["level1_understand"]
    assert first["kpis"][0]["value"] == f"${expected:,.2f}"
    assert first["kpis"][0]["value"] in first["headline"]
    assert variance["distinct_order_count"] == len({r["order_id"] for r in variance["order_lines"]})
    assert variance["order_count"] == len(variance["order_lines"])
    assert all(actor.is_plant_allowed(r["plant_id"]) for r in variance["recorded_references"])
    assert Decimal(variance["gl_reconciliation_diff"]) == Decimal(variance["gl_4010000_total"]) - Decimal(variance["d01_recorded_total"])
    assert variance["gl_reconciled"] == (abs(Decimal(variance["gl_reconciliation_diff"])) <= Decimal("1.00"))


def test_partial_company_and_empty_scopes_fail_closed(ledger):
    actor = controller(ledger, "id")
    for plant in ("DEMO-P-ID1", "DEMO-P-NL1"):
        scope = financial_scope(actor, plant=plant, db_path=ledger)
        options = dict(period=PERIOD, scope=scope, db_path=ledger, persist=False)
        variance = compute_period_manufacturing_variance(**options)
        assert not variance["gl_available"] and variance["gl_reconciliation_diff"] is None
        assert variance["ledger_references"] == []
        assert all(r["plant_id"] in scope.plants for r in variance["order_lines"])
        cogs = compute_cogs_normalization(**options)
        assert not cogs["reference_available"] and cogs["oracle_reconciliation_diff"] is None
        assert not cogs["bom_shadow_samples"]
        if not scope.plants:
            assert not variance["order_lines"] and not cogs["lines"]
            assert not get_inventory_intelligence(**options)["soh_layers"]


def test_override_and_evidence_agree(ledger):
    scope = financial_scope(controller(ledger, "id"), db_path=ledger)
    for phase in ["PHASE_1", "PHASE_2", None]:
        options = dict(period=PERIOD, scope=scope, db_path=ledger, phase_override=phase)
        summary = compute_cogs_normalization(**options, persist=False)
        evidence = get_metric_explainability(metric_id="cogs_normalization", **options)
        assert summary["selected_cogs_normalization"] == evidence["operands"]["selected_cogs_normalization"]
        assert summary["input_coverage"] == evidence["operands"]["input_coverage"]
        assert evidence["operands"]["selected_inputs"] == ("Provisional" if phase == "PHASE_1" else "Complete")
        assert all(row["phase_applied"] == (phase or row["recommended_phase"]) for row in summary["lines"])


def test_inventory_totals_and_shipments(ledger):
    scope = financial_scope(controller(ledger, "id"), db_path=ledger)
    assert not scope.shipment_allowed(dict(ownership_entity="DEMO-E-ID", from_plant="DEMO-P-NL1", to_plant="DEMO-P-ID1"))
    selected = financial_scope(controller(ledger), country="ID", db_path=ledger)
    assert selected.shipment_allowed(dict(ownership_entity="DEMO-E-ID", from_plant="DEMO-P-NL1", to_plant="DEMO-P-ID1"))
    assert scope.shipment_allowed(dict(ownership_entity="DEMO-E-ID", from_plant="DEMO-P-ID2", to_plant="DEMO-P-ID1"))
    for period in [PERIOD, "2023-02"]:
        inv = get_inventory_intelligence(period=period, scope=scope, db_path=ledger, persist=False)
        assert all(scope.shipment_allowed(row) for row in inv["git_shipments"])
        assert all(row["plant_id"] in scope.plants for row in inv["soh_layers"])
        with sqlite3.connect(ledger) as db:
            amount = db.execute("SELECT SUM(value_local) FROM D08_stock_on_hand WHERE period=? AND owner_entity=?",
                                (period, "DEMO-E-ID")).fetchone()[0]
        assert abs(float(inv["soh_total_value"]) - (amount or 0)) < .01


def test_review_count_and_ownership(ledger):
    actor = controller(ledger, "id")
    for user in [actor.user_id, "controller.global"]:
        create_exception(period=PERIOD, category="GL_RECONCILIATION", severity="HIGH", title="Review GL",
                         detail="Test", owner_role="Finance Controller", actor_id=user, db_path=ledger)
    own = list_exceptions(period=PERIOD, db_path=ledger, actor=actor)
    assert len(own) == 1
    audit = get_audit_trail(actor_id=actor.user_id, db_path=ledger)
    assert all(r["actor_id"] == actor.user_id for r in audit["application_audit_events"])
    workspace = build_role_workspace_intelligence(actor=controller(ledger), period=PERIOD, db_path=ledger)
    controls = workspace["level1_understand"]["financial_assurance"]
    expected = {r["exception_id"] for r in list_exceptions(PERIOD, ledger) if r["status"] == "OPEN"}
    assert controls["urgent_open"] == sum(r["status"] == "OPEN" and r["severity"] in ("HIGH", "CRITICAL")
                                           for r in list_exceptions(PERIOD, ledger))
    assert controls["critical_exceptions"] == len(expected)
    assert controls["close_readiness"] == "Review controls"


def test_gl_tolerance_retains_nonzero_difference(ledger, tmp_path):
    test_db = tmp_path / "tolerance.db"
    with sqlite3.connect(ledger) as source, sqlite3.connect(test_db) as db:
        source.backup(db)
        db.execute("UPDATE D02_gl_variance SET net_amount = net_amount + 0.50 "
                   "WHERE rowid = (SELECT MIN(rowid) FROM D02_gl_variance WHERE period=? AND account_code='4010000')",
                   (PERIOD,))
    v = compute_period_manufacturing_variance(period=PERIOD, db_path=test_db, persist=False)
    assert v["gl_reconciled"] and v["gl_reconciliation_diff"] == "0.50"


def test_reference_zero_and_quantity_grain(ledger):
    response = compute_cogs_normalization(period=PERIOD, db_path=ledger, persist=False, enable_bom_shadow=False)
    assert response["reference_available"] and response["oracle_e04_cogs_reference"] == "0.00"
    with sqlite3.connect(ledger) as db:
        qty = db.execute("SELECT SUM(actual_qty) FROM D03_process_order_component "
                         "WHERE substr(COALESCE(finish_ts, start_ts), 1, 7)=?", (PERIOD,)).fetchone()[0]
    assert abs(sum(Decimal(r["quantity"]) for r in response["lines"]) - Decimal(str(qty))) < Decimal(".01")
    missing = compute_cogs_normalization(period="1999-01", db_path=ledger, persist=False, enable_bom_shadow=False)
    assert not missing["reference_available"] and missing["oracle_e04_cogs_reference"] is None


@pytest.mark.parametrize("region", ["global", "id"])
def test_company_evidence_is_complete_and_scoped(ledger, region):
    scope = financial_scope(controller(ledger, region), db_path=ledger)
    args = dict(scope=scope, db_path=ledger, persist=False, period=PERIOD)
    result = compute_period_manufacturing_variance(**args, include_evidence=True)
    default = compute_period_manufacturing_variance(**args)
    assert len(default["recorded_references"]) <= 50
    assert len(result["recorded_references"]) == result["recorded_count"] > 50
    assert result["gl_reconciliation_diff"] == default["gl_reconciliation_diff"]
    for company in result["company_comparison"]:
        code = company["company_code"]
        assert not scope or code in scope.companies
        for side, field in (("recorded", "amount_local"), ("ledger", "net_amount")):
            rows = [r for r in result[side + "_references"] if r["company_code"] == code]
            if rows:
                assert sum(Decimal(str(r[field])) for r in rows).quantize(Decimal(".01")) == Decimal(company[side])
            else:
                assert company["difference"] is None and side not in company
        if company["difference"] is not None:
            assert Decimal(company["difference"]) == Decimal(company["ledger"]) - Decimal(company["recorded"])


@pytest.mark.parametrize("region", ["global", "id"])
def test_december_stock_and_historical_receipts(ledger, region):
    scope = financial_scope(controller(ledger, region), db_path=ledger)
    args = dict(scope=scope, db_path=ledger, persist=False, period=PERIOD)
    inv = get_inventory_intelligence(**args, include_evidence=True)
    original = get_inventory_intelligence(**args)
    assert inv["soh_tp_premium_reserve"] == original["soh_tp_premium_reserve"]
    with sqlite3.connect(ledger) as db:
        stock = [Decimal(str(v)) for plant, owner, v in db.execute(
            "SELECT plant_id, owner_entity, value_local FROM D08_stock_on_hand WHERE period=? AND currency='USD'", (PERIOD,))
            if not scope or (plant in scope.plants and owner in scope.entities)]
        assert len(stock) == len(inv["soh_layers"])
        assert Decimal(inv["soh_total_value"]) == sum(stock).quantize(Decimal(".01"))
        pairs = 0
        for layer in inv["soh_layers"]:
            price = layer["receipt_prices"]
            if not price or "previous" not in price:
                continue
            pairs += 1
            current, previous = price["current"], price["previous"]
            assert previous["date"] < current["date"] <= "2025-12-31"
            matches = db.execute(
                "SELECT seller_partner, markup_version_id, batch_id FROM D04_purchase_price_history "
                "WHERE receipt_id IN (?,?) AND buyer_plant=? AND ipc=? AND uom=? AND currency=? ORDER BY receipt_date",
                (current["receipt"], previous["receipt"], layer["plant_id"], layer["ipc"], layer["uom"], layer["currency"])
            ).fetchall()
            assert len(matches) == 2 and matches[1][2] == layer["batch_id"]
            assert matches[0][0] == matches[1][0] and matches[0][1] != matches[1][1]
        assert pairs > 0


@pytest.mark.parametrize("region,rows,costs,est_rows,refs,total", [
    ("global", 50, 20, 20, 556, "142447.63"),
    ("id", 30, 0, 0, 0, "74855.58"),
])
def test_december_cogs_inputs_and_reference(ledger, region, rows, costs, est_rows, refs, total):
    actor = controller(ledger, region)
    scope = financial_scope(actor, db_path=ledger)
    options = dict(period=PERIOD, scope=scope, db_path=ledger)
    summary = compute_cogs_normalization(**options, persist=False)
    evidence = get_metric_explainability(metric_id="cogs_normalization", **options)["operands"]
    assert summary["input_coverage"] == evidence["input_coverage"] == {
        "rows": rows, "average_cost_rows": costs, "estimate_rows": est_rows,
        "consumption_rows": rows, "selected_missing": 0, "reference_rows": refs,
    }
    if est_rows > 0:
        assert Decimal(evidence["phase1_acc_total"]) > Decimal("0")
    else:
        assert evidence["phase1_acc_total"] is None
    assert evidence["phase2_consumption_total"] == summary["selected_cogs_normalization"] == total
    assert evidence["oracle_e04_cogs_reference"] == ("0.00" if refs else None)
    assert evidence["reference_difference"] == (total if refs else None)
    assert all(r["consumption_orders"] and r["phase_applied"] == "PHASE_2" for r in summary["lines"])
    assert sum(1 for r in summary["lines"] if r["estimate_available"]) == est_rows
    workspace = build_role_workspace_intelligence(actor=actor, period=PERIOD, db_path=ledger, phase_override="PHASE_1")
    controls = workspace["level1_understand"]["financial_assurance"]
    if region == "id":
        assert workspace["finance"]["cogs"] is None
        assert workspace["finance"]["reference_difference"] is None
        assert controls["cogs_inputs_missing"] == rows
    else:
        assert Decimal(workspace["finance"]["cogs"]) > Decimal("0")
        assert controls["cogs_inputs_missing"] == rows - est_rows


def test_material_cogs_matches_order_and_reference_acc(ledger):
    options = dict(period=PERIOD, db_path=ledger, persist=False)
    cogs = compute_cogs_normalization(**options)
    row = next(r for r in cogs["lines"] if r["ipc"] == "DEMO-FG-001")
    assert row["estimate_inputs"]["average_cost"] is not None and row["estimate_inputs"]["baseline"] == "159.9910"
    assert row["estimate_available"] is True
    assert row["consumption_orders"] == ["DEMO-ORD-0001754"]
    assert Decimal(row["phase2_consumption_amount"]) > Decimal("0")
    assert Decimal(row["recognized_sold_amount"]) > Decimal("0")
    assert row["production_embedded_amount"] == "2675.29"
