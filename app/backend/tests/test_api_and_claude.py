"""API endpoint tests and Claude tool-calling + fallback tests."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_and_overview_endpoints():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["datasets_loaded"] == 23

    ov = client.get("/api/overview")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["total_countries"] == 7
    assert ov_data["active_countries"] == 6
    assert ov_data["total_materials"] == 11
    assert ov_data["active_materials"] == 11
    assert len(ov_data["recent_transfer_price_changes"]) == 12


def test_materials_and_source_record_endpoints():
    r = client.get("/api/materials", params={"search": "Citrus"})
    assert r.status_code == 200
    assert any(m["material_id"] == "RM001" for m in r.json())

    r_detail = client.get("/api/materials/RM001")
    assert r_detail.status_code == 200
    assert len(r_detail.json()["locations"]) == 2

    r_missing = client.get("/api/materials/UNKNOWN999")
    assert r_missing.status_code == 404

    r_txn = client.get("/api/transactions/IC000001")
    assert r_txn.status_code == 200
    assert r_txn.json()["transaction"]["material_id"] == "RM001"

    r_po = client.get("/api/process-orders/PO000001")
    assert r_po.status_code == 200
    assert r_po.json()["process_order"]["output_material_id"] == "IM001"


def test_trace_and_impact_api_endpoints():
    fwd = client.post(
        "/api/trace/forward",
        json={"material_id": "RM001", "node_id": "RM001::E01::P01", "direction": "forward"},
    )
    assert fwd.status_code == 200
    assert fwd.json()["summary"]["finished_products"] == 2

    bwd = client.post(
        "/api/trace/backward",
        json={"material_id": "FG001", "node_id": "FG001::E04::P04", "direction": "backward"},
    )
    assert bwd.status_code == 200
    assert bwd.json()["summary"]["raw_materials"] == 4  # RM001, RM002, RM003, RM004

    imp = client.post(
        "/api/impact-analysis",
        json={"transfer_price_id": "TP000002", "reporting_period": "all"},
    )
    assert imp.status_code == 200
    assert imp.json()["summary"]["finished_products"] == 2

    imp_bad = client.post(
        "/api/impact-analysis",
        json={"transfer_price_id": "TP999999"},
    )
    assert imp_bad.status_code == 400


def test_data_quality_and_preview_endpoints():
    dq = client.get("/api/data-quality")
    assert dq.status_code == 200
    assert dq.json()["passed"] is True
    assert dq.json()["total_datasets"] == 23

    prev = client.get("/api/data-sources/intercompany_transactions/preview", params={"limit": 5})
    assert prev.status_code == 200
    assert len(prev.json()["rows"]) == 5

    edge_recs = client.get(
        "/api/graph/edges/intercompany_transfer::RM001::E01::P01->RM001::E03::P03/records",
        params={"offset": 0, "limit": 10},
    )
    assert edge_recs.status_code == 200
    assert edge_recs.json()["total_records"] == 18
    assert edge_recs.json()["returned_records"] == 10
    assert edge_recs.json()["has_more"] is True


def test_assistant_fallback_when_unconfigured(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    r = client.post(
        "/api/assistant/chat",
        json={"message": "Which finished products depend on RM001?", "reporting_period": "all"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["mode"] == "fallback_unconfigured"
    assert "trace_forward" in data["tools_used"]
    assert "FG001" in data["relevant_materials"]
    assert "FG002" in data["relevant_materials"]
    assert len(data["supporting_records"]) >= 1
    assert data["graph_highlight"]["material_id"] == "RM001"


def test_assistant_mocked_gemini_tool_calling(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")

    tool_step = SimpleNamespace(
        type="function_call",
        id="call_1",
        name="trace_forward",
        arguments={"material_id": "RM001", "reporting_period": "all"},
    )
    resp1 = SimpleNamespace(id="inter_1", status="requires_action", steps=[tool_step], output_text=None)
    resp2 = SimpleNamespace(
        id="inter_2",
        status="completed",
        steps=[],
        output_text="RM001 (Citrus Oil 1) from USA (P01) feeds FG001 in Singapore (P04) and FG002 in Thailand (P05), supported by IC000001 and PO000001.",
    )

    mock_client = MagicMock()
    mock_client.interactions.create.side_effect = [resp1, resp2]

    with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
        r = client.post(
            "/api/assistant/chat",
            json={"message": "Which finished products depend on RM001?"},
        )
    assert r.status_code == 200
    data = r.json()
    assert data["mode"] == "gemini"
    assert data["tools_used"] == ["trace_forward"]
    assert "FG001" in data["relevant_materials"]
    assert "FG002" in data["relevant_materials"]
    assert data["graph_highlight"] is not None
    assert len(data["supporting_records"]) >= 1


def test_assistant_handles_gemini_api_failure_gracefully(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-fake-gemini-key")
    mock_client = MagicMock()
    mock_client.interactions.create.side_effect = RuntimeError("429 Rate limit exceeded")

    with patch("app.services.gemini_service.genai.Client", return_value=mock_client):
        r = client.post(
            "/api/assistant/chat",
            json={"message": "Trace raw materials for FG001"},
        )
    assert r.status_code == 200
    data = r.json()
    assert data["mode"] == "fallback_error"
    assert "trace_backward" in data["tools_used"]
    assert len(data["warnings"]) >= 1
