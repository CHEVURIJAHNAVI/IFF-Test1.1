"""Explainability ('Show calculation & evidence'), Policy-Grounded Assistant & CSV/XLSX Exports."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import xlsxwriter

from app.core.decimal_utils import d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.ingestion.service import get_data_quality_dashboard
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.normalization.cogs_engine import compute_cogs_normalization

METRIC_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "gl_reconciliation": {
        "title": "Recorded variance vs GL 4010000",
        "formula": "Difference = GL 4010000 balance − recorded manufacturing variance. Compare the absolute difference with the tolerance.",
        "policy_keywords": ["4010000", "reconciliation", "variance"],
    },
    "manufacturing_variance": {
        "title": "Manufacturing Price vs Usage Variance & Cost/Markup Split",
        "formula": "PriceVar = (P_act - P_std) * Q_basis; UsageVar = (Q_act - Q_plan) * P_complement; GL Tie-Out = D02(4010000) - Sum(D01)",
        "policy_keywords": ["variance", "markup", "4010000", "price"],
    },
    "cogs_normalization": {
        "title": "Two-Phase COGS Normalization (Phase 1 ACC vs Phase 2 Consumption)",
        "formula": "Phase 1 = (ACC_post - ACC_pre) * SalesVol; Phase 2 = Sum(TP uplift per kg * ConsumedQty) excluding pre-revision R12 old stock",
        "policy_keywords": ["COGS", "Phase", "consumption", "ACC"],
    },
    "inventory_attribution": {
        "title": "Mixed-Cost Inventory SOH Layer & Unreceived GIT Valuation",
        "formula": "Reserve = sum of snapshot quantity × TP uplift per kg. Transit = reported shipment values. Layer scenarios are separate.",
        "policy_keywords": ["inventory", "FIFO", "transit", "GIT"],
    },
    "country_bridge": {
        "title": "Country Profitability Normalization Bridge & Group Elimination",
        "formula": "Normalized_EBIT = Reported_EBIT + TP_Adjustment; Sum(TP_Adjustment) == 0.00 (Net-to-Zero Invariance); External Duties segregated",
        "policy_keywords": ["country", "elimination", "margin", "duty"],
    },
}


def get_semantic_glossary(db_path: Path = DEFAULT_DB_PATH) -> List[Dict[str, Any]]:
    conn = get_db_connection(db_path)
    try:
        clauses = conn.execute(
            "SELECT * FROM D24_policy_clause ORDER BY policy_id, clause_id LIMIT 60"
        ).fetchall()
        custom = conn.execute("SELECT * FROM semantic_terms").fetchall()
        return [dict(c) for c in custom] + [dict(r) for r in clauses]
    finally:
        conn.close()


def get_metric_explainability(
    *,
    metric_id: str,
    period: str,
    run_id: Optional[str] = None,
    allowed_entities: Optional[List[str]] = None,
    allowed_plants: Optional[List[str]] = None,
    db_path: Path = DEFAULT_DB_PATH,
    scope=None,
    variance_basis="actual_qty",
    decomposition_mode="cost_first",
    phase_override=None,
    inventory_method="FIFO",
) -> Dict[str, Any]:
    """Return 'Show calculation & evidence': formula, operands, policy clauses, and supporting rows."""
    meta = METRIC_DEFINITIONS.get(metric_id, METRIC_DEFINITIONS["manufacturing_variance"])
    conn = get_db_connection(db_path)
    try:
        clauses = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM D24_policy_clause"
            ).fetchall()
        ]
        clauses = [r for r in clauses if any(word.lower() in str(r).lower() for word in meta["policy_keywords"])]
        policy_version = "TP-POL-2025.01"
        run_status = "DRAFT"
        if run_id:
            r = conn.execute("SELECT status, policy_version FROM finance_runs WHERE run_id = ? AND period = ?", (run_id, period)).fetchone()
            if r:
                policy_version = r["policy_version"] or policy_version
                run_status = r["status"]
    finally:
        conn.close()

    def _scope_filter(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        if not allowed_entities and not allowed_plants:
            return rows
        ent_set = {e.upper() for e in (allowed_entities or ["*"])}
        plt_set = {p.upper() for p in (allowed_plants or ["*"])}
        out = []
        for r in rows:
            ent = str(r.get("entity_id") or "")
            plt = str(r.get("plant_id") or "")
            if "*" not in ent_set and ent and ent.upper() not in ent_set:
                continue
            if "*" not in plt_set and plt and plt.upper() not in plt_set:
                continue
            out.append(r)
        return out

    if metric_id == "gl_reconciliation":
        calc = compute_period_manufacturing_variance(
            period=period, run_id=run_id, scope=scope, persist=False, db_path=db_path,
        )
        operands = {
            "recorded_variance": calc["d01_recorded_total"] if calc["recorded_count"] else None,
            "computed_total_variance": calc["computed_total_variance"],
            "ledger_balance": calc["gl_4010000_total"],
            "difference": calc["gl_reconciliation_diff"],
            "computed_vs_gl_diff": calc.get("computed_vs_gl_diff"),
            "computed_vs_d01_diff": calc.get("computed_vs_d01_diff"),
            "tolerance": calc["gl_tolerance"],
            "within_tolerance": calc["gl_reconciled"] if calc["gl_available"] else None,
        }
        evidence_rows = [
            {"source": "D01", "reference": r["variance_id"], "company": r["company_code"],
             "currency": r["currency"], "amount": r["amount_local"]}
            for r in calc["recorded_references"][:10]
        ] + [
            {"source": "D02", "reference": r["gl_id"], "company": r["company_code"],
             "currency": r["currency"], "amount": r["net_amount"]}
            for r in calc["ledger_references"][:10]
        ]
    elif metric_id == "manufacturing_variance":
        calc = compute_period_manufacturing_variance(period=period, variance_basis=variance_basis, decomposition_mode=decomposition_mode, run_id=run_id, scope=scope, persist=False, db_path=db_path)
        evidence_rows = _scope_filter(calc["order_lines"])[:20]
        operands = {
            "categories": calc["categories"],
            "variance_basis": variance_basis,
            "recorded_variance": calc["d01_recorded_total"] if calc["recorded_count"] else None,
            "gl_difference": calc["gl_reconciliation_diff"],
            "tolerance": calc["gl_tolerance"],
            "computed_total_variance": calc["computed_total_variance"] if calc["order_count"] or calc["recorded_count"] or calc["work_centres"] else None,
            "gl_4010000_total": calc["gl_4010000_total"],
            "gl_reconciled": calc["gl_reconciled"],
        }
    elif metric_id == "cogs_normalization":
        calc = compute_cogs_normalization(period=period, phase_override=phase_override, run_id=run_id, scope=scope, persist=False, db_path=db_path)
        coverage = calc["input_coverage"]
        evidence_rows = _scope_filter(calc["lines"])[:20]
        operands = {
            "selection": calc["phase_mode"],
            "phase1_reference_window": calc.get("phase1_reference_window"),
            "input_coverage": coverage,
            "selected_inputs": ("No rows" if not coverage["rows"] else
                                "Provisional" if coverage["selected_missing"] else "Complete"),
            "phase1_acc_total": calc["phase1_acc_total"] if coverage["estimate_rows"] else None,
            "phase2_consumption_total": calc["phase2_consumption_total"] if coverage["consumption_rows"] else None,
            "selected_cogs_normalization": calc["selected_cogs_normalization"] if calc["lines"] else None,
            "lifecycle_breakdown": calc.get("lifecycle_breakdown"),
            "r12_old_price_excluded_amount": calc["r12_old_price_excluded_amount"],
            "oracle_e04_cogs_reference": calc["oracle_e04_cogs_reference"],
            "oracle_e04_buyer_cogs_reference": calc.get("oracle_e04_buyer_cogs_reference"),
            "reference_difference": calc["oracle_reconciliation_diff"] if calc["lines"] else None,
        }
    elif metric_id == "inventory_attribution":
        calc = get_inventory_intelligence(period=period, method=inventory_method, run_id=run_id, scope=scope, persist=False, db_path=db_path)
        evidence_rows = _scope_filter(calc["soh_layers"])[:20]
        operands = {
            "soh_total_qty": calc["soh_total_qty"],
            "soh_total_value": calc["soh_total_value"] if calc["soh_layers"] and calc["stock_currency_valid"] else None,
            "soh_tp_premium_reserve": calc["soh_tp_premium_reserve"] if calc["soh_layers"] and calc["stock_currency_valid"] else None,
            "git_total_value": calc["git_total_value"] if calc["git_shipments"] and calc["transit_currency_valid"] else None,
            "snapshot_method_context": inventory_method,
        }
    else:
        calc = compute_country_profitability_bridge(period=period, run_id=run_id, persist=False, db_path=db_path)
        evidence_rows = _scope_filter(calc["country_rows"])
        if scope is not None:
            evidence_rows = [r for r in evidence_rows if r["entity_id"] in scope.entities and scope.complete_entities]
        operands = calc["group_totals"] | {"group_consolidation": calc["group_consolidation"]}

    return {
        "metric_id": metric_id,
        "title": meta["title"],
        "formula": meta["formula"],
        "period": period,
        "run_id": run_id or calc.get("run_id"),
        "run_status": run_status,
        "policy_version": policy_version,
        "operands": operands,
        "policy_clauses": clauses[:6],
        "supporting_rows": evidence_rows,
    }


def answer_grounded_query(
    *,
    question: str,
    period: str,
    run_id: Optional[str] = None,
    actor_role: str = "Finance Analyst",
    allowed_countries: Optional[List[str]] = None,
    allowed_entities: Optional[List[str]] = None,
    actor_permissions: Optional[Iterable[str]] = None,
    db_path: Path = DEFAULT_DB_PATH,
    scope=None,
) -> Dict[str, Any]:
    """Read-only grounded explanation assistant backed exclusively by computed Python Decimal tool outputs + D24 policy clauses.
    Enforces actor permissions and country/entity data scopes so AI can never leak restricted records.
    """
    q = question.lower()
    perms = set(actor_permissions) if actor_permissions is not None else {
        "financial.normalization.read", "financial.country_performance.read",
        "manufacturing.variance.read", "data.dataset.read",
    }
    country_scope = [c.upper() for c in (allowed_countries or ["*"])]
    entity_scope = [e.upper() for e in (allowed_entities or ["*"])]

    # Security guard: check if prompt asks for a country outside user's authorized scope
    COUNTRY_KEYWORDS = {
        "netherlands": "NL", "holland": "NL", "nl": "NL",
        "indonesia": "ID", "indo": "ID",
        "thailand": "TH", "thai": "TH",
        "philippines": "PH", "ph": "PH",
        "usa": "US", "united states": "US",
        "singapore": "SG", "sg929": "SG",
    }
    if "*" not in country_scope:
        for kw, code in COUNTRY_KEYWORDS.items():
            if f" {kw}" in f" {q} " and code not in country_scope:
                return {
                    "mode": "READ_ONLY_DETERMINISTIC_GROUNDED",
                    "actor_role": actor_role,
                    "period": period,
                    "run_id": run_id,
                    "answer": (
                        f"Access restricted: your current scope ({', '.join(country_scope)}) does not authorize querying "
                        f"financial performance or transaction data for {code}. Switch to an authorized country or global persona."
                    ),
                    "verified_citations": ["RBAC Scope Enforcement Policy (auth_user_scopes)"],
                    "notice": "RBAC security check enforced prior to financial retrieval.",
                }

    can_var = "manufacturing.variance.read" in perms or "financial.normalization.read" in perms
    can_norm = "financial.normalization.read" in perms
    can_ctry = "financial.country_performance.read" in perms
    can_dq = "data.dataset.read" in perms or "executive.overview.read" in perms

    var_res = compute_period_manufacturing_variance(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path) if can_var else None
    cogs_res = compute_cogs_normalization(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path) if can_norm else None
    inv_res = get_inventory_intelligence(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path) if can_norm else None
    ctry_res = compute_country_profitability_bridge(period=period, run_id=run_id, persist=False, db_path=db_path) if can_ctry else None
    dq = get_data_quality_dashboard(db_path=db_path) if can_dq else None

    citations: List[str] = []
    bullets: List[str] = []
    if var_res and ("variance" in q or "price" in q or "usage" in q or "gl" in q):
        citations.append(f"D01/D02 GL 4010000 Reconciliation ({period})")
        bullets.append(
            f"Manufacturing variance ({period}, basis={var_res['variance_basis']}): Total = ${var_res['computed_total_variance']} "
            f"(RM Price = ${var_res['categories']['RM_PRICE']}, RM Usage = ${var_res['categories']['RM_USAGE']}, "
            f"Work Centre = ${var_res['categories']['WORK_CENTRE']}). GL 4010000 tie-out = {'RECONCILED' if var_res['gl_reconciled'] else 'MISMATCH'} (diff ${var_res['gl_reconciliation_diff']})."
        )
    if cogs_res and ("cogs" in q or "phase" in q or "norm" in q):
        citations.append(f"D03/D07/E04 COGS Normalization ({period})")
        bullets.append(
            f"COGS normalization ({period}): Selected adjustment = ${cogs_res['selected_cogs_normalization']} "
            f"(Phase 1 ACC proxy = ${cogs_res['phase1_acc_total']}, Phase 2 consumption = ${cogs_res['phase2_consumption_total']}; "
            f"R12 old-price recovered qty = {cogs_res['r12_old_price_qty_recovered']} kg)."
        )
    if inv_res and ("inventory" in q or "soh" in q or "git" in q or "stock" in q):
        citations.append(f"D08/D09 Inventory SOH & GIT ({period})")
        bullets.append(
            f"Inventory Intelligence ({period}, method={inv_res['valuation_method']}): SOH = {inv_res['soh_total_qty']} kg "
            f"(value ${inv_res['soh_total_value']}, TP reserve ${inv_res['soh_tp_premium_reserve']}); "
            f"GIT unreceived value = ${inv_res['git_total_value']}."
        )
    if ctry_res and ("country" in q or "profit" in q or "ebit" in q or "group" in q or "zero" in q or "indonesia" in q or not bullets):
        citations.append(f"D23/D25 Country P&L Bridge ({period})")
        scoped_rows = ctry_res["country_rows"]
        if scope is not None:
            scoped_rows = [r for r in scoped_rows if scope.complete_entities and r["entity_id"] in scope.entities]
        if "*" not in country_scope:
            scoped_rows = [r for r in scoped_rows if r["country"].upper() in country_scope]
        if "*" not in entity_scope:
            scoped_rows = [r for r in scoped_rows if r["entity_id"].upper() in entity_scope]
        if "*" in country_scope and "*" in entity_scope:
            bullets.append(
                f"Country P&L Bridge ({period}): Reported Group Profit = ${ctry_res['group_totals']['total_reported_profit']}, "
                f"Net TP Adjustment = ${ctry_res['group_totals']['net_tp_adjustment']} (Net-to-Zero verified={ctry_res['group_totals']['net_to_zero_verified']}), "
                f"Normalized Group Profit = ${ctry_res['group_totals']['total_normalized_profit']}."
            )
        else:
            summaries = "; ".join(
                f"{r['country']} ({r['entity_id']}): Reported ${r['reported_profit']}, TP Adj ${r['tp_adjustment']}, Normalized ${r['normalized_profit']}"
                for r in scoped_rows
            )
            bullets.append(f"Scoped Country Profitability ({period}, scope={','.join(country_scope)}): {summaries or 'No records in authorized scope.'}")
    if dq and (not bullets or "ready" in q or "quality" in q or "all" in q):
        citations.append(f"C1 Ingestion & Quality Dashboard ({dq['total_tables']} tables)")
        bullets.append(
            f"Data Readiness: {dq['total_tables']} canonical tables ({dq['total_canonical_rows']:,} rows), "
            f"validation passed={dq['validation_passed']}, unresolved critical={dq['unresolved_critical_count']}."
        )

    if not bullets:
        bullets.append(
            f"Your active role ({actor_role}) does not authorize viewing the requested financial datasets. "
            "Contact System Administrator if additional data scope or permissions are required."
        )

    return {
        "mode": "READ_ONLY_DETERMINISTIC_GROUNDED",
        "actor_role": actor_role,
        "period": period,
        "run_id": run_id or (var_res["run_id"] if var_res else None),
        "answer": "\n\n".join(bullets),
        "verified_citations": citations,
        "notice": "All numbers come exclusively from RBAC-filtered Python Decimal engines; unverified estimates and unauthorized countries are blocked.",
    }


def generate_export_bytes(
    *,
    period: str,
    run_id: Optional[str] = None,
    fmt: str = "csv",
    currency: str = "USD",
    allowed_countries: Optional[List[str]] = None,
    scope=None,
    allowed_entities: Optional[List[str]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Generate CSV or multi-sheet XLSX export with automatic DRAFT watermark if run is unapproved."""
    conn = get_db_connection(db_path)
    try:
        run_status = "DRAFT"
        if run_id:
            r = conn.execute("SELECT status, is_immutable FROM finance_runs WHERE run_id = ?", (run_id,)).fetchone()
            if r:
                run_status = r["status"]
    finally:
        conn.close()

    is_approved = run_status == "APPROVED"
    watermark = "APPROVED FINAL RECORD" if is_approved else "DRAFT - UNAPPROVED SIMULATION / PRELIMINARY RUN"

    var_res = compute_period_manufacturing_variance(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path)
    cogs_res = compute_cogs_normalization(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path)
    inv_res = get_inventory_intelligence(scope=scope, period=period, run_id=run_id, persist=False, db_path=db_path)
    ctry_res = compute_country_profitability_bridge(period=period, run_id=run_id, persist=False, db_path=db_path)

    c_set = {c.upper() for c in (allowed_countries or ["*"])}
    e_set = {e.upper() for e in (allowed_entities or ["*"])}
    scoped_country_rows = [
        r
        for r in ctry_res["country_rows"]
        if ("*" in c_set or str(r.get("country", "")).upper() in c_set)
        and ("*" in e_set or str(r.get("entity_id", "")).upper() in e_set)
        and (scope is None or (scope.complete_entities and r["entity_id"] in scope.entities))
    ]
    scoped_soh_layers = [
        r
        for r in inv_res["soh_layers"]
        if "*" in e_set or str(r.get("entity_id", "")).upper() in e_set
    ]

    if fmt.lower() == "csv":
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["WATERMARK", watermark])
        w.writerow(["PERIOD", period, "RUN_ID", run_id or var_res["run_id"], "STATUS", run_status, "SCOPE", ",".join(sorted(c_set))])
        w.writerow([])
        w.writerow(["SECTION", "ENTITY / KEY", "METRIC", "AMOUNT", "CURRENCY"])
        for row in scoped_country_rows:
            w.writerow(["COUNTRY_BRIDGE", row["entity_id"], "Reported Profit", row["reported_profit"], row["currency"]])
            w.writerow(["COUNTRY_BRIDGE", row["entity_id"], "TP Adjustment", row["tp_adjustment"], row["currency"]])
            w.writerow(["COUNTRY_BRIDGE", row["entity_id"], "Normalized Profit", row["normalized_profit"], row["currency"]])
        for k, v in var_res["categories"].items():
            w.writerow(["VARIANCE", k, "Category Amount", v, "USD"])
        w.writerow(["COGS", cogs_res["phase_mode"], "Selected Normalization", cogs_res["selected_cogs_normalization"], "USD"])
        w.writerow(["INVENTORY", inv_res["valuation_method"], "SOH TP Reserve", inv_res["soh_tp_premium_reserve"], "USD"])
        return {
            "filename": f"uc02_tp_pack_{period}_{'FINAL' if is_approved else 'DRAFT'}.csv",
            "media_type": "text/csv",
            "watermark": watermark,
            "content_bytes": buf.getvalue().encode("utf-8"),
        }

    if fmt.lower() == "pdf":
        from app.domains.reporting.report_suite import export_executive_pdf_pack
        pdf_bytes = export_executive_pdf_pack(
            period=period,
            run_id=run_id,
            watermark=watermark,
            scope=scope,
            currency=currency,
            db_path=db_path,
        )
        return {
            "filename": f"uc02_tp_pack_{period}_{currency}_{'FINAL' if is_approved else 'DRAFT'}.pdf",
            "media_type": "application/pdf",
            "watermark": watermark,
            "content_bytes": pdf_bytes,
        }

    if fmt.lower() == "xlsx_suite":
        from app.domains.reporting.report_suite import export_seven_reports_xlsx
        xlsx_bytes = export_seven_reports_xlsx(
            period=period,
            run_id=run_id,
            watermark=watermark,
            scope=scope,
            currency=currency,
            db_path=db_path,
        )
        return {
            "filename": f"uc02_tp_7reports_{period}_{currency}_{'FINAL' if is_approved else 'DRAFT'}.xlsx",
            "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "watermark": watermark,
            "content_bytes": xlsx_bytes,
        }

    # XLSX multi-sheet workbook
    out_buf = io.BytesIO()
    wb = xlsxwriter.Workbook(out_buf, {"in_memory": True})
    hdr_fmt = wb.add_format({"bold": True, "bg_color": "#102A43", "font_color": "#FFFFFF"})
    warn_fmt = wb.add_format({"bold": True, "bg_color": "#FEF3C7" if not is_approved else "#D1FAE5", "font_color": "#92400E" if not is_approved else "#065F46"})

    # Sheet 1: Country Bridge
    ws1 = wb.add_worksheet("Country Bridge")
    ws1.write(0, 0, watermark, warn_fmt)
    ws1.write(1, 0, f"Period: {period} | Run: {run_id or var_res['run_id']} | Status: {run_status} | Scope: {','.join(sorted(c_set))}")
    headers1 = ["Entity", "Country", "Role", "Margin Policy", "Reported Profit", "TP Adjustment", "External Duties", "Normalized Profit", "Currency"]
    for c_idx, h in enumerate(headers1):
        ws1.write(3, c_idx, h, hdr_fmt)
    for r_idx, row in enumerate(scoped_country_rows, start=4):
        ws1.write(r_idx, 0, row["entity_id"])
        ws1.write(r_idx, 1, row["country"])
        ws1.write(r_idx, 2, row["entity_role"])
        ws1.write(r_idx, 3, row["margin_policy"])
        ws1.write(r_idx, 4, row["reported_profit"])
        ws1.write(r_idx, 5, row["tp_adjustment"])
        ws1.write(r_idx, 6, row["external_duties_non_eliminable"])
        ws1.write(r_idx, 7, row["normalized_profit"])
        ws1.write(r_idx, 8, row["currency"])

    # Sheet 2: Variance & COGS
    ws2 = wb.add_worksheet("Variance & COGS")
    ws2.write(0, 0, watermark, warn_fmt)
    ws2.write(2, 0, "Variance Category", hdr_fmt)
    ws2.write(2, 1, "Amount (USD)", hdr_fmt)
    for r_idx, (k, v) in enumerate(var_res["categories"].items(), start=3):
        ws2.write(r_idx, 0, k)
        ws2.write(r_idx, 1, v)
    ws2.write(10, 0, "COGS Normalization Selected", hdr_fmt)
    ws2.write(10, 1, cogs_res["selected_cogs_normalization"])

    # Sheet 3: Inventory SOH
    ws3 = wb.add_worksheet("Inventory SOH")
    ws3.write(0, 0, watermark, warn_fmt)
    headers3 = ["Plant", "Entity", "IPC", "Batch", "Qty", "UOM", "Value (USD)", "TP Premium"]
    for c_idx, h in enumerate(headers3):
        ws3.write(2, c_idx, h, hdr_fmt)
    for r_idx, item in enumerate(scoped_soh_layers[:150], start=3):
        ws3.write(r_idx, 0, item["plant_id"])
        ws3.write(r_idx, 1, item["entity_id"])
        ws3.write(r_idx, 2, item["ipc"])
        ws3.write(r_idx, 3, item["batch_id"])
        ws3.write(r_idx, 4, item["qty"])
        ws3.write(r_idx, 5, item["uom"])
        ws3.write(r_idx, 6, item["value_local"])
        ws3.write(r_idx, 7, item["tp_premium_amount"])

    wb.close()
    return {
        "filename": f"uc02_tp_pack_{period}_{'FINAL' if is_approved else 'DRAFT'}.xlsx",
        "media_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "watermark": watermark,
        "content_bytes": out_buf.getvalue(),
    }
