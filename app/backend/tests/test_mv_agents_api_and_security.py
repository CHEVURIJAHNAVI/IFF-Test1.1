"""Verification suite for MV Investigation Service, 5-Agent Orchestrator, Triggers, RBAC & Defect Fixes D2-D4."""
from decimal import Decimal
import json
from pathlib import Path
import sqlite3

from fastapi.testclient import TestClient
import pytest

from app.auth.rbac import _load_actor_from_db
from app.db.state2_db import build_state2_database
from app.domains.context.knowledge_graph import trace_variance_investigation_graph
from app.domains.finance.variance_investigation_service import (
    detect_mv_anomalies_robust,
    export_mv_csv,
    get_mv_investigation,
    invalidate_stale_mv_investigations,
    list_mv_investigations,
    record_mv_review_decision,
    run_automated_variance_investigation,
)
from app.domains.intelligence.orchestrator import orchestrate_ai_intelligence
from app.domains.intelligence.service import run_contextual_ai_assistant
from app.domains.lineage.service import compute_trace_coverage_and_value_propagation
from app.domains.workflows.trigger_engine import dispatch_mv_event
from app.main import app


@pytest.fixture(scope="module")
def mv_db(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("mv_agents") / "synthetic.db"
    build_state2_database(db_path=path)
    return path


def _actor(db_path: Path, uid: str):
    return _load_actor_from_db(user_id=uid, requested_role_name=None, acting_mode="DEMO", correlation_id="mv-test", db_path=db_path)


def test_defect_d2_d14_allocation_not_inflated(mv_db):
    cov = compute_trace_coverage_and_value_propagation(period="2025-12", db_path=mv_db)
    alloc_sum = sum(Decimal(r["propagated_tp_usd"]) for r in cov["destination_entity_allocations"])
    assert abs(alloc_sum - Decimal(cov["traced_tp_value_usd"])) <= Decimal("0.10")


def test_defect_d3_flow_trace_max_mfg_depth_positive(mv_db):
    actor = _actor(mv_db, "controller.global")
    res = orchestrate_ai_intelligence(
        actor=actor,
        question="Trace downstream manufacturing depth and countries for DEMO-RM-001",
        period="2025-12",
        db_path=mv_db,
    )
    ft = next(t for t in res["tool_results"] if t["tool"] == "tool_flow_trace")
    assert ft["data"]["max_mfg_depth"] >= 1
    assert ft["data"]["ic_transfer_count"] >= 1


def test_knowledge_graph_investigation_trace_links_sap_sources(mv_db):
    g = trace_variance_investigation_graph(period="2025-12", product_ipc="DEMO-FG-019", db_path=mv_db)
    assert g["node_count"] >= 4
    assert g["edge_count"] >= 3
    rels = {e["relationship"] for e in g["edges"]}
    assert "CONSUMED_IN_ORDER" in rels
    assert "PRODUCES_PRODUCT" in rels


def test_automated_investigation_8_sections_and_lifecycle(mv_db):
    actor = _actor(mv_db, "controller.global")
    inv = run_automated_variance_investigation(
        actor=actor, period="2025-12", product_ipc="DEMO-FG-019", db_path=mv_db,
    )
    assert set(inv["sections"].keys()) == {
        "A_summary", "B_lineage_flow", "C_process_order_evidence",
        "D_tp_vs_non_tp_decomposition", "E_purchase_and_markup_evidence",
        "F_reconciliation_checks", "G_confidence_and_gaps", "H_recommended_actions",
    }
    assert len(inv["agent_trace"]) == 5
    assert inv["status"] in ("COMPLETED", "PARTIAL", "REVIEW_REQUIRED")
    fetched = get_mv_investigation(actor=actor, investigation_id=inv["investigation_id"], db_path=mv_db)
    assert fetched["investigation_id"] == inv["investigation_id"]
    dec = record_mv_review_decision(
        actor=actor, investigation_id=inv["investigation_id"],
        decision_type="CONFIRM_ATTRIBUTION", comment="Verified against GL 4010000", db_path=mv_db,
    )
    assert dec["status"] == "COMPLETED"
    # Horizontal isolation: scoped ID controller must not fetch global PH/TH investigation if country is restricted
    id_actor = _actor(mv_db, "controller.id")
    run_global = run_automated_variance_investigation(
        actor=actor, period="2025-12", country="TH", db_path=mv_db,
    )
    with pytest.raises(PermissionError):
        get_mv_investigation(actor=id_actor, investigation_id=run_global["investigation_id"], db_path=mv_db)


def test_multi_turn_variance_orchestrator_and_agent_grounding(mv_db):
    actor = _actor(mv_db, "controller.global")
    turn1 = run_contextual_ai_assistant(
        actor=actor,
        question="Investigate manufacturing variance for DEMO-FG-019",
        period="2025-12",
        active_page="variance",
        db_path=mv_db,
    )
    assert "DEMO-FG-019" in turn1["plain_text"] or turn1["resolved_material_id"] == "DEMO-FG-019"
    # Turn 2 follow-up preserving FG-019 context
    turn2 = run_contextual_ai_assistant(
        actor=actor,
        question="Separate markup vs supplier cost for that variance",
        period="2025-12",
        active_page="variance",
        history=[{"role": "user", "content": "Investigate manufacturing variance for DEMO-FG-019"}],
        db_path=mv_db,
    )
    assert turn2["resolved_material_id"] == "DEMO-FG-019"
    assert "TP Markup" in turn2["plain_text"] or "Variance Total" in turn2["plain_text"]


def test_proactive_triggers_dedup_stale_and_retry(tmp_path):
    db = tmp_path / "trig.db"
    build_state2_database(db_path=db)
    actor = _actor(db, "controller.global")
    inv = run_automated_variance_investigation(actor=actor, period="2025-12", db_path=db)
    assert inv["stale_flag"] is False
    evt1 = dispatch_mv_event(event_type="TP_RULE_UPDATED", period="2025-12", actor=actor, db_path=db)
    assert evt1["status"] == "COMPLETED"
    assert evt1["stale_investigations_marked"] >= 1
    stale_check = get_mv_investigation(actor=actor, investigation_id=inv["investigation_id"], db_path=db)
    assert stale_check["stale_flag"] is True
    # Running again deduplicates triggers
    evt2 = dispatch_mv_event(event_type="MANUAL_SYNC", period="2025-12", actor=actor, auto_investigate=False, db_path=db)
    assert evt2["persistence_summary"]["deduplicated_updates"] >= 1


def test_isolated_mutation_unexplained_and_scoped_export(tmp_path):
    db = tmp_path / "mut.db"
    build_state2_database(db_path=db)
    actor = _actor(db, "controller.global")
    # Delete D04 + slice for 1 order input batch so pricing evidence is missing -> must become unexplained_variance
    with sqlite3.connect(db) as conn:
        row = conn.execute("SELECT input_batch_id FROM D03_process_order_component WHERE order_id='DEMO-ORD-0001796' LIMIT 1").fetchone()
        b_id = row[0]
        conn.execute("DELETE FROM D04_purchase_price_history WHERE batch_id = ?", (b_id,))
        conn.execute("DELETE FROM X_batch_tp_cost_slice WHERE batch_id = ?", (b_id,))
    inv = run_automated_variance_investigation(actor=actor, period="2025-12", order_id="DEMO-ORD-0001796", db_path=db)
    assert Decimal(inv["sections"]["D_tp_vs_non_tp_decomposition"]["unexplained_variance"]) > Decimal("0")
    assert inv["status"] in ("REVIEW_REQUIRED", "PARTIAL")
    csv_id = export_mv_csv(period="2025-12", country="TH", db_path=db)
    assert "DEMO-P-TH" in csv_id and "DEMO-P-ID" not in csv_id


def test_api_endpoints_and_defect_d4_scope_enforcement():
    client = TestClient(app)
    s_id = client.post("/api/v1/auth/demo-login", json={"user_id": "controller.id"}).json()["session_token"]
    h_id = {"Authorization": f"Bearer {s_id}"}
    # D4 check: scoped ID controller must not see TH/PH only coverage or out-of-scope country in MV summary
    res_mv = client.get("/api/v1/manufacturing-variance/summary?period=2025-12", headers=h_id)
    assert res_mv.status_code == 200
    body = res_mv.json()
    assert all(p["country"] == "ID" or p["plant_id"].startswith("DEMO-P-ID") for p in body["lines"])
    res_th = client.get("/api/v1/manufacturing-variance/summary?period=2025-12&country=TH", headers=h_id)
    assert res_th.status_code == 403
    res_cov = client.get("/api/v1/lineage/coverage?period=2025-12", headers=h_id)
    assert res_cov.status_code == 200
    assert all(r["destination_entity"] == "DEMO-E-ID" for r in res_cov.json()["destination_entity_allocations"])
    res_ic = client.get("/api/v1/master/ic-changes?period=2025-12", headers=h_id)
    assert res_ic.status_code == 200
    assert res_ic.json().get("scope_filtered") is True
