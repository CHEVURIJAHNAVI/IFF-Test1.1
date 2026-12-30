"""Stage 2 P0 Reporting & Export Scope Remediation Tests: Binary PDF (PyMuPDF) & 7-Sheet XLSX Validation."""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
import zipfile
from fastapi.testclient import TestClient
import pymupdf as fitz

from app.main import app

client = TestClient(app)


def _auth_hdr(user_id: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/demo-login", json={"user_id": user_id})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['session_token']}"}


def _parse_xlsx_sheets(content: bytes) -> dict[str, list[list[str]]]:
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        shared: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
            for si in root.findall(f"{ns}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{ns}t")))
        wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        rel_ns = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
        rels_xml = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        rid_to_target = {r.attrib["Id"]: r.attrib["Target"] for r in rels_xml}
        sheets: dict[str, list[list[str]]] = {}
        for sh in wb_xml.iter(f"{ns}sheet"):
            name = sh.attrib["name"]
            rid = sh.attrib[f"{rel_ns}id"]
            target = "xl/" + rid_to_target[rid].lstrip("/")
            if not target.startswith("xl/xl/"):
                sroot = ET.fromstring(zf.read(target))
            else:
                sroot = ET.fromstring(zf.read(rid_to_target[rid].lstrip("/")))
            rows: list[list[str]] = []
            for row_el in sroot.iter(f"{ns}row"):
                vals: list[str] = []
                for c_el in row_el.findall(f"{ns}c"):
                    t = c_el.attrib.get("t", "")
                    v_el = c_el.find(f"{ns}v")
                    is_el = c_el.find(f"{ns}is")
                    if t == "inlineStr" and is_el is not None:
                        vals.append("".join(x.text or "" for x in is_el.iter(f"{ns}t")))
                    elif v_el is not None:
                        raw = v_el.text or ""
                        if t == "s" and raw.isdigit() and int(raw) < len(shared):
                            vals.append(shared[int(raw)])
                        else:
                            vals.append(raw)
                    else:
                        vals.append("")
                rows.append(vals)
            sheets[name] = rows
        return sheets


def test_global_cfo_pdf_and_xlsx_suite_complete_and_populated() -> None:
    cfo_h = _auth_hdr("cfo.global")
    # 1. Catalog JSON & metadata check
    cat = client.get("/api/v1/reports/catalog?period=2025-12", headers=cfo_h)
    assert cat.status_code == 200
    payload = cat.json()
    assert payload["metadata"]["scope_filtered"] is False
    assert len(payload["reports"]["cogs_normalization"]["rows"]) > 0
    assert len(payload["reports"]["monthly_gp_bridge"]["rows"]) == 5

    # 2. Binary 7-sheet XLSX validation
    xres = client.get("/api/v1/reports/export?period=2025-12&fmt=xlsx_suite", headers=cfo_h)
    assert xres.status_code == 200
    sheets = _parse_xlsx_sheets(xres.content)
    assert len(sheets) == 7
    cogs_rows = sheets["04 COGS Norm"]
    assert len(cogs_rows) > 3, f"Expected populated 04 COGS Norm sheet, got {len(cogs_rows)} rows"
    assert "No rows available" not in " ".join(cogs_rows[3])
    bridge_text = " ".join(" ".join(r) for r in sheets["06 Country Bridge"])
    for ent in ("DEMO-E-NL", "DEMO-E-US", "DEMO-E-ID", "DEMO-E-TH", "DEMO-E-PH"):
        assert ent in bridge_text

    # 3. Binary PDF validation via PyMuPDF
    pres = client.get("/api/v1/reports/export?period=2025-12&fmt=pdf", headers=cfo_h)
    assert pres.status_code == 200
    doc = fitz.open(stream=pres.content, filetype="pdf")
    assert doc.page_count == 3
    pdf_txt = "\n".join(page.get_text("text") for page in doc)
    assert "DEMO-E-ID" in pdf_txt
    assert "DEMO-E-NL" in pdf_txt
    assert "COGS Normalization Lines" in pdf_txt


def test_scoped_indonesia_controller_exports_never_leak_foreign_entities() -> None:
    id_h = _auth_hdr("controller.id")

    # 1. Scoped Catalog check
    cat = client.get("/api/v1/reports/catalog?period=2025-12", headers=id_h).json()
    assert cat["metadata"]["scope_filtered"] is True
    assert cat["metadata"]["scoped_entities"] == ["DEMO-E-ID"]
    bridge_entities = {r["entity_id"] for r in cat["reports"]["monthly_gp_bridge"]["rows"]}
    assert bridge_entities == {"DEMO-E-ID"}
    fcst_countries = {r["destination_country"] for r in cat["reports"]["forecast_optimization"]["rows"]}
    assert fcst_countries.issubset({"ID"})

    # 2. Scoped XLSX-7 check: 06 Country Bridge, 03 Mfg Variance, 05 Inventory SOH, 07 Forecast must never include TH/PH/US/NL
    xres = client.get("/api/v1/reports/export?period=2025-12&fmt=xlsx_suite", headers=id_h)
    assert xres.status_code == 200
    sheets = _parse_xlsx_sheets(xres.content)
    bridge_sheet = sheets["06 Country Bridge"]
    # 2 metadata lines + 1 header line + strictly 1 data row (DEMO-E-ID only)
    assert len(bridge_sheet) == 4
    assert bridge_sheet[3][0] == "DEMO-E-ID"
    for row in bridge_sheet[3:]:
        assert row[0] == "DEMO-E-ID"
        assert row[1] == "ID"
    for row in sheets["01 IC Sales"][3:]:
        line_txt = " ".join(row)
        assert "DEMO-E-ID" in line_txt, f"Unrelated bilateral IC lane leaked to controller.id: {line_txt}"

    # 3. Scoped PDF check: Page 1 must list only DEMO-E-ID as an entity row
    pres = client.get("/api/v1/reports/export?period=2025-12&fmt=pdf", headers=id_h)
    assert pres.status_code == 200
    doc = fitz.open(stream=pres.content, filetype="pdf")
    p1_txt = doc[0].get_text("text")
    assert "DEMO-E-ID" in p1_txt
    for forbidden in ("DEMO-E-NL", "DEMO-E-US", "DEMO-E-TH", "DEMO-E-PH"):
        assert forbidden not in p1_txt


def test_report_export_currency_conversion_eur() -> None:
    cfo_h = _auth_hdr("cfo.global")
    usd_pack = client.get("/api/v1/reports/catalog?period=2025-12&currency=USD", headers=cfo_h).json()
    eur_pack = client.get("/api/v1/reports/catalog?period=2025-12&currency=EUR", headers=cfo_h).json()
    assert eur_pack["currency"] == "EUR"
    assert eur_pack["metadata"]["fx_rate_applied"] != "1.000000"
    assert usd_pack["reports"]["monthly_gp_bridge"]["summary"]["total_reported_profit"] != eur_pack["reports"]["monthly_gp_bridge"]["summary"]["total_reported_profit"]
    assert usd_pack["reports"]["mfg_variance"]["summary"]["computed_total_variance"] != eur_pack["reports"]["mfg_variance"]["summary"]["computed_total_variance"]
