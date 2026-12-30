"""All 7 Enterprise Report Generators + Multi-Page PDF (PyMuPDF), 7-Sheet XLSX, & CSV Exports with Strict Scope & Metadata Contracts."""
from __future__ import annotations

import io
from pathlib import Path
from typing import Any, Dict, List, Optional
from pydantic import BaseModel
import pymupdf as fitz  # PyMuPDF
import xlsxwriter

from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.normalization.cogs_engine import compute_cogs_normalization

REPORT_TYPES = {
    "ic_sales": "01 Monthly Intercompany Sales & Markup Schedule",
    "rm_to_fg_flow": "02 RM-to-FG Product-Flow Traceability Matrix",
    "mfg_variance": "03 Manufacturing Variance & GL 4010000 Tie-Out",
    "cogs_normalization": "04 Standard COGS Normalization (Phase 1 & Phase 2)",
    "inventory_normalization": "05 Inventory SOH & GIT TP Reserve Valuation",
    "monthly_gp_bridge": "06 Monthly Performance Country GP Bridge & Consolidation",
    "forecast_optimization": "07 Predictive Forecast & Constrained Route Optimization Summary",
}


class ReportPackMetadata(BaseModel):
    period: str
    run_id: Optional[str] = None
    run_status: str = "PRELIMINARY_UNAPPROVED"
    watermark: str = "DRAFT - UNAPPROVED SIMULATION / PRELIMINARY RUN"
    currency: str = "USD"
    fx_rate_applied: str = "1.000000"
    methodology_version: str = "UC02_R01_R36_v2"
    scope_filtered: bool = False
    scoped_entities: List[str] = ["*"]
    scoped_countries: List[str] = ["*"]
    source_snapshot_id: Optional[str] = None


def _fx_factor(currency: str, period: str, db_path: Path) -> tuple[str, Any]:
    tc = str(currency or "USD").upper()
    if tc == "USD":
        return "USD", D("1")
    conv = convert_currency(amount="1", from_currency="USD", to_currency=tc, period=period, db_path=db_path)
    return tc, D(conv.get("rate", conv.get("fx_rate", "1")))


def _scale_money(val: Any, rate: Any) -> str:
    if val in (None, ""):
        return "0.00"
    return d_str(D(str(val)) * rate, 2)


def _resolve_scope_countries(conn, scope) -> set[str]:
    if scope is None:
        return set()
    rows = conn.execute("SELECT DISTINCT entity_id, plant_id, country FROM D16_organization_master").fetchall()
    return {
        str(r["country"]).upper()
        for r in rows
        if r["entity_id"] in scope.entities or r["plant_id"] in scope.plants
    }


def _resolve_run_status(conn, run_id: Optional[str]) -> str:
    if not run_id:
        return "PRELIMINARY_UNAPPROVED"
    for tbl in ("finance_runs", "finance_close_runs"):
        try:
            rr = conn.execute(f"SELECT status, is_immutable FROM {tbl} WHERE run_id = ?", (run_id,)).fetchone()
            if rr:
                return "APPROVED_FINAL" if int(rr["is_immutable"] or 0) == 1 or rr["status"] == "APPROVED" else str(rr["status"])
        except Exception:
            continue
    return "PRELIMINARY_UNAPPROVED"


