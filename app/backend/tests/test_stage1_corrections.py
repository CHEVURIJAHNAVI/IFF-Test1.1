"""Stage 1 Verification Tests: COGS Phase 1/2, BOM revision selection, GL $0.03 diff, and API RBAC."""
from __future__ import annotations

from decimal import Decimal
from fastapi.testclient import TestClient

from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.lineage.service import explode_bom
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.main import app

client = TestClient(app)


def _login_hdr(uid: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": uid})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_stage1_cogs_phase1_phase2_lifecycle_separation() -> None:
    res = compute_cogs_normalization(period="2025-12", persist=False)
    # Phase 1 computes non-zero ACC delta vs 2025-07..2025-09 reference period
    assert Decimal(res["phase1_acc_total"]) == Decimal("6601.59")
    assert res["input_coverage"]["estimate_rows"] == 20
    # Documented Phase 2 is strictly separated from Manufacturing Variance ($223,600.19) and Recognized Sales COGS ($73,295.35)
    assert res["phase2_consumption_total"] != "223600.19"
    lc = res["lifecycle_breakdown"]
    assert lc["production_embedded_tp_d03"] == "223600.19"
    assert lc["recognized_sold_cogs_tp_d20"] == "73295.35"
    assert lc["recognized_vs_e04_buyer_diff"] == "0.00"
    assert len(res["phase_transition_eval"]) > 0

    # Missing reference period without fallback must NOT fabricate $0.00
    earliest = compute_cogs_normalization(period="2023-01", ref_start="2025-07", ref_end="2025-09", persist=False)
    if earliest["input_coverage"]["average_cost_rows"] > 0:
        assert earliest["input_coverage"]["estimate_rows"] == 0
        assert len(earliest["missing_reference_exceptions"]) > 0


def test_stage1_bom_single_effective_revision_and_alternative() -> None:
    r2 = explode_bom(parent_ipc="DEMO-FG-001", plant_id="DEMO-P-TH1", target_qty="100", as_of_date="2025-12-31")
    assert r2["resolved_bom_revision"] == "R2"
    assert r2["resolved_alternative"] == "A"
    assert len(r2["explosion_lines"]) == 9
    assert sum(Decimal(v) for v in r2["leaf_rm_requirements"].values()) == Decimal("100.0000")

    r1 = explode_bom(parent_ipc="DEMO-FG-001", plant_id="DEMO-P-TH1", target_qty="100", as_of_date="2025-05-01")
    assert r1["resolved_bom_revision"] == "R1"
    assert sum(Decimal(v) for v in r1["leaf_rm_requirements"].values()) == Decimal("100.0000")

    # Alternative B selection on SEMI-001 produces different child mix without mixing Alt A & Alt B
    alt_b = explode_bom(parent_ipc="DEMO-SEMI-001", plant_id="DEMO-P-ID1", target_qty="10", as_of_date="2025-12-31", alternative="B")
    assert alt_b["resolved_alternative"] == "B"
    assert sum(Decimal(v) for v in alt_b["leaf_rm_requirements"].values()) == Decimal("10.0000")


def test_stage1_variance_retains_computed_vs_gl_diff() -> None:
    v = compute_period_manufacturing_variance(period="2025-12", persist=False)
    assert v["computed_total_variance"] == "255872.42"
    assert v["gl_4010000_total"] == "255872.39"
    assert v["gl_reconciliation_diff"] == "0.00"
    assert v["computed_vs_gl_diff"] == "0.03"
    assert v["computed_vs_d01_diff"] == "0.03"
    assert v["gl_reconciled"] is True


def test_stage1_api_workspace_and_inventory_rbac_hardening() -> None:
    da_h = _login_hdr("data.admin")
    sa_h = _login_hdr("sys.admin")
    fc_h = _login_hdr("controller.id")
    tax_h = _login_hdr("tax.specialist")
    sc_h = _login_hdr("supply.manager")
    cfo_h = _login_hdr("cfo.global")

    for h in (da_h, sa_h):
        assert client.get("/api/v1/inventory/summary?period=2025-12", headers=h).status_code == 403
        assert client.get("/api/v1/command-centre?period=2025-12", headers=h).status_code == 403
        assert client.get("/api/v1/cfo/overview?period=2025-12", headers=h).status_code == 403
        assert client.get("/api/v1/tax/overview?period=2025-12", headers=h).status_code == 403
        assert client.get("/api/v1/supply-chain/overview?period=2025-12", headers=h).status_code == 403

    assert client.get("/api/v1/cfo/overview?period=2025-12", headers=fc_h).status_code == 403
    assert client.get("/api/v1/tax/overview?period=2025-12", headers=fc_h).status_code == 403
    assert client.get("/api/v1/supply-chain/overview?period=2025-12", headers=fc_h).status_code == 403
    assert client.get("/api/v1/cfo/overview?period=2025-12", headers=tax_h).status_code == 403
    assert client.get("/api/v1/cfo/overview?period=2025-12", headers=sc_h).status_code == 403
    assert client.get("/api/v1/cfo/overview?period=2025-12", headers=cfo_h).status_code == 200
