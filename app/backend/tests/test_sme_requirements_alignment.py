"""Independent Runtime Verification of Srividya Original 9-Sheet SME Requirements Workbook Alignment."""
from __future__ import annotations

import sqlite3
from fastapi.testclient import TestClient

from app.db.state2_db import DEFAULT_DB_PATH
from app.domains.context.rules_engine import (
    BUSINESS_RULES,
    enforce_non_summation_guard,
    evaluate_rule_compliance_summary,
    get_rules_catalog,
)
from app.domains.context.semantic_model import (
    CANONICAL_BUSINESS_ENTITIES,
    CANONICAL_RELATIONSHIPS,
    CANONICAL_TERMS,
    SEMANTIC_CAPABILITY_REQUIREMENTS,
    execute_governed_semantic_query,
    get_semantic_model_catalog,
    translate_nl_to_governed_query,
)
from app.domains.finance.country_engine import detect_country_adjustment_anomalies
from app.domains.finance.parallel_reconciler import evaluate_consecutive_parallel_closes
from app.domains.inventory.service import detect_inventory_exceptions_and_exclusions
from app.domains.lineage.service import compute_trace_coverage_and_value_propagation
from app.domains.master.service import classify_tp_relevant_materials, detect_dynamic_ic_changes
from app.domains.planning.forecast_engine import predict_markup_flow_through_timing
from app.main import app

client = TestClient(app)


