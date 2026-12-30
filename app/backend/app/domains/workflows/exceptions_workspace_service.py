"""Centralized Exceptions Workspace Service (Screen 9).

Unifies proactive business triggers, audit_exceptions, E06_review_exception,
raw_quarantine, cross_role_workflows, and Controller feedback into a 3-tab
action-oriented workflow (Open Issues, Awaiting Response, Resolved) with
rule-based prioritization, genuine recalculation-backed resolution
verification, non-deletable audit history, and strict RBAC/country scoping.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional
import uuid

from fastapi import HTTPException

from app.auth.rbac import ActorContext
from app.core.decimal_utils import D, ZERO, d_str
from app.core.read_cache import invalidate_read_cache
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.scope import restricted
from app.domains.orchestration.service import create_exception, log_audit_event

OPEN_STATUSES = {"DETECTED", "ASSIGNED", "INVESTIGATING", "REOPENED", "PENDING_VERIFICATION", "OPEN", "IN_WORKFLOW"}
AWAITING_STATUSES = {"AWAITING_DATA", "AWAITING_CLARIFICATION", "AWAITING_AUTHORIZATION", "AWAITING_RESPONSE"}
RESOLVED_STATUSES = {"VERIFIED_RESOLVED", "AUTHORIZED_DISPOSITION", "RESOLVED", "CLOSED"}

_CATEGORY_META: Dict[str, Dict[str, Any]] = {
    "TP_POLICY": {
        "label": "Transfer pricing",
        "component": "policies",
        "tab": 2,
        "action": "Open Transfer Pricing",
        "calcs": [("Transfer Pricing", "policies", 2), ("Manufacturing Variance", "variance", 0), ("Standard COGS", "cogs", 0)],
        "default_team": "Transfer Pricing & Tax",
    },
    "TP_CHANGE": {
        "label": "Transfer pricing",
        "component": "policies",
        "tab": 2,
        "action": "Open Transfer Pricing",
        "calcs": [("Transfer Pricing", "policies", 2), ("Standard COGS", "cogs", 0), ("Inventory & GIT", "inventory", 0)],
        "default_team": "Transfer Pricing & Tax",
    },
    "MASTER_DATA_GAP": {
        "label": "Transfer pricing",
        "component": "policies",
        "tab": 3,
        "action": "Open Transfer Pricing",
        "calcs": [("Transfer Pricing", "policies", 3), ("Manufacturing Variance", "variance", 0), ("Standard COGS", "cogs", 0)],
        "default_team": "Transfer Pricing & Tax",
    },
    "R36_LOW_CONFIDENCE_CLASSIFICATION": {
        "label": "Product lineage",
        "component": "impact",
        "tab": 0,
        "action": "Open Product Flow Explorer",
        "calcs": [("Product Flow Explorer", "impact", 0), ("Transfer Pricing", "policies", 0)],
        "default_team": "Transfer Pricing & Tax",
    },
    "MANUFACTURING_VARIANCE": {
        "label": "Manufacturing",
        "component": "variance",
        "tab": 1,
        "action": "Open Manufacturing Variance",
        "calcs": [("Manufacturing Variance", "variance", 1), ("Product Flow Explorer", "impact", 1), ("Financial Reconciliation", "reconciliation", 1)],
        "default_team": "Finance Analyst",
    },
    "VARIANCE_SPIKE": {
        "label": "Manufacturing",
        "component": "variance",
        "tab": 1,
        "action": "Open Manufacturing Variance",
        "calcs": [("Manufacturing Variance", "variance", 1), ("Financial Reconciliation", "reconciliation", 1)],
        "default_team": "Finance Analyst",
    },
    "COGS_NORMALIZATION": {
        "label": "Standard COGS",
        "component": "cogs",
        "tab": 0,
        "action": "Open Standard COGS",
        "calcs": [("Standard COGS", "cogs", 0), ("Country Profitability", "country", 0), ("Financial Reconciliation", "reconciliation", 1)],
        "default_team": "Finance Analyst",
    },
    "COGS": {
        "label": "Standard COGS",
        "component": "cogs",
        "tab": 0,
        "action": "Open Standard COGS",
        "calcs": [("Standard COGS", "cogs", 0), ("Financial Reconciliation", "reconciliation", 1)],
        "default_team": "Finance Analyst",
    },
    "PHASE_TRANSITION": {
        "label": "Phase transition",
        "component": "cogs",
        "tab": 1,
        "action": "Open Phase Transition",
        "calcs": [("Phase Transition", "cogs", 1), ("Inventory & GIT", "inventory", 0)],
        "default_team": "Finance Controller",
    },
    "MIXED_INVENTORY": {
        "label": "Inventory",
        "component": "inventory",
        "tab": 2,
        "action": "Open Inventory & GIT",
        "calcs": [("Inventory & GIT", "inventory", 2), ("Standard COGS", "cogs", 1)],
        "default_team": "Finance Analyst",
    },
    "INVENTORY": {
        "label": "Inventory",
        "component": "inventory",
        "tab": 0,
        "action": "Open Inventory & GIT",
        "calcs": [("Inventory & GIT", "inventory", 0), ("Financial Reconciliation", "reconciliation", 1)],
        "default_team": "Finance Analyst",
    },
    "LOT_INTELLIGENCE": {
        "label": "Inventory",
        "component": "inventory",
        "tab": 2,
        "action": "Open Cost Layers",
        "calcs": [("Inventory & GIT", "inventory", 2), ("Manufacturing Variance", "variance", 1)],
        "default_team": "Supply Chain",
    },
    "LOT_PROFITABILITY": {
        "label": "Manufacturing",
        "component": "inventory",
        "tab": 2,
        "action": "Open Order Lot Allocation",
        "calcs": [("Inventory & GIT", "inventory", 2), ("Manufacturing Variance", "variance", 1)],
        "default_team": "Finance Analyst",
    },
    "R19_SOH_EXCLUSION_REVIEW": {
        "label": "Inventory",
        "component": "inventory",
        "tab": 0,
        "action": "Open Inventory & GIT",
        "calcs": [("Inventory & GIT", "inventory", 0)],
        "default_team": "Supply Chain",
    },
    "GOODS_IN_TRANSIT": {
        "label": "GIT",
        "component": "inventory",
        "tab": 1,
        "action": "Open Goods in Transit",
        "calcs": [("Goods in Transit", "inventory", 1), ("Financial Reconciliation", "reconciliation", 1)],
        "default_team": "Supply Chain",
    },
    "CLOSE_CALENDAR": {
        "label": "GIT",
        "component": "inventory",
        "tab": 1,
        "action": "Verify MFR13 Snapshot",
        "calcs": [("Goods in Transit", "inventory", 1), ("Reports & Submissions", "reports", 0)],
        "default_team": "Supply Chain",
    },
    "COUNTRY_BRIDGE": {
        "label": "Country profitability",
        "component": "country",
        "tab": 1,
        "action": "Open Impact Allocation",
        "calcs": [("Impact Allocation", "country", 1), ("Profitability Overview", "country", 0), ("Consolidation Checks", "reconciliation", 3)],
        "default_team": "Finance Controller",
    },
    "GL_RECONCILIATION": {
        "label": "Reconciliation",
        "component": "reconciliation",
        "tab": 1,
        "action": "Open Financial Reconciliation",
        "calcs": [("Financial Reconciliation", "reconciliation", 1), ("Manufacturing Variance", "variance", 0)],
        "default_team": "Finance Analyst",
    },
    "RECONCILIATION": {
        "label": "Reconciliation",
        "component": "reconciliation",
        "tab": 1,
        "action": "Open Financial Reconciliation",
        "calcs": [("Financial Reconciliation", "reconciliation", 1), ("Finance Excel Comparison", "reconciliation", 2)],
        "default_team": "Finance Analyst",
    },
    "CONSOLIDATION": {
        "label": "Consolidation",
        "component": "reconciliation",
        "tab": 3,
        "action": "Open Consolidation Checks",
        "calcs": [("Consolidation Checks", "reconciliation", 3), ("Country Profitability", "country", 1)],
        "default_team": "Finance Controller",
    },
    "DATA_QUALITY": {
        "label": "Product lineage",
        "component": "impact",
        "tab": 0,
        "action": "Open Product Flow Explorer",
        "calcs": [("Product Flow Explorer", "impact", 0), ("Inventory & GIT", "inventory", 0)],
        "default_team": "IT / Data Governance",
    },
    "CONTROLLER_REVIEW": {
        "label": "Review",
        "component": "reports",
        "tab": 2,
        "action": "Open Submission Review",
        "calcs": [("Reports & Submissions", "reports", 2), ("Financial Reconciliation", "reconciliation", 0)],
        "default_team": "Finance Analyst",
    },
    "FORECASTING": {
        "label": "Forecasting",
        "component": "forecast",
        "tab": 0,
        "action": "Open Forecast & Scenarios",
        "calcs": [("Forecast & Scenarios", "forecast", 0)],
        "default_team": "Finance Analyst",
    },
    "OPTIMIZATION": {
        "label": "Optimization",
        "component": "optimization",
        "tab": 0,
        "action": "Open Flow Optimization",
        "calcs": [("Flow Optimization", "optimization", 0)],
        "default_team": "Supply Chain",
    },
}

_COUNTRY_NAMES = {
    "ID": "Indonesia",
    "NL": "Netherlands",
    "PH": "Philippines",
    "TH": "Thailand",
    "US": "United States",
    "ALL": "All authorized entities",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_exception_workspace_tables(conn: Any) -> None:
    """Create centralized exception metadata and audit history tables if missing."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS exception_workflow_records (
            exception_id TEXT PRIMARY KEY,
            deduplication_key TEXT UNIQUE,
            source_table TEXT NOT NULL,
            exception_type TEXT NOT NULL,
            business_title TEXT NOT NULL,
            subtitle TEXT,
            what_happened TEXT NOT NULL,
            why_it_matters TEXT NOT NULL,
            source_component TEXT NOT NULL,
            source_tab INTEGER NOT NULL DEFAULT 0,
            trigger_rule_id TEXT,
            entity_id TEXT,
            country TEXT,
            plant_id TEXT,
            reporting_period TEXT NOT NULL,
            material_id TEXT,
            product_id TEXT,
            source_record_refs TEXT NOT NULL DEFAULT '[]',
            financial_impact TEXT,
            impact_currency TEXT NOT NULL DEFAULT 'USD',
            severity TEXT NOT NULL,
            is_blocking INTEGER NOT NULL DEFAULT 0,
            assigned_user_id TEXT,
            responsible_team TEXT NOT NULL,
            workflow_status TEXT NOT NULL DEFAULT 'DETECTED',
            suspected_root_cause TEXT,
            confirmed_root_cause TEXT,
            resolution_action TEXT,
            before_value TEXT,
            after_value TEXT,
            resolution_evidence_id TEXT,
            calculation_version TEXT,
            detected_at TEXT NOT NULL,
            due_at TEXT,
            resolved_at TEXT,
            resolved_by TEXT,
            related_exception_id TEXT,
            updated_at TEXT NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS exception_activity_log (
            activity_id TEXT PRIMARY KEY,
            exception_id TEXT NOT NULL,
            action TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            target_team TEXT,
            from_status TEXT,
            to_status TEXT,
            note TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )
        """
    )


def _cat_meta(category: str, title: str = "", detail: str = "") -> Dict[str, Any]:
    up = str(category or "").upper()
    if up in _CATEGORY_META:
        return _CATEGORY_META[up]
    blob = f"{up} {title} {detail}".upper()
    if "MARKUP" in blob or "D12" in blob or "POLICY" in blob:
        return _CATEGORY_META["TP_POLICY"]
    if "MFR13" in blob or "TRANSIT" in blob or "GIT" in blob:
        return _CATEGORY_META["GOODS_IN_TRANSIT"]
    if "PHASE" in blob:
        return _CATEGORY_META["PHASE_TRANSITION"]
    if "COGS" in blob or "ACC" in blob:
        return _CATEGORY_META["COGS_NORMALIZATION"]
    if "GL " in blob or "RECONCIL" in blob or "D29" in blob:
        return _CATEGORY_META["RECONCILIATION"]
    if "BOM" in blob or "FLOW REF" in blob or "LINEAGE" in blob:
        return _CATEGORY_META["R36_LOW_CONFIDENCE_CLASSIFICATION"]
    if "INVENTORY" in blob or "STOCK" in blob or "LOT" in blob or "BATCH" in blob:
        return _CATEGORY_META["INVENTORY"]
    if "CONSOLIDAT" in blob or "NET-TO-ZERO" in blob:
        return _CATEGORY_META["CONSOLIDATION"]
    if "MARGIN" in blob or "COUNTRY" in blob or "BEARING" in blob:
        return _CATEGORY_META["COUNTRY_BRIDGE"]
    if "FORECAST" in blob:
        return _CATEGORY_META["FORECASTING"]
    if "OPTIMIZ" in blob or "CAPACITY" in blob:
        return _CATEGORY_META["OPTIMIZATION"]
    if "RETURN" in blob or "REJECT" in blob or "CONTROLLER" in blob:
        return _CATEGORY_META["CONTROLLER_REVIEW"]
    return _CATEGORY_META["MANUFACTURING_VARIANCE"]


def _extract_entities_and_materials(
    text: str,
    mat_names: Dict[str, str],
    plant_country: Dict[str, str],
    ent_country: Dict[str, str],
) -> Dict[str, Any]:
    """Extract clean material/product/plant/country cues from issue text without raw log clutter."""
    ipcs = re.findall(r"DEMO-(?:RM|SF|FG|SEMI)-\d+", text)
    plants = re.findall(r"DEMO-P-[A-Z]{2}\d*", text)
    entities = re.findall(r"DEMO-E-[A-Z]{2}", text)
    orders = re.findall(r"DEMO-ORD-\d+", text)
    shipments = re.findall(r"(?:SHIP|GIT|SHP)-[\w-]+", text)

    mat_id = ipcs[0] if ipcs else None
    prod_id = next((x for x in ipcs if "-FG-" in x), None)
    plant_id = plants[0] if plants else None
    entity_id = entities[0] if entities else None

    countries = set()
    if entity_id and entity_id in ent_country:
        countries.add(ent_country[entity_id])
    elif entity_id:
        countries.add(entity_id.replace("DEMO-E-", ""))
    if plant_id and plant_id in plant_country:
        countries.add(plant_country[plant_id])
    elif plant_id:
        countries.add(plant_id.replace("DEMO-P-", "")[:2])
    if "Indonesia" in text or "ID-" in text:
        countries.add("ID")
    if "Netherlands" in text or "NL-" in text:
        countries.add("NL")
    if "Philippines" in text or "PH-" in text:
        countries.add("PH")
    if "Thailand" in text or "TH-" in text:
        countries.add("TH")
    if "United States" in text or "US-" in text:
        countries.add("US")

    primary_cty = sorted(countries)[0] if countries else "ID"
    mat_label = mat_names.get(mat_id, mat_id) if mat_id else None
    prod_label = mat_names.get(prod_id, prod_id) if prod_id else None
    return {
        "material_id": mat_id,
        "material_name": mat_label,
        "product_id": prod_id,
        "product_name": prod_label,
        "plant_id": plant_id,
        "entity_id": entity_id or f"DEMO-E-{primary_cty}",
        "country": primary_cty,
        "orders": orders,
        "shipments": shipments,
    }


def _extract_dollar_impact(text: str) -> Optional[str]:
    """Extract dollar exposure ONLY when explicitly supported in the record; return None when indeterminable."""
    upper = text.upper()
    if "MISSING" in upper and ("BASELINE" in upper or "D07" in upper or "MARKUP" in upper or "POLICY" in upper):
        # Missing reference/markup prevents reliable calculation -> show "Impact not yet determined"
        if "$" not in text:
            return None
    matches = re.findall(r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)", text)
    if not matches:
        return None
    # Prefer the first meaningful dollar exposure (ignoring tiny tolerance notes if a larger exposure exists)
    vals = []
    for m in matches:
        try:
            vals.append(D(m.replace(",", "")))
        except Exception:
            pass
    if not vals:
        return None
    return d_str(vals[0], 2)


def _business_copy(
    raw_title: str,
    raw_detail: str,
    category: str,
    meta: Dict[str, Any],
    ext: Dict[str, Any],
) -> Dict[str, str]:
    """Transform technical trigger/exception strings into concise, business-oriented copy."""
    blob = f"{raw_title} {raw_detail}"
    mat_name = ext.get("material_name") or ext.get("product_name") or ext.get("material_id")
    cty_name = _COUNTRY_NAMES.get(ext.get("country") or "ID", ext.get("country") or "Indonesia")

    if "MV_T01" in blob or "outlier" in raw_title.lower() or "variance spike" in raw_title.lower():
        ord_label = ext["orders"][0] if ext.get("orders") else None
        title = f"Manufacturing variance spike on {ord_label}" if ord_label else "Manufacturing variance spike requires verification"
        sub = f"{mat_name or meta['label']} · {cty_name}"
        what = (
            f"Production cost variance for {mat_name or 'the selected order'}"
            + (f" ({ord_label})" if ord_label else "")
            + " is significantly higher than typical plant runs."
        )
        why = "Unverified TP and operational variances can distort manufacturing margin attribution before period close."
    elif "R19_SOH" in blob or "MISSING_MARKUP_VERSION" in blob:
        title = "Stock batch missing markup version link"
        sub = f"{mat_name or 'Warehouse stock'} · {cty_name}"
        what = f"Warehouse stock lots for {mat_name or 'this material'} lack a verified markup version reference under inventory review rule R19."
        why = "Stock valuation and TP reserve attribution remain provisional until the batch markup link is confirmed."
    elif "R36" in blob or "LOW_CONFIDENCE" in blob:
        title = "Material classification requires confirmation"
        sub = f"{mat_name or 'Catalog material'} · {cty_name}"
        what = f"Automated lineage classification for {mat_name or 'this material'} requires analyst confirmation before close."
        why = "Unconfirmed material classifications can misroute downstream BOM and COGS dependencies."
    elif "MV_T02" in blob or "unexplained" in raw_title.lower():
        title = "Unexplained manufacturing variance detected"
        sub = f"{mat_name or 'Production orders'} · {cty_name}"
        what = "A portion of manufacturing variance cannot be linked cleanly to purchase price history, markup, or usage rules."
        why = "Unexplained amounts must be investigated and cannot be silently allocated to transfer pricing."
    elif "T01_MARKUP" in blob or "markup shift" in raw_title.lower():
        title = "Intercompany markup revision requires attribution review"
        sub = f"{mat_name or 'Affected material'} · {cty_name}"
        what = f"A transfer price markup update affects intercompany billings and receipts for {mat_name or 'this material'}."
        why = "Downstream manufacturing, COGS normalization, and inventory layers depend on confirming the revised markup baseline."
    elif "MISSING_D12" in blob or "lack approved d12" in raw_title.lower() or "missing markup" in raw_title.lower():
        title = "Missing markup reference"
        sub = f"{mat_name or 'Intercompany material'} · {cty_name}"
        what = "An intercompany purchase does not have an approved reference markup policy for the transaction date."
        why = "Part of the material's TP impact cannot be reliably calculated until the reference policy is confirmed."
    elif "COGS_T01" in blob or "non-tp acc" in raw_title.lower() or "acc cost" in raw_title.lower():
        title = "COGS calculation reflects non-TP cost drivers"
        sub = f"{ext.get('product_name') or mat_name or 'Sold finished goods'} · {cty_name}"
        what = "Standard COGS movement includes supplier or manufacturing cost changes alongside transfer pricing revisions."
        why = "Phase 1 ACC adjustments must separate non-TP cost movements before finalizing COGS normalization."
    elif "T05_MISSING" in blob or "missing phase 1 reference acc" in raw_title.lower():
        title = "Missing historical ACC cost reference"
        sub = f"{ext.get('product_name') or 'Finished products'} · {cty_name}"
        what = "The prescribed historical average actual cost baseline is unavailable for one or more eligible finished products."
        why = "Phase 1 COGS normalization for affected SKUs is blocked until an authorized reference baseline is verified."
    elif "INV_T01" in blob or "mixed old and revised tp" in raw_title.lower():
        title = "Mixed old and revised markup inventory layers"
        sub = f"{mat_name or 'Warehouse stock'} · {cty_name}"
        what = "Remaining stock on hand contains lots received under both legacy and revised transfer pricing markups."
        why = "Lot consumption order determines how much TP exposure remains in inventory versus recognized in COGS."
    elif "INV_T03" in blob or "duplicate soh" in raw_title.lower():
        title = "Potential stock and in-transit overlap"
        sub = f"{mat_name or 'In-transit shipments'} · {cty_name}"
        what = "Goods-in-transit records show overlap risk with plant stock-on-hand balances."
        why = "Cut-off must prevent counting the same shipment inventory twice at period close."
    elif "T10_FIXED_MARGIN" in blob or "fixed-margin" in raw_title.lower():
        title = "Margin policy requires verification"
        sub = f"Country profitability · {cty_name}"
        what = f"The {cty_name} fixed-margin arrangement is currently recorded as a draft/scenario rule rather than an active approved policy."
        why = "Bearing-entity reallocation between entities cannot be finalized without an approved effective margin policy."
    elif "QUARANTINE" in blob or category.upper() == "DATA_QUALITY":
        title = "Incomplete source data quarantined"
        sub = f"Product lineage & source feeds · {cty_name}"
        what = re.sub(r"\b[A-Z0-9_-]{8,}\b", "", raw_detail).strip() or raw_title
        why = "Quarantined records prevent complete traceability and must be cleared before final close lock."
    elif "RETURN" in category.upper() or "REJECT" in category.upper() or category.upper() == "CONTROLLER_REVIEW":
        title = raw_title
        sub = f"Controller review · {cty_name}"
        what = raw_detail
        why = "Controller review feedback must be addressed and recalculated before resubmission."
    else:
        # Strip noisy numeric/technical fragments cleanly while preserving clarity
        clean_title = re.sub(r"\s*\(robust z=[^)]+\)", "", raw_title).strip()
        clean_title = clean_title.replace("DEMO-RM-001", mat_name or "Sweet Orange Peel Oil")
        title = clean_title
        sub = f"{mat_name or meta['label']} · {cty_name}"
        what = raw_detail
        why = f"Affects downstream {meta['label'].lower()} calculations and reporting readiness."

    return {"title": title, "subtitle": sub, "what_happened": what, "why_it_matters": why}


def _priority_score(
    *,
    is_blocking: bool,
    severity: str,
    financial_impact: Optional[str],
    calc_count: int,
    assigned_to_me: bool,
    detected_at: str,
    due_at: Optional[str],
) -> int:
    score = 0
    if is_blocking:
        score += 1000
    sev = str(severity or "MEDIUM").upper()
    score += {"CRITICAL": 400, "HIGH": 250, "MEDIUM": 120, "LOW": 40}.get(sev, 80)

    if financial_impact is not None:
        try:
            amt = abs(D(financial_impact))
            if amt >= Decimal("50000"):
                score += 200
            elif amt >= Decimal("10000"):
                score += 150
            elif amt >= Decimal("1000"):
                score += 90
            elif amt > ZERO:
                score += 40
        except Exception:
            pass
    else:
        # Unknown/blocked financial impact still warrants timely review
        score += 75

    score += min(calc_count * 25, 100)
    if assigned_to_me:
        score += 50

    if due_at:
        try:
            due_dt = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
            days_left = (due_dt - datetime.now(timezone.utc)).days
            if days_left <= 1:
                score += 80
            elif days_left <= 3:
                score += 40
        except Exception:
            pass
    if detected_at:
        try:
            det_dt = datetime.fromisoformat(detected_at.replace("Z", "+00:00"))
            age_days = max(0, (datetime.now(timezone.utc) - det_dt).days)
            score += min(age_days * 5, 45)
        except Exception:
            pass
    return score


def _map_status(raw_status: str, wf_status: Optional[str]) -> str:
    if wf_status:
        w = wf_status.upper()
        if w in OPEN_STATUSES or w in AWAITING_STATUSES or w in RESOLVED_STATUSES:
            return w
    s = str(raw_status or "OPEN").upper()
    if s in ("RESOLVED", "CLOSED", "APPROVED"):
        return "VERIFIED_RESOLVED"
    if s in ("AWAITING_RESPONSE", "AWAITING_DATA", "AWAITING_CLARIFICATION", "AWAITING_AUTHORIZATION"):
        return s if s != "AWAITING_RESPONSE" else "AWAITING_CLARIFICATION"
    return "ASSIGNED" if s == "OPEN" else s


def _tab_bucket(status: str) -> str:
    u = status.upper()
    if u in RESOLVED_STATUSES:
        return "resolved"
    if u in AWAITING_STATUSES:
        return "awaiting"
    return "open"


def _sync_controller_feedback_into_exceptions(conn: Any, period: str) -> None:
    """Turn unhandled Controller RETURN/REJECT desk_events into blocking Open Issues (idempotent)."""
    events = conn.execute(
        "SELECT id, actor, kind, subject, note, created FROM desk_events WHERE period = ? AND kind IN ('RETURN', 'REJECT') ORDER BY id DESC",
        (period,),
    ).fetchall()
    for ev in events:
        run_id = ev["subject"]
        # Check if a newer APPROVED or SUBMITTED run superseded this feedback
        newer = conn.execute(
            "SELECT status FROM finance_runs WHERE run_id = ?",
            (run_id,),
        ).fetchone()
        exc_id = f"EXC-FB-{ev['id']}"
        dedup_key = f"CTRL_FEEDBACK::{period}::{ev['id']}"
        exists = conn.execute("SELECT exception_id, status FROM audit_exceptions WHERE exception_id = ?", (exc_id,)).fetchone()
        is_cleared = bool(newer and str(newer["status"]).upper() in ("APPROVED", "SUBMITTED"))
        now = _now_iso()
        if not exists and not is_cleared:
            conn.execute(
                """
                INSERT INTO audit_exceptions (
                    exception_id, run_id, period, category, severity, title, detail,
                    owner_role, status, created_at, updated_at
                ) VALUES (?, ?, ?, 'CONTROLLER_REVIEW', 'CRITICAL', ?, ?, 'Finance Analyst', 'OPEN', ?, ?)
                """,
                (
                    exc_id,
                    run_id,
                    period,
                    f"Controller requested corrections on {run_id}",
                    f"Controller ({ev['actor']}) marked {run_id} as {ev['kind']}: {ev['note']}",
                    ev["created"] or now,
                    now,
                ),
            )


def get_exceptions_workspace(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build the unified 3-tab Exceptions Workspace payload from live DB evidence."""
    cty_filter = (country or "ALL").upper()
    tc = (currency or "USD").upper()
    fx = D(convert_currency(amount="1", from_currency="USD", to_currency=tc, period=period).get("rate", "1")) if tc != "USD" else Decimal("1")

    def _conv(val: Optional[str]) -> Optional[str]:
        if val is None:
            return None
        try:
            return d_str(D(val) * fx, 2)
        except Exception:
            return None

    conn = get_db_connection(db_path)
    try:
        ensure_exception_workspace_tables(conn)
        _sync_controller_feedback_into_exceptions(conn, period)
        conn.commit()

        mat_names = {
            r["ipc"]: r["material_description"]
            for r in conn.execute("SELECT DISTINCT ipc, material_description FROM D15_material_plant_master").fetchall()
        }
        ent_country = {
            r["entity_id"]: r["country"]
            for r in conn.execute("SELECT DISTINCT entity_id, country FROM D16_organization_master").fetchall()
        }
        plant_country = {
            r["plant_id"]: r["country"]
            for r in conn.execute("SELECT DISTINCT plant_id, country FROM D16_organization_master").fetchall()
        }

        wf_meta = {
            r["exception_id"]: dict(r)
            for r in conn.execute(
                "SELECT * FROM exception_workflow_records WHERE reporting_period = ? OR reporting_period = 'ALL'",
                (period,),
            ).fetchall()
        }
        act_logs_raw = conn.execute(
            "SELECT * FROM exception_activity_log ORDER BY created_at DESC LIMIT 400"
        ).fetchall()
        logs_by_exc: Dict[str, List[Dict[str, Any]]] = {}
        for al in act_logs_raw:
            logs_by_exc.setdefault(al["exception_id"], []).append(dict(al))

        is_restricted = restricted(actor)
        own_exc_ids: set[str] = set()
        if is_restricted:
            own_exc_ids = {
                r[0]
                for r in conn.execute(
                    "SELECT resource_id FROM audit_events WHERE actor_id = ? AND action = 'CREATE_EXCEPTION'",
                    (actor.user_id,),
                ).fetchall()
            }

        items: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()
        seen_dedup: Dict[str, Dict[str, Any]] = {}

        def _add_item(rec: Dict[str, Any], merge_refs: bool = False) -> None:
            eid = rec["exception_id"]
            dkey = rec.get("deduplication_key") or eid
            if eid in seen_ids:
                return
            if dkey in seen_dedup:
                if merge_refs:
                    existing_rec = seen_dedup[dkey]
                    for ref in rec.get("source_record_refs") or []:
                        if ref not in existing_rec["source_record_refs"]:
                            existing_rec["source_record_refs"].append(ref)
                return
            # Geography & RBAC enforcement
            item_cty = (rec.get("country") or "ALL").upper()
            if is_restricted and rec.get("source_table") == "audit_exceptions" and eid not in own_exc_ids:
                if item_cty != "ALL" and not actor.is_country_allowed(item_cty):
                    return
            if item_cty != "ALL" and not actor.is_country_allowed(item_cty):
                return
            if cty_filter != "ALL" and item_cty != "ALL" and item_cty != cty_filter:
                return

            seen_ids.add(eid)
            seen_dedup[dkey] = rec
            items.append(rec)

        # 1. audit_exceptions (CRITICAL prioritized first so it never collapses under HIGH)
        ae_rows = conn.execute(
            """
            SELECT * FROM audit_exceptions
            WHERE period = ?
            ORDER BY CASE severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END, created_at DESC
            """,
            (period,),
        ).fetchall()
        for r in ae_rows:
            eid = r["exception_id"]
            wm = wf_meta.get(eid, {})
            meta = _cat_meta(r["category"], r["title"], r["detail"])
            ext = _extract_entities_and_materials(f"{r['title']} {r['detail']}", mat_names, plant_country, ent_country)
            copy = _business_copy(r["title"], r["detail"], r["category"], meta, ext)
            raw_impact = wm.get("financial_impact") if "financial_impact" in wm else _extract_dollar_impact(f"{r['title']} {r['detail']}")
            conv_impact = _conv(raw_impact)
            sev = str(wm.get("severity") or r["severity"] or "MEDIUM").upper()
            is_blocking = bool(
                wm.get("is_blocking")
                if "is_blocking" in wm and wm.get("is_blocking") is not None
                else (
                    sev == "CRITICAL"
                    or r["category"] in ("CONTROLLER_REVIEW", "GL_RECONCILIATION")
                    or "T05_MISSING" in r["detail"]
                    or "missing phase 1 reference acc" in r["title"].lower()
                )
            )
            wf_status = _map_status(r["status"], wm.get("workflow_status"))
            bucket = _tab_bucket(wf_status)
            assigned_user = wm.get("assigned_user_id") or (actor.user_id if "Analyst" in str(r["owner_role"]) else None)
            calcs = [{"label": lbl, "page": pg, "tab": tb} for lbl, pg, tb in meta["calcs"]]
            detected_at = wm.get("detected_at") or r["created_at"]
            due_at = wm.get("due_at")
            if not due_at and detected_at:
                try:
                    dt = datetime.fromisoformat(detected_at.replace("Z", "+00:00"))
                    due_at = (dt + timedelta(days=2 if is_blocking else 5)).date().isoformat()
                except Exception:
                    due_at = None

            item_cty = wm.get("country") or ext["country"] or "ALL"
            target_ref = ext["orders"][0] if ext["orders"] else (ext["material_id"] or eid)
            dedup = wm.get("deduplication_key") or f"AE::{period}::{r['category']}::{target_ref}"
            _add_item({
                "exception_id": eid,
                "deduplication_key": dedup,
                "source_table": "audit_exceptions",
                "exception_type": wm.get("exception_type") or meta["label"],
                "category": r["category"],
                "business_title": wm.get("business_title") or copy["title"],
                "subtitle": wm.get("subtitle") or copy["subtitle"],
                "what_happened": wm.get("what_happened") or copy["what_happened"],
                "why_it_matters": wm.get("why_it_matters") or copy["why_it_matters"],
                "source_component": wm.get("source_component") or meta["component"],
                "source_tab": wm.get("source_tab") if wm.get("source_tab") is not None else meta["tab"],
                "recommended_action_label": meta["action"],
                "affected_calculations": calcs,
                "trigger_rule_id": wm.get("trigger_rule_id") or r["category"],
                "entity_id": wm.get("entity_id") or ext["entity_id"],
                "country": item_cty,
                "plant_id": wm.get("plant_id") or ext["plant_id"],
                "reporting_period": period,
                "material_id": wm.get("material_id") or ext["material_id"],
                "material_name": ext["material_name"],
                "product_id": wm.get("product_id") or ext["product_id"],
                "product_name": ext["product_name"],
                "source_record_refs": json.loads(wm["source_record_refs"]) if wm.get("source_record_refs") else (ext["orders"] or ext["shipments"] or [r["run_id"] or eid]),
                "financial_impact": conv_impact,
                "impact_currency": tc,
                "impact_display": "Impact not yet determined" if conv_impact is None else conv_impact,
                "severity": sev,
                "is_blocking": is_blocking,
                "assigned_user_id": assigned_user,
                "assigned_to_me": assigned_user == actor.user_id or "Analyst" in str(r["owner_role"]),
                "responsible_team": wm.get("responsible_team") or r["owner_role"] or meta["default_team"],
                "status": wf_status,
                "tab_bucket": bucket,
                "detected_at": detected_at,
                "due_at": due_at,
                "suspected_root_cause": wm.get("suspected_root_cause") or r["detail"],
                "confirmed_root_cause": wm.get("confirmed_root_cause") or (r["resolution_note"] if bucket == "resolved" else None),
                "resolution_action": wm.get("resolution_action") or r["resolution_note"],
                "before_value": _conv(wm.get("before_value")) or conv_impact,
                "after_value": _conv(wm.get("after_value")) or ("0.00" if wf_status == "VERIFIED_RESOLVED" else None),
                "resolution_evidence_id": wm.get("resolution_evidence_id") or (f"EVD-{eid}" if bucket == "resolved" else None),
                "resolved_at": wm.get("resolved_at") or (r["updated_at"] if bucket == "resolved" else None),
                "resolved_by": wm.get("resolved_by") or r["resolved_by"],
                "calculation_version": wm.get("calculation_version") or r["run_id"] or "LIVE-STATE2",
                "related_exception_id": wm.get("related_exception_id"),
                "activity_history": logs_by_exc.get(eid, []),
                "priority_score": _priority_score(
                    is_blocking=is_blocking,
                    severity=sev,
                    financial_impact=raw_impact,
                    calc_count=len(calcs),
                    assigned_to_me=(assigned_user == actor.user_id or "Analyst" in str(r["owner_role"])),
                    detected_at=detected_at,
                    due_at=due_at,
                ),
            })

        # 2. E06_review_exception (if not restricted or authorized)
        if not is_restricted:
            e6_rows = conn.execute("SELECT * FROM E06_review_exception ORDER BY created_at DESC LIMIT 80").fetchall()
            for r in e6_rows:
                eid = r["exception_id"]
                wm = wf_meta.get(eid, {})
                meta = _cat_meta(r["code"], r["object_id"], r["message"])
                ext = _extract_entities_and_materials(f"{r['object_id']} {r['message']}", mat_names, plant_country, ent_country)
                copy = _business_copy(f"{r['code']}: {r['object_id']}", r["message"], r["code"], meta, ext)
                raw_impact = wm.get("financial_impact") if "financial_impact" in wm else _extract_dollar_impact(r["message"])
                conv_impact = _conv(raw_impact)
                sev = str(wm.get("severity") or r["severity"] or "HIGH").upper()
                is_blocking = bool(wm.get("is_blocking") if "is_blocking" in wm and wm.get("is_blocking") is not None else (sev == "CRITICAL"))
                wf_status = _map_status(r["status"], wm.get("workflow_status"))
                bucket = _tab_bucket(wf_status)
                calcs = [{"label": lbl, "page": pg, "tab": tb} for lbl, pg, tb in meta["calcs"]]
                e6_dedup = (
                    wm.get("deduplication_key")
                    or (
                        f"E06::{r['code']}::{ext['material_id'] or ''}:{ext['plant_id'] or ''}"
                        if r["code"] == "R19_SOH_EXCLUSION_REVIEW"
                        else f"E06::{r['code']}::{r['object_id']}"
                    )
                )
                _add_item({
                    "exception_id": eid,
                    "deduplication_key": e6_dedup,
                    "source_table": "E06_review_exception",
                    "exception_type": wm.get("exception_type") or meta["label"],
                    "category": r["code"],
                    "business_title": wm.get("business_title") or copy["title"],
                    "subtitle": wm.get("subtitle") or copy["subtitle"],
                    "what_happened": wm.get("what_happened") or copy["what_happened"],
                    "why_it_matters": wm.get("why_it_matters") or copy["why_it_matters"],
                    "source_component": wm.get("source_component") or meta["component"],
                    "source_tab": wm.get("source_tab") if wm.get("source_tab") is not None else meta["tab"],
                    "recommended_action_label": meta["action"],
                    "affected_calculations": calcs,
                    "trigger_rule_id": r["code"],
                    "entity_id": wm.get("entity_id") or ext["entity_id"],
                    "country": wm.get("country") or ext["country"] or "ALL",
                    "plant_id": wm.get("plant_id") or ext["plant_id"],
                    "reporting_period": period,
                    "material_id": wm.get("material_id") or ext["material_id"],
                    "material_name": ext["material_name"],
                    "product_id": wm.get("product_id") or ext["product_id"],
                    "product_name": ext["product_name"],
                    "source_record_refs": [r["object_id"], r["run_id"]],
                    "financial_impact": conv_impact,
                    "impact_currency": tc,
                    "impact_display": "Impact not yet determined" if conv_impact is None else conv_impact,
                    "severity": sev,
                    "is_blocking": is_blocking,
                    "assigned_user_id": wm.get("assigned_user_id"),
                    "assigned_to_me": "Analyst" in str(r["owner_role"]) or wm.get("assigned_user_id") == actor.user_id,
                    "responsible_team": wm.get("responsible_team") or r["owner_role"] or meta["default_team"],
                    "status": wf_status,
                    "tab_bucket": bucket,
                    "detected_at": r["created_at"],
                    "due_at": wm.get("due_at"),
                    "suspected_root_cause": wm.get("suspected_root_cause") or r["message"],
                    "confirmed_root_cause": wm.get("confirmed_root_cause") or (r["resolution"] if bucket == "resolved" else None),
                    "resolution_action": wm.get("resolution_action") or r["resolution"],
                    "before_value": _conv(wm.get("before_value")) or conv_impact,
                    "after_value": _conv(wm.get("after_value")) or ("0.00" if wf_status == "VERIFIED_RESOLVED" else None),
                    "resolution_evidence_id": wm.get("resolution_evidence_id"),
                    "resolved_at": wm.get("resolved_at"),
                    "resolved_by": wm.get("resolved_by") or r["resolved_by"],
                    "calculation_version": r["run_id"] or "LIVE-STATE2",
                    "related_exception_id": wm.get("related_exception_id"),
                    "activity_history": logs_by_exc.get(eid, []),
                    "priority_score": _priority_score(
                        is_blocking=is_blocking,
                        severity=sev,
                        financial_impact=raw_impact,
                        calc_count=len(calcs),
                        assigned_to_me=("Analyst" in str(r["owner_role"])),
                        detected_at=r["created_at"],
                        due_at=wm.get("due_at"),
                    ),
                }, merge_refs=(r["code"] == "R19_SOH_EXCLUSION_REVIEW"))

        # 3. Unresolved raw_quarantine
        if not is_restricted:
            quars = conn.execute("SELECT * FROM raw_quarantine WHERE resolved = 0").fetchall()
            for q in quars:
                qid = q["quarantine_id"]
                wm = wf_meta.get(qid, {})
                meta = _CATEGORY_META["DATA_QUALITY"]
                ext = _extract_entities_and_materials(q["detail"], mat_names, plant_country, ent_country)
                sev = str(q["severity"] or "HIGH").upper()
                is_blocking = sev == "CRITICAL"
                calcs = [{"label": lbl, "page": pg, "tab": tb} for lbl, pg, tb in meta["calcs"]]
                _add_item({
                    "exception_id": qid,
                    "deduplication_key": f"QUAR::{qid}",
                    "source_table": "raw_quarantine",
                    "exception_type": "Product lineage",
                    "category": q["error_code"],
                    "business_title": f"Incomplete source feed ({q['dataset_name']})",
                    "subtitle": f"{q['dataset_name']} · Data quality",
                    "what_happened": q["detail"],
                    "why_it_matters": q["recommended_action"] or "Missing or invalid source fields prevent complete lineage and normalization.",
                    "source_component": "impact",
                    "source_tab": 0,
                    "recommended_action_label": "Open Product Flow Explorer",
                    "affected_calculations": calcs,
                    "trigger_rule_id": q["error_code"],
                    "entity_id": ext["entity_id"],
                    "country": "ALL",
                    "plant_id": ext["plant_id"],
                    "reporting_period": period,
                    "material_id": ext["material_id"],
                    "material_name": ext["material_name"],
                    "product_id": ext["product_id"],
                    "product_name": ext["product_name"],
                    "source_record_refs": [q["snapshot_id"], q["dataset_name"]],
                    "financial_impact": None,
                    "impact_currency": tc,
                    "impact_display": "Impact not yet determined",
                    "severity": sev,
                    "is_blocking": is_blocking,
                    "assigned_user_id": wm.get("assigned_user_id"),
                    "assigned_to_me": False,
                    "responsible_team": wm.get("responsible_team") or q["owner_role"] or "IT / Data Governance",
                    "status": _map_status("OPEN", wm.get("workflow_status")),
                    "tab_bucket": _tab_bucket(_map_status("OPEN", wm.get("workflow_status"))),
                    "detected_at": q["created_at"],
                    "due_at": wm.get("due_at"),
                    "suspected_root_cause": q["detail"],
                    "confirmed_root_cause": None,
                    "resolution_action": q["recommended_action"],
                    "before_value": None,
                    "after_value": None,
                    "resolution_evidence_id": None,
                    "resolved_at": None,
                    "resolved_by": None,
                    "calculation_version": q["snapshot_id"],
                    "related_exception_id": None,
                    "activity_history": logs_by_exc.get(qid, []),
                    "priority_score": _priority_score(
                        is_blocking=is_blocking,
                        severity=sev,
                        financial_impact=None,
                        calc_count=len(calcs),
                        assigned_to_me=False,
                        detected_at=q["created_at"],
                        due_at=wm.get("due_at"),
                    ),
                })

        # 4. Cross-role workflows (awaiting external / cross-team response or resolved)
        wf_rows = conn.execute(
            "SELECT * FROM cross_role_workflows WHERE period = ? OR period = 'ALL' ORDER BY updated_at DESC",
            (period,),
        ).fetchall()
        for wf in wf_rows:
            wid = wf["workflow_id"]
            wm = wf_meta.get(wid, {})
            meta = _CATEGORY_META["TP_CHANGE"] if wf["workflow_type"] == "WORKFLOW_A" else (
                _CATEGORY_META["PHASE_TRANSITION"] if wf["workflow_type"] == "WORKFLOW_B" else _CATEGORY_META["OPTIMIZATION"]
            )
            st_upper = str(wf["status"] or "IN_REVIEW").upper()
            if st_upper in ("APPROVED", "CLOSED", "RESOLVED"):
                mapped = "VERIFIED_RESOLVED"
            elif st_upper == "REJECTED":
                mapped = "REOPENED"
            else:
                owner = str(wf["current_owner_role"] or "")
                mapped = wm.get("workflow_status") or (
                    "AWAITING_AUTHORIZATION" if ("Controller" in owner or "CFO" in owner) else "AWAITING_CLARIFICATION"
                )
            cmts = [
                {
                    "activity_id": c["comment_id"],
                    "action": c["action"],
                    "actor_id": c["actor_id"],
                    "actor_role": c["actor_role"],
                    "note": c["comment_text"],
                    "created_at": c["created_at"],
                }
                for c in conn.execute(
                    "SELECT * FROM cross_role_comments WHERE workflow_id = ? ORDER BY created_at DESC",
                    (wid,),
                ).fetchall()
            ]
            raw_impact = wf["quantified_impact_usd"]
            conv_impact = _conv(raw_impact)
            mat_id = wf["material_id"]
            mat_label = mat_names.get(mat_id, mat_id)
            item_cty = (wf["country"] or "ALL").upper()
            calcs = [{"label": lbl, "page": pg, "tab": tb} for lbl, pg, tb in meta["calcs"]]
            _add_item({
                "exception_id": wid,
                "deduplication_key": f"WF::{wid}",
                "source_table": "cross_role_workflows",
                "exception_type": meta["label"],
                "category": wf["workflow_type"],
                "business_title": wf["title"].split(": ", 1)[-1],
                "subtitle": f"{mat_label or meta['label']} · {_COUNTRY_NAMES.get(item_cty, item_cty)}",
                "what_happened": wf["summary"],
                "why_it_matters": f"Requires {wf['current_owner_role']} sign-off before final financial package approval.",
                "source_component": meta["component"],
                "source_tab": meta["tab"],
                "recommended_action_label": meta["action"],
                "affected_calculations": calcs,
                "trigger_rule_id": wf["trigger_id"] or wf["workflow_type"],
                "entity_id": f"DEMO-E-{item_cty}" if item_cty != "ALL" else None,
                "country": item_cty,
                "plant_id": None,
                "reporting_period": period,
                "material_id": mat_id,
                "material_name": mat_label,
                "product_id": None,
                "product_name": None,
                "source_record_refs": [wid, wf["trigger_id"] or wf["workflow_type"]],
                "financial_impact": conv_impact,
                "impact_currency": tc,
                "impact_display": "Impact not yet determined" if conv_impact is None else conv_impact,
                "severity": "HIGH",
                "is_blocking": False,
                "assigned_user_id": None,
                "assigned_to_me": False,
                "responsible_team": wm.get("responsible_team") or wf["current_owner_role"],
                "status": mapped,
                "tab_bucket": _tab_bucket(mapped),
                "detected_at": wf["created_at"],
                "due_at": wm.get("due_at"),
                "suspected_root_cause": wf["summary"],
                "confirmed_root_cause": wf["summary"] if _tab_bucket(mapped) == "resolved" else None,
                "resolution_action": "Cross-role approval recorded" if _tab_bucket(mapped) == "resolved" else None,
                "before_value": conv_impact,
                "after_value": "0.00" if _tab_bucket(mapped) == "resolved" else None,
                "resolution_evidence_id": f"WF-EVD-{wid}" if _tab_bucket(mapped) == "resolved" else None,
                "resolved_at": wf["updated_at"] if _tab_bucket(mapped) == "resolved" else None,
                "resolved_by": wf["current_owner_role"] if _tab_bucket(mapped) == "resolved" else None,
                "calculation_version": wid,
                "related_exception_id": None,
                "activity_history": logs_by_exc.get(wid, []) + cmts,
                "priority_score": _priority_score(
                    is_blocking=False,
                    severity="HIGH",
                    financial_impact=raw_impact,
                    calc_count=len(calcs),
                    assigned_to_me=False,
                    detected_at=wf["created_at"],
                    due_at=wm.get("due_at"),
                ),
            })

        open_issues = sorted([i for i in items if i["tab_bucket"] == "open"], key=lambda x: x["priority_score"], reverse=True)
        awaiting_response = sorted([i for i in items if i["tab_bucket"] == "awaiting"], key=lambda x: x["priority_score"], reverse=True)
        resolved_issues = sorted([i for i in items if i["tab_bucket"] == "resolved"], key=lambda x: str(x.get("resolved_at") or x["detected_at"]), reverse=True)

        # Evaluate reporting readiness accurately before recommending "Continue to reporting"
        mfr13_cnt = int(conn.execute("SELECT COUNT(*) FROM D10_mfr13_snapshot WHERE period = ?", (period,)).fetchone()[0])
        latest_run = conn.execute("SELECT run_id, status, run_mode, manifest_json FROM finance_runs WHERE period = ? ORDER BY created_at DESC LIMIT 1", (period,)).fetchone()
        manifest = json.loads(latest_run["manifest_json"] or "{}") if latest_run else {}
        blocking_open = [i for i in open_issues if i["is_blocking"]]
        gl_ok = bool(manifest.get("gl_reconciled", True))
        net_ok = bool(manifest.get("net_to_zero_verified", True))
        can_report = len(blocking_open) == 0 and len(open_issues) == 0 and mfr13_cnt > 0 and gl_ok and net_ok

        if not gl_ok:
            next_ws, next_lbl = "reconciliation", "Review Financial Reconciliation"
        elif mfr13_cnt == 0:
            next_ws, next_lbl = "inventory", "Check Inventory & GIT (MFR13)"
        elif can_report:
            next_ws, next_lbl = "reports", "Continue to reporting"
        else:
            next_ws, next_lbl = "reports", "Review reporting checklist"

        top = open_issues[0] if open_issues else None
        top_impact = (
            top["impact_display"]
            if (not top or top["financial_impact"] is None)
            else f"{tc} {top['impact_display']}"
        )
        ai_summary = {
            "top_priority_reason": (
                f"{top['business_title']} is prioritized first because it "
                f"{'blocks submission under financial control rules' if top['is_blocking'] else 'carries the highest combined priority across affected calculations'}"
                f" ({top_impact})."
                if top
                else "No open exceptions require triage in the current scope."
            ),
            "blocking_explanation": (
                f"{len(blocking_open)} submission-blocking issue(s) remain open under approved close control rules."
                if blocking_open
                else "No active blocking exceptions prevent continuing normalization work."
            ),
            "can_continue_while_waiting": (
                f"Yes — {len(awaiting_response)} item(s) are assigned to external/partner teams; "
                f"non-dependent normalization in other workspaces can continue while awaiting confirmation."
                if awaiting_response
                else "All tracked items are either open for Analyst review or already resolved."
            ),
        }

        return {
            "scope": {
                "period": period,
                "country": cty_filter,
                "currency": tc,
                "is_restricted": is_restricted,
            },
            "summary": {
                "open_count": len(open_issues),
                "blocking_count": len(blocking_open),
                "awaiting_count": len(awaiting_response),
                "resolved_count": len(resolved_issues),
                "assigned_to_me_count": sum(1 for i in open_issues if i["assigned_to_me"]),
            },
            "recommended_next": top,
            "open_issues": open_issues,
            "awaiting_response": awaiting_response,
            "resolved_issues": resolved_issues,
            "reporting_readiness": {
                "can_continue_reporting": can_report,
                "blockers_remaining": len(blocking_open),
                "gl_reconciled": gl_ok,
                "mfr13_available": mfr13_cnt > 0,
                "next_recommended_workspace": next_ws,
                "next_recommended_label": next_lbl,
            },
            "ai_summary": ai_summary,
        }
    finally:
        conn.close()


