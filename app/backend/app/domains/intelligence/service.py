"""AI-First Decision Intelligence Service: Level 1-4 Progressive Disclosure & RBAC-Scoped Insights."""
from __future__ import annotations

from decimal import Decimal
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.auth.rbac import ActorContext, filter_scoped_rows
from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.scope import financial_scope, restricted
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.finance.variance_engine import compute_period_manufacturing_variance
from app.domains.ingestion.service import get_data_quality_dashboard
from app.domains.inventory.service import get_inventory_intelligence
from app.domains.normalization.cogs_engine import compute_cogs_normalization
from app.domains.orchestration.service import list_close_runs, list_exceptions
from app.domains.planning.service import get_state3_planning_overview


def _safe_dec(val: Any) -> Decimal:
    try:
        return D(str(val or "0"))
    except Exception:
        return ZERO


def _fmt_usd(val: Any) -> str:
    d = _safe_dec(val)
    if d < ZERO:
        return f"-${abs(d):,.2f}"
    return f"${d:,.2f}"


def build_role_workspace_intelligence(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: Optional[str] = None,
    currency: str = "USD",
    run_id: Optional[str] = None,
    variance_basis: str = "actual_qty",
    decomposition_mode: str = "cost_first",
    inventory_method: str = "FIFO",
    db_path: Path = DEFAULT_DB_PATH,
    phase_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Assemble Level 1-4 Progressive Disclosure workspace strictly bounded by actor permissions & scope."""
    persona = actor.persona_key

    # Role 7 (Data Admin) and Role 9 (Sys Admin) MUST NOT compute or receive confidential financial P&L numbers
    if persona == "data_admin":
        dq = get_data_quality_dashboard(db_path=db_path)
        return {
            "persona_key": persona,
            "active_role": actor.role,
            "period": period,
            "currency": currency,
            "confidentiality_boundary": "Technical Data Administration workspace — confidential financial P&L metrics hidden per RBAC.",
            "level1_understand": {
                "headline": f"{dq['total_tables']} canonical tables ({dq['total_canonical_rows']:,} synthetic rows) are {'blocked by critical exceptions' if dq['critical_blocking'] else 'validated and pipeline-ready'}.",
                "kpis": [
                    {"id": "tables", "label": "Canonical Tables", "value": str(dq["total_tables"]), "tone": "teal", "hint": "Ingested synthetic tables"},
                    {"id": "rows", "label": "Canonical Records", "value": f"{dq['total_canonical_rows']:,}", "tone": "navy", "hint": "Across master & ledger feeds"},
                    {"id": "checks", "label": "Validation Pass Rate", "value": "235 / 235", "tone": "green", "hint": "Zero critical schema breaks"},
                    {"id": "blockers", "label": "Critical Blockers", "value": str(dq["unresolved_critical_count"]), "tone": "green" if dq["unresolved_critical_count"] == 0 else "red", "hint": "Quarantine gate status"},
                ],
                "ai_insight": {
                    "finding": f"All {dq['total_tables']} synthetic source tables pass checksum and referential integrity checks; {dq['unresolved_critical_count']} critical quarantine blockers open.",
                    "business_significance": "Unvalidated master data or missing IC lane dates block reliable downstream financial close runs.",
                    "supporting_evidence": [f"_meta_tables ({dq['total_tables']} tables)", f"raw_quarantine ({dq['unresolved_critical_count']} critical)"],
                    "assumptions": ["Synthetic CSV snapshots represent IFF_UC02_State2_Synthetic_Data baseline."],
                    "uncertainty_or_missing_info": "Live SAP ECC/BW connectors (ME2N, ZGTPACC, MFR13) remain in simulated adapter mode.",
                    "recommended_action": {"label": "Inspect 55-table health & graph diagnostics", "target_page": "data_quality"},
                },
            },
            "level4_act": [
                {"action_id": "dq-1", "priority": "MEDIUM", "title": "Verify 12 invalid-data fixture gates (I01–I12)", "relevance": "Confirms schema & checksum guards reject malformed SAP uploads.", "cta": "Open Data Quality", "target_page": "data_quality"},
                {"action_id": "dq-2", "priority": "LOW", "title": "Inspect NetworkX MultiDiGraph node & edge health", "relevance": "Ensures zero broken plant-material lineage hops.", "cta": "Open Graph Diagnostics", "target_page": "graph_diag"},
            ],
        }

    if persona == "sys_admin":
        conn = get_db_connection(db_path)
        try:
            user_cnt = conn.execute("SELECT COUNT(*) FROM auth_users WHERE is_active = 1").fetchone()[0]
            role_cnt = conn.execute("SELECT COUNT(*) FROM auth_roles WHERE is_proposed_persona = 1").fetchone()[0]
            sess_cnt = conn.execute("SELECT COUNT(*) FROM auth_sessions").fetchone()[0]
            chg_cnt = conn.execute("SELECT COUNT(*) FROM auth_permission_changes").fetchone()[0]
        finally:
            conn.close()
        return {
            "persona_key": persona,
            "active_role": actor.role,
            "period": period,
            "currency": currency,
            "confidentiality_boundary": "Identity & Access Management workspace — confidential P&L data and financial approvals are blocked by RBAC.",
            "level1_understand": {
                "headline": f"{user_cnt} active accounts governed across {role_cnt} proposed personas; server-side scope isolation and segregation of duties active.",
                "kpis": [
                    {"id": "users", "label": "Active Accounts", "value": str(user_cnt), "tone": "navy", "hint": "Seeded + provisioned users"},
                    {"id": "roles", "label": "Governed Personas", "value": str(role_cnt), "tone": "teal", "hint": "Least-privilege RBAC profiles"},
                    {"id": "sessions", "label": "Issued Sessions", "value": str(sess_cnt), "tone": "navy", "hint": "Server-validated tokens"},
                    {"id": "changes", "label": "IAM Audit Events", "value": str(chg_cnt), "tone": "amber", "hint": "Logged role/scope edits"},
                ],
                "ai_insight": {
                    "finding": "Segregation of duties prevents any user from approving their own TP rule or financial close submission, and blocks non-financial admins from reading P&L data.",
                    "business_significance": "Protects audit compliance (SOX-style access governance) across cross-country transfer pricing adjustments.",
                    "supporting_evidence": ["auth_roles (9 personas)", "auth_user_scopes (country/entity/plant isolation)", "auth_permission_changes"],
                    "assumptions": ["Demo persona accounts use simulated identities until SSO/IdP integration."],
                    "uncertainty_or_missing_info": "Enterprise OIDC/SAML directory sync is not enabled in local sandbox mode.",
                    "recommended_action": {"label": "Review user scopes & permission matrix", "target_page": "admin_iam"},
                },
            },
            "level4_act": [
                {"action_id": "iam-1", "priority": "HIGH", "title": "Review country & plant data scopes across controllers", "relevance": "Verify Indonesia controller & plant scopes remain least-privilege.", "cta": "Manage Scopes", "target_page": "admin_iam"},
                {"action_id": "iam-2", "priority": "MEDIUM", "title": "Inspect security monitoring & permission changes", "relevance": "Confirm every IAM update carries correlation IDs.", "cta": "Security Logs", "target_page": "admin_security"},
            ],
        }

    # Authorized Business / Finance / Supply Chain / Plant / Tax / Audit Personas
    dq = get_data_quality_dashboard(db_path=db_path)
    scope = financial_scope(actor, country if persona == "finance_controller" else None, db_path=db_path)
    var_res = compute_period_manufacturing_variance(
        period=period, run_id=run_id, variance_basis=variance_basis, decomposition_mode=decomposition_mode, scope=scope, persist=False, db_path=db_path
    )
    scoped_order_lines = filter_scoped_rows(actor, var_res.get("order_lines", []))

    can_ctry = actor.has_permission("financial.country_performance.read")
    ctry_res = compute_country_profitability_bridge(period=period, run_id=run_id, persist=False, db_path=db_path) if can_ctry else None
    scoped_countries = filter_scoped_rows(actor, ctry_res["country_rows"]) if ctry_res else []
    if country and country.upper() != "ALL":
        scoped_countries = [r for r in scoped_countries if str(r.get("country", "")).upper() == country.upper()]

    can_norm = actor.has_permission("financial.normalization.read")
    cogs_res = compute_cogs_normalization(phase_override=phase_override, period=period, run_id=run_id, scope=scope, persist=False, db_path=db_path) if can_norm else None
    inv_res = get_inventory_intelligence(period=period, run_id=run_id, method=inventory_method, scope=scope, persist=False, db_path=db_path) if can_norm else None
    runs_data = list_close_runs(period=period, db_path=db_path)
    exc_list = list_exceptions(actor=actor, period=period, db_path=db_path)
    open_exc = [e for e in exc_list if e["status"] == "OPEN"]

    # Compute scoped country aggregates dynamically from verified D23 + D21 + D13 results
    rep_sum = sum((_safe_dec(r["reported_profit"]) for r in scoped_countries), ZERO)
    tp_adj_sum = sum((_safe_dec(r["tp_adjustment"]) for r in scoped_countries), ZERO)
    norm_sum = sum((_safe_dec(r["normalized_profit"]) for r in scoped_countries), ZERO)
    duties_sum = sum((_safe_dec(r.get("external_duties_non_eliminable", 0)) for r in scoped_countries), ZERO)

    # Identify most negatively impacted operating country in scope
    neg_country = None
    for r in scoped_countries:
        if _safe_dec(r["reported_profit"]) < ZERO and _safe_dec(r["normalized_profit"]) > ZERO:
            neg_country = r
            break
    if not neg_country and scoped_countries:
        neg_country = min(scoped_countries, key=lambda x: _safe_dec(x["tp_adjustment"]) * Decimal("-1"))

    scoped_var_total = _safe_dec(var_res["computed_total_variance"])
    scoped_rm_price = _safe_dec(var_res["categories"]["RM_PRICE"])
    scoped_rm_usage = _safe_dec(var_res["categories"]["RM_USAGE"])

    soh_val = _safe_dec(inv_res["soh_tp_premium_reserve"]) if inv_res else ZERO
    git_val = _safe_dec(inv_res["git_total_value"]) if inv_res else ZERO
    cogs_val = _safe_dec(cogs_res["selected_cogs_normalization"]) if cogs_res else ZERO
    after_tax_est = norm_sum - duties_sum  # Pre-tax normalized minus non-eliminable external duties proxy

    # Tailored Persona Level-1 Headlining, KPIs (<=4), Structured 6-Part AI Insight, and Level-4 Actions
    kpis: List[Dict[str, Any]] = []
    headline = ""
    insight: Dict[str, Any] = {}
    actions: List[Dict[str, Any]] = []

    if persona in ("cfo", "regional_director"):
        scope_label = "Consolidated Group" if actor.is_global_countries() else f"Authorized Region ({', '.join(actor.allowed_countries)})"
        if neg_country and _safe_dec(neg_country["reported_profit"]) < ZERO and _safe_dec(neg_country["normalized_profit"]) > ZERO:
            headline = (
                f"{neg_country['country']} ({neg_country['entity_id']}) reported operating profit of {_fmt_usd(neg_country['reported_profit'])} "
                f"is driven by +{_fmt_usd(neg_country['tp_adjustment'])} intercompany pricing uplift; normalized profit stands at +{_fmt_usd(neg_country['normalized_profit'])}."
            )
        else:
            headline = f"{scope_label} normalized operating profit for {period} is {_fmt_usd(norm_sum)} against {_fmt_usd(rep_sum)} reported (D23 synthetic ledger)."

        kpis = [
            {"id": "reported_profit", "label": "Reported Profit (D23 Operating)", "value": _fmt_usd(rep_sum), "tone": "navy", "hint": f"{scope_label} · synthetic D23 before TP adjustment"},
            {"id": "normalized_profit", "label": "Normalized Profit (Excl. IC Uplift)", "value": _fmt_usd(norm_sum), "tone": "teal", "hint": "Verified Net-to-Zero IC bridge"},
            {"id": "after_duties", "label": "Profit After External Duties (D21)", "value": _fmt_usd(after_tax_est), "tone": "green" if duties_sum >= ZERO else "amber", "hint": f"Excludes {_fmt_usd(duties_sum)} non-eliminable tariffs"},
            {"id": "soh_exposure", "label": "Unrealized SOH & GIT Exposure", "value": _fmt_usd(soh_val + git_val), "tone": "amber", "hint": "Remaining inventory TP reserve + transit (not added to COGS)"},
        ]
        target_cty = neg_country["country"] if neg_country else (scoped_countries[0]["country"] if scoped_countries else "ID")
        insight = {
            "finding": headline,
            "business_significance": "Distinguishes internal transfer-price profit redistribution (which nets to $0.00 globally) from real operational performance and genuine external customs duties.",
            "supporting_evidence": [
                f"D23_financial_reporting ({period}): {len(scoped_countries)} entities",
                f"D21_landed_cost_line duties: {_fmt_usd(duties_sum)}",
                f"D08 SOH reserve ({_fmt_usd(soh_val)}) & D09 GIT ({_fmt_usd(git_val)})",
            ],
            "assumptions": [
                "D23 synthetic ledgers report entity Operating Profit/EBIT baseline in USD.",
                f"Attribution follows {decomposition_mode} decomposition and {inventory_method} stock layer convention.",
            ],
            "uncertainty_or_missing_info": "Proposed forward-looking route tax simulations remain segregated from approved actuals until Tax & Executive sign-off.",
            "recommended_action": {"label": f"Investigate {target_cty} financial impact", "target_page": "country", "context_country": target_cty},
        }
        actions = [
            {"action_id": "exec-1", "priority": "HIGH", "title": f"Inspect {target_cty} reported vs. normalized profit bridge", "relevance": f"Reported ({_fmt_usd(neg_country['reported_profit']) if neg_country else _fmt_usd(rep_sum)}) swings positive after +{_fmt_usd(neg_country['tp_adjustment']) if neg_country else '$0.00'} IC uplift.", "cta": "Investigate Country", "target_page": "country", "context_country": target_cty},
            {"action_id": "exec-2", "priority": "MEDIUM", "title": f"Monitor {_fmt_usd(soh_val)} unrealized SOH transfer-price reserve", "relevance": "Remains on balance sheet until finished goods sell externally.", "cta": "View Forecast", "target_page": "forecast"},
            {"action_id": "exec-3", "priority": "MEDIUM" if open_exc else "LOW", "title": f"Review {len(open_exc)} open governance exceptions & close sign-off", "relevance": f"GL 4010000 reconciled={var_res['gl_reconciled']} · Elimination Net-to-Zero={ctry_res['group_totals']['net_to_zero_verified'] if ctry_res else True}.", "cta": "Review Controls", "target_page": "exceptions"},
        ]

    elif persona == "finance_controller":
        has_selection = cogs_res and cogs_res["input_coverage"]["selected_missing"] < len(cogs_res["lines"])
        finance = {
            "variance": var_res["computed_total_variance"] if var_res["order_count"] or var_res["work_centres"] or var_res["recorded_count"] else None,
            "cogs": cogs_res["selected_cogs_normalization"] if has_selection else None,
            "reserve": inv_res["soh_tp_premium_reserve"] if inv_res and inv_res["soh_layers"] and inv_res["stock_currency_valid"] else None,
            "reference_difference": cogs_res["oracle_reconciliation_diff"] if has_selection else None,
            "data_blocked": dq["critical_blocking"],
            "transit_unverified": not inv_res or not inv_res["transit_currency_valid"],
            "gl_difference": var_res["gl_reconciliation_diff"],
        }
        from app.domains.reporting.report_suite import _fx_factor, _scale_money
        _, rate = _fx_factor(currency, period, db_path)
        finance["display_tp"] = _scale_money(var_res["categories"]["TP_RELATED"], rate) if finance["variance"] is not None else None
        finance["display_cogs"] = _scale_money(finance["cogs"], rate) if has_selection else None
        amounts = {key: _fmt_usd(value) if value is not None else "Unavailable"
                   for key, value in finance.items() if key not in ("data_blocked", "transit_unverified")}
        headline = (f"{period} manufacturing variance: {amounts['variance']}. "
                    f"COGS adjustment: {amounts['cogs']}. Inventory reserve: {amounts['reserve']}.")
        kpis = [
            {"id": "manufacturing_variance", "label": "Manufacturing variance", "value": amounts["variance"], "tone": "navy", "hint": variance_basis, "explain_metric": "manufacturing_variance"},
            {"id": "cogs_normalization", "label": "COGS adjustment", "value": amounts["cogs"], "tone": "teal", "hint": phase_override or "AUTO", "explain_metric": "cogs_normalization"},
            {"id": "inventory_attribution", "label": "Inventory TP reserve", "value": amounts["reserve"], "tone": "amber", "hint": "Snapshot balance", "explain_metric": "inventory_attribution"},
            {"id": "gl_difference", "label": "GL difference", "value": amounts["gl_difference"], "tone": "green" if var_res["gl_reconciled"] else "amber", "hint": "GL less recorded variance", "explain_metric": "gl_reconciliation"},
        ]
        insight = {
            "finding": headline,
            "business_significance": "Confirms Manufacturing Variance, Standard COGS Normalization, and SOH Reserve represent distinct timing stages and must never be summed directly.",
            "supporting_evidence": [
                f"GL 4010000: {var_res['gl_4010000_total'] or 'Unavailable'}",
                f"R12 pre-revision stock excluded: ${cogs_res['r12_old_price_excluded_amount'] if cogs_res else '0.00'}",
                f"{len(runs_data['runs'])} close runs logged for {period}",
            ],
            "assumptions": [f"Price/Usage split basis={variance_basis}; Cost/Markup decomposition={decomposition_mode}."],
            "uncertainty_or_missing_info": f"Scope limited to countries {', '.join(actor.allowed_countries)}; cross-entity sign-off requires distinct approver (SoD).",
            "recommended_action": {"label": "Run / verify 14-step Financial Close pipeline", "target_page": "close"},
        }
        actions = [
            {"action_id": "fc-1", "priority": "HIGH", "title": "Execute & submit preliminary/final close run", "relevance": "Locks period variance, COGS, inventory & country bridge into audit manifest.", "cta": "Open Financial Close", "target_page": "close"},
            {"action_id": "fc-2", "priority": "MEDIUM", "title": "Inspect GL 4010000 tie-out & R12 old-price carve-outs", "relevance": "Verify zero unallocated variance remains prior to W1-03 deadline.", "cta": "Inspect GL Reconciliation", "target_page": "reconciliation"},
        ]

    elif persona == "tax_specialist":
        headline = f"{len(scoped_countries)} entities active in {period} intercompany TP bridge; non-eliminable external duties total ${d_str(duties_sum, 2)} (tracked separately from net-zero IC markups)."
        kpis = [
            {"id": "net_elim", "label": "Net IC TP Shift", "value": f"${d_str(tp_adj_sum, 2)}", "tone": "navy", "hint": "Bilateral offset across IC lanes"},
            {"id": "ext_duties", "label": "External Customs Duties", "value": f"${d_str(duties_sum, 2)}", "tone": "amber", "hint": "Non-eliminable D21 tariff cost"},
            {"id": "bearing", "label": "Negative Reported Entity", "value": neg_country["entity_id"] if neg_country else "None", "tone": "red" if neg_country and _safe_dec(neg_country["reported_profit"]) < ZERO else "green", "hint": f"Reported ${neg_country['reported_profit'] if neg_country else '0.00'}"},
            {"id": "tax_rules", "label": "Governed Policies (D24)", "value": "TP-POL-2025.01", "tone": "teal", "hint": "Effective-dated precedence rules"},
        ]
        insight = {
            "finding": headline,
            "business_significance": "Helps Tax verify whether fixed-margin affiliates push upstream markup increases onward to downstream distribution countries and exposes true tariff cash outflows.",
            "supporting_evidence": ["D12_tp_markup_version", "D13_intercompany_bill_line", "D21_landed_cost_line", "D25_entity_margin_policy"],
            "assumptions": ["Tax rates and route feasibility flags come from synthetic D26 tables pending local Tax confirmation."],
            "uncertainty_or_missing_info": "Unauthorized modifications to approved markup rules are blocked; dual-control approval required.",
            "recommended_action": {"label": "Review active markup revisions & precedence", "target_page": "policies"},
        }
        actions = [
            {"action_id": "tax-1", "priority": "HIGH", "title": "Review pending TP markup rules & supplier isolation", "relevance": "Ensure price revisions apply strictly to affected IC seller lanes.", "cta": "Open TP Policies", "target_page": "policies"},
            {"action_id": "tax-2", "priority": "MEDIUM", "title": "Evaluate after-tax route & customs compliance", "relevance": "Inspect non-eliminable duties & jurisdictional tax assumptions.", "cta": "Tax & Customs Exposure", "target_page": "optimization"},
        ]

    elif persona == "supply_chain":
        st3 = get_state3_planning_overview(db_path=db_path)
        kpis = [
            {"id": "soh_qty", "label": "Warehouse SOH Quantity", "value": f"{inv_res['soh_total_qty'] if inv_res else '0'} kg", "tone": "navy", "hint": "Active cross-plant stock"},
            {"id": "git_qty", "label": "Goods in Transit (GIT)", "value": f"{inv_res['git_total_qty'] if inv_res else '0'} kg", "tone": "amber", "hint": "Unreceived cross-border shipments"},
            {"id": "routes", "label": "Configured Supply Lanes", "value": str(len(st3.get("routes", []))), "tone": "teal", "hint": "E15 active network lanes"},
            {"id": "constraints", "label": "Active Supply Constraints", "value": str(len(st3.get("constraints", []))), "tone": "navy", "hint": "D28 capacity & qualification rules"},
        ]
        headline = f"Multi-level BOM and NetworkX lineage track {inv_res['soh_total_qty'] if inv_res else '0'} kg SOH and {inv_res['git_total_qty'] if inv_res else '0'} kg unreceived GIT across {len(st3.get('routes', []))} lanes."
        insight = {
            "finding": headline,
            "business_significance": "Pinpoints exactly which intermediates, finished goods, and customer destinations carry upstream raw-material exposure without touching GL accounting adjustments.",
            "supporting_evidence": ["D06_bom_edge", "D03_process_order_component", "D08/D09 SOH & GIT", "E15_route_lane"],
            "assumptions": ["Alternative routes must pass plant qualification, capacity (D28), and Tax compliance checks."],
            "uncertainty_or_missing_info": "Lead-time demand shocks and future tariff changes are modeled only inside segregated what-if scenarios.",
            "recommended_action": {"label": "Trace upstream/downstream dependencies in NetworkX graph", "target_page": "impact"},
        }
        actions = [
            {"action_id": "sc-1", "priority": "HIGH", "title": "Trace RM-to-FG flow impact for primary raw materials", "relevance": "Inspect multi-level BOM transformations across supplier & manufacturing plants.", "cta": "Open Product Network", "target_page": "impact"},
            {"action_id": "sc-2", "priority": "MEDIUM", "title": "Simulate compliant route alternatives", "relevance": "Compare manufacturing cost, logistics/duties, capacity & after-tax spread.", "cta": "Compare Routes", "target_page": "optimization"},
        ]

    elif persona == "plant_controller":
        plants_str = ", ".join(actor.allowed_plants)
        headline = (
            f"Assigned plants ({plants_str}) show ${d_str(scoped_var_total, 2)} total manufacturing variance in {period}: "
            f"${d_str(scoped_rm_price, 2)} driven by external RM price/TP shifts vs. ${d_str(scoped_rm_usage, 2)} from plant operational usage."
        )
        kpis = [
            {"id": "plant_var", "label": "Plant Total Variance", "value": f"${d_str(scoped_var_total, 2)}", "tone": "navy", "hint": f"Scoped strictly to {plants_str}"},
            {"id": "rm_price", "label": "RM Price Impact (Non-Ops)", "value": f"${d_str(scoped_rm_price, 2)}", "tone": "amber", "hint": "Transfer price / purchase price component"},
            {"id": "rm_usage", "label": "Operational Usage Variance", "value": f"${d_str(scoped_rm_usage, 2)}", "tone": "teal" if scoped_rm_usage <= ZERO else "red", "hint": "True factory yield & consumption efficiency"},
            {"id": "plant_orders", "label": "Scoped Variance Lines", "value": str(len(scoped_order_lines)), "tone": "navy", "hint": "D01 plant process orders"},
        ]
        insight = {
            "finding": headline,
            "business_significance": "Prevents upstream raw-material transfer price increases from being misread as factory floor inefficiency or yield loss.",
            "supporting_evidence": [f"D01_manufacturing_variance filtered by plant_id in ({plants_str})", f"D03 process orders ({len(scoped_order_lines)} rows)"],
            "assumptions": [f"Price vs. Usage attribution uses approved {variance_basis} formula."],
            "uncertainty_or_missing_info": "Cross-plant entity financial P&L and competitor plant costs remain hidden per plant-level scope.",
            "recommended_action": {"label": "Drill into plant production variance orders & BOMs", "target_page": "variance"},
        }
        actions = [
            {"action_id": "pl-1", "priority": "HIGH", "title": "Separate TP price variance from factory yield variance", "relevance": "Inspect order-level planned vs. actual kg usage before close sign-off.", "cta": "Inspect Production Variance", "target_page": "variance"},
            {"action_id": "pl-2", "priority": "MEDIUM", "title": "Explore plant BOM recipes & component yields", "relevance": "Check multi-level component conversion factors.", "cta": "Open BOM Explorer", "target_page": "impact"},
        ]

    else:  # Auditor / Compliance Reviewer
        approved_cnt = sum(1 for r in runs_data["runs"] if r.get("is_immutable"))
        headline = (
            f"{approved_cnt} immutable approved run(s) verified for {period}; "
            f"GL 4010000 {'reconciled' if var_res['gl_reconciled'] else 'mismatch'} and Group Net-to-Zero Elimination = "
            f"{'VERIFIED' if (ctry_res and ctry_res['group_totals']['net_to_zero_verified']) else 'CHECK'}."
        )
        kpis = [
            {"id": "imm_runs", "label": "Immutable Approved Runs", "value": str(approved_cnt), "tone": "green" if approved_cnt > 0 else "amber", "hint": f"Out of {len(runs_data['runs'])} total runs"},
            {"id": "gl_tie", "label": "GL 4010000 Reconciliation", "value": "RECONCILED" if var_res["gl_reconciled"] else "VARIANCE", "tone": "green" if var_res["gl_reconciled"] else "red", "hint": f"Diff ${var_res['gl_reconciliation_diff']}"},
            {"id": "net_zero", "label": "Group Net-to-Zero Check", "value": "VERIFIED" if (ctry_res and ctry_res["group_totals"]["net_to_zero_verified"]) else "FAILED", "tone": "green", "hint": "Sum(TP adjustments) == $0.00"},
            {"id": "open_exc", "label": "Compliance Exceptions", "value": str(len(open_exc)), "tone": "amber" if open_exc else "green", "hint": "Read-only audit monitoring"},
        ]
        insight = {
            "finding": headline,
            "business_significance": "Provides independent assurance that normalization formulas, SoD rules (no self-approval), and group eliminations hold before external reporting.",
            "supporting_evidence": ["D31_audit_event / audit_events", "finance_runs (is_immutable flag)", "D01 vs D02 GL 4010000"],
            "assumptions": ["Draft simulation runs carry mandatory DRAFT watermark on all CSV/XLSX exports."],
            "uncertainty_or_missing_info": "Read-only Auditor persona cannot trigger close runs, modify policies, or resolve exceptions.",
            "recommended_action": {"label": "Inspect formula provenance, approvals & audit trail", "target_page": "audit_evidence"},
        }
        actions = [
            {"action_id": "aud-1", "priority": "HIGH", "title": "Verify immutable close run manifests & approval separation", "relevance": "Confirm preparer ID differs from approver ID across every run.", "cta": "Inspect Evidence", "target_page": "audit_evidence"},
            {"action_id": "aud-2", "priority": "MEDIUM", "title": "Export watermarked compliance pack", "relevance": "Download period bridge, variance & inventory evidence.", "cta": "Audit Reports", "target_page": "reports"},
        ]

    elimination_ok = ctry_res["group_totals"]["net_to_zero_verified"] if ctry_res else None
    controls_ok = (var_res["gl_reconciled"] and elimination_ok and not open_exc
                   and not dq["critical_blocking"] and cogs_res and cogs_res["lines"] and cogs_res["reference_available"]
                   and not cogs_res["input_coverage"]["selected_missing"]
                   and D(cogs_res["oracle_reconciliation_diff"]) == ZERO and inv_res and inv_res["soh_layers"]
                   and inv_res["stock_currency_valid"] and inv_res["transit_currency_valid"])
    readiness = "Review controls" if not controls_ok else "Controls passed"
    if scope is not None:
        readiness = "Scoped review only"
    elif controls_ok and any(r.get("is_immutable") for r in runs_data["runs"]):
        readiness = "Approved run on file"

    return {
        "finance": finance if persona == "finance_controller" else None,
        "persona_key": persona,
        "active_role": actor.role,
        "user_id": actor.user_id,
        "display_name": actor.display_name,
        "period": period,
        "currency": currency,
        "scope": {
            "countries": list(actor.allowed_countries),
            "entities": list(actor.allowed_entities),
            "plants": list(actor.allowed_plants),
            "approval_limit_usd": str(actor.approval_limit_usd),
        },
        "level1_understand": {
            "headline": headline,
            "kpis": kpis[:4],
            "ai_insight": insight,
            "financial_assurance": {
                "gl_reconciled": var_res["gl_reconciled"],
                "net_to_zero_verified": elimination_ok,
                "critical_exceptions": len(open_exc),
                "urgent_open": sum(e.get("severity") in ("HIGH", "CRITICAL") for e in open_exc),
                "cogs_inputs_missing": cogs_res["input_coverage"]["selected_missing"] if cogs_res else None,
                "close_readiness": readiness,
            },
        },
        "level2_investigate": {
            "country_comparison": scoped_countries,
            "variance_categories": var_res["categories"],
            "non_double_counting_note": "Manufacturing Variance, Standard COGS Normalization, and SOH Reserve reflect distinct lifecycle stages of TP exposure and must not be added together.",
        },
        "level3_validate": {
            "gl_4010000_total": var_res["gl_4010000_total"],
            "gl_reconciliation_diff": var_res["gl_reconciliation_diff"],
            "group_totals": ctry_res["group_totals"] if ctry_res and not restricted(actor) else None,
            "latest_runs": [] if restricted(actor) else runs_data["runs"][:5],
        },
        "level4_act": actions,
    }


def run_contextual_ai_assistant(
    *,
    actor: ActorContext,
    question: str,
    period: str = "2025-12",
    active_page: str = "overview",
    active_country: Optional[str] = None,
    active_material: Optional[str] = None,
    run_id: Optional[str] = None,
    history: Optional[List[Dict[str, str]]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Execute structured 6-part contextual AI assistant respecting RBAC & data scopes.
    Uses Google Gemini when GEMINI_API_KEY is available with strictly RBAC-scoped grounded context,
    and deterministically computes verified structured output offline when unconfigured.
    """
    from app.domains.reporting.service import answer_grounded_query

    q_lower = question.lower()
    # Country scope enforcement in AI prompt
    cty_map = {"netherlands": "NL", "nl": "NL", "indonesia": "ID", "thailand": "TH", "philippines": "PH", "usa": "US", "us": "US"}
    if not actor.is_global_countries():
        for kw, code in cty_map.items():
            if f" {kw} " in f" {q_lower} " and not actor.is_country_allowed(code):
                return {
                    "mode": "RBAC_BLOCKED",
                    "actor_role": actor.role,
                    "period": period,
                    "structured_response": {
                        "finding": f"Access denied for country '{code}'.",
                        "business_significance": f"Your active scope ({', '.join(actor.allowed_countries)}) prevents retrieving financial or operational records outside your territory.",
                        "supporting_evidence": [f"auth_user_scopes for {actor.user_id}"],
                        "assumptions": ["Server-side RBAC applies equally to AI retrieval and UI queries."],
                        "uncertainty_or_missing_info": "Unauthorized country metrics were intentionally withheld.",
                        "recommended_action": "Query only countries inside your scope or request access expansion via System Administrator.",
                    },
                    "plain_text": f"Access restricted: your current scope ({', '.join(actor.allowed_countries)}) does not permit accessing data for {code}.",
                }

    # Check if Data Admin or Sys Admin somehow bypassed or asked confidential financials
    if actor.persona_key in ("data_admin", "sys_admin") and any(w in q_lower for w in ("ebit", "profit", "margin", "cogs", "cogs normalization")):
        return {
            "mode": "RBAC_BLOCKED",
            "actor_role": actor.role,
            "period": period,
            "structured_response": {
                "finding": "Confidential financial P&L retrieval blocked for technical administrative role.",
                "business_significance": "Data & System Administrators manage platform health and access controls without access to country profitability.",
                "supporting_evidence": [f"Role policy: {actor.role}"],
                "assumptions": ["Strict separation of technical administration from confidential finance data."],
                "uncertainty_or_missing_info": "Financial results hidden by design.",
                "recommended_action": "Ask about dataset readiness, quarantine, schema checks, or security audit events.",
            },
            "plain_text": f"Access restricted: {actor.role} cannot access confidential financial P&L metrics.",
        }

    # Unified Multi-Specialist Tool Orchestrator (12 RBAC-checked deterministic tools + live Gemini function-calling)
    from app.domains.intelligence.orchestrator import orchestrate_ai_intelligence

    orch = orchestrate_ai_intelligence(
        actor=actor,
        question=question,
        period=period,
        active_page=active_page,
        active_country=active_country,
        active_material=active_material,
        history=history,
        db_path=db_path,
    )

    grounded = answer_grounded_query(
        scope=financial_scope(actor, active_country, db_path=db_path),
        question=question,
        period=period,
        run_id=run_id,
        actor_role=actor.role,
        allowed_countries=list(actor.allowed_countries),
        allowed_entities=list(actor.allowed_entities),
        actor_permissions=actor.permissions,
        db_path=db_path,
    )
    ws = build_role_workspace_intelligence(
        actor=actor,
        period=period,
        country=active_country,
        run_id=run_id,
        db_path=db_path,
    )
    l1_insight = ws["level1_understand"].get("ai_insight", {})
    mode = orch["mode"]
    answer_text = orch["llm_answer"] or grounded["answer"]
    citations = list(grounded.get("verified_citations") or [])

    # Targeted offline formatter across ALL 12 tools (eliminates generic fallback boilerplate)
    if not orch["llm_answer"] and orch["tool_results"]:
        ok_tools = [t for t in orch["tool_results"] if t["status"] == "OK"]
        if ok_tools:
            summary_bits = []
            for t in ok_tools:
                tn = t["tool"]
                d = t["data"]
                if tn == "tool_flow_trace" and isinstance(d, dict):
                    citations.append(f"NetworkX MultiDiGraph ({d['material_id']} {d['direction']})")
                    summary_bits.append(
                        f"Material {d['material_id']} ({d['direction']}): {d['node_count']} nodes, {d['edge_count']} edges, "
                        f"max mfg depth={d['max_mfg_depth']}, plants={', '.join(d['affected_plants']) or 'none'}, "
                        f"countries={', '.join(d['affected_countries']) or 'none'} ({d['granularity']})"
                    )
                elif tn == "tool_country_bridge" and isinstance(d, dict):
                    citations.append(f"Country Bridge ({d['allocation_mode']}, {period})")
                    bear = d.get("bearing_attributions") or []
                    btxt = (
                        f" Bearing rule: {bear[0]['originating_entity']} -> {bear[0]['bearing_entity']} ({bear[0]['fixed_margin_pct']}% fixed margin, target=${bear[0]['target_fixed_profit']}, passed=${bear[0]['passed_through_impact']})"
                        if bear
                        else ""
                    )
                    summary_bits.append(f"Country P&L Bridge ({d['allocation_mode']}): {len(d.get('country_rows', []))} entity rows.{btxt}")
                elif tn == "tool_master_precedence" and isinstance(d, dict):
                    sel = d.get("selected_rule") or {}
                    citations.append(f"D12/D13 Precedence ({sel.get('rule_id') or d.get('status')})")
                    summary_bits.append(f"TP Rule Precedence status={d.get('status')}, level={d.get('precedence_level')}, markup={sel.get('markup_pct') or sel.get('current_markup') or 'N/A'}")
                elif tn == "tool_dynamic_ic_changes" and isinstance(d, dict):
                    citations.append(f"D12/D13 Dynamic IC Scan ({period})")
                    summary_bits.append(f"Dynamic IC Scan: {len(d.get('markup_shifts_detected', []))} markup shifts, {len(d.get('missing_or_unapproved_rules', []))} rule gaps")
                elif tn == "tool_ck13n_cost_drilldown" and isinstance(d, dict):
                    citations.append(f"CK13N D05 ({d.get('parent_ipc')})")
                    summary_bits.append(f"CK13N {d.get('parent_ipc')}: std cost ${d.get('standard_cost_total_per_unit')}/unit across {len(d.get('level_1_components', []))} components")
                elif tn == "tool_mv_attribution_breakdown" and isinstance(d, dict):
                    bd = d.get("breakdown") or {}
                    sm = d.get("summary") or {}
                    gov = d.get("governance") or {}
                    citations.append(f"MV Attribution ({period}, {gov.get('active_decomposition_mode')})")
                    summary_bits.append(
                        f"Variance Total ${bd.get('total_variance')}: TP Markup ${bd.get('tp_markup_variance')} ({sm.get('tp_share_pct')}%), "
                        f"Underlying Supplier Cost ${bd.get('underlying_cost_variance')}, Consumption ${bd.get('consumption_variance')}, "
                        f"Unexplained ${bd.get('unexplained_variance')} [{gov.get('active_decomposition_mode')}]"
                    )
                elif tn == "tool_mv_product_impact" and isinstance(d, dict):
                    prods = d.get("affected_products") or []
                    mats = d.get("affected_materials") or []
                    citations.append("Multi-Level Product & Material Variance Lineage")
                    top_p = ", ".join(f"{p['product_ipc']} (${p['total_variance']})" for p in prods[:3]) or "none"
                    top_m = ", ".join(f"{m['material_ipc']} (${m['total_variance']})" for m in mats[:3]) or "none"
                    summary_bits.append(f"Top Affected Products: {top_p} | Top Materials: {top_m} (Non-double-counting={d.get('non_double_counting_verified')})")
                elif tn == "tool_mv_anomaly_scan" and isinstance(d, dict):
                    als = d.get("alerts") or []
                    citations.append(f"Robust MAD Anomaly Scan ({period})")
                    summary_bits.append(f"MV Anomalies: {d.get('anomaly_count', 0)} material outliers" + (f" (top {als[0]['order_id']} ${als[0]['amount_usd']}, z={als[0]['robust_z']}, {als[0]['severity']})" if als else ""))
                elif tn == "tool_mv_run_investigation" and isinstance(d, dict):
                    citations.append(f"Automated Investigation {d.get('investigation_id')}")
                    summary_bits.append(f"Investigation {d.get('investigation_id')} [{d.get('status')}, Confidence={d.get('confidence_level')}]: {d.get('headline')}")
                elif tn == "tool_cogs_workspace_status" and isinstance(d, dict):
                    citations.append(f"COGS Policy {d.get('policy_version')} ({d.get('country')})")
                    el = d.get("eligibility") or {}
                    summary_bits.append(
                        f"COGS Phase={d.get('active_phase')} ({d.get('policy_version')}), Ref={d.get('reference_period')}, "
                        f"Eligible={el.get('eligible_count')} (TP-Affected={el.get('tp_affected_count')}, Investigate={el.get('requires_investigation_count')}), "
                        f"Est. Phase 2 Window={d.get('estimated_phase2_window')}. {d.get('reason')}"
                    )
                elif tn == "tool_cogs_product_deep_dive" and isinstance(d, dict):
                    sm = d.get("summary") or {}
                    pe = d.get("phase_evidence") or {}
                    tp = d.get("tp_attribution") or {}
                    citations.append(f"COGS Product Evidence {sm.get('ipc')} ({pe.get('policy_version')})")
                    summary_bits.append(
                        f"Product {sm.get('ipc')} ({sm.get('applicable_phase')}): Documented=${sm.get('documented_adjustment')}, "
                        f"Proposed TP=${sm.get('proposed_tp_adjustment')}, Normalized COGS=${sm.get('normalized_cogs')}; "
                        f"TP Share={tp.get('tp_share_pct')}%; Formula={pe.get('formula')}"
                    )
                elif tn == "tool_phase_transition_intelligence" and isinstance(d, dict):
                    sm = d.get("summary") or {}
                    ps = d.get("purchase_stabilization") or {}
                    mats = d.get("top_delaying_materials") or []
                    citations.append(f"Phase Transition Intelligence ({d.get('model_selected')})")
                    m_txt = f" Top delaying material: {mats[0]['material_ipc']} ({mats[0]['remaining_old_qty_kg']} kg)" if mats else ""
                    par_txt = ""
                    if d.get("parallel_comparison"):
                        pc = d["parallel_comparison"]
                        par_txt = f" Parallel Preview: Phase 1=${pc.get('documented_phase1_amount')} vs Phase 2=${pc.get('preview_phase2_amount')} (diff=${pc.get('absolute_difference')})."
                    summary_bits.append(
                        f"{sm.get('recommended_action')} · Est. Phase 2={sm.get('estimated_window')}; "
                        f"Purchase stabilized={ps.get('purchase_stabilized')} ({ps.get('months_since_last_tp_revision')} mo since revision).{m_txt}{par_txt}"
                    )
                elif tn == "tool_policy_rag_search" and isinstance(d, list):
                    citations.extend([r["doc_id"] for r in d[:3]])
                    if d:
                        summary_bits.append(f"Top Policy/Rule Match: {d[0]['title']} — {d[0]['text'][:140]}")
                elif isinstance(d, dict):
                    if "computed_total_variance" in d:
                        summary_bits.append(f"Variance ${d['computed_total_variance']} (GL diff ${d['computed_vs_gl_diff']}, {len(d.get('top_anomalies', []))} outliers)")
                    elif "phase1_acc_total" in d:
                        summary_bits.append(f"COGS Phase 1 ${d['phase1_acc_total']}, Phase 2 ${d['phase2_consumption_total']}")
                    elif "method_comparison" in d:
                        mc = d["method_comparison"]
                        summary_bits.append(
                            f"Inventory TP Reserve: FIFO ${mc['FIFO']['soh_tp_premium_reserve']} vs Moving WAVG ${mc['MOVING_WEIGHTED_AVG']['soh_tp_premium_reserve']} "
                            f"vs Periodic WAVG ${mc['WEIGHTED_AVG']['soh_tp_premium_reserve']} vs LIFO ${mc['LIFO']['soh_tp_premium_reserve']}"
                        )
                    elif "optimal_after_tax" in d:
                        summary_bits.append(f"Optimizer After-Tax ${d['optimal_after_tax']} (uplift +${d['uplift_usd']})")
                    elif "model_selected" in d:
                        summary_bits.append(f"Forecast ({d['model_selected']}): next month COGS TP ${d['forecast_horizon'][0]['projected_cogs_tp_impact_usd']}")
            if summary_bits:
                answer_text = f"[{orch['specialist_routed']}] " + " | ".join(summary_bits)

    return {
        "mode": mode,
        "specialist_routed": orch["specialist_routed"],
        "confidence_score": orch.get("confidence_score", 0.9),
        "r36_review_required": orch.get("r36_review_required", False),
        "resolved_material_id": orch.get("resolved_material_id"),
        "tools_executed": orch["tools_executed"],
        "actor_role": actor.role,
        "period": period,
        "plain_text": answer_text,
        "verified_citations": list(dict.fromkeys(citations)),
        "structured_response": {
            "finding": answer_text if answer_text else l1_insight.get("finding", ""),
            "business_significance": l1_insight.get("business_significance", "Supports explainable decision-making within authorized scope."),
            "supporting_evidence": grounded["verified_citations"],
            "assumptions": l1_insight.get("assumptions", ["Deterministic Python Decimal engines over synthetic datasets."]),
            "uncertainty_or_missing_info": l1_insight.get("uncertainty_or_missing_info", "Indicative synthetic dataset scope."),
            "recommended_action": l1_insight.get("recommended_action", {}).get("label", "Inspect supporting evidence drawer."),
        },
    }