def _login_hdr(uid: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": uid})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_all_31_datasets_present_in_db() -> None:
    conn = sqlite3.connect(DEFAULT_DB_PATH)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()
    for i in range(1, 32):
        prefix = f"D{i:02d}_"
        assert any(t.startswith(prefix) for t in tables), f"Missing SME dataset table for {prefix}"


def test_exact_36_sme_rules_and_non_summation_safeguard() -> None:
    cat = get_rules_catalog()
    assert cat["total_rules"] == 36
    by_id = {r["rule_id"]: r for r in BUSINESS_RULES}
    assert by_id["R01"]["title"] == "GL reconciliation"
    assert by_id["R05"]["title"] == "TP-relevant material"
    assert "05/06/08" in by_id["R05"]["formula"] and "0373" in by_id["R05"]["formula"]
    assert by_id["R23"]["title"] == "Trace coverage check"
    assert by_id["R27"]["title"] == "Component tie-out"
    assert by_id["R35"]["title"].lower() == "parallel run"
    assert by_id["R36"]["title"].lower() == "ai confidence thresholds"

    comp = evaluate_rule_compliance_summary(period="2025-12")
    assert comp["r01_r36_complete"] is True
    assert comp["runtime_checks"]["R23_trace_coverage_enabled"] == "ACTIVE"

    guard = enforce_non_summation_guard(["variance_total", "cogs_phase2", "soh_tp_reserve"])
    assert guard["allowed_summation"] is False
    assert guard["rule_id"] == "R27"


def test_semantic_layer_25_entities_32_relationships_23_terms_23_sl_and_nl_query() -> None:
    cat = get_semantic_model_catalog()
    assert len(CANONICAL_BUSINESS_ENTITIES) == 25
    assert len(CANONICAL_RELATIONSHIPS) == 32
    assert len(CANONICAL_TERMS) == 23
    assert len(SEMANTIC_CAPABILITY_REQUIREMENTS) == 23
    assert cat["canonical_entity_count"] == 25
    assert cat["canonical_relationship_count"] == 32
    assert cat["canonical_term_count"] == 23
    assert cat["capability_requirement_count"] == 23

    # Verify SQLite semantic_terms is seeded with all 23 canonical terms
    conn = sqlite3.connect(DEFAULT_DB_PATH)
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM semantic_terms").fetchone()[0]
    finally:
        conn.close()
    assert cnt == 23

    # Execute all 23 governed SME terms deterministically
    for term in CANONICAL_TERMS:
        res = execute_governed_semantic_query(metric_id=term["term_id"], period="2025-12", as_of_date="2025-12-15")
        if term["term_id"] == "analyst_hours_per_close":
            assert res["value_status"] == "AWAITING_WAVE0_BASELINE", f"{term['term_id']}: {res}"
            assert res["value"] is None
        else:
            assert res["value_status"] == "COMPUTED", f"{term['term_id']}: {res}"
            assert res["value"] is not None, f"{term['term_id']}: {res}"

    # SL-06 NL to governed query translation (free SQL blocked)
    nl = translate_nl_to_governed_query(question="What is the trace coverage % for 2025-12?", period="2025-12")
    assert nl["free_sql_blocked"] is True
    assert nl["governed_query_plan"]["metric_id"] == "trace_coverage_pct"
    assert float(nl["result"]["value"]) > 0.0


def test_uc1_ml_classification_and_r07_price_step_detection() -> None:
    cls_res = classify_tp_relevant_materials(period="2025-12", route_low_confidence=False)
    assert cls_res["total_evaluated"] > 0
    assert cls_res["tp_relevant_count"] > 0
    assert 0.0 <= cls_res["auto_identification_rate_pct"] <= 100.0

    chg = detect_dynamic_ic_changes(period="2025-12")
    assert "new_ic_ipcs_detected" in chg
    assert "price_step_anomalies" in chg


def test_uc5_trace_coverage_r23_and_uc4_stock_exceptions_r19() -> None:
    cov = compute_trace_coverage_and_value_propagation(period="2025-12")
    assert 0.0 <= cov["trace_coverage_pct"] <= 100.0
    assert cov["distinct_root_rms_traced"] >= 1
    assert len(cov["destination_entity_allocations"]) >= 1

    exc = detect_inventory_exceptions_and_exclusions(period="2025-12", route_to_e06=False)
    assert exc["evaluated_soh_rows"] > 0
    assert "exception_count" in exc


def test_uc6_country_anomalies_r35_streak_and_uc7_flow_through_timing() -> None:
    anom = detect_country_adjustment_anomalies(anchor_period="2025-12")
    assert anom["periods_evaluated"] >= 24
    assert len(anom["entity_diagnostics"]) >= 5

    streak = evaluate_consecutive_parallel_closes(anchor_period="2025-12", required_consecutive_n=3)
    assert streak["awaiting_finance_confirmation"] is True
    assert len(streak["evaluated_periods"]) >= 3

    ft = predict_markup_flow_through_timing(period="2025-12", horizon_months=6)
    curve = ft["timing_curve"]
    assert len(curve) == 6
    assert curve[-1]["cumulative_cogs_realized_pct"] == 100.0
    assert all(curve[i]["cumulative_cogs_realized_pct"] <= curve[i + 1]["cumulative_cogs_realized_pct"] for i in range(5))


def test_sme_routes_auth_and_end_to_end() -> None:
    # Unauthenticated fails closed
    assert client.post("/api/v1/context/nl-query", json={"question": "trace coverage"}).status_code == 401

    cfo_h = _login_hdr("cfo.global")
    assert client.post("/api/v1/context/nl-query", json={"question": "normalized gross profit"}, headers=cfo_h).status_code == 200
    assert client.get("/api/v1/master/classify-tp?period=2025-12", headers=cfo_h).status_code == 200
    assert client.get("/api/v1/lineage/coverage?period=2025-12", headers=cfo_h).status_code == 200
    assert client.get("/api/v1/inventory/exceptions?period=2025-12", headers=cfo_h).status_code == 200
    assert client.get("/api/v1/country/anomalies?anchor_period=2025-12", headers=cfo_h).status_code == 200
    assert client.get("/api/v1/reconciliation/parallel/streak?anchor_period=2025-12", headers=cfo_h).status_code == 200
    assert client.get("/api/v1/planning/flow-through-timing?period=2025-12", headers=cfo_h).status_code == 200
