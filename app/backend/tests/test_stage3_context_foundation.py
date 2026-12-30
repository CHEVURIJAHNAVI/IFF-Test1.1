"""Stage 3 Verification Tests: Shared Context Foundation (Semantic Model, Governed Query, Rules/R27, Knowledge Graph, CK13N, Hybrid RAG, CSV/XLSX Ingestion)."""
from __future__ import annotations

import io
from decimal import Decimal
import xlsxwriter
from fastapi.testclient import TestClient

from app.domains.context.hybrid_rag import hybrid_retrieve_context
from app.domains.context.ingestion_adapters import parse_and_validate_upload
from app.domains.context.knowledge_graph import (
    build_unified_knowledge_graph,
    ck13n_cost_component_drilldown,
    trace_financial_lineage,
)
from app.domains.context.rules_engine import enforce_non_summation_guard
from app.domains.context.semantic_model import (
    convert_currency,
    convert_uom,
    execute_governed_semantic_query,
    get_semantic_model_catalog,
)
from app.main import app

client = TestClient(app)


def _login_hdr(uid: str) -> dict:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": uid})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_stage3_semantic_catalog_fx_uom_and_governed_query() -> None:
    cat = get_semantic_model_catalog()
    assert cat["total_entities"] == 40
    assert len(cat["governed_metrics"]) >= 7

    # FX conversion USD -> EUR & IDR via D18_fx_rate
    fx_eur = convert_currency(amount="1000.00", from_currency="USD", to_currency="EUR", period="2025-12")
    assert Decimal(fx_eur["amount"]) != Decimal("1000.00")
    assert Decimal(fx_eur["rate"]) > Decimal("0")

    # UoM conversion G <-> KG via E02_uom_conversion & fail-closed on unconfigured pair
    uom_kg = convert_uom(qty="2500", material_id="DEMO-RM-001", from_uom="G", to_uom="KG")
    assert Decimal(uom_kg["qty"]) == Decimal("2.5000")
    try:
        convert_uom(qty="10", material_id="DEMO-RM-001", from_uom="GAL", to_uom="KG")
        assert False, "Should fail on unconfigured UoM pair"
    except ValueError:
        pass

    # Governed metric query + FX translation
    q = execute_governed_semantic_query(metric_id="variance_total", period="2025-12", target_currency="EUR")
    assert q["value_usd"] == "255872.42"
    assert q["currency"] == "EUR"
    assert Decimal(q["value"]) != Decimal("255872.42")


def test_stage3_rules_r27_guard_and_knowledge_graph_ck13n() -> None:
    guard_fail = enforce_non_summation_guard(["variance_total", "cogs_phase2", "soh_tp_reserve"])
    assert guard_fail["allowed_summation"] is False
    assert guard_fail["rule_id"] == "R27"

    guard_ok = enforce_non_summation_guard(["cogs_phase2", "external_duties"])
    assert guard_ok["allowed_summation"] is True

    kg = build_unified_knowledge_graph(period="2025-12")
    assert kg["node_count"] >= 40
    assert kg["backing_tables"]["E05_lineage_evidence_total"] >= 8000
    assert kg["backing_tables"]["X_recognition_link_total"] >= 20000

    lin = trace_financial_lineage(target_id="DEMO-RM-001", period="2025-12")
    assert lin["total_provenance_links"] > 0

    ck = ck13n_cost_component_drilldown(parent_ipc="DEMO-FG-001", plant_id="DEMO-P-TH1", period="2025-12")
    assert Decimal(ck["standard_cost_total_per_unit"]) > Decimal("0")
    assert len(ck["level_1_components"]) > 0
    assert len(ck["sub_assembly_breakdowns"]) > 0


def test_stage3_hybrid_rag_rbac_and_xlsx_csv_ingestion() -> None:
    # Finance/Tax retrieves FINANCE_TAX D24 policy clauses; Supply Chain excludes restricted FINANCE_TAX clauses
    rag_tax = hybrid_retrieve_context(query="NL ID markup pricing FIFO historical batch", top_k=5, persona_key="tax_specialist")
    rag_sc = hybrid_retrieve_context(query="NL ID markup pricing FIFO historical batch", top_k=5, persona_key="supply_chain")
    assert len(rag_tax["results"]) > 0
    assert any(r["doc_type"] == "POLICY_CLAUSE" for r in rag_tax["results"])
    assert all(r["access_scope"] != "FINANCE_TAX" for r in rag_sc["results"])

    # Real OOXML .xlsx upload & schema validation
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    ws = wb.add_worksheet("ZPR_VARIANCE")
    headers = ["variance_id", "order_id", "plant_id", "material_id", "period", "variance_amount"]
    ws.write_row(0, 0, headers)
    ws.write_row(1, 0, ["V-1", "O-1", "DEMO-P-ID1", "DEMO-RM-001", "2025-12", "123.45"])
    ws.write_row(2, 0, ["V-2", "", "DEMO-P-ID1", "DEMO-RM-001", "2025-12", "50.00"])  # missing order_id -> quarantined
    wb.close()

    ing = parse_and_validate_upload(
        filename="variance_extract.xlsx",
        file_bytes=buf.getvalue(),
        adapter_id="SAP_ZPR_VARIANCE",
        persist_quarantine=False,
    )
    assert ing["total_rows"] == 2
    assert ing["valid_row_count"] == 1
    assert ing["quarantined_count"] == 1
    assert ing["sheets_detected"] == ["ZPR_VARIANCE"]

    # End-to-end API route smoke check
    cfo_h = _login_hdr("cfo.global")
    assert client.get("/api/v1/context/semantic-model", headers=cfo_h).status_code == 200
    assert client.post("/api/v1/context/rag-search", json={"query": "R27 non-summation FIFO", "top_k": 3}, headers=cfo_h).status_code == 200
    assert client.post("/api/v1/context/ck13n-drilldown", json={"parent_ipc": "DEMO-FG-001", "plant_id": "DEMO-P-TH1"}, headers=cfo_h).status_code == 200