def evaluate_exceptions_triggers(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Run proactive trigger detection across engines idempotently and return refreshed workspace."""
    from app.domains.workflows.trigger_engine import evaluate_all_business_triggers

    cty = None if (not country or country.upper() == "ALL") else country.upper()
    trig_res = evaluate_all_business_triggers(actor=actor, period=period, country=cty, db_path=db_path)
    invalidate_read_cache()
    ws = get_exceptions_workspace(actor=actor, period=period, country=country, currency=currency, db_path=db_path)
    return {
        "trigger_evaluation": {
            "trigger_count": trig_res["trigger_count"],
            "persistence_summary": trig_res["persistence_summary"],
            "evaluated_at": trig_res["evaluated_at"],
        },
        "workspace": ws,
    }


def _record_activity(
    conn: Any,
    *,
    exception_id: str,
    action: str,
    actor: ActorContext,
    target_team: Optional[str] = None,
    from_status: Optional[str] = None,
    to_status: Optional[str] = None,
    note: str,
    evidence: Optional[Dict[str, Any]] = None,
) -> None:
    conn.execute(
        """
        INSERT INTO exception_activity_log (
            activity_id, exception_id, action, actor_id, actor_role,
            target_team, from_status, to_status, note, evidence_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            f"ACT-{uuid.uuid4().hex[:10].upper()}",
            exception_id,
            action,
            actor.user_id,
            actor.role,
            target_team,
            from_status,
            to_status,
            note,
            json.dumps(evidence or {}, default=str),
            _now_iso(),
        ),
    )


