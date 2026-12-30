"""Central Ingestion Adapters: CSV & OOXML .xlsx Parser, Schema Validation, Quarantine, & SAP Extract Contracts."""
from __future__ import annotations

import csv
import io
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection

# Explicit SAP & future integration extract contracts (simulated/offline in POC & synthetic Enterprise DB)
SAP_EXTRACT_CONTRACTS: List[Dict[str, Any]] = [
    {"adapter_id": "SAP_ZPR_VARIANCE", "tcode": "ZPR_VARIANCE", "target_table": "D01_manufacturing_variance", "required_columns": ["variance_id", "order_id", "plant_id", "material_id", "period", "variance_amount"], "mode": "SYNTHETIC_EXTRACT_FILE_CONTRACT"},
    {"adapter_id": "SAP_KE24", "tcode": "KE24", "target_table": "D20_sales_billing_line", "required_columns": ["billing_id", "entity_id", "fg_ipc", "qty", "net_revenue", "period"], "mode": "SYNTHETIC_EXTRACT_FILE_CONTRACT"},
    {"adapter_id": "SAP_MB51", "tcode": "MB51", "target_table": "D22_inventory_movement", "required_columns": ["movement_id", "ipc", "plant_id", "movement_type", "signed_qty", "period"], "mode": "SYNTHETIC_EXTRACT_FILE_CONTRACT"},
    {"adapter_id": "SAP_ME2N", "tcode": "ME2N", "target_table": "D04_purchase_price_history", "required_columns": ["po_id", "buyer_plant", "ipc", "qty", "unit_price", "receipt_date"], "mode": "SYNTHETIC_EXTRACT_FILE_CONTRACT"},
    {"adapter_id": "SAP_COR3", "tcode": "COR3", "target_table": "D03_process_order_component", "required_columns": ["order_id", "plant_id", "output_ipc", "component_ipc", "actual_qty"], "mode": "SYNTHETIC_EXTRACT_FILE_CONTRACT"},
    {"adapter_id": "SAP_CK13N", "tcode": "CK13N", "target_table": "D05_cost_estimate_component", "required_columns": ["estimate_id", "plant_id", "parent_ipc", "component_ipc", "amount"], "mode": "SYNTHETIC_EXTRACT_FILE_CONTRACT"},
    {"adapter_id": "SAP_VF04_MFR13", "tcode": "MFR13 / VF04", "target_table": "D13_intercompany_bill_line", "required_columns": ["bill_id", "seller_entity", "buyer_entity", "ipc", "net_value", "period"], "mode": "SYNTHETIC_EXTRACT_FILE_CONTRACT"},
    {"adapter_id": "FUTURE_SAP_RFC", "tcode": "RFC_READ_TABLE", "target_table": "ALL", "required_columns": [], "mode": "INTERFACE_CONTRACT_ONLY_NO_LIVE_SAP"},
    {"adapter_id": "FUTURE_SFTP_BATCH", "tcode": "SFTP_DROP", "target_table": "ALL", "required_columns": [], "mode": "INTERFACE_CONTRACT_ONLY_NO_LIVE_SERVER"},
    {"adapter_id": "FUTURE_SAP_BW", "tcode": "BW_INFOCUBE", "target_table": "D23_financial_reporting", "required_columns": [], "mode": "INTERFACE_CONTRACT_ONLY_NO_LIVE_SAP"},
]


def _col_ref_to_idx(ref: str) -> int:
    col = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in col:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def parse_xlsx_bytes(data: bytes) -> Dict[str, List[Dict[str, Any]]]:
    """Pure-stdlib OOXML .xlsx parser supporting multiple worksheets cleanly without external openpyxl."""
    sheets_out: Dict[str, List[Dict[str, Any]]] = {}
    with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root:
                parts = [t.text or "" for t in si.iter() if t.tag.endswith("}t") or t.tag == "t"]
                shared_strings.append("".join(parts))

        # Map workbook sheet names if workbook.xml present
        sheet_names: List[str] = []
        if "xl/workbook.xml" in zf.namelist():
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            for elem in wb_root.iter():
                if elem.tag.endswith("}sheet") or elem.tag == "sheet":
                    if elem.attrib.get("name"):
                        sheet_names.append(elem.attrib["name"])

        ws_paths = sorted(p for p in zf.namelist() if p.startswith("xl/worksheets/sheet") and p.endswith(".xml"))
        for idx, ws_path in enumerate(ws_paths):
            sname = sheet_names[idx] if idx < len(sheet_names) else f"Sheet{idx + 1}"
            ws_root = ET.fromstring(zf.read(ws_path))
            raw_rows: List[List[str]] = []
            for row_el in ws_root.iter():
                if not (row_el.tag.endswith("}row") or row_el.tag == "row"):
                    continue
                row_vals: Dict[int, str] = {}
                max_col = -1
                for c_el in row_el:
                    if not (c_el.tag.endswith("}c") or c_el.tag == "c"):
                        continue
                    c_idx = _col_ref_to_idx(c_el.attrib.get("r", "A1"))
                    c_type = c_el.attrib.get("t", "")
                    val_str = ""
                    for child in c_el:
                        if child.tag.endswith("}v") or child.tag == "v":
                            raw_v = child.text or ""
                            if c_type == "s" and raw_v.isdigit():
                                s_i = int(raw_v)
                                val_str = shared_strings[s_i] if s_i < len(shared_strings) else raw_v
                            else:
                                val_str = raw_v
                        elif child.tag.endswith("}is") or child.tag == "is":
                            val_str = "".join(t.text or "" for t in child.iter() if t.tag.endswith("}t") or t.tag == "t")
                    row_vals[c_idx] = val_str
                    max_col = max(max_col, c_idx)
                if max_col >= 0:
                    raw_rows.append([row_vals.get(i, "") for i in range(max_col + 1)])

            if raw_rows:
                headers = [h.strip() or f"col_{i}" for i, h in enumerate(raw_rows[0])]
                records: List[Dict[str, Any]] = []
                for r in raw_rows[1:]:
                    if not any(cell != "" for cell in r):
                        continue
                    rec = {headers[i]: (r[i] if i < len(r) else "") for i in range(len(headers))}
                    records.append(rec)
                sheets_out[sname] = records
            else:
                sheets_out[sname] = []
    return sheets_out