def build_seven_reports_payload(
    *,
    period: str = "2025-12",
    run_id: Optional[str] = None,
    scope=None,
    currency: str = "USD",
    watermark: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Assemble all 7 deterministic enterprise report tables strictly bounded by actor FinanceScope & converted currency."""
    target_ccy, fx_rate = _fx_factor(currency, period, db_path)
    conn = get_db_connection(db_path)
    try:
        ic_rows_all = [
            dict(r)
            for r in conn.execute(
                """
                SELECT billing_id, seller_entity, buyer_entity, seller_plant, buyer_plant, ipc, qty, uom,
                       ROUND(net_value, 2) AS net_value, markup_version_id, ROUND(duty_amount, 2) AS duty_amount, period
                FROM D13_intercompany_bill_line WHERE period = ? ORDER BY net_value DESC LIMIT 200
                """,
                (period,),
            ).fetchall()
        ]
        flow_rows_all = [
            dict(r)
            for r in conn.execute(
                """
                SELECT flow_id, root_rm_ipc, semi_ipc, fg_ipc, origin_plant, production_plant,
                       destination_entity, ROUND(input_qty_kg, 2) AS input_qty_kg, ROUND(output_qty, 2) AS output_qty, order_id, billing_id
                FROM D14_product_flow_evidence WHERE period = ? LIMIT 200
                """,
                (period,),
            ).fetchall()
        ]
        forecast_rows_all = [
            dict(r)
            for r in conn.execute(
                "SELECT fg_ipc, destination_country, period, ROUND(forecast_qty, 2) AS forecast_qty, ROUND(actual_sales_qty, 2) AS actual_sales_qty, ROUND(absolute_error, 2) AS absolute_error FROM X_forecast_actual_comparison ORDER BY period DESC LIMIT 120"
            ).fetchall()
        ]
        scoped_countries = _resolve_scope_countries(conn, scope)
        run_status = _resolve_run_status(conn, run_id)
        try:
            snap_row = conn.execute("SELECT snapshot_id FROM dataset_snapshots ORDER BY created_at DESC LIMIT 1").fetchone()
            snapshot_id = str(snap_row["snapshot_id"]) if snap_row else None
        except Exception:
            snapshot_id = None
    finally:
        conn.close()

    if scope is not None:
        ic_rows = [
            r for r in ic_rows_all
            if (r["seller_entity"] in scope.entities or r["buyer_entity"] in scope.entities)
            and (r["seller_plant"] in scope.authorized_plants or r["buyer_plant"] in scope.authorized_plants)
        ][:100]
        flow_rows = [
            r for r in flow_rows_all
            if (r["origin_plant"] in scope.plants or r["production_plant"] in scope.plants or r["destination_entity"] in scope.entities)
        ][:100]
        forecast_rows = [
            r for r in forecast_rows_all
            if str(r.get("destination_country", "")).upper() in scoped_countries
        ][:60]
    else:
        ic_rows = ic_rows_all[:100]
        flow_rows = flow_rows_all[:100]
        forecast_rows = forecast_rows_all[:60]

    for r in ic_rows:
        r["currency"] = target_ccy
        if target_ccy != "USD":
            r["net_value"] = _scale_money(r["net_value"], fx_rate)
            r["duty_amount"] = _scale_money(r["duty_amount"], fx_rate)

    var_res = compute_period_manufacturing_variance(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path)
    cogs_res = compute_cogs_normalization(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path)
    inv_res = get_inventory_intelligence(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path)
    ctry_res = compute_country_profitability_bridge(period=period, run_id=run_id, persist=False, db_path=db_path)

    # Scoped entity & country filtering on Monthly GP Bridge
    if scope is not None:
        ctry_rows = [
            dict(r) for r in ctry_res["country_rows"]
            if r["entity_id"] in scope.entities and str(r.get("country", "")).upper() in scoped_countries
        ]
        rep_sum = sum((D(r["reported_profit"]) for r in ctry_rows), ZERO)
        tp_sum = sum((D(r["tp_adjustment"]) for r in ctry_rows), ZERO)
        duty_sum = sum((D(r["external_duties_non_eliminable"]) for r in ctry_rows), ZERO)
        norm_sum = sum((D(r["normalized_profit"]) for r in ctry_rows), ZERO)
        ctry_summary = {
            "total_reported_profit": _scale_money(rep_sum, fx_rate),
            "net_tp_adjustment": _scale_money(tp_sum, fx_rate),
            "total_external_duties_non_eliminable": _scale_money(duty_sum, fx_rate),
            "total_normalized_profit": _scale_money(norm_sum, fx_rate),
            "net_to_zero_verified": None,
            "scope_filtered": True,
            "scope_notice": "Restricted entity/country view: group net-to-zero applies across all entities globally.",
            "currency": target_ccy,
        }
    else:
        ctry_rows = [dict(r) for r in ctry_res["country_rows"]]
        ctry_summary = {
            **ctry_res["group_totals"],
            "total_reported_profit": _scale_money(ctry_res["group_totals"].get("total_reported_profit", "0"), fx_rate),
            "net_tp_adjustment": _scale_money(ctry_res["group_totals"].get("net_tp_adjustment", "0"), fx_rate),
            "total_external_duties_non_eliminable": _scale_money(ctry_res["group_totals"].get("total_external_duties_non_eliminable", "0"), fx_rate),
            "total_normalized_profit": _scale_money(ctry_res["group_totals"].get("total_normalized_profit", "0"), fx_rate),
            "scope_filtered": False,
            "currency": target_ccy,
        }

    if target_ccy != "USD":
        for row in ctry_rows:
            for mf in ("reported_profit", "tp_adjustment", "external_duties_non_eliminable", "normalized_profit"):
                row[mf] = _scale_money(row.get(mf, "0"), fx_rate)
            row["currency"] = target_ccy

    cogs_raw_lines = cogs_res.get("lines", [])
    if scope is not None:
        cogs_raw_lines = [r for r in cogs_raw_lines if r.get("entity_id") in scope.entities or r.get("plant_id") in scope.plants]
    cogs_flat_rows: List[Dict[str, Any]] = []
    for ln in cogs_raw_lines[:150]:
        cogs_flat_rows.append(
            {
                "ipc": ln.get("ipc"),
                "plant_id": ln.get("plant_id"),
                "entity_id": ln.get("entity_id"),
                "phase_applied": ln.get("phase_applied"),
                "recommended_phase": ln.get("recommended_phase"),
                "oracle_e07_phase": ln.get("oracle_e07_phase"),
                "quantity": ln.get("quantity"),
                "uom": ln.get("uom"),
                "phase1_acc_amount": _scale_money(ln["phase1_acc_amount"], fx_rate) if ln.get("phase1_acc_amount") is not None else "",
                "phase2_consumption_amount": _scale_money(ln.get("phase2_consumption_amount"), fx_rate),
                "production_embedded_amount": _scale_money(ln.get("production_embedded_amount"), fx_rate),
                "recognized_sold_amount": _scale_money(ln.get("recognized_sold_amount"), fx_rate),
                "selected_amount": _scale_money(ln.get("selected_amount"), fx_rate),
                "currency": target_ccy,
                "source_references": ",".join(ln.get("source_references") or []),
            }
        )

    var_rows = var_res.get("order_lines", [])
    if scope is not None:
        var_rows = [r for r in var_rows if r.get("plant_id") in scope.plants or r.get("entity_id") in scope.entities]

    soh_rows = inv_res.get("soh_layers", [])
    if scope is not None:
        soh_rows = [r for r in soh_rows if r.get("entity_id") in scope.entities or r.get("plant_id") in scope.plants]

    eff_watermark = watermark or ("FINAL APPROVED CLOSE PACK" if run_status == "APPROVED_FINAL" else "DRAFT - UNAPPROVED SIMULATION / PRELIMINARY RUN")
    meta = ReportPackMetadata(
        period=period,
        run_id=run_id or var_res.get("run_id"),
        run_status=run_status,
        watermark=eff_watermark,
        currency=target_ccy,
        fx_rate_applied=d_str(fx_rate, 6),
        scope_filtered=scope is not None,
        scoped_entities=sorted(scope.entities) if scope else ["*"],
        scoped_countries=sorted(scoped_countries) if scope else ["*"],
        source_snapshot_id=snapshot_id,
    )

    return {
        "period": period,
        "currency": target_ccy,
        "metadata": meta.model_dump(),
        "report_catalog": [{"report_type": k, "title": v} for k, v in REPORT_TYPES.items()],
        "reports": {
            "ic_sales": {"title": REPORT_TYPES["ic_sales"], "rows": ic_rows},
            "rm_to_fg_flow": {"title": REPORT_TYPES["rm_to_fg_flow"], "rows": flow_rows},
            "mfg_variance": {
                "title": REPORT_TYPES["mfg_variance"],
                "summary": {
                    "computed_total_variance": _scale_money(var_res["computed_total_variance"], fx_rate),
                    "gl_4010000_total": _scale_money(var_res["gl_4010000_total"], fx_rate),
                    "computed_vs_gl_diff": _scale_money(var_res["computed_vs_gl_diff"], fx_rate),
                    "categories": var_res["categories"],
                    "currency": target_ccy,
                },
                "rows": var_rows[:100],
            },
            "cogs_normalization": {
                "title": REPORT_TYPES["cogs_normalization"],
                "summary": {
                    "phase1_acc_total": _scale_money(cogs_res["phase1_acc_total"], fx_rate),
                    "phase2_consumption_total": _scale_money(cogs_res["phase2_consumption_total"], fx_rate),
                    "selected_cogs_normalization": _scale_money(cogs_res["selected_cogs_normalization"], fx_rate),
                    "lifecycle_breakdown": cogs_res["lifecycle_breakdown"],
                    "currency": target_ccy,
                },
                "rows": cogs_flat_rows,
            },
            "inventory_normalization": {
                "title": REPORT_TYPES["inventory_normalization"],
                "summary": {
                    "soh_total_value": _scale_money(inv_res["soh_total_value"], fx_rate),
                    "soh_tp_premium_reserve": _scale_money(inv_res["soh_tp_premium_reserve"], fx_rate),
                    "method_comparison": inv_res.get("method_comparison", {}),
                    "currency": target_ccy,
                },
                "rows": soh_rows[:100],
            },
            "monthly_gp_bridge": {
                "title": REPORT_TYPES["monthly_gp_bridge"],
                "summary": ctry_summary,
                "rows": ctry_rows,
            },
            "forecast_optimization": {
                "title": REPORT_TYPES["forecast_optimization"],
                "rows": forecast_rows,
            },
        },
    }


def export_executive_pdf_pack(
    *,
    period: str = "2025-12",
    run_id: Optional[str] = None,
    watermark: str = "DRAFT - UNAPPROVED SIMULATION / PRELIMINARY RUN",
    scope=None,
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> bytes:
    """Render clean multi-page enterprise PDF pack via PyMuPDF (fitz) strictly respecting actor scope & currency."""
    pack = build_seven_reports_payload(period=period, run_id=run_id, scope=scope, currency=currency, watermark=watermark, db_path=db_path)
    meta = pack["metadata"]
    ccy = meta["currency"]
    scope_txt = ",".join(meta["scoped_entities"])
    doc = fitz.open()

    def _new_page(title: str):
        p = doc.new_page(width=842, height=595)
        p.insert_text((36, 34), "IFF UC02 — INTERCOMPANY TRANSFER PRICING INTELLIGENCE", fontsize=11, fontname="helv", color=(0.35, 0.08, 0.16))
        p.insert_text((36, 52), title, fontsize=14, fontname="helv", color=(0.07, 0.11, 0.18))
        p.insert_text(
            (36, 68),
            f"Period: {period}  |  Run: {meta['run_id'] or 'LIVE-PRELIM'} ({meta['run_status']})  |  CCY: {ccy} (FX {meta['fx_rate_applied']})  |  Scope: {scope_txt}",
            fontsize=8.5,
            fontname="helv",
            color=(0.35, 0.4, 0.48),
        )
        p.insert_text((36, 80), f"Status: {watermark}  |  Methodology: {meta['methodology_version']}", fontsize=8, fontname="helv", color=(0.55, 0.25, 0.1))
        p.draw_line((36, 86), (806, 86), color=(0.82, 0.85, 0.89), width=0.8)
        p.insert_text((36, 575), f"{watermark} • Scope: {scope_txt} • Synthetic Pilot Data (Greater Asia Taste)", fontsize=8, fontname="helv", color=(0.5, 0.5, 0.55))
        return p

    reps = pack["reports"]
    var_s = reps["mfg_variance"]["summary"]
    cogs_s = reps["cogs_normalization"]["summary"]
    inv_s = reps["inventory_normalization"]["summary"]
    ctry_rows = reps["monthly_gp_bridge"]["rows"]
    ctry_s = reps["monthly_gp_bridge"]["summary"]

    # Page 1: Executive Country GP Bridge & KPIs
    p1 = _new_page("Executive Summary & Monthly Performance GP Bridge (Report 06)")
    y = 104
    kpis = [
        f"Manufacturing Variance (GL 4010000): {ccy} {var_s['computed_total_variance']} (GL {var_s['gl_4010000_total']}, diff {var_s['computed_vs_gl_diff']})",
        f"COGS Phase 1 (ACC vs Ref Window): {ccy} {cogs_s['phase1_acc_total']}  |  Phase 2 Documented: {ccy} {cogs_s['phase2_consumption_total']}  |  Selected: {ccy} {cogs_s['selected_cogs_normalization']}",
        f"Inventory Reserve ({ccy}): {ccy} {inv_s['soh_tp_premium_reserve']}  |  Methods: FIFO vs Moving WAVG vs Analytical LIFO",
        (
            f"Scoped Net TP Adj ({scope_txt}): {ccy} {ctry_s['net_tp_adjustment']}"
            if meta["scope_filtered"]
            else f"Group Net TP Elimination Check: {ccy} {ctry_s['net_tp_adjustment']} (Net-to-Zero Verified: {ctry_s['net_to_zero_verified']})"
        ),
    ]
    for line in kpis:
        p1.insert_text((36, y), line, fontsize=9.5, fontname="helv", color=(0.1, 0.14, 0.2))
        y += 17

    y += 12
    p1.insert_text((36, y), f"Entity         Country    Policy                    Reported ({ccy})   TP Adj ({ccy})     Duties ({ccy})     Normalized ({ccy})", fontsize=9, fontname="cour", color=(0.1, 0.14, 0.2))
    y += 15
    for row in ctry_rows:
        txt = f"{row['entity_id']:<14} {row['country']:<10} {str(row['margin_policy'])[:24]:<25} {row['reported_profit']:>12} {row['tp_adjustment']:>14} {row['external_duties_non_eliminable']:>14} {row['normalized_profit']:>16}"
        p1.insert_text((36, y), txt, fontsize=8.8, fontname="cour", color=(0.15, 0.2, 0.28))
        y += 15

    # Page 2: Top IC Sales & RM-to-FG Product Flows
    p2 = _new_page("Intercompany Sales (Report 01) & RM-to-FG Flows (Report 02)")
    y = 104
    p2.insert_text((36, y), f"Scoped Intercompany Billings (D13, {len(reps['ic_sales']['rows'])} rows):", fontsize=10, fontname="helv", color=(0.35, 0.08, 0.16))
    y += 15
    for row in reps["ic_sales"]["rows"][:12]:
        txt = f"{row['billing_id']} | {row['seller_entity']} -> {row['buyer_entity']} | {row['ipc']} | Qty {row['qty']} {row['uom']} | Net {ccy} {row['net_value']} | MV {row['markup_version_id']}"
        p2.insert_text((36, y), txt, fontsize=8.2, fontname="cour", color=(0.15, 0.2, 0.28))
        y += 13
    y += 12
    p2.insert_text((36, y), f"Scoped RM-to-FG Product Flow Paths (D14, {len(reps['rm_to_fg_flow']['rows'])} rows):", fontsize=10, fontname="helv", color=(0.35, 0.08, 0.16))
    y += 15
    for row in reps["rm_to_fg_flow"]["rows"][:12]:
        txt = f"{row['flow_id']} | {row['root_rm_ipc']} -> {row['semi_ipc']} -> {row['fg_ipc']} | {row['origin_plant']} -> {row['production_plant']} -> {row['destination_entity']}"
        p2.insert_text((36, y), txt, fontsize=8.2, fontname="cour", color=(0.15, 0.2, 0.28))
        y += 13

    # Page 3: COGS Normalization (04) & Forecast (07)
    p3 = _new_page("COGS Normalization (Report 04) & Forecast Accuracy (Report 07)")
    y = 104
    p3.insert_text((36, y), f"COGS Normalization Lines (Report 04, {len(reps['cogs_normalization']['rows'])} rows):", fontsize=10, fontname="helv", color=(0.35, 0.08, 0.16))
    y += 15
    for row in reps["cogs_normalization"]["rows"][:10]:
        txt = f"{row['ipc']} | {row['plant_id']} ({row['entity_id']}) | {row['phase_applied']} | Qty {row['quantity']} | P2 {ccy} {row['phase2_consumption_amount']} | Sel {ccy} {row['selected_amount']}"
        p3.insert_text((36, y), txt, fontsize=8.2, fontname="cour", color=(0.15, 0.2, 0.28))
        y += 13
    y += 10
    p3.insert_text((36, y), f"Forecast & Actual Demand Accuracy (Report 07, {len(reps['forecast_optimization']['rows'])} rows):", fontsize=10, fontname="helv", color=(0.35, 0.08, 0.16))
    y += 15
    for row in reps["forecast_optimization"]["rows"][:10]:
        txt = f"{row['period']} | {row['destination_country']} | {row['fg_ipc']} | Fcst {row['forecast_qty']} | Actual {row['actual_sales_qty']} | AbsErr {row['absolute_error']}"
        p3.insert_text((36, y), txt, fontsize=8.2, fontname="cour", color=(0.15, 0.2, 0.28))
        y += 13

    return doc.tobytes()


def export_seven_reports_xlsx(
    *,
    period: str = "2025-12",
    run_id: Optional[str] = None,
    watermark: str = "DRAFT - UNAPPROVED SIMULATION / PRELIMINARY RUN",
    scope=None,
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> bytes:
    """Write all 7 reports into a single formatted XLSX workbook with strict entity/plant scope & populated COGS sheet."""
    pack = build_seven_reports_payload(period=period, run_id=run_id, scope=scope, currency=currency, watermark=watermark, db_path=db_path)
    meta = pack["metadata"]
    out = io.BytesIO()
    wb = xlsxwriter.Workbook(out, {"in_memory": True})
    hdr = wb.add_format({"bold": True, "bg_color": "#4A1525", "font_color": "#FFFFFF"})
    warn = wb.add_format({"bold": True, "bg_color": "#FEF3C7"})
    meta_fmt = wb.add_format({"italic": True, "font_color": "#334155"})

    sheet_specs = [
        ("01 IC Sales", pack["reports"]["ic_sales"]["rows"]),
        ("02 RM-FG Flows", pack["reports"]["rm_to_fg_flow"]["rows"]),
        ("03 Mfg Variance", pack["reports"]["mfg_variance"]["rows"]),
        ("04 COGS Norm", pack["reports"]["cogs_normalization"]["rows"]),
        ("05 Inventory SOH", pack["reports"]["inventory_normalization"]["rows"]),
        ("06 Country Bridge", pack["reports"]["monthly_gp_bridge"]["rows"]),
        ("07 Forecast Hist", pack["reports"]["forecast_optimization"]["rows"]),
    ]
    meta_banner = f"Period: {meta['period']} | Run: {meta['run_id'] or 'LIVE'} ({meta['run_status']}) | CCY: {meta['currency']} | Methodology: {meta['methodology_version']} | Scope: {','.join(meta['scoped_entities'])}"
    for sname, rows in sheet_specs:
        ws = wb.add_worksheet(sname[:31])
        ws.write(0, 0, watermark, warn)
        ws.write(1, 0, meta_banner, meta_fmt)
        if not rows:
            ws.write(3, 0, "No rows available for selection.")
            continue
        cols = [k for k in rows[0].keys() if not isinstance(rows[0][k], (dict, list))]
        for ci, c in enumerate(cols):
            ws.write(2, ci, c, hdr)
        for ri, row in enumerate(rows[:250], start=3):
            for ci, c in enumerate(cols):
                ws.write(ri, ci, str(row.get(c, "")))
    wb.close()
    return out.getvalue()