def _upsert_workflow_meta(
    conn: Any,
    *,
    item: Dict[str, Any],
    updates: Dict[str, Any],
) -> None:
    now = _now_iso()
    existing = conn.execute(
        "SELECT * FROM exception_workflow_records WHERE exception_id = ?",
        (item["exception_id"],),
    ).fetchone()
    if existing:
        merged = {**dict(existing), **updates, "updated_at": now}
        cols = [
            "workflow_status", "responsible_team", "assigned_user_id", "confirmed_root_cause",
            "resolution_action", "before_value", "after_value", "resolution_evidence_id",
            "calculation_version", "resolved_at", "resolved_by", "is_blocking", "updated_at",
        ]
        set_sql = ", ".join(f"{c} = ?" for c in cols)
        vals = [merged.get(c) for c in cols] + [item["exception_id"]]
        conn.execute(f"UPDATE exception_workflow_records SET {set_sql} WHERE exception_id = ?", vals)
    else:
        row_data = {
            "exception_id": item["exception_id"],
            "deduplication_key": item["deduplication_key"],
            "source_table": item["source_table"],
            "exception_type": item["exception_type"],
            "business_title": item["business_title"],
            "subtitle": item.get("subtitle"),
            "what_happened": item["what_happened"],
            "why_it_matters": item["why_it_matters"],
            "source_component": item["source_component"],
            "source_tab": item["source_tab"],
            "trigger_rule_id": item.get("trigger_rule_id"),
            "entity_id": item.get("entity_id"),
            "country": item.get("country"),
            "plant_id": item.get("plant_id"),
            "reporting_period": item["reporting_period"],
            "material_id": item.get("material_id"),
            "product_id": item.get("product_id"),
            "source_record_refs": json.dumps(item.get("source_record_refs") or []),
            "financial_impact": item.get("financial_impact"),
            "impact_currency": item.get("impact_currency") or "USD",
            "severity": item["severity"],
            "is_blocking": int(bool(item["is_blocking"])),
            "assigned_user_id": item.get("assigned_user_id"),
            "responsible_team": item["responsible_team"],
            "workflow_status": item["status"],
            "suspected_root_cause": item.get("suspected_root_cause"),
            "confirmed_root_cause": item.get("confirmed_root_cause"),
            "resolution_action": item.get("resolution_action"),
            "before_value": item.get("before_value"),
            "after_value": item.get("after_value"),
            "resolution_evidence_id": item.get("resolution_evidence_id"),
            "calculation_version": item.get("calculation_version"),
            "detected_at": item["detected_at"],
            "due_at": item.get("due_at"),
            "resolved_at": item.get("resolved_at"),
            "resolved_by": item.get("resolved_by"),
            "related_exception_id": item.get("related_exception_id"),
            "updated_at": now,
        }
        row_data.update(updates)
        cols = list(row_data.keys())
        placeholders = ", ".join("?" for _ in cols)
        conn.execute(
            f"INSERT INTO exception_workflow_records ({', '.join(cols)}) VALUES ({placeholders})",
            [row_data[c] for c in cols],
        )


