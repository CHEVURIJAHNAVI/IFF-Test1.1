"""End-to-end API tests verifying SQLite-backed State 2 synthetic dataset routes."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_state2_bootstrap_and_master():
    boot = client.get("/api/state2/bootstrap")
    assert boot.status_code == 200
    data = boot.json()
    assert data["defaultPeriod"] == "2025-12"
    assert len(data["periods"]) >= 36
    assert "DEMO-E-NL" in data["entities"]
    assert "DEMO-P-ID1" in data["plants"]
    assert data["metrics"]["total_rows"] == 274443

    master = client.get("/api/state2/master")
    assert master.status_code == 200
    m = master.json()
    assert len(m["imports"]) == 55
    assert len(m["materials"]) == 195
    assert len(m["entities"]) == 8
    assert m["validationSummary"]["passed"] == 235
    assert m["validationSummary"]["failed"] == 0


def test_state2_close_flow_pricing_finance_inventory_optimization_country():
    close = client.get("/api/state2/close?period=2025-12")
    assert close.status_code == 200
    cj = close.json()
    assert cj["kpis"]["sourcesLoaded"] == 55
    assert len(cj["stages"]) == 8
    assert len(cj["trend"]) == 6

    flow = client.get("/api/state2/flow?period=2025-12&material=DEMO-RM-001")
    assert flow.status_code == 200
    fj = flow.json()
    assert fj["nxNodeCount"] > 0
    assert len(fj["nodes"]) >= 4
    assert len(fj["edges"]) >= 3
    assert len(fj["bomTree"]) >= 1
    assert len(fj["transactions"]) >= 1

    mat = client.get("/api/state2/material/DEMO-RM-001")
    assert mat.status_code == 200
    assert "DEMO-RM-001" in mat.json()["title"]

    pricing = client.get("/api/state2/pricing?period=2025-12&country=Netherlands")
    assert pricing.status_code == 200
    pj = pricing.json()
    assert len(pj["tpMaster"]) > 0
    assert all(r["selling"] == "DEMO-E-NL" for r in pj["tpMaster"])

    finance = client.get("/api/state2/finance?period=2025-12")
    assert finance.status_code == 200
    assert len(finance.json()["impactDetail"]) == 5
    assert len(finance.json()["varianceDrivers"]) > 0

    inv = client.get("/api/state2/inventory?period=2025-12")
    assert inv.status_code == 200
    ij = inv.json()
    assert len(ij["batches"]) > 0
    assert len(ij["movements"]) > 0

    opt = client.get("/api/state2/optimization?period=2025-12")
    assert opt.status_code == 200
    assert len(opt.json()["routeRows"]) == 10

    cty = client.get("/api/state2/country?period=2025-12")
    assert cty.status_code == 200
    assert len(cty.json()["perfRows"]) == 5
    assert len(cty.json()["groupRecon"]) == 4
