"""Comprehensive Security, RBAC, Data-Scope, and Decision Intelligence Verification Suite."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _login(user_id: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": user_id})
    assert r.status_code == 200, r.text
    return r.json()


def test_consolidated_four_personas_seeded_and_dynamic_navigation() -> None:
    dp = client.get("/api/v1/auth/demo-personas").json()
    assert dp["is_demo_switcher"] is True
    roles_found = {p["primary_role"] for p in dp["personas"]}
    expected = {
        "Finance Controller",
        "Transfer Pricing & Tax Specialist",
        "Supply Chain Manager",
        "Chief Financial Officer",
    }
    assert roles_found == expected
    # Retired roles must NOT appear in business-facing demo selector
    for retired in (
        "Regional Finance Director",
        "Plant / Manufacturing Controller",
        "Data Administrator",
        "Auditor / Compliance Reviewer",
        "System Administrator",
    ):
        assert retired not in roles_found

    # Verify CFO streamlined navigation excludes raw technical & controller sub-ledgers
    cfo_login = _login("cfo.global")
    cfo_pages = {n["page_id"] for n in cfo_login["actor"]["navigation"]}
    assert {"overview", "country", "tp_exposure", "forecast", "optimization", "decisions", "reports"}.issubset(cfo_pages)
    assert "data_quality" not in cfo_pages
    assert "admin_iam" not in cfo_pages

    # Verify Tax Specialist navigation
    tax_login = _login("tax.specialist")
    tax_pages = {n["page_id"] for n in tax_login["actor"]["navigation"]}
    assert {"overview", "policies", "pricing_master", "tp_exposure", "tax_customs", "methodology", "forecast", "optimization", "exceptions", "reports"}.issubset(tax_pages)

    # Verify Supply Chain Manager navigation
    sc_login = _login("supply.manager")
    sc_pages = {n["page_id"] for n in sc_login["actor"]["navigation"]}
    assert {"overview", "impact", "bom_traceability", "inventory", "capacity", "landed_cost", "forecast", "optimization", "exceptions", "reports"}.issubset(sc_pages)

    # Verify restricted technical role isolation remains enforced in backend
    da_login = _login("data.admin")
    da_pages = {n["page_id"] for n in da_login["actor"]["navigation"]}
    assert {"overview", "data_quality", "graph_diag"}.issubset(da_pages)
    assert "country" not in da_pages
    assert "close" not in da_pages


def test_security_boundary_blocks_privilege_escalation_and_confidential_leaks() -> None:
    # 1. Unauthenticated raw X-User-Id header must fail closed with 401
    unauth_spoof = client.get(
        "/api/v1/auth/me",
        headers={"X-User-Id": "controller.id", "X-User-Role": "Chief Financial Officer (CFO)"},
    )
    assert unauth_spoof.status_code == 401

    # 1b. Authenticated user attempting to spoof unassigned X-User-Role header must fail with 403
    ctrl_tok = _login("controller.id")["session_token"]
    spoof = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {ctrl_tok}", "X-User-Role": "Chief Financial Officer (CFO)"},
    )
    assert spoof.status_code == 403

    # 2. Data Administrator blocked from confidential Country P&L and Financial Exports
    da_tok = _login("data.admin")["session_token"]
    da_h = {"Authorization": f"Bearer {da_tok}"}
    assert client.get("/api/v1/country/bridge?period=2025-12", headers=da_h).status_code == 403
    assert client.get("/api/v1/reports/export?period=2025-12&fmt=csv", headers=da_h).status_code == 403
    assert client.post("/api/v1/close/runs/RUN-FAKE/approve", headers=da_h).status_code == 403
    # ...but Data Admin can access ingestion & graph diagnostics
    assert client.get("/api/v1/ingestion/dashboard", headers=da_h).status_code == 200
    assert client.get("/api/v1/graph/diagnostics?period=2025-12", headers=da_h).status_code == 200

    # 3. System Administrator blocked from confidential financial P&L & financial close approval
    sa_tok = _login("sys.admin")["session_token"]
    sa_h = {"Authorization": f"Bearer {sa_tok}"}
    assert client.get("/api/v1/country/bridge?period=2025-12", headers=sa_h).status_code == 403
    assert client.post("/api/v1/close/runs/RUN-FAKE/approve", headers=sa_h).status_code == 403
    # ...and allowed IAM user & role listing
    assert client.get("/api/v1/admin/users", headers=sa_h).status_code == 200
    assert client.get("/api/v1/admin/roles", headers=sa_h).status_code == 200

    # 4. Auditor is strictly read-only: cannot calculate close run, propose rule, or resolve exception
    aud_tok = _login("auditor.compliance")["session_token"]
    aud_h = {"Authorization": f"Bearer {aud_tok}"}
    assert client.post("/api/v1/close/runs", headers=aud_h, json={"period": "2025-12"}).status_code == 403
    assert client.post("/api/v1/exceptions", headers=aud_h, json={"period": "2025-12", "category": "T", "title": "x", "detail": "y"}).status_code == 403
    assert client.get("/api/v1/audit/events", headers=aud_h).status_code == 200
    assert client.get("/api/v1/country/bridge?period=2025-12", headers=aud_h).status_code == 200


def test_data_level_country_and_plant_scope_isolation() -> None:
    # Indonesia Finance Controller strictly isolated to ID / DEMO-E-ID
    id_tok = _login("controller.id")["session_token"]
    id_h = {"Authorization": f"Bearer {id_tok}"}

    # Authorized ID query succeeds and returns ONLY ID rows
    ok_cty = client.get("/api/v1/country/bridge?period=2025-12", headers=id_h)
    assert ok_cty.status_code == 200
    rows = ok_cty.json()["country_rows"]
    assert len(rows) >= 1
    assert all(r["country"] == "ID" for r in rows)

    # Querying NL or TH via URL param is rejected 403!
    assert client.get("/api/v1/country/bridge?period=2025-12&country=NL", headers=id_h).status_code == 403
    assert client.get("/api/v1/variance/summary?period=2025-12&entity_id=DEMO-E-NL", headers=id_h).status_code == 403

    # Export CSV respects ID scope (does not leak NL/TH/US entity rows)
    csv_id = client.get("/api/v1/reports/export?period=2025-12&fmt=csv", headers=id_h)
    assert csv_id.status_code == 200
    assert "DEMO-E-ID" in csv_id.text
    assert "DEMO-E-NL" not in csv_id.text
    assert "DEMO-E-TH" not in csv_id.text

    # AI Assistant enforces ID scope and blocks NL queries
    ai_blocked = client.post(
        "/api/v1/intelligence/ask",
        headers=id_h,
        json={"question": "What is Netherlands profit in December?", "period": "2025-12"},
    )
    assert ai_blocked.status_code == 200
    assert ai_blocked.json()["mode"] == "RBAC_BLOCKED"

    # Plant Controller strictly scoped to DEMO-P-ID1, DEMO-P-ID2
    pl_tok = _login("plant.id1")["session_token"]
    pl_h = {"Authorization": f"Bearer {pl_tok}"}
    assert client.get("/api/v1/variance/summary?period=2025-12&plant_id=DEMO-P-TH1", headers=pl_h).status_code == 403
    ok_pl = client.get("/api/v1/variance/summary?period=2025-12&plant_id=DEMO-P-ID1", headers=pl_h)
    assert ok_pl.status_code == 200


def test_workspace_switcher_only_permits_assigned_roles() -> None:
    # Dual-role user multi.leader can switch between Regional Finance Director and TP/Tax Specialist
    ml_login = _login("multi.leader")
    ml_h = {"Authorization": f"Bearer {ml_login['session_token']}"}
    sw_ok = client.post("/api/v1/auth/switch-workspace", headers=ml_h, json={"target_role": "Transfer Pricing & Tax Specialist"})
    assert sw_ok.status_code == 200
    assert sw_ok.json()["actor"]["active_role"] == "Transfer Pricing & Tax Specialist"

    # Switching to unassigned CFO role is strictly rejected 403!
    sw_bad = client.post("/api/v1/auth/switch-workspace", headers=ml_h, json={"target_role": "Chief Financial Officer"})
    assert sw_bad.status_code == 403


def test_progressive_disclosure_workspace_endpoints() -> None:
    cfo_h = {"Authorization": f"Bearer {_login('cfo.global')['session_token']}"}
    ws = client.get("/api/v1/intelligence/workspace?period=2025-12", headers=cfo_h)
    assert ws.status_code == 200
    data = ws.json()
    assert len(data["level1_understand"]["kpis"]) <= 4
    ai = data["level1_understand"]["ai_insight"]
    assert all(k in ai for k in ("finding", "business_significance", "supporting_evidence", "assumptions", "uncertainty_or_missing_info", "recommended_action"))
    assert data["level1_understand"]["financial_assurance"]["net_to_zero_verified"] is True

    ask = client.post(
        "/api/v1/intelligence/ask",
        headers=cfo_h,
        json={"question": "Why did Indonesia profitability decrease?", "period": "2025-12", "active_page": "overview"},
    )
    assert ask.status_code == 200
    assert "finding" in ask.json()["structured_response"]


def test_proactive_triggers_domain_overviews_and_workflow_gates() -> None:
    tax_h = {"Authorization": f"Bearer {_login('tax.specialist')['session_token']}"}
    sc_h = {"Authorization": f"Bearer {_login('supply.manager')['session_token']}"}
    fc_h = {"Authorization": f"Bearer {_login('controller.id')['session_token']}"}
    cfo_h = {"Authorization": f"Bearer {_login('cfo.global')['session_token']}"}

    # Proactive triggers & domain overviews return real DB-derived summaries
    trg = client.get("/api/v1/workflows/triggers?period=2025-12", headers=cfo_h)
    assert trg.status_code == 200
    assert trg.json()["trigger_count"] >= 1

    # Indonesia controller only sees ID triggers & never triggers 403 error on own scope
    fc_trg = client.get("/api/v1/workflows/triggers?period=2025-12", headers=fc_h)
    assert fc_trg.status_code == 200
    assert client.get("/api/v1/workflows/triggers?period=2025-12&country=NL", headers=fc_h).status_code == 403

    assert client.get("/api/v1/tax/overview?period=2025-12", headers=tax_h).status_code == 200
    assert client.get("/api/v1/supply-chain/overview?period=2025-12", headers=sc_h).status_code == 200
    cfo_ov = client.get("/api/v1/cfo/overview?period=2025-12", headers=cfo_h)
    assert cfo_ov.status_code == 200
    cfo_j = cfo_ov.json()
    assert len(cfo_j["kpis"]) == 4
    assert [k["id"] for k in cfo_j["kpis"]] == [
        "group_operating_profit",
        "external_customs_duties",
        "inventory_transit_exposure",
        "optimization_benefit",
    ]
    assert cfo_j["net_to_zero_verified"] is True
    assert "Indonesia" in cfo_j["executive_brief"]["headline"]
    assert len(cfo_j["requires_attention"]) <= 3
    assert cfo_j["assurance_summary"]["group_reconciliation_label"] == "Group reconciliation verified"

    # Country filter & currency conversion update briefing & KPIs deterministically
    cfo_nl = client.get("/api/v1/cfo/overview?period=2025-12&country=NL&currency=IDR", headers=cfo_h)
    assert cfo_nl.status_code == 200
    assert cfo_nl.json()["currency"] == "IDR"
    assert "Netherlands" in cfo_nl.json()["executive_brief"]["headline"]

    # Create isolated cross-role Workflow C handoff to test mandatory gates idempotently
    hf = client.post(
        "/api/v1/workflows/handoff",
        headers=sc_h,
        json={
            "workflow_type": "WORKFLOW_C",
            "title": "Test Flow Optimization Gate",
            "target_role": "Finance Controller",
            "period": "2025-12",
            "country": "ALL",
            "summary": "Verify specialist gate enforcement before executive approval.",
        },
    )
    assert hf.status_code == 200
    wf_id = hf.json()["workflow_id"]

    # Workflow gate: Non-CFO cannot execute executive APPROVE (403)
    assert client.post(f"/api/v1/workflows/items/{wf_id}/act", headers=tax_h, json={"action": "APPROVE"}).status_code == 403

    # CFO cannot approve before Tax & Finance complete validations (409)
    blocked = client.post(f"/api/v1/workflows/items/{wf_id}/act", headers=cfo_h, json={"action": "APPROVE"})
    assert blocked.status_code == 409

    # Finance & Tax validate -> CFO approves cleanly (200)
    assert client.post(f"/api/v1/workflows/items/{wf_id}/act", headers=fc_h, json={"action": "VALIDATE_FINANCE"}).status_code == 200
    tax_val = client.post(
        f"/api/v1/workflows/items/{wf_id}/act",
        headers=tax_h,
        json={"action": "VALIDATE_TAX", "comment": "Verified customs tariff & arm's-length documentation."},
    )
    assert tax_val.status_code == 200
    assert tax_val.json()["gates_ready_for_executive"] is True

    cfo_ok = client.post(
        f"/api/v1/workflows/items/{wf_id}/act",
        headers=cfo_h,
        json={"action": "APPROVE", "comment": "Approved after full Tax, Finance, and Supply Chain sign-off."},
    )
    assert cfo_ok.status_code == 200
    assert cfo_ok.json()["status"] == "APPROVED"
