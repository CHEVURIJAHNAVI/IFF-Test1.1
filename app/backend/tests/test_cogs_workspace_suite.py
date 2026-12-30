"""Comprehensive 26-scenario Financial, Phase Transition, Agent, SoD & RBAC Validation Suite for Standard COGS Normalization."""
from decimal import Decimal
import json
from pathlib import Path
import sqlite3

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from app.auth.rbac import _load_actor_from_db
from app.db.state2_db import build_state2_database
from app.domains.finance.scope import financial_scope
from app.domains.intelligence.service import run_contextual_ai_assistant
from app.domains.normalization.cogs_engine import compute_phase1_acc
from app.domains.normalization.cogs_workspace_service import (
    ensure_cogs_workspace_tables,
    execute_cogs_normalization_run,
    export_cogs_run_csv,
    get_cogs_product_investigation,
    get_cogs_workspace_overview,
    resolve_country_phase_policy,
    submit_or_approve_cogs_run,
)
from app.domains.normalization.phase_transition_service import (
    compare_phase1_vs_phase2_parallel,
    decide_phase_transition_request,
    evaluate_phase_transition_intelligence,
    simulate_transition_what_if,
    submit_phase_transition_request,
)
from app.domains.workflows.trigger_engine import dispatch_cogs_event
from app.main import app


@pytest.fixture(scope="module")
def cogs_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("cogs_ws") / "synthetic.db"
    build_state2_database(db_path=path)
    return path


def _actor(db_path: Path, uid: str):
    return _load_actor_from_db(user_id=uid, requested_role_name=None, acting_mode="DEMO", correlation_id="cogs-test", db_path=db_path)


def test_01_to_05_phase1_adverse_unaffected_non_tp_mixed_and_favourable():
    # Test 1: TP-affected adverse ACC ($23 - $20) * 10000 = $30,000
    adv = compute_phase1_acc(acc_post=23, acc_pre=20, sales_volume=10000)
    assert adv["adjustment_amount"] == "30000.00"
    # Test 2: Unaffected ($18 - $18) * 8000 = $0.00
    unaff = compute_phase1_acc(acc_post=18, acc_pre=18, sales_volume=8000)
    assert unaff["adjustment_amount"] == "0.00"
    # Test 5: Favourable negative movement ($28 - $30) * 3000 = -$6,000
    fav = compute_phase1_acc(acc_post=28, acc_pre=30, sales_volume=3000)
    assert fav["adjustment_amount"] == "-6000.00"


def test_03_04_10_11_13_non_tp_contamination_and_bom_trace_in_run(cogs_db):
    actor = _actor(cogs_db, "controller.global")
    run_th = execute_cogs_normalization_run(actor=actor, period="2025-12", country="TH", db_path=cogs_db)
    assert run_th["active_phase"] == "PHASE_1"
    assert D_eq(run_th["reported_cogs"]) - D_eq(run_th["proposed_adjustment"]) == D_eq(run_th["normalized_cogs"])
    assert D_eq(run_th["documented_adjustment"]) - D_eq(run_th["proposed_adjustment"]) == D_eq(run_th["unresolved_difference"])
    assert Decimal(run_th["unresolved_difference"]) > Decimal("0")  # Test 3 & 4: Non-TP cost isolated from pure TP
    assert any(ex["exception_type"] == "NON_TP_ACC_CONTAMINATION" for ex in run_th["exceptions"])
    # Test 10 & 11 & 13: Product drawer resolves multi-level BOM without double-counting
    inv = get_cogs_product_investigation(actor=actor, ipc="DEMO-FG-019", period="2025-12", country="TH", db_path=cogs_db)
    assert len(inv["D_material_traceability"]["nodes"]) > 0
    assert Decimal(inv["E_financial_lifecycle"]["consumed_tp_exposure"]) > Decimal("0")


def D_eq(val) -> Decimal:
    return Decimal(str(val))


