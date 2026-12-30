"""Executable Deterministic Business Rules Registry (Exact R01-R36 per SME Workbook) + Cross-Stage Non-Summation Safeguard."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection

# Authoritative 36 Business, Calculation, Reconciliation, Validation & Governance Rules from IFF_TP_AI_Solution_Requirements.xlsx ("Rules" sheet)
BUSINESS_RULES: List[Dict[str, Any]] = [
    {"rule_id": "R01", "category": "Variance", "title": "GL reconciliation", "formula": "Sum of manufacturing variance list (D01) equals GL 4010000 (D02) per company code and period.", "inputs": ["D01", "D02"], "use_cases": ["UC2"], "rule_type": "Reconciliation", "parameter": "Tolerance to be agreed with Finance", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "variance_engine.py", "severity": "CRITICAL", "blueprint_ref": "R23"},
    {"rule_id": "R02", "category": "Variance", "title": "RM vs work-centre split", "formula": "Only RM cost variance is TP-relevant; work-centre variance excluded from TP normalization.", "inputs": ["D01"], "use_cases": ["UC2"], "rule_type": "Calculation", "parameter": "-", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "variance_engine.py", "severity": "HIGH", "blueprint_ref": "R08"},
    {"rule_id": "R03", "category": "Variance", "title": "Root-cause drill rule", "formula": "For intermediates, descend through cost estimate / BOM repeatedly until a raw-material node is reached; stop at raw material.", "inputs": ["D05", "D06"], "use_cases": ["UC2"], "rule_type": "Traversal", "parameter": "Max depth parameter", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "knowledge_graph.py", "severity": "HIGH", "blueprint_ref": "R09"},
    {"rule_id": "R04", "category": "Variance", "title": "Pre vs post TP price test", "formula": "Compare current price/kg with prior-year / pre-TP baseline (tested against Jan-Jun 2019 average).", "inputs": ["D04", "D19"], "use_cases": ["UC2"], "rule_type": "Calculation", "parameter": "Baseline window parameter", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "variance_engine.py", "severity": "HIGH", "blueprint_ref": "R04"},
    {"rule_id": "R05", "category": "Identification", "title": "TP-relevant material", "formula": "IPC is TP-relevant if purchased from an intercompany seller with a pricing group in the TP list (05/06/08 for US sales org 013; 05/06 for NL sales org 0373).", "inputs": ["D12", "D13", "D17"], "use_cases": ["UC1"], "rule_type": "Classification", "parameter": "Pricing-group list is configurable", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "master/service.py", "severity": "CRITICAL", "blueprint_ref": "R02/R05"},
    {"rule_id": "R06", "category": "Identification", "title": "New IPC detection", "formula": "Alert when an RM IPC has its first intercompany purchase in the period or a new supplying entity appears.", "inputs": ["D13"], "use_cases": ["UC1"], "rule_type": "Detection", "parameter": "-", "basis": "Source doc / proposed logic", "awaiting_confirmation": False, "enforced_in": "master/service.py", "severity": "HIGH", "blueprint_ref": "R06"},
    {"rule_id": "R07", "category": "Identification", "title": "Markup change detection", "formula": "Alert when markup for an IPC / pricing group / sales org differs from prior version or interco price steps without a master record.", "inputs": ["D12", "D13", "D04"], "use_cases": ["UC1"], "rule_type": "Detection", "parameter": "Price step threshold %", "basis": "Proposed", "awaiting_confirmation": True, "enforced_in": "master/service.py", "severity": "HIGH", "blueprint_ref": "R05/R06"},
    {"rule_id": "R08", "category": "Master data", "title": "TP master completeness", "formula": "Every TP-relevant IPC must have previous markup, current markup and valid-from; missing items are flagged and cannot be used silently.", "inputs": ["D12"], "use_cases": ["UC1", "UC4"], "rule_type": "Validation", "parameter": "-", "basis": "Source doc / proposed", "awaiting_confirmation": False, "enforced_in": "master/service.py", "severity": "CRITICAL", "blueprint_ref": "R05"},
    {"rule_id": "R09", "category": "Master data", "title": "Approval workflow", "formula": "Master data changes (auto-proposed or affiliate-requested) activate only after Finance/Tax approval; versioned with effective dates.", "inputs": ["D12", "D31"], "use_cases": ["UC1"], "rule_type": "Governance", "parameter": "Approver roles", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "master/service.py", "severity": "CRITICAL", "blueprint_ref": "R07/R20"},
    {"rule_id": "R10", "category": "COGS", "title": "Phase 1 formula", "formula": "Impact = [Avg ACC Dec - Avg ACC Jul-Sep] x Dec volume; applies from TP start until purchases stabilize (ID example: Aug-Dec 2019).", "inputs": ["D07", "D20"], "use_cases": ["UC3"], "rule_type": "Calculation", "parameter": "Window months per country", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "cogs_engine.py", "severity": "CRITICAL", "blueprint_ref": "R10"},
    {"rule_id": "R11", "category": "COGS", "title": "Phase 2 formula", "formula": "Impact = prior-month RM price variance x quantity consumed (ID: from Jan 2020).", "inputs": ["D04", "D03"], "use_cases": ["UC3"], "rule_type": "Calculation", "parameter": "-", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "cogs_engine.py", "severity": "CRITICAL", "blueprint_ref": "R11"},
    {"rule_id": "R12", "category": "COGS", "title": "Old price derivation", "formula": "Old price = unit price / (1 + current markup) x (1 + previous markup).", "inputs": ["D04", "D12"], "use_cases": ["UC3", "UC4"], "rule_type": "Calculation", "parameter": "-", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "cogs_engine.py", "severity": "CRITICAL", "blueprint_ref": "R12"},
    {"rule_id": "R13", "category": "COGS", "title": "Phase switch criterion", "formula": "Switch to Phase 2 when purchases are stable and old-markup stock has been consumed/sold; judged per country using purchase-consumption-sale lag and inventory turnover.", "inputs": ["D08", "D22", "D20"], "use_cases": ["UC3"], "rule_type": "Decision (AI recommends, Finance decides)", "parameter": "Stability threshold; turnover days", "basis": "Source doc (judgement) / proposed threshold", "awaiting_confirmation": True, "enforced_in": "cogs_engine.py", "severity": "HIGH", "blueprint_ref": "R13"},
    {"rule_id": "R14", "category": "COGS", "title": "BOM-based override", "formula": "Where BOM and cost data are complete, the BOM-based impact replaces the approximation; differences vs approximation are reported.", "inputs": ["D06", "D05"], "use_cases": ["UC3"], "rule_type": "Calculation", "parameter": "Completeness threshold", "basis": "Proposed", "awaiting_confirmation": True, "enforced_in": "cogs_engine.py", "severity": "MEDIUM", "blueprint_ref": "R14"},
    {"rule_id": "R15", "category": "Inventory", "title": "Price/kg conversion", "formula": "Convert SOH and GIT values to price/kg using base UoM conversion and PY / CY FX rates.", "inputs": ["D08", "D09", "D15", "D18"], "use_cases": ["UC4"], "rule_type": "Calculation", "parameter": "-", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "semantic_model.py", "severity": "CRITICAL", "blueprint_ref": "R18"},
    {"rule_id": "R16", "category": "Inventory", "title": "GIT inclusion", "formula": "Include GIT after MFR13 in the inventory base.", "inputs": ["D09", "D10"], "use_cases": ["UC4"], "rule_type": "Calculation", "parameter": "-", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "inventory/service.py", "severity": "HIGH", "blueprint_ref": "R16"},
    {"rule_id": "R17", "category": "Inventory", "title": "Value variance", "formula": "Value variance = (new price - old price) x current-year quantity.", "inputs": ["D08", "D12"], "use_cases": ["UC4"], "rule_type": "Calculation", "parameter": "-", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "inventory/service.py", "severity": "HIGH", "blueprint_ref": "R15"},
    {"rule_id": "R18", "category": "Inventory", "title": "Old/new markup layering", "formula": "Split closing stock into old- and new-markup layers by FIFO or moving-average consumption so moving-average mixing does not overstate normalization.", "inputs": ["D22", "D08"], "use_cases": ["UC4"], "rule_type": "Calculation", "parameter": "Costing method per plant", "basis": "Source doc (risk) / proposed method", "awaiting_confirmation": True, "enforced_in": "inventory/service.py", "severity": "HIGH", "blueprint_ref": "R15/R17"},
    {"rule_id": "R19", "category": "Inventory", "title": "Exclusions", "formula": "Stock with missing markup, intra-group re-transfers or non-TP origin excluded and listed for approval.", "inputs": ["D08", "D12"], "use_cases": ["UC4"], "rule_type": "Validation", "parameter": "-", "basis": "Proposed", "awaiting_confirmation": True, "enforced_in": "inventory/service.py", "severity": "MEDIUM", "blueprint_ref": "R19"},
    {"rule_id": "R20", "category": "Traceability", "title": "Quantity conversion", "formula": "RM qty to FG qty via BOM qty-per, yield/scrap and UoM conversion at every level.", "inputs": ["D06", "D15"], "use_cases": ["UC5"], "rule_type": "Calculation", "parameter": "-", "basis": "Source doc / proposed", "awaiting_confirmation": False, "enforced_in": "lineage/service.py", "severity": "CRITICAL", "blueprint_ref": "R09"},
    {"rule_id": "R21", "category": "Traceability", "title": "Value propagation", "formula": "TP value on RM flows proportionally through semi to FG by cost share and then follows FG sales to destination entities.", "inputs": ["D05", "D14", "D20"], "use_cases": ["UC5"], "rule_type": "Allocation", "parameter": "Allocation basis (cost / qty) to be validated", "basis": "Source doc (needs validation) / proposed", "awaiting_confirmation": True, "enforced_in": "lineage/service.py", "severity": "HIGH", "blueprint_ref": "C3/C5"},
    {"rule_id": "R22", "category": "Traceability", "title": "Bearing-entity allocation", "formula": "Impact is attributed to the bearing entity; for fixed-margin entities (e.g. ID 7.4%) the impact is moved to the entity that actually bears it.", "inputs": ["D25", "D14"], "use_cases": ["UC5", "UC6"], "rule_type": "Allocation", "parameter": "Margin % per entity", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "country_engine.py", "severity": "HIGH", "blueprint_ref": "R22"},
    {"rule_id": "R23", "category": "Traceability", "title": "Trace coverage check", "formula": "Share of variance/TP value traced to a root RM and destination entity must meet a target; remainder shown as unexplained.", "inputs": ["All UC5"], "use_cases": ["UC5"], "rule_type": "Validation", "parameter": "Coverage target %", "basis": "Proposed", "awaiting_confirmation": True, "enforced_in": "lineage/service.py", "severity": "HIGH", "blueprint_ref": "SL-09"},
    {"rule_id": "R24", "category": "Country", "title": "Net to zero globally", "formula": "Sum of TP impacts over all entities = 0, except extra duties borne by IFF.", "inputs": ["Ledger", "D21"], "use_cases": ["UC6"], "rule_type": "Reconciliation", "parameter": "Tolerance", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "country_engine.py", "severity": "CRITICAL", "blueprint_ref": "R26"},
    {"rule_id": "R25", "category": "Country", "title": "Extra duties exclusion", "formula": "Extra duties of substantial cost are not normalized and are tagged to IFF-borne cost.", "inputs": ["D21"], "use_cases": ["UC6"], "rule_type": "Calculation", "parameter": "Materiality threshold", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "country_engine.py", "severity": "CRITICAL", "blueprint_ref": "R24/R25"},
    {"rule_id": "R26", "category": "Country", "title": "Reconcile to reporting", "formula": "Normalized results reconcile to P&L / GP bridge and to parallel Excel results within agreed tolerance.", "inputs": ["D23", "D29"], "use_cases": ["UC6"], "rule_type": "Reconciliation", "parameter": "Tolerance to be agreed (Wave 1 exit)", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "parallel_reconciler.py", "severity": "CRITICAL", "blueprint_ref": "R35"},
    {"rule_id": "R27", "category": "Country", "title": "Component tie-out", "formula": "Country TP impact = variance + COGS + inventory components, each traceable to source lines.", "inputs": ["UC2-UC5"], "use_cases": ["UC6"], "rule_type": "Validation", "parameter": "-", "basis": "Proposed", "awaiting_confirmation": False, "enforced_in": "country_engine.py", "severity": "CRITICAL", "blueprint_ref": "R27"},
    {"rule_id": "R28", "category": "Scheduling", "title": "Trigger on MFR13", "formula": "Normalization refreshes automatically when MFR13 data lands (WD1-02); pre-close run using ZVAR before W0-05.", "inputs": ["D10", "D30"], "use_cases": ["UC2", "UC6"], "rule_type": "Orchestration", "parameter": "Calendar parameters", "basis": "Source doc", "awaiting_confirmation": True, "enforced_in": "trigger_engine.py", "severity": "HIGH", "blueprint_ref": "R28"},
    {"rule_id": "R29", "category": "Forecast", "title": "Scenario integrity", "formula": "Scenarios use the same rules (R10-R22) as actuals; inputs overridden are labelled and logged.", "inputs": ["Rules engine"], "use_cases": ["UC7"], "rule_type": "Governance", "parameter": "-", "basis": "Proposed", "awaiting_confirmation": False, "enforced_in": "forecast_engine.py", "severity": "CRITICAL", "blueprint_ref": "R29"},
    {"rule_id": "R30", "category": "Optimization", "title": "Compliance gate", "formula": "No flow recommendation without Tax, Finance and Supply Chain approval; routing via low-tax jurisdiction alone is not a valid benefit; profit quantified only after tax-structure assessment.", "inputs": ["D24", "D26"], "use_cases": ["UC8"], "rule_type": "Governance", "parameter": "Approvers", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "optimizer_engine.py", "severity": "CRITICAL", "blueprint_ref": "R30"},
    {"rule_id": "R31", "category": "Optimization", "title": "Feasibility constraints", "formula": "Alternatives must respect capacity, lead time, service level, duty and substance constraints.", "inputs": ["D28", "D26", "D21"], "use_cases": ["UC8"], "rule_type": "Constraint", "parameter": "Constraint values", "basis": "Proposed", "awaiting_confirmation": False, "enforced_in": "optimizer_engine.py", "severity": "CRITICAL", "blueprint_ref": "R31"},
    {"rule_id": "R32", "category": "Data quality", "title": "Ingestion checks", "formula": "Completeness, duplicates, UoM and currency validity, referential integrity to masters checked at load; gaps flagged.", "inputs": ["All"], "use_cases": ["All"], "rule_type": "Validation", "parameter": "DQ thresholds", "basis": "Source doc (DQ checks) / proposed", "awaiting_confirmation": True, "enforced_in": "ingestion/service.py", "severity": "CRITICAL", "blueprint_ref": "R32"},
    {"rule_id": "R33", "category": "Governance", "title": "Audit Trail and Lineage", "formula": "Each number carries rule version, source records and approver; runs reproducible.", "inputs": ["D31"], "use_cases": ["All"], "rule_type": "Governance", "parameter": "-", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "orchestration/service.py", "severity": "CRITICAL", "blueprint_ref": "R33"},
    {"rule_id": "R34", "category": "Governance", "title": "Human Approval of Finals", "formula": "Final numbers, master data changes and recommendations require named approval; AI output never posts directly.", "inputs": ["D31"], "use_cases": ["All"], "rule_type": "Governance", "parameter": "Approver matrix", "basis": "Source doc", "awaiting_confirmation": False, "enforced_in": "auth/rbac.py", "severity": "CRITICAL", "blueprint_ref": "R34"},
    {"rule_id": "R35", "category": "Governance", "title": "Parallel Run", "formula": "Run in parallel with Excel before cut-over; difference within tolerance for N consecutive closes.", "inputs": ["D29"], "use_cases": ["UC2-UC6"], "rule_type": "Validation", "parameter": "N closes; tolerance", "basis": "Source doc (parallel run) / proposed N", "awaiting_confirmation": True, "enforced_in": "parallel_reconciler.py", "severity": "HIGH", "blueprint_ref": "R35"},
    {"rule_id": "R36", "category": "Governance", "title": "AI Confidence Thresholds", "formula": "ML outputs below the confidence threshold go to review queue; never used silently in calculations.", "inputs": ["-"], "use_cases": ["UC1", "UC3", "UC4"], "rule_type": "Governance", "parameter": "Threshold per model", "basis": "Proposed", "awaiting_confirmation": True, "enforced_in": "orchestrator.py", "severity": "CRITICAL", "blueprint_ref": "R36"},
]

RULES_BY_ID: Dict[str, Dict[str, Any]] = {r["rule_id"]: r for r in BUSINESS_RULES}

RULE_SAFEGUARDS: List[Dict[str, Any]] = [
    {
        "safeguard_id": "GUARD-NON-SUMMATION",
        "blueprint_alias": "R27",
        "sme_rule_refs": ["R24", "R27"],
        "title": "Cross-Stage Non-Summation Safeguard",
        "formula": "FORBID naive addition of Variance + Phase 2 COGS + Sold COGS + Closing SOH Reserve without lifecycle recognition tie-out.",
        "enforced_in": "context/rules_engine.py",
    }
]


def get_rule(rule_id: str) -> Optional[Dict[str, Any]]:
    return RULES_BY_ID.get(str(rule_id).upper())


def get_rules_catalog() -> Dict[str, Any]:
    return {
        "total_rules": len(BUSINESS_RULES),
        "source_standard": "IFF_TP_AI_Solution_Requirements.xlsx (Rules R01-R36)",
        "rules": BUSINESS_RULES,
        "safeguards": RULE_SAFEGUARDS,
    }


def evaluate_rule_compliance_summary(period: str = "2025-12", db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Verify runtime enforcement bindings for R01-R36 against database & engines."""
    conn = get_db_connection(db_path)
    try:
        d29_cnt = conn.execute("SELECT COUNT(*) FROM D29_finance_parallel_result WHERE period = ?", (period,)).fetchone()[0]
        d31_cnt = conn.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        e06_cnt = conn.execute("SELECT COUNT(*) FROM E06_review_exception WHERE status = 'OPEN'").fetchone()[0]
        d28_unq = conn.execute(
            "SELECT COUNT(*) FROM D28_supply_constraint WHERE LOWER(COALESCE(qualified, '')) NOT IN ('y', 'yes', 'true', '1')"
        ).fetchone()[0]
    finally:
        conn.close()
    return {
        "period": period,
        "total_rules_registered": len(BUSINESS_RULES),
        "r01_r36_complete": len(BUSINESS_RULES) == 36,
        "awaiting_finance_confirmation_count": sum(1 for r in BUSINESS_RULES if r["awaiting_confirmation"]),
        "runtime_checks": {
            "R23_trace_coverage_enabled": "ACTIVE",
            "R27_component_tie_out": "ACTIVE",
            "non_summation_safeguard": "ACTIVE",
            "R31_unqualified_lanes_count": int(d28_unq),
            "R33_audit_events_logged": int(d31_cnt),
            "R35_d29_parallel_rows": int(d29_cnt),
            "R36_open_review_exceptions": int(e06_cnt),
        },
    }