def parse_and_validate_upload(
    *,
    filename: str,
    file_bytes: bytes,
    adapter_id: str = "SAP_ZPR_VARIANCE",
    actor_id: str = "system.ingest",
    persist_quarantine: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Parse CSV or OOXML .xlsx extract, validate required schema contract, and route invalid rows to ingestion_quarantine."""
    contract = next((c for c in SAP_EXTRACT_CONTRACTS if c["adapter_id"] == adapter_id), None)
    if not contract:
        raise ValueError(f"Unsupported SAP extract adapter: {adapter_id}")

    fname_l = filename.lower()
    if fname_l.endswith(".xlsx"):
        sheets = parse_xlsx_bytes(file_bytes)
        first_sheet = next(iter(sheets.keys()), "Sheet1")
        rows = sheets.get(first_sheet, [])
    elif fname_l.endswith(".csv"):
        text = file_bytes.decode("utf-8-sig")
        rows = list(csv.DictReader(io.StringIO(text)))
        sheets = {"CSV": rows}
    else:
        raise ValueError("Unsupported file format. Only .csv and .xlsx are supported.")

    req_cols = contract["required_columns"]
    cols_present = list(rows[0].keys()) if rows else []
    missing_cols = [c for c in req_cols if c not in cols_present]

    valid_rows: List[Dict[str, Any]] = []
    quarantined: List[Dict[str, Any]] = []
    for idx, r in enumerate(rows, 1):
        row_missing = [c for c in req_cols if not str(r.get(c, "")).strip()]
        if missing_cols or row_missing:
            reason = f"Missing columns {missing_cols}" if missing_cols else f"Row {idx} blank required values: {row_missing}"
            quarantined.append({"row_number": idx, "reason": reason, "payload": r})
        else:
            valid_rows.append(r)

    if persist_quarantine and quarantined:
        conn = get_db_connection(db_path)
        try:
            import json
            now_iso = datetime.now(timezone.utc).isoformat()
            snap_id = f"ING-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
            for q in quarantined[:50]:
                conn.execute(
                    """
                    INSERT INTO raw_quarantine (
                        quarantine_id, snapshot_id, dataset_name, row_number, error_code,
                        severity, detail, raw_payload_json, affected_process, owner_role,
                        recommended_action, resolved, resolved_by, created_at
                    ) VALUES (?, ?, ?, ?, 'SCHEMA_VALIDATION_ERROR', 'HIGH', ?, ?, ?, 'ROLE-FC', 'Review missing required SAP extract fields', 0, '', ?)
                    """,
                    (
                        f"Q-{uuid.uuid4().hex[:10].upper()}",
                        snap_id,
                        contract["target_table"],
                        q["row_number"],
                        q["reason"],
                        json.dumps(q["payload"]),
                        contract["tcode"],
                        now_iso,
                    ),
                )
            conn.commit()
        finally:
            conn.close()

    return {
        "filename": filename,
        "adapter_id": adapter_id,
        "sap_tcode": contract["tcode"],
        "target_table": contract["target_table"],
        "mode": contract["mode"],
        "sheets_detected": list(sheets.keys()),
        "total_rows": len(rows),
        "valid_row_count": len(valid_rows),
        "quarantined_count": len(quarantined),
        "missing_required_columns": missing_cols,
        "sample_valid_rows": valid_rows[:10],
        "quarantined_preview": quarantined[:10],
        "ingested_by": actor_id,
    }


def get_sap_adapter_contracts() -> Dict[str, Any]:
    return {
        "adapters": SAP_EXTRACT_CONTRACTS,
        "live_sap_connected": False,
        "note": "SAP T-code batch extracts (.csv/.xlsx) are fully supported locally. Live RFC/SFTP/BW connectors remain documented interface contracts until connected in client IT environment.",
    }