def test_06_07_08_missing_acc_and_sales_block_or_flag_insufficient(tmp_path):
    db = tmp_path / "missing_acc.db"
    build_state2_database(db_path=db)
    actor = _actor(db, "controller.global")
    with sqlite3.connect(db) as c:
        c.execute("DELETE FROM D07_average_actual_cost WHERE ipc='DEMO-FG-001' AND period BETWEEN '2025-04' AND '2025-06'")
        c.execute("DELETE FROM D07_average_actual_cost WHERE ipc='DEMO-FG-003' AND period='2025-12'")
        c.execute("UPDATE D20_sales_billing_line SET qty=0 WHERE fg_ipc='DEMO-FG-005' AND period='2025-12'")
    ov = get_cogs_workspace_overview(actor=actor, period="2025-12", country="TH", db_path=db)
    assert ov["eligibility_summary"]["insufficient_data_count"] >= 3
    assert ov["eligibility_summary"]["blocking_count"] >= 1
    assert ov["can_run"] is False
    run_partial = execute_cogs_normalization_run(actor=actor, period="2025-12", country="TH", db_path=db)
    assert run_partial["status"] == "PARTIAL"
    assert any(p["validation_status"] == "MISSING_BASELINE" for p in run_partial["products"])


def test_09_sold_intermediate_configurable_id_phase2(cogs_db):
    actor = _actor(cogs_db, "controller.global")
    ov_id = get_cogs_workspace_overview(actor=actor, period="2025-12", country="ID", db_path=cogs_db)
    assert ov_id["policy"]["active_phase"] == "PHASE_2"
    assert ov_id["policy"]["include_sold_intermediates"] is True
    assert ov_id["eligibility_summary"]["eligible_count"] == 10
    assert all(p["is_sold_intermediate"] for p in ov_id["eligible_products"])
    r_id = execute_cogs_normalization_run(actor=actor, period="2025-12", country="ID", db_path=cogs_db)
    assert r_id["active_phase"] == "PHASE_2"
    assert Decimal(r_id["proposed_adjustment"]) > Decimal("0")


def test_14_15_16_country_phases_and_unconfigured_country(cogs_db):
    p_th = resolve_country_phase_policy(country="TH", period="2025-12", db_path=cogs_db)
    p_id = resolve_country_phase_policy(country="ID", period="2025-12", db_path=cogs_db)
    p_zz = resolve_country_phase_policy(country="ZZ", period="2025-12", db_path=cogs_db)
    assert p_th["active_phase"] == "PHASE_1" and p_th["configured"] is True
    assert p_id["active_phase"] == "PHASE_2" and p_id["configured"] is True
    assert p_zz["active_phase"] == "UNCONFIGURED" and p_zz["configured"] is False
    actor = _actor(cogs_db, "controller.global")
    with pytest.raises(ValueError):
        execute_cogs_normalization_run(actor=actor, period="2025-12", country="ZZ", db_path=cogs_db)


def test_12_17_18_19_20_transition_intel_whatif_and_parallel_compare(cogs_db, tmp_path):
    intel = evaluate_phase_transition_intelligence(period="2025-12", country="TH", db_path=cogs_db)
    assert len(intel["turnover_indicators"]) == 5
    assert intel["purchase_stabilization"]["trailing_6m_qty_kg"] > 0
    assert len(intel["forecast"]["series"]) == 6
    assert len(intel["delaying_materials"]) > 0
    # Test 17 & Scenario: Additional markup change delays transition
    wif_shock = simulate_transition_what_if(period="2025-12", country="TH", additional_tp_markup_pct=15.0, db_path=cogs_db)
    assert wif_shock["simulation_only"] is True
    assert wif_shock["scenario_window"] >= "2026-03"
    # Test 20: Parallel Phase 1 vs Phase 2 comparison on comparable TH scope without activating Phase 2
    par = compare_phase1_vs_phase2_parallel(period="2025-12", country="TH", db_path=cogs_db)
    assert par["does_not_activate_phase2"] is True
    assert Decimal(par["documented_phase1_amount"]) != Decimal(par["preview_phase2_amount"])
    assert len(par["explained_drivers"]) == 3
    # Test 19: Insufficient historical data refuses false precision
    sparse = tmp_path / "sparse.db"
    build_state2_database(db_path=sparse)
    with sqlite3.connect(sparse) as c:
        c.execute("DELETE FROM D22_inventory_movement WHERE period < '2025-11'")
    intel_sparse = evaluate_phase_transition_intelligence(period="2025-12", country="TH", db_path=sparse)
    assert "cannot be reliably estimated" in intel_sparse["summary"]["estimated_window"]


