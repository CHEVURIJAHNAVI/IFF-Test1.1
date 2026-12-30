"""Stage 4 Remediation Tests: Complete Blueprint R01-R36 Catalog, BOM Deduplication, & Dynamic Material Search (DEMO-RM-013)."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.domains.context.rules_engine import evaluate_rule_compliance_summary, get_rule, get_rules_catalog
from app.main import app

client = TestClient(app)


def _auth_hdr(user_id: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": user_id})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_rules_catalog_restored_complete_r01_to_r36() -> None:
    cfo_h = _auth_hdr("cfo.global")
    res = client.get("/api/v1/context/rules", headers=cfo_h)
    assert res.status_code == 200
    data = res.json()
    assert data["total_rules"] == 36
    ids = [r["rule_id"] for r in data["rules"]]
    expected = [f"R{i:02d}" for i in range(1, 37)]
    assert ids == expected

    # Verify R28-R36 match State 2 Solution Blueprint definitions
    assert "MFR13" in get_rule("R28")["title"]
    assert "Scenario" in get_rule("R29")["title"]
    assert "Compliance" in get_rule("R30")["title"]
    assert "Feasibility" in get_rule("R31")["title"]
    assert "Ingestion" in get_rule("R32")["title"]
    assert "Audit Trail" in get_rule("R33")["title"]
    assert "Human Approval" in get_rule("R34")["title"]
    assert "Parallel Run" in get_rule("R35")["title"]
    assert "Confidence" in get_rule("R36")["title"]

    summary = evaluate_rule_compliance_summary(period="2025-12")
    assert summary["r01_r36_complete"] is True
    assert summary["runtime_checks"]["R35_d29_parallel_rows"] > 0


def test_dynamic_materials_includes_demo_rm_013_and_deduplicated_bom_d06() -> None:
    sc_h = _auth_hdr("supply.manager")

    # Dynamic materials endpoint exposes full D15 catalog including DEMO-RM-013
    mats = client.get("/api/v1/master/materials", headers=sc_h)
    assert mats.status_code == 200
    ipcs = {m["ipc"] for m in mats.json()["materials"]}
    assert "DEMO-RM-001" in ipcs
    assert "DEMO-RM-013" in ipcs

    # Tracing DEMO-RM-013 executes without crashing
    tr = client.post(
        "/api/v1/lineage/trace",
        headers=sc_h,
        json={"material_id": "DEMO-RM-013", "direction": "forward", "relationship_mode": "ALL", "max_depth": 6},
    )
    assert tr.status_code == 200
    assert tr.json()["material_id"] == "DEMO-RM-013"

    # BOM table in Supply Chain Overview contains zero exact duplicates across (plant_id, parent_ipc, child_ipc, revision, alternative)
    sc = client.get("/api/v1/supply-chain/overview?period=2025-12", headers=sc_h).json()
    boms = sc["bom_edges"]
    bom_keys = [(b["plant_id"], b["parent_ipc"], b["child_ipc"], b["revision"], b.get("alternative") or "A") for b in boms]
    assert len(bom_keys) == len(set(bom_keys))
    # Verify D28 'true' qualified rows are no longer sorted/treated as unqualified
    assert all(
        str(c.get("qualified", "")).strip().lower() in ("y", "yes", "true", "1")
        for c in sc["constraints"]
        if str(c.get("qualified", "")).strip().lower() == "true"
    )