def _find_scoped_item(
    *,
    actor: ActorContext,
    exception_id: str,
    period: str,
    country: str,
    db_path: Path,
) -> Dict[str, Any]:
    ws = get_exceptions_workspace(actor=actor, period=period, country="ALL", currency="USD", db_path=db_path)
    all_items = ws["open_issues"] + ws["awaiting_response"] + ws["resolved_issues"]
    found = next((i for i in all_items if i["exception_id"] == exception_id), None)
    if not found:
        raise HTTPException(status_code=404, detail=f"Exception '{exception_id}' not found in your authorized scope.")
    return found


def escalate_exception_issue(
    *,
    actor: ActorContext,
    exception_id: str,
    responsible_team: str,
    request_type: str = "AWAITING_CLARIFICATION",
    message: str,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Escalate an exception to a partner team and move it to Awaiting Response."""
    req_st = str(request_type or "AWAITING_CLARIFICATION").upper()
    if req_st not in AWAITING_STATUSES:
        raise HTTPException(status_code=422, detail="request_type must be AWAITING_DATA, AWAITING_CLARIFICATION, or AWAITING_AUTHORIZATION")
    if not message.strip():
        raise HTTPException(status_code=422, detail="Provide a clear request description and required evidence.")

    item = _find_scoped_item(actor=actor, exception_id=exception_id, period=period, country="ALL", db_path=db_path)
    conn = get_db_connection(db_path)
    try:
        ensure_exception_workspace_tables(conn)
        _upsert_workflow_meta(
            conn,
            item=item,
            updates={"workflow_status": req_st, "responsible_team": responsible_team.strip()},
        )
        if item["source_table"] == "audit_exceptions":
            conn.execute(
                "UPDATE audit_exceptions SET status = 'AWAITING_RESPONSE', owner_role = ?, updated_at = ? WHERE exception_id = ?",
                (responsible_team.strip(), _now_iso(), exception_id),
            )
        elif item["source_table"] == "cross_role_workflows":
            conn.execute(
                "UPDATE cross_role_workflows SET current_owner_role = ?, status = 'IN_REVIEW', updated_at = ? WHERE workflow_id = ?",
                (responsible_team.strip(), _now_iso(), exception_id),
            )
        _record_activity(
            conn,
            exception_id=exception_id,
            action="ESCALATED",
            actor=actor,
            target_team=responsible_team.strip(),
            from_status=item["status"],
            to_status=req_st,
            note=f"Internal workflow request logged for {responsible_team.strip()}: {message.strip()}",
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=item.get("calculation_version"),
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="ESCALATE_EXCEPTION",
            resource_type="EXCEPTION",
            resource_id=exception_id,
            detail={"responsible_team": responsible_team, "request_type": req_st},
        )
        conn.commit()
    finally:
        conn.close()
    invalidate_read_cache()
    return get_exceptions_workspace(actor=actor, period=period, country=country, currency=currency, db_path=db_path)


def log_exception_response_or_followup(
    *,
    actor: ActorContext,
    exception_id: str,
    action_kind: str,
    note: str,
    new_owner_team: Optional[str] = None,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Record follow-up, additional evidence, owner reassignment, or received response."""
    kind = str(action_kind or "").upper()
    if kind not in ("FOLLOW_UP", "ADD_EVIDENCE", "RECORD_RESPONSE", "REASSIGN"):
        raise HTTPException(status_code=422, detail="Invalid action_kind")
    if not note.strip():
        raise HTTPException(status_code=422, detail="Note / evidence description is required.")

    item = _find_scoped_item(actor=actor, exception_id=exception_id, period=period, country="ALL", db_path=db_path)
    updates: Dict[str, Any] = {}
    if kind == "RECORD_RESPONSE":
        updates["workflow_status"] = "PENDING_VERIFICATION"
    if kind == "REASSIGN" and new_owner_team and new_owner_team.strip():
        updates["responsible_team"] = new_owner_team.strip()

    conn = get_db_connection(db_path)
    try:
        ensure_exception_workspace_tables(conn)
        _upsert_workflow_meta(conn, item=item, updates=updates)
        if kind == "RECORD_RESPONSE" and item["source_table"] == "audit_exceptions":
            conn.execute(
                "UPDATE audit_exceptions SET status = 'OPEN', updated_at = ? WHERE exception_id = ?",
                (_now_iso(), exception_id),
            )
        if kind == "REASSIGN" and new_owner_team and item["source_table"] == "audit_exceptions":
            conn.execute(
                "UPDATE audit_exceptions SET owner_role = ?, updated_at = ? WHERE exception_id = ?",
                (new_owner_team.strip(), _now_iso(), exception_id),
            )
        _record_activity(
            conn,
            exception_id=exception_id,
            action=kind,
            actor=actor,
            target_team=new_owner_team,
            from_status=item["status"],
            to_status=updates.get("workflow_status", item["status"]),
            note=note.strip(),
        )
        conn.commit()
    finally:
        conn.close()
    invalidate_read_cache()
    return get_exceptions_workspace(actor=actor, period=period, country=country, currency=currency, db_path=db_path)


def verify_and_resolve_exception(
    *,
    actor: ActorContext,
    exception_id: str,
    mode: str = "VERIFY_RECALCULATE",
    corrective_action: str,
    confirmed_root_cause: Optional[str] = None,
    disposition_reason: Optional[str] = None,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Verify corrective action by recalculating affected financial engines before resolving.

    Never allows marking a discrepancy resolved simply by clicking a button when
    underlying blocking controls or financial gaps remain unresolved in the DB.
    """
    m = str(mode or "VERIFY_RECALCULATE").upper()
    if m not in ("VERIFY_RECALCULATE", "AUTHORIZED_DISPOSITION"):
        raise HTTPException(status_code=422, detail="mode must be VERIFY_RECALCULATE or AUTHORIZED_DISPOSITION")
    if not corrective_action.strip():
        raise HTTPException(status_code=422, detail="Document the corrective action or verification evidence.")

    item = _find_scoped_item(actor=actor, exception_id=exception_id, period=period, country="ALL", db_path=db_path)
    if item["tab_bucket"] == "resolved":
        raise HTTPException(status_code=409, detail="This exception is already resolved. Reopen it first if it recurred.")

    # Enforce authorized disposition rules & permissions
    if m == "AUTHORIZED_DISPOSITION":
        if not (actor.has_permission("financial.exception.resolve") or actor.has_permission("financial.normalization.approve")):
            raise HTTPException(
                status_code=403,
                detail="Authorized disposition requires Finance Controller / Reviewer approval permission.",
            )
        if not (disposition_reason or "").strip():
            raise HTTPException(status_code=422, detail="Authorized disposition requires a documented approval reason.")
        if item["is_blocking"] and not actor.has_permission("financial.normalization.approve"):
            raise HTTPException(
                status_code=403,
                detail="Blocking financial control exceptions require Finance Controller approval for disposition.",
            )

    # Genuine deterministic recalculation check when verifying resolution
    verified = True
    verify_detail = ""
    after_val = "0.00" if item["financial_impact"] is not None else None
    calc_ver = f"VER-{period.replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"

    if m == "VERIFY_RECALCULATE":
        conn_chk = get_db_connection(db_path)
        try:
            trig_id = str(item.get("trigger_rule_id") or "")
            cat = str(item.get("category") or "").upper()
            if item["source_table"] == "raw_quarantine":
                qrow = conn_chk.execute("SELECT resolved FROM raw_quarantine WHERE quarantine_id = ?", (exception_id,)).fetchone()
                if qrow and int(qrow["resolved"]) == 0:
                    verified = False
                    verify_detail = "Quarantined source record is still unresolved in data ingestion."
            elif "MISSING_D12" in trig_id or "TP-GAP" in item["exception_id"]:
                from app.domains.master.service import detect_dynamic_ic_changes
                ic_scan = detect_dynamic_ic_changes(period=period, db_path=db_path)
                gaps = len(ic_scan.get("missing_or_unapproved_rules") or [])
                if gaps > 0:
                    verified = False
                    verify_detail = f"Recalculation checked D12 master data: {gaps} IC lane(s) still lack an approved D12 markup version."
            elif "COGS-REF" in item["exception_id"] or "T05_MISSING" in trig_id:
                from app.domains.normalization.cogs_engine import compute_cogs_normalization
                cogs_res = compute_cogs_normalization(period=period, persist=False, db_path=db_path)
                miss = len(cogs_res.get("missing_reference_exceptions") or [])
                if miss > 0:
                    verified = False
                    verify_detail = f"COGS recalculation confirmed {miss} SKU(s) are still missing a historical ACC baseline."
            elif "MV-UNEXP" in item["exception_id"] or "MV_T02" in trig_id:
                from app.domains.finance.variance_attribution_engine import build_period_variance_attribution
                mv_attr = build_period_variance_attribution(period=period, db_path=db_path)
                unexp = D(mv_attr["summary"]["unexplained_variance"])
                if unexp != ZERO:
                    verified = False
                    after_val = d_str(unexp, 2)
                    verify_detail = f"Manufacturing variance recalculation still shows ${unexp:,.2f} unexplained residual."
            elif "GL" in cat or "RECONCIL" in cat:
                from app.domains.finance.variance_engine import compute_period_manufacturing_variance
                vr = compute_period_manufacturing_variance(period=period, persist=False, db_path=db_path)
                if not vr.get("gl_reconciled", True):
                    verified = False
                    after_val = vr.get("computed_vs_gl_diff")
                    verify_detail = f"GL tie-out still outside tolerance (diff: ${vr.get('computed_vs_gl_diff')})."
                else:
                    after_val = str(vr.get("computed_vs_gl_diff") or "0.00")
            elif cat == "CONTROLLER_REVIEW":
                run_ref = item.get("calculation_version")
                rrow = conn_chk.execute("SELECT status FROM finance_runs WHERE run_id = ?", (run_ref,)).fetchone()
                if rrow and str(rrow["status"]).upper() in ("RETURNED", "REJECTED"):
                    verified = False
                    verify_detail = f"Calculation run {run_ref} is still in {rrow['status']} state. Recalculate & resubmit in Reports & Submissions."
            elif "MV_T01" in str(item.get("suspected_root_cause") or "") or any(str(x).startswith("DEMO-ORD-") for x in (item.get("source_record_refs") or [])):
                ord_ref = next((str(x) for x in (item.get("source_record_refs") or []) if str(x).startswith("DEMO-ORD-")), None)
                if ord_ref:
                    inv_row = conn_chk.execute(
                        "SELECT status FROM mv_investigations WHERE target_id = ? AND period = ? ORDER BY created_at DESC LIMIT 1",
                        (ord_ref, period),
                    ).fetchone()
                    if not inv_row or str(inv_row["status"]).upper() not in ("VALIDATED", "APPROVED"):
                        verified = False
                        verify_detail = f"Order {ord_ref} has not been validated in Manufacturing Variance yet."
            elif "MFR13" in trig_id or "GIT" in cat:
                mfr_cnt = int(conn_chk.execute("SELECT COUNT(*) FROM D10_mfr13_snapshot WHERE period = ?", (period,)).fetchone()[0])
                if mfr_cnt == 0:
                    verified = False
                    verify_detail = f"MFR13 snapshot data for {period} is still missing."
        finally:
            conn_chk.close()

    if not verified:
        # Log failed verification attempt without closing the issue!
        conn_fail = get_db_connection(db_path)
        try:
            ensure_exception_workspace_tables(conn_fail)
            _upsert_workflow_meta(conn_fail, item=item, updates={"workflow_status": "INVESTIGATING", "after_value": after_val})
            _record_activity(
                conn_fail,
                exception_id=exception_id,
                action="RECALCULATED",
                actor=actor,
                from_status=item["status"],
                to_status="INVESTIGATING",
                note=f"Verification recalculation failed: {verify_detail}",
                evidence={"verified": False, "after_value": after_val},
            )
            conn_fail.commit()
        finally:
            conn_fail.close()
        invalidate_read_cache()
        return {
            "verified": False,
            "blocked_reason": verify_detail,
            "workspace": get_exceptions_workspace(actor=actor, period=period, country=country, currency=currency, db_path=db_path),
        }

    new_status = "VERIFIED_RESOLVED" if m == "VERIFY_RECALCULATE" else "AUTHORIZED_DISPOSITION"
    evd_id = f"EVD-{hashlib.sha1(f'{exception_id}:{calc_ver}'.encode()).hexdigest()[:8].upper()}"
    now = _now_iso()
    conn = get_db_connection(db_path)
    try:
        ensure_exception_workspace_tables(conn)
        _upsert_workflow_meta(
            conn,
            item=item,
            updates={
                "workflow_status": new_status,
                "confirmed_root_cause": (confirmed_root_cause or disposition_reason or item.get("suspected_root_cause") or corrective_action).strip(),
                "resolution_action": corrective_action.strip(),
                "before_value": item.get("financial_impact"),
                "after_value": after_val if m == "VERIFY_RECALCULATE" else item.get("financial_impact"),
                "resolution_evidence_id": evd_id,
                "calculation_version": calc_ver,
                "resolved_at": now,
                "resolved_by": actor.user_id,
            },
        )
        res_note = (
            f"[{new_status} · {evd_id}] {corrective_action.strip()}"
            + (f" (Disposition: {disposition_reason.strip()})" if m == "AUTHORIZED_DISPOSITION" and disposition_reason else "")
        )
        if item["source_table"] == "audit_exceptions":
            conn.execute(
                "UPDATE audit_exceptions SET status = 'RESOLVED', resolution_note = ?, resolved_by = ?, updated_at = ? WHERE exception_id = ?",
                (res_note, actor.user_id, now, exception_id),
            )
        elif item["source_table"] == "E06_review_exception":
            conn.execute(
                "UPDATE E06_review_exception SET status = 'RESOLVED', resolution = ?, resolved_by = ? WHERE exception_id = ?",
                (res_note, actor.user_id, exception_id),
            )
            if item.get("category") == "R19_SOH_EXCLUSION_REVIEW" and item.get("material_id") and item.get("plant_id"):
                conn.execute(
                    "UPDATE E06_review_exception SET status = 'RESOLVED', resolution = ?, resolved_by = ? WHERE code = ? AND object_id LIKE ?",
                    (res_note, actor.user_id, "R19_SOH_EXCLUSION_REVIEW", f"{item['material_id']}@{item['plant_id']}%"),
                )
        elif item["source_table"] == "cross_role_workflows":
            conn.execute(
                "UPDATE cross_role_workflows SET status = 'RESOLVED', updated_at = ? WHERE workflow_id = ?",
                (now, exception_id),
            )

        _record_activity(
            conn,
            exception_id=exception_id,
            action=new_status,
            actor=actor,
            from_status=item["status"],
            to_status=new_status,
            note=res_note,
            evidence={"verified": True, "evidence_id": evd_id, "calculation_version": calc_ver, "after_value": after_val},
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=calc_ver,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action=f"RESOLVE_{new_status}",
            resource_type="EXCEPTION",
            resource_id=exception_id,
            detail={"evidence_id": evd_id, "mode": m, "note": res_note},
        )
        conn.commit()
    finally:
        conn.close()

    invalidate_read_cache()
    return {
        "verified": True,
        "evidence_id": evd_id,
        "calculation_version": calc_ver,
        "workspace": get_exceptions_workspace(actor=actor, period=period, country=country, currency=currency, db_path=db_path),
    }


def reopen_resolved_exception(
    *,
    actor: ActorContext,
    exception_id: str,
    reason: str,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Reopen a previously resolved issue on recurrence while preserving immutable audit trail."""
    if not reason.strip():
        raise HTTPException(status_code=422, detail="Explain why this issue recurred or requires reopening.")
    item = _find_scoped_item(actor=actor, exception_id=exception_id, period=period, country="ALL", db_path=db_path)
    now = _now_iso()
    conn = get_db_connection(db_path)
    try:
        ensure_exception_workspace_tables(conn)
        _upsert_workflow_meta(
            conn,
            item=item,
            updates={"workflow_status": "REOPENED", "resolved_at": None, "resolved_by": None},
        )
        if item["source_table"] == "audit_exceptions":
            conn.execute(
                "UPDATE audit_exceptions SET status = 'OPEN', updated_at = ? WHERE exception_id = ?",
                (now, exception_id),
            )
        elif item["source_table"] == "E06_review_exception":
            conn.execute(
                "UPDATE E06_review_exception SET status = 'OPEN' WHERE exception_id = ?",
                (exception_id,),
            )
        elif item["source_table"] == "cross_role_workflows":
            conn.execute(
                "UPDATE cross_role_workflows SET status = 'IN_REVIEW', updated_at = ? WHERE workflow_id = ?",
                (now, exception_id),
            )
        _record_activity(
            conn,
            exception_id=exception_id,
            action="REOPENED",
            actor=actor,
            from_status=item["status"],
            to_status="REOPENED",
            note=f"Reopened on recurrence: {reason.strip()}",
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=item.get("calculation_version"),
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="REOPEN_EXCEPTION",
            resource_type="EXCEPTION",
            resource_id=exception_id,
            detail={"reason": reason.strip()},
        )
        conn.commit()
    finally:
        conn.close()
    invalidate_read_cache()
    return get_exceptions_workspace(actor=actor, period=period, country=country, currency=currency, db_path=db_path)