def test_21_22_23_24_workflow_sod_future_transition_and_history_preserved(tmp_path):
    db = tmp_path / "workflow_sod.db"
    build_state2_database(db_path=db)
    ctrl = _actor(db, "controller.global")
    approver = _actor(db, "cfo.global")

    # Closed historical Phase 1 run in 2025-12
    run_dec = execute_cogs_normalization_run(actor=ctrl, period="2025-12", country="TH", db_path=db)
    sub_run = submit_or_approve_cogs_run(actor=ctrl, run_id=run_dec["run_id"], action="SUBMIT", comment="Ready", db_path=db)
    assert sub_run["status"] == "SUBMITTED_FOR_REVIEW"
    # SoD: controller cannot approve own run & lacks financial.normalization.approve
    with pytest.raises((PermissionError, HTTPException)):
        submit_or_approve_cogs_run(actor=ctrl, run_id=run_dec["run_id"], action="APPROVE", db_path=db)
    app_run = submit_or_approve_cogs_run(actor=approver, run_id=run_dec["run_id"], action="APPROVE", comment="OK", db_path=db)
    assert app_run["status"] == "APPROVED"

    # Submit Phase 1 -> Phase 2 transition effective 2026-03
    tr_req = submit_phase_transition_request(actor=ctrl, country="TH", proposed_effective_period="2026-03", reason="Stabilized", period="2025-12", db_path=db)
    # Test 22: Unauthorized controller cannot approve phase transition
    with pytest.raises((PermissionError, HTTPException)):
        decide_phase_transition_request(actor=ctrl, request_id=tr_req["request_id"], decision="APPROVE", db_path=db)
    # Authorized approver approves future effective date 2026-03
    dec_res = decide_phase_transition_request(actor=approver, request_id=tr_req["request_id"], decision="APPROVE", comment="Verified stabilization", db_path=db)
    assert dec_res["status"] == "APPROVED"
    # Test 24: Historical 2025-12 remains PHASE_1; 2026-03 becomes PHASE_2
    assert resolve_country_phase_policy(country="TH", period="2025-12", db_path=db)["active_phase"] == "PHASE_1"
    assert resolve_country_phase_policy(country="TH", period="2026-03", db_path=db)["active_phase"] == "PHASE_2"


def test_25_26_rbac_isolation_agents_triggers_and_api(cogs_db, tmp_path):
    # AI Agents over COGS & Phase Transition questions
    cfo = _actor(cogs_db, "cfo.global")
    q1 = run_contextual_ai_assistant(actor=cfo, question="Why are we still using Phase 1 in TH and when should Phase 2 begin?", period="2025-12", active_page="cogs", active_country="TH", db_path=cogs_db)
    assert q1["specialist_routed"] == "Phase Transition Agent"
    assert "PHASE_1" in q1["plain_text"] or "2026" in q1["plain_text"]
    q2 = run_contextual_ai_assistant(actor=cfo, question="What would the Phase 2 adjustment be today vs Phase 1 in TH?", period="2025-12", active_page="cogs", active_country="TH", db_path=cogs_db)
    assert "Parallel Preview" in q2["plain_text"]

    # Proactive stale invalidation trigger
    db_t = tmp_path / "cogs_trig.db"
    build_state2_database(db_path=db_t)
    ctrl_t = _actor(db_t, "controller.global")
    r_run = execute_cogs_normalization_run(actor=ctrl_t, period="2025-12", country="TH", db_path=db_t)
    assert r_run["stale_flag"] is False
    evt = dispatch_cogs_event(event_type="TP_RULE_UPDATED", period="2025-12", country="TH", actor=ctrl_t, db_path=db_t)
    assert evt["stale_runs_marked"] >= 1
    ov_after = get_cogs_workspace_overview(actor=ctrl_t, period="2025-12", country="TH", db_path=db_t)
    assert ov_after["latest_run"]["stale_flag"] is True

    # HTTP RBAC horizontal check for Indonesia-scoped controller (controller.id)
    client = TestClient(app)
    tok = client.post("/api/v1/auth/demo-login", json={"user_id": "controller.id"}).json()["session_token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/v1/cogs-workspace/overview?period=2025-12&country=TH", headers=h).status_code == 403
    ok_id = client.get("/api/v1/cogs-workspace/overview?period=2025-12&country=ID", headers=h)
    assert ok_id.status_code == 200 and ok_id.json()["policy"]["active_phase"] == "PHASE_2"
    csv_exp = export_cogs_run_csv(actor=_actor(cogs_db, "controller.id"), period="2025-12", country="ID", scope=financial_scope(_actor(cogs_db, "controller.id"), db_path=cogs_db), db_path=cogs_db)
    assert "DRAFT" in csv_exp and "DEMO-SEMI-" in csv_exp and "DEMO-FG-001" not in csv_exp
