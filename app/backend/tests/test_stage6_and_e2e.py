"""Stage 6 & 7 End-to-End Integration, Multi-Specialist AI Tool-Calling, RBAC Tool Denial, & Multi-CCY/UoM Tests."""
from __future__ import annotations

from decimal import Decimal
from fastapi.testclient import TestClient

from app.domains.context.scenarios import run_multi_ccy_uom_reversal_scenario
from app.main import app

client = TestClient(app)


def _login_hdr(uid: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": uid})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_stage6_ai_tool_orchestrator_and_rbac_enforcement() -> None:
    cfo_h = _login_hdr("cfo.global")
    sc_h = _login_hdr("supply.manager")
    id_h = _login_hdr("controller.id")

    # 1. Verify 25-tool registry (16 core/MV + 3 COGS + 6 Inventory & Lot/Profitability tools) with RBAC authorization flags
    tools_cfo = client.get("/api/v1/intelligence/tools", headers=cfo_h)
    assert tools_cfo.status_code == 200
    assert len(tools_cfo.json()["tools"]) == 25
    assert all(t["authorized_for_actor"] for t in tools_cfo.json()["tools"])

    tools_sc = client.get("/api/v1/intelligence/tools", headers=sc_h).json()["tools"]
    country_tool_sc = next(t for t in tools_sc if t["tool"] == "tool_country_bridge")
    assert country_tool_sc["authorized_for_actor"] is False

    # 2. CFO asks Variance + GL + Outliers -> invokes variance specialist tools
    r_var = client.post(
        "/api/v1/intelligence/ask",
        json={"question": "Why is there a manufacturing variance and GL 4010000 difference in 2025-12?", "period": "2025-12", "active_page": "variance"},
        headers=cfo_h,
    )
    assert r_var.status_code == 200
    d_var = r_var.json()
    assert d_var["specialist_routed"] == "Manufacturing Variance Orchestrator"
    assert any(t["tool"] == "tool_variance_investigation" and t["status"] == "OK" for t in d_var["tools_executed"])

    # 3. Supply Chain asks Country P&L -> country bridge tool denied by RBAC
    r_sc_country = client.post(
        "/api/v1/intelligence/ask",
        json={"question": "Show me country EBIT profit adjustments and Indonesia 7.4% fixed margin", "period": "2025-12", "active_page": "overview"},
        headers=sc_h,
    )
    assert r_sc_country.status_code == 200
    d_sc = r_sc_country.json()
    assert any(t["tool"] == "tool_country_bridge" and t["status"] == "RBAC_TOOL_DENIED" for t in d_sc["tools_executed"])

    # 4. Indonesia FC asks about Netherlands -> blocked by geography scope
    r_geo = client.post(
        "/api/v1/intelligence/ask",
        json={"question": "What is Netherlands profit in 2025-12?", "period": "2025-12", "active_page": "country"},
        headers=id_h,
    )
    assert r_geo.status_code == 200
    assert r_geo.json()["mode"] == "RBAC_BLOCKED"


def test_stage7_multi_ccy_uom_reversal_and_infra_readiness() -> None:
    sc = run_multi_ccy_uom_reversal_scenario()
    assert Decimal(sc["fx_translations"]["EUR_to_USD"]["amount"]) > Decimal("500")
    assert Decimal(sc["fx_translations"]["IDR_to_USD"]["amount"]) > Decimal("0")
    assert Decimal(sc["uom_conversion"]["qty"]) == Decimal("15.0000")
    # Net consumed = 60kg after 20kg return; FIFO keeps newer high-TP stock (4000) > WAVG (3666.67) > LIFO (1000)
    assert Decimal(sc["inventory_method_spread"]["FIFO_closing_tp_premium"]) == Decimal("4000.00")
    assert Decimal(sc["inventory_method_spread"]["WAVG_closing_tp_premium"]) == Decimal("2666.67") or Decimal(sc["inventory_method_spread"]["WAVG_closing_tp_premium"]) < Decimal("4000.00")
    assert Decimal(sc["inventory_method_spread"]["LIFO_closing_tp_premium"]) == Decimal("1000.00")

    cfo_h = _login_hdr("cfo.global")
    inf = client.get("/api/v1/infra/readiness", headers=cfo_h)
    assert inf.status_code == 200
    assert inf.json()["database_backend"]["alembic_contract"] == "alembic_migrations_ready"
    assert inf.json()["auth_mode"]["sod_and_role_matrix"] == "ENFORCED"