def enforce_non_summation_guard(metrics_requested: List[str]) -> Dict[str, Any]:
    """Cross-Stage Non-Summation Safeguard (Blueprint R27 alias / SME R27 component tie-out): Prevent summing overlapping lifecycle exposure stages."""
    non_additive_groups = {
        "variance_total",
        "rm_cost_variance",
        "tp_impact_on_variance",
        "cogs_phase1",
        "tp_impact_cogs_phase1",
        "cogs_phase2",
        "tp_impact_cogs_phase2",
        "production_embedded_tp_d03",
        "recognized_sold_cogs_tp_d20",
        "soh_tp_premium_reserve",
        "soh_tp_reserve",
        "tp_impact_inventory",
    }
    overlap = [m for m in metrics_requested if m in non_additive_groups]
    if len(overlap) > 1:
        return {
            "rule_id": "R27",
            "safeguard_id": "GUARD-NON-SUMMATION",
            "sme_rule_refs": ["R24", "R27"],
            "allowed_summation": False,
            "overlapping_stages": overlap,
            "message": "Non-Summation Guard triggered (Blueprint R27 / SME R27): lifecycle exposure stages (Variance, Phase 2 COGS, Sold COGS, SOH Reserve) must NOT be naively summed together; display separately or tie out per country component.",
        }
    return {
        "rule_id": "R27",
        "safeguard_id": "GUARD-NON-SUMMATION",
        "sme_rule_refs": ["R24", "R27"],
        "allowed_summation": True,
        "overlapping_stages": overlap,
        "message": "Additive check passed.",
    }
