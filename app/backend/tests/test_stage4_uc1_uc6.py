"""Stage 4 Verification Tests: E01 Entity Resolution, Dynamic IC Change Scan, Variance Anomalies, Comprehensive Triggers & 7 Reports/PDF/XLSX."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.domains.finance.variance_engine import detect_variance_anomalies
from app.domains.master.service import detect_dynamic_ic_changes, resolve_erp_identity_candidates
from app.domains.reporting.report_suite import build_seven_reports_payload
from app.domains.reporting.service import generate_export_bytes
from app.main import app

client = TestClient(app)


def _login_hdr(uid: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": uid})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_stage4_e01_entity_resolution_and_dynamic_ic_scan() -> None:
    res = resolve_erp_identity_candidates(source_keys=["DEMO-RM-001", "DEMO_RM_001_ALT", "UNKNOWN-XYZ-999"])
    assert res["total_e01_mappings"] >= 146
    assert res["results"][0]["classification"] == "EXACT_APPROVED"
    assert res["results"][0]["requires_human_review"] is False
    # Fuzzy candidate requires human signoff
    assert res["results"][1]["canonical_id"] == "DEMO-RM-001"
    assert res["results"][1]["requires_human_review"] is True
    assert res["results"][2]["requires_human_review"] is True

    ic = detect_dynamic_ic_changes(period="2025-12")
    assert ic["active_ic_lanes_count"] > 0


def test_stage4_variance_statistical_anomaly_detector() -> None:
    anom = detect_variance_anomalies(period="2025-12", z_threshold=2.0, top_k=10)
    assert anom["evaluated_lines"] > 0
    assert anom["anomaly_count"] > 0
    assert anom["anomalies"][0]["anomaly_score"] >= 2.0
    assert len(anom["anomalies"][0]["drivers"]) > 0


def test_stage4_comprehensive_triggers_seven_reports_and_pdf_export() -> None:
    pack = build_seven_reports_payload(period="2025-12")
    assert len(pack["report_catalog"]) == 7
    for key in (
        "ic_sales",
        "rm_to_fg_flow",
        "mfg_variance",
        "cogs_normalization",
        "inventory_normalization",
        "monthly_gp_bridge",
        "forecast_optimization",
    ):
        assert key in pack["reports"]

    pdf_out = generate_export_bytes(period="2025-12", fmt="pdf")
    assert pdf_out["media_type"] == "application/pdf"
    assert pdf_out["content_bytes"].startswith(b"%PDF")

    xlsx7 = generate_export_bytes(period="2025-12", fmt="xlsx_suite")
    assert xlsx7["filename"].endswith(".xlsx")
    assert xlsx7["content_bytes"][:2] == b"PK"

    cfo_h = _login_hdr("cfo.global")
    tr = client.get("/api/v1/workflows/triggers/comprehensive?period=2025-12", headers=cfo_h)
    assert tr.status_code == 200
    assert tr.json()["trigger_count"] >= 6

    cat = client.get("/api/v1/reports/catalog?period=2025-12", headers=cfo_h)
    assert cat.status_code == 200
    assert len(cat.json()["report_catalog"]) == 7
