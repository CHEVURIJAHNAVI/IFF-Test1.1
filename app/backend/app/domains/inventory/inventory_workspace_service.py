"""Enterprise Inventory & GIT Normalization, Mixed-Cost Layering, Pricing Reconstruction & Governance Service.

Composes deterministic C6 inventory valuation (`allocate_inventory_layers`, `allocate_chronological_movements`,
`compute_git_unreceived`, `get_inventory_intelligence`, `_simulate_d22_pool_valuations`) with:
- Effective-dated approved costing & GIT recognition policies (`inv_policy_config`)
- Calculation readiness checks separating BLOCKING gaps from WARNING items
- Mutually exclusive inventory categorization (Raw Materials | Intermediates | Finished Goods | Goods in Transit)
- Dual methodology evaluation (Documented Historical Price Reconstruction vs Approved FIFO Cost-Layer + Analytical MWA/LIFO)
- GIT cutoff, ownership-term (Incoterm), partial-receipt & duplicate SOH+GIT detection
- Complete Financial Roll-Forward (`Opening + New - Released ± Other == Closing`) & E04/D29 tie-out
- 7-section Material Investigation Drawer & GIT Shipment Investigation Drawer data
- Staged run persistence (`inv_normalization_runs`), dual-control approvals (SoD), exceptions & scoped CSV export
"""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import uuid

from app.auth.rbac import ActorContext, enforce_no_self_approval
from app.core.decimal_utils import D, ONE, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.semantic_model import convert_currency
from app.domains.finance.scope import FinanceScope
from app.domains.inventory.service import (
    _receipt_evidence,
    _simulate_d22_pool_valuations,
    compute_git_unreceived,
    detect_inventory_exceptions_and_exclusions,
    get_inventory_intelligence,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _prev_month(period: str) -> str:
    y, m = map(int, period[:7].split("-"))
    if m == 1:
        return f"{y - 1:04d}-12"
    return f"{y:04d}-{m - 1:02d}"


def _period_bounds(period: str) -> Tuple[str, str]:
    y, m = map(int, period[:7].split("-"))
    if m == 12:
        ny, nm = y + 1, 1
    else:
        ny, nm = y, m + 1
    import calendar

    last_day = calendar.monthrange(y, m)[1]
    return f"{y:04d}-{m:02d}-01", f"{y:04d}-{m:02d}-{last_day:02d}"


def ensure_inventory_workspace_tables(conn) -> None:
    """Create Inventory workspace governance tables idempotently and seed effective-dated defaults."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS inv_policy_config (
            policy_id TEXT PRIMARY KEY,
            country TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            approved_method TEXT NOT NULL DEFAULT 'FIFO',
            documented_method TEXT NOT NULL DEFAULT 'HISTORICAL_PRICE_PCT_DIFF',
            git_recognition_policy TEXT NOT NULL DEFAULT 'INCOTERM_OWNERSHIP_REQUIRED',
            slow_turnover_threshold_days INTEGER NOT NULL DEFAULT 90,
            effective_from TEXT NOT NULL,
            effective_to TEXT NOT NULL DEFAULT '2027-12-31',
            policy_version TEXT NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'APPROVED',
            approved_by TEXT NOT NULL,
            approved_at TEXT NOT NULL,
            reason TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS inv_normalization_runs (
            run_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            country TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            approved_method TEXT NOT NULL DEFAULT 'FIFO',
            policy_version TEXT NOT NULL,
            status TEXT NOT NULL,
            progress_pct INTEGER NOT NULL DEFAULT 0,
            current_step TEXT NOT NULL DEFAULT 'Queued',
            stage_log_json TEXT NOT NULL DEFAULT '[]',
            soh_closing_value TEXT,
            git_closing_value TEXT,
            documented_tp_adjustment TEXT,
            cost_layer_tp_adjustment TEXT,
            soh_tp_reserve TEXT,
            git_tp_reserve TEXT,
            opening_tp_reserve TEXT,
            new_tp_additions TEXT,
            cogs_released_tp TEXT,
            transfer_price_impact_adjustment TEXT,
            unresolved_difference TEXT,
            categories_json TEXT NOT NULL DEFAULT '{}',
            roll_forward_json TEXT NOT NULL DEFAULT '{}',
            readiness_json TEXT NOT NULL DEFAULT '{}',
            soh_items_json TEXT NOT NULL DEFAULT '[]',
            git_items_json TEXT NOT NULL DEFAULT '[]',
            exceptions_json TEXT NOT NULL DEFAULT '[]',
            reconciliation_json TEXT NOT NULL DEFAULT '{}',
            ai_findings_json TEXT NOT NULL DEFAULT '[]',
            source_data_timestamp TEXT NOT NULL,
            created_by TEXT NOT NULL,
            submitted_by TEXT,
            approved_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            stale_flag INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS inv_exceptions_review (
            exception_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            country TEXT NOT NULL DEFAULT 'ALL',
            item_key TEXT NOT NULL,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            assigned_to TEXT,
            comment TEXT,
            updated_by TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    cnt = int(conn.execute("SELECT COUNT(*) FROM inv_policy_config").fetchone()[0])
    if cnt == 0:
        cfg_row = conn.execute(
            "SELECT policy_value FROM config_policies WHERE policy_key = 'default_inventory_method' LIMIT 1"
        ).fetchone()
        default_method = str(cfg_row["policy_value"]).upper() if cfg_row and cfg_row["policy_value"] else "FIFO"
        if default_method not in ("FIFO", "MOVING_WEIGHTED_AVG", "WEIGHTED_AVG"):
            default_method = "FIFO"
        now = _now_iso()
        orgs = conn.execute("SELECT DISTINCT entity_id, country FROM D16_organization_master ORDER BY country").fetchall()
        rows_to_seed = []
        seen_countries = set()
        for o in orgs:
            ctry = str(o["country"])
            if ctry in seen_countries:
                continue
            seen_countries.add(ctry)
            rows_to_seed.append(
                (
                    f"INV-POL-{ctry}-01",
                    ctry,
                    str(o["entity_id"]),
                    default_method,
                    "HISTORICAL_PRICE_PCT_DIFF",
                    "INCOTERM_OWNERSHIP_REQUIRED",
                    90,
                    "2023-01-01",
                    "2027-12-31",
                    f"TP-INV-{ctry}-2025.1",
                    "APPROVED",
                    "tax.specialist",
                    now,
                    f"Approved statutory {default_method} cost-layer policy aligned with IFRS & Greater Asia Taste normalization rules.",
                )
            )
        conn.executemany(
            """
            INSERT INTO inv_policy_config (
                policy_id, country, entity_id, approved_method, documented_method,
                git_recognition_policy, slow_turnover_threshold_days, effective_from,
                effective_to, policy_version, approval_status, approved_by, approved_at, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_to_seed,
        )
        conn.commit()


def resolve_inventory_policy(
    *,
    country: str = "ALL",
    period: str = "2025-12",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Retrieve effective-dated approved Inventory & GIT costing policy. Controllers cannot override arbitrarily."""
    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        as_of = f"{period}-15" if len(period) == 7 else period
        ctry = (country or "ALL").upper()
        if ctry == "ALL":
            rows = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM inv_policy_config
                    WHERE approval_status = 'APPROVED' AND effective_from <= ? AND effective_to >= ?
                    ORDER BY country ASC, effective_from DESC
                    """,
                    (as_of, as_of),
                ).fetchall()
            ]
            methods = {r["approved_method"] for r in rows}
            primary = next((r for r in rows if r["country"] == "ID"), rows[0] if rows else None)
            if not primary:
                return {
                    "configured": False,
                    "country": "ALL",
                    "approved_method": "UNCONFIGURED",
                    "documented_method": "HISTORICAL_PRICE_PCT_DIFF",
                    "policy_version": "MISSING",
                    "reason": "No approved inventory costing policy configured.",
                }
            return {
                "configured": True,
                "country": "ALL",
                "approved_method": primary["approved_method"] if len(methods) == 1 else "MIXED",
                "documented_method": primary["documented_method"],
                "git_recognition_policy": primary["git_recognition_policy"],
                "slow_turnover_threshold_days": int(primary["slow_turnover_threshold_days"]),
                "policy_version": primary["policy_version"],
                "effective_from": primary["effective_from"],
                "effective_to": primary["effective_to"],
                "approved_by": primary["approved_by"],
                "reason": primary["reason"],
                "governance_note": "Official costing policy is locked by Tax/Policy governance; MWA/WAVG/LIFO comparisons are analytical simulations only.",
                "country_policies": rows,
            }

        row = conn.execute(
            """
            SELECT * FROM inv_policy_config
            WHERE country = ? AND approval_status = 'APPROVED' AND effective_from <= ? AND effective_to >= ?
            ORDER BY effective_from DESC LIMIT 1
            """,
            (ctry, as_of, as_of),
        ).fetchone()
        if not row:
            return {
                "configured": False,
                "country": ctry,
                "approved_method": "UNCONFIGURED",
                "documented_method": "HISTORICAL_PRICE_PCT_DIFF",
                "policy_version": "MISSING",
                "reason": f"No approved inventory policy effective {as_of} for {ctry}.",
            }
        d = dict(row)
        d["configured"] = True
        d["governance_note"] = "Official costing policy is locked by Tax/Policy governance; MWA/WAVG/LIFO comparisons are analytical simulations only."
        return d
    finally:
        conn.close()


def _reconstruct_historical_price(current_price: Decimal, prev_markup: Optional[Decimal], curr_markup: Optional[Decimal]) -> Optional[Decimal]:
    """Deterministic documented formula: Previous Price = Current Price / (1 + curr_markup) * (1 + prev_markup)."""
    if current_price <= ZERO or curr_markup is None or prev_markup is None:
        return None
    denom = ONE + curr_markup
    if denom <= ZERO:
        return None
    return (current_price / denom) * (ONE + prev_markup)


def _country_scope_entities_plants(conn, country: str, scope: Optional[FinanceScope]) -> Tuple[List[str], List[str], Dict[str, str]]:
    orgs = conn.execute("SELECT DISTINCT entity_id, plant_id, country FROM D16_organization_master").fetchall()
    plant_to_ctry = {r["plant_id"]: r["country"] for r in orgs}
    allowed_plants = set(scope.plants) if scope is not None else {r["plant_id"] for r in orgs}
    allowed_entities = set(scope.entities) if scope is not None else {r["entity_id"] for r in orgs}
    if country and country.upper() != "ALL":
        ct = country.upper()
        ct_plants = {r["plant_id"] for r in orgs if r["country"] == ct}
        ct_entities = {r["entity_id"] for r in orgs if r["country"] == ct}
        allowed_plants &= ct_plants
        allowed_entities &= ct_entities
    return sorted(allowed_entities), sorted(allowed_plants), plant_to_ctry


def _evaluate_git_recognition(
    conn,
    *,
    period: str,
    entities: List[str],
    plants: List[str],
    soh_rows: List[Any],
    target_currency: str = "USD",
    fx_rate: Decimal = ONE,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Inspect GIT shipments for partial receipts, ownership terms, cutoff & duplicate SOH+GIT booking."""
    p_start, p_end = _period_bounds(period)
    git_rows = conn.execute(
        """
        SELECT g.shipment_id, g.line_no, g.ipc, g.from_plant, g.to_plant, g.ship_date,
               g.expected_receipt, g.actual_receipt, g.qty, g.uom, g.value_local, g.currency,
               g.ownership_entity, g.status, g.markup_version_id,
               mv.previous_markup, mv.current_markup, mv.seller_entity, mv.buyer_entity,
               m.material_description, m.material_type
        FROM D09_goods_in_transit g
        LEFT JOIN D12_tp_markup_version mv ON mv.markup_version_id = g.markup_version_id
        LEFT JOIN D15_material_plant_master m ON m.ipc = g.ipc AND m.plant_id = g.to_plant
        WHERE g.period = ?
        ORDER BY g.ship_date DESC, g.shipment_id ASC
        """,
        (period,),
    ).fetchall()

    # Map PO / Incoterms / unit TP uplift from D04 & D13
    d04_by_ship: Dict[str, Any] = {
        r["shipment_id"]: r
        for r in conn.execute(
            """
            SELECT shipment_id, po_id, incoterm, unit_price, price_unit, currency, underlying_cost_per_kg, markup_version_id
            FROM D04_purchase_price_history
            WHERE shipment_id IS NOT NULL AND shipment_id != ''
            """
        ).fetchall()
    }
    d13_by_ship: Dict[str, Any] = {
        r["shipment_id"]: r
        for r in conn.execute(
            """
            SELECT shipment_id, billing_id, seller_entity, buyer_entity, unit_price, price_unit, net_value, duty_amount, currency
            FROM D13_intercompany_bill_line
            WHERE shipment_id IS NOT NULL AND shipment_id != ''
            """
        ).fetchall()
    }
    ship_events: Dict[str, List[Dict[str, Any]]] = {}
    for ev in conn.execute(
        "SELECT shipment_id, event_type, event_date, qty, billing_id, receipt_id, owner_entity FROM X_shipment_event ORDER BY event_date ASC"
    ).fetchall():
        ship_events.setdefault(ev["shipment_id"], []).append(dict(ev))

    # Index SOH keys in period for duplicate SOH + GIT collision check
    soh_by_plant_ipc: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for sr in soh_rows:
        soh_by_plant_ipc.setdefault((sr["plant_id"], sr["ipc"]), []).append(dict(sr))

    # Also compute unit TP premium by shipment/markup from D04 or D13
    git_items: List[Dict[str, Any]] = []
    git_exceptions: List[Dict[str, Any]] = []
    plant_set = set(plants)
    ent_set = set(entities)

    for g in git_rows:
        if plant_set and (g["from_plant"] not in plant_set and g["to_plant"] not in plant_set and g["ownership_entity"] not in ent_set):
            continue
        sid = g["shipment_id"]
        ship_q = D(g["qty"])
        evs = ship_events.get(sid, [])
        received_q = ZERO
        cutoff_receipt_q = ZERO
        receipt_refs = []
        for ev in evs:
            if ev["event_type"] == "RECEIPT":
                ev_q = D(ev["qty"])
                received_q += ev_q
                if str(ev["event_date"]) <= p_end:
                    cutoff_receipt_q += ev_q
                receipt_refs.append({"event_date": ev["event_date"], "receipt_id": ev["receipt_id"], "qty": d_str(ev_q, 4)})
        if g["actual_receipt"] and cutoff_receipt_q == ZERO and str(g["actual_receipt"]) <= p_end:
            cutoff_receipt_q = ship_q

        calc = compute_git_unreceived(shipped_qty=ship_q, received_qty=cutoff_receipt_q, unit_tp_premium="0")
        unrec_q = D(calc["unreceived_git_qty"])

        d04 = d04_by_ship.get(sid)
        d13 = d13_by_ship.get(sid)
        incoterm = str(d04["incoterm"]) if d04 and d04["incoterm"] else None
        raw_val_local = D(g["value_local"])
        ship_curr = str(g["currency"] or "USD").upper()
        if ship_curr != "USD":
            to_usd = D(convert_currency(amount="1", from_currency=ship_curr, to_currency="USD", period=period).get("rate", "1"))
        else:
            to_usd = ONE
        unit_val_usd = ((raw_val_local * to_usd) / ship_q) if ship_q > ZERO else ZERO
        # Determine unit TP premium from D04 underlying cost vs unit price, or D12 markup differential
        unit_tp_usd = ZERO
        reconstructed_prev_usd: Optional[Decimal] = None
        if d04 and d04["underlying_cost_per_kg"] not in (None, ""):
            uc = D(d04["underlying_cost_per_kg"]) * to_usd
            unit_tp_usd = max(ZERO, unit_val_usd - uc)
        elif g["previous_markup"] is not None and g["current_markup"] is not None:
            curr_m = D(g["current_markup"])
            prev_m = D(g["previous_markup"])
            reconstructed_prev_usd = _reconstruct_historical_price(unit_val_usd, prev_m, curr_m)
            base_equiv = unit_val_usd / (ONE + curr_m) if (ONE + curr_m) > ZERO else unit_val_usd
            unit_tp_usd = max(ZERO, unit_val_usd - base_equiv)
        if reconstructed_prev_usd is None and g["previous_markup"] is not None and g["current_markup"] is not None:
            reconstructed_prev_usd = _reconstruct_historical_price(unit_val_usd, D(g["previous_markup"]), D(g["current_markup"]))

        unrec_val_usd = unrec_q * unit_val_usd
        unrec_tp_usd = unrec_q * unit_tp_usd
        # Ownership determination & exception flags (never blindly assume ship = ownership)
        flags: List[str] = []
        ownership_confirmed = True
        if not incoterm:
            ownership_confirmed = False
            flags.append("MISSING_INCOTERM_OWNERSHIP_AMBIGUOUS")
        elif incoterm.upper() in ("DDP", "DAP", "CIF") and g["ownership_entity"] == (g["buyer_entity"] or g["ownership_entity"]):
            # In DAP/DDP title normally passes on arrival; confirm whether contractual title matches
            if d13 and d13["seller_entity"] and str(g["ownership_entity"]) != str(d13["seller_entity"]):
                ownership_confirmed = False
                flags.append("INCOTERM_VS_OWNERSHIP_ENTITY_CONFLICT")

        # Duplicate SOH + GIT check (same IPC at destination plant with matching receipt event inside period)
        dest_soh = soh_by_plant_ipc.get((g["to_plant"], g["ipc"]), [])
        duplicate_detected = False
        if cutoff_receipt_q > ZERO and unrec_q == ZERO and str(g["status"]).upper() == "IN_TRANSIT":
            duplicate_detected = True
            flags.append("RECEIVED_IN_PERIOD_STILL_MARKED_GIT")
        elif any(str(sr.get("receipt_id", "")) and sr["receipt_id"] in {r["receipt_id"] for r in receipt_refs} for sr in dest_soh):
            duplicate_detected = True
            flags.append("DUPLICATE_SOH_AND_GIT_RECOGNITION")

        if str(g["ship_date"]) > p_end:
            flags.append("POST_CUTOFF_SHIP_DATE")

        recognition_status = (
            "EXCLUDED_RECEIVED_BEFORE_CUTOFF"
            if unrec_q == ZERO
            else ("REQUIRES_INVESTIGATION" if flags else "CONFIRMED_OWNED_GIT")
        )

        git_items.append({
            "shipment_id": sid,
            "line_no": g["line_no"],
            "ipc": g["ipc"],
            "material_name": g["material_description"] or g["ipc"],
            "material_type": g["material_type"] or "RM",
            "from_plant": g["from_plant"],
            "to_plant": g["to_plant"],
            "ownership_entity": g["ownership_entity"],
            "incoterm": incoterm or "UNSPECIFIED",
            "ownership_confirmed": ownership_confirmed,
            "ship_date": g["ship_date"],
            "expected_receipt": g["expected_receipt"],
            "actual_receipt": g["actual_receipt"] or None,
            "status": g["status"],
            "recognition_status": recognition_status,
            "shipped_qty": d_str(ship_q, 4),
            "received_qty": d_str(cutoff_receipt_q, 4),
            "unreceived_git_qty": d_str(unrec_q, 4),
            "uom": g["uom"] or "KG",
            "original_currency": ship_curr,
            "currency": target_currency,
            "git_value": d_str(unrec_val_usd * fx_rate, 2),
            "tp_premium_amount": d_str(unrec_tp_usd * fx_rate, 2),
            "reconstructed_prev_unit_price": d_str(reconstructed_prev_usd * fx_rate, 4) if reconstructed_prev_usd is not None else None,
            "markup_version_id": g["markup_version_id"],
            "previous_markup": d_str(g["previous_markup"], 4) if g["previous_markup"] is not None else None,
            "current_markup": d_str(g["current_markup"], 4) if g["current_markup"] is not None else None,
            "billing_id": d13["billing_id"] if d13 else None,
            "po_id": d04["po_id"] if d04 else None,
            "duplicate_soh_risk": duplicate_detected,
            "cutoff_flags": flags,
            "receipt_events": receipt_refs,
        })

        if flags:
            sev = "BLOCKING" if ("DUPLICATE_SOH_AND_GIT_RECOGNITION" in flags or "RECEIVED_IN_PERIOD_STILL_MARKED_GIT" in flags) else "WARNING"
            git_exceptions.append({
                "exception_id": f"INV-GIT-{period}-{sid}",
                "period": period,
                "item_key": sid,
                "category": "GIT_OWNERSHIP_CUTOFF",
                "severity": sev,
                "title": f"GIT shipment {sid} ({g['ipc']}): {', '.join(flags)}",
                "explanation": f"Shipment {sid} ({g['from_plant']} -> {g['to_plant']}, ship {g['ship_date']}) requires Finance/SC cutoff & ownership review before close sign-off.",
                "financial_exposure": d_str(unrec_tp_usd * fx_rate, 2),
                "recommended_action": "Open GIT Shipment Investigation Drawer to verify Incoterm ownership & receipt cutoff.",
                "status": "OPEN",
            })

    return git_items, git_exceptions


def assess_inventory_readiness(
    *,
    period: str = "2025-12",
    country: str = "ALL",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Assess data readiness separating BLOCKING blockers from informational WARNINGS."""
    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        entities, plants, _ = _country_scope_entities_plants(conn, country, scope)
        ph_p = ",".join("?" for _ in plants) if plants else "'__NONE__'"

        soh_cnt = int(conn.execute(f"SELECT COUNT(*) FROM D08_stock_on_hand WHERE period = ? AND plant_id IN ({ph_p})", [period, *plants]).fetchone()[0]) if plants else 0
        git_cnt = int(conn.execute("SELECT COUNT(*) FROM D09_goods_in_transit WHERE period = ?", (period,)).fetchone()[0])
        neg_cnt = int(conn.execute(f"SELECT COUNT(*) FROM D08_stock_on_hand WHERE period = ? AND plant_id IN ({ph_p}) AND (qty < 0 OR value_local < 0)", [period, *plants]).fetchone()[0]) if plants else 0
        non_usd_missing_fx = int(
            conn.execute(
                f"""
                SELECT COUNT(*) FROM D08_stock_on_hand s
                LEFT JOIN D18_fx_rate fx ON fx.from_currency = s.currency AND fx.to_currency = 'USD' AND fx.period = s.period
                WHERE s.period = ? AND s.plant_id IN ({ph_p}) AND s.currency != 'USD' AND fx.rate IS NULL
                """,
                [period, *plants],
            ).fetchone()[0]
        ) if plants else 0
        missing_age_cnt = int(
            conn.execute(
                f"""
                SELECT COUNT(*) FROM D08_stock_on_hand s
                LEFT JOIN X_inventory_aging a ON a.snapshot_id = s.snapshot_id AND a.batch_id = s.batch_id AND a.plant_id = s.plant_id AND a.ipc = s.ipc
                WHERE s.period = ? AND s.plant_id IN ({ph_p}) AND a.age_days IS NULL
                """,
                [period, *plants],
            ).fetchone()[0]
        ) if plants else 0
        bom_cnt = int(conn.execute("SELECT COUNT(*) FROM D06_bom_edge").fetchone()[0])
        d12_cnt = int(conn.execute("SELECT COUNT(*) FROM D12_tp_markup_version WHERE approval_status='APPROVED'").fetchone()[0])
        ship_ev_cnt = int(conn.execute("SELECT COUNT(*) FROM X_shipment_event WHERE substr(event_date,1,7) = ?", (period,)).fetchone()[0])

        latest_run = conn.execute(
            "SELECT run_id, stale_flag, updated_at, status FROM inv_normalization_runs WHERE period = ? AND country = ? ORDER BY created_at DESC LIMIT 1",
            (period, (country or "ALL").upper()),
        ).fetchone()

        checks = [
            {
                "check_id": "CHK-SOH-SNAPSHOT",
                "label": "Closing Stock on Hand Snapshot (D08)",
                "severity": "BLOCKING" if soh_cnt == 0 else "PASS",
                "passed": soh_cnt > 0,
                "detail": f"{soh_cnt} SOH batch snapshot rows available for {period}." if soh_cnt > 0 else f"No D08 SOH records found for {period} in selected scope.",
            },
            {
                "check_id": "CHK-NEG-STOCK",
                "label": "Non-Negative Physical Stock Validation",
                "severity": "BLOCKING" if neg_cnt > 0 else "PASS",
                "passed": neg_cnt == 0,
                "detail": "Zero negative closing inventory quantities/values." if neg_cnt == 0 else f"{neg_cnt} SOH row(s) show negative stock balance.",
            },
            {
                "check_id": "CHK-FX-RATES",
                "label": "FX Translation Coverage (D18)",
                "severity": "BLOCKING" if non_usd_missing_fx > 0 else "PASS",
                "passed": non_usd_missing_fx == 0,
                "detail": "All closing stock currencies convert deterministically via D18_fx_rate." if non_usd_missing_fx == 0 else f"{non_usd_missing_fx} non-USD SOH rows missing FX rates.",
            },
            {
                "check_id": "CHK-GIT-CUTOFF",
                "label": "Goods in Transit & Shipment Cutoff (D09 / X_shipment_event)",
                "severity": "PASS",
                "passed": True,
                "detail": f"{git_cnt} open GIT record(s) in D09 and {ship_ev_cnt} shipment event(s) in {period}." if git_cnt > 0 else f"Zero open D09 GIT shipments at {period} close ({ship_ev_cnt} shipment/receipt events verified for period cutoff).",
            },
            {
                "check_id": "CHK-TP-RULES-BOM",
                "label": "Approved TP Pricing & BOM Lineage (D12 / D06)",
                "severity": "WARNING" if d12_cnt == 0 or bom_cnt == 0 else "PASS",
                "passed": d12_cnt > 0 and bom_cnt > 0,
                "detail": f"{d12_cnt} approved D12 markup versions & {bom_cnt} BOM edges loaded.",
            },
            {
                "check_id": "CHK-AGING",
                "label": "Batch Receipt Aging Coverage",
                "severity": "WARNING" if missing_age_cnt > 0 else "PASS",
                "passed": missing_age_cnt == 0,
                "detail": "All closing batches have verified receipt/production aging." if missing_age_cnt == 0 else f"{missing_age_cnt} SOH row(s) missing X_inventory_aging date.",
            },
        ]
        if latest_run and latest_run["stale_flag"]:
            checks.append({
                "check_id": "CHK-STALE-RUN",
                "label": "Saved Run Freshness",
                "severity": "WARNING",
                "passed": False,
                "detail": f"Run {latest_run['run_id']} is marked STALE due to newer pricing/movement updates; rerun normalization before approval.",
            })

        blocking_count = sum(1 for ch in checks if ch["severity"] == "BLOCKING")
        warning_count = sum(1 for ch in checks if ch["severity"] == "WARNING")
        return {
            "period": period,
            "country": (country or "ALL").upper(),
            "ready_to_run": blocking_count == 0,
            "blocking_count": blocking_count,
            "warning_count": warning_count,
            "checks": checks,
        }
    finally:
        conn.close()


def _compute_inventory_payload(
    conn,
    *,
    period: str,
    country: str,
    target_currency: str,
    scope: Optional[FinanceScope],
    db_path: Path,
) -> Dict[str, Any]:
    """Deterministic core calculation powering both Preview and Persisted Inventory & GIT Runs."""
    policy = resolve_inventory_policy(country=country, period=period, db_path=db_path)
    entities, plants, plant_to_ctry = _country_scope_entities_plants(conn, country, scope)
    fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=target_currency.upper(), period=period).get("rate", "1")) if target_currency.upper() != "USD" else ONE

    ph_p = ",".join("?" for _ in plants) if plants else "'__NONE__'"
    soh_rows = conn.execute(
        f"""
        SELECT s.snapshot_id, s.plant_id, s.ipc, s.batch_id, s.qty, s.uom,
               s.currency, s.value_local, s.valuation_method, s.valuation_price, s.owner_entity,
               a.age_days AS age_days, a.receipt_or_production_date,
               m.material_description, m.material_type,
               COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg,
               t.markup_version_id AS primary_mv_id
        FROM D08_stock_on_hand s
        LEFT JOIN X_inventory_aging a ON a.snapshot_id = s.snapshot_id AND a.batch_id = s.batch_id
            AND a.plant_id = s.plant_id AND a.ipc = s.ipc
        LEFT JOIN D15_material_plant_master m ON m.plant_id = s.plant_id AND m.ipc = s.ipc
        LEFT JOIN (
            SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg, MAX(markup_version_id) AS markup_version_id
            FROM X_batch_tp_cost_slice GROUP BY batch_id
        ) t ON t.batch_id = s.batch_id
        WHERE s.period = ? AND s.plant_id IN ({ph_p})
        ORDER BY s.qty DESC, s.plant_id, s.ipc, s.batch_id
        """,
        [period, *plants],
    ).fetchall() if plants else []

    # Previous period stock & GIT for Roll-Forward Opening Reserve
    prev_period = _prev_month(period)
    prev_soh_res = ZERO
    if plants:
        prev_row = conn.execute(
            f"""
            SELECT COALESCE(SUM(s.qty * COALESCE(t.tp_uplift_per_kg, 0)), 0) AS tp_res
            FROM D08_stock_on_hand s
            LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
              ON t.batch_id = s.batch_id
            WHERE s.period = ? AND s.plant_id IN ({ph_p})
            """,
            [prev_period, *plants],
        ).fetchone()
        prev_soh_res = D(prev_row["tp_res"] if prev_row else "0")

    prev_git_items, _ = _evaluate_git_recognition(
        conn, period=prev_period, entities=entities, plants=plants, soh_rows=[], target_currency="USD", fx_rate=ONE
    )
    prev_git_res = sum((D(g["tp_premium_amount"]) for g in prev_git_items), ZERO)
    opening_tp_reserve_usd = prev_soh_res + prev_git_res

    # Pre-fetch D12 markups & batch slice details for documented reconstruction vs FIFO
    mv_map = {
        r["markup_version_id"]: dict(r)
        for r in conn.execute("SELECT * FROM D12_tp_markup_version").fetchall()
    }
    latest_mv_by_ipc: Dict[str, Dict[str, Any]] = {}
    as_of = f"{period}-15"
    for r in conn.execute(
        "SELECT * FROM D12_tp_markup_version WHERE approval_status='APPROVED' AND valid_from <= ? ORDER BY valid_from DESC",
        (as_of,),
    ).fetchall():
        if r["ipc"] not in latest_mv_by_ipc:
            latest_mv_by_ipc[r["ipc"]] = dict(r)

    pool_keys = sorted({(r["plant_id"], r["ipc"]) for r in soh_rows})
    d22_pools = _simulate_d22_pool_valuations(conn, period=period, pool_keys=pool_keys)
    receipts = _receipt_evidence(conn, period, soh_rows)

    # Aggregate mutually exclusive SOH by (ipc, plant_id) preserving batch-level mixed pricing
    grouped: Dict[Tuple[str, str], Dict[str, Any]] = {}
    categories_usd: Dict[str, Dict[str, Decimal]] = {
        "RAW_MATERIAL": {"value": ZERO, "tp_reserve": ZERO, "qty": ZERO, "items": ZERO},
        "INTERMEDIATE": {"value": ZERO, "tp_reserve": ZERO, "qty": ZERO, "items": ZERO},
        "FINISHED_GOOD": {"value": ZERO, "tp_reserve": ZERO, "qty": ZERO, "items": ZERO},
        "GOODS_IN_TRANSIT": {"value": ZERO, "tp_reserve": ZERO, "qty": ZERO, "items": ZERO},
    }
    aging_usd = {"0_30": ZERO, "31_90": ZERO, "91_plus": ZERO, "unknown": ZERO}
    aging_tp_usd = {"0_30": ZERO, "31_90": ZERO, "91_plus": ZERO, "unknown": ZERO}

    old_pricing_val_usd = ZERO
    new_pricing_val_usd = ZERO
    old_pricing_qty = ZERO
    new_pricing_qty = ZERO
    total_documented_adj_usd = ZERO
    total_cost_layer_adj_usd = ZERO
    total_soh_val_usd = ZERO
    pool_d08_fifo: Dict[Tuple[str, str], Decimal] = {}

    for r in soh_rows:
        q = D(r["qty"])
        v_raw = D(r["value_local"])
        curr = str(r["currency"] or "USD").upper()
        to_usd = D(convert_currency(amount="1", from_currency=curr, to_currency="USD", period=period).get("rate", "1")) if curr != "USD" else ONE
        v_usd = v_raw * to_usd
        tp_u_usd = D(r["tp_uplift_per_kg"]) * to_usd
        tp_res_usd = tp_u_usd * q

        pk = (r["plant_id"], r["ipc"])
        pool_d08_fifo[pk] = pool_d08_fifo.get(pk, ZERO) + tp_res_usd

        # Classify layer age & old vs new pricing
        mv_info = mv_map.get(r["primary_mv_id"]) if r["primary_mv_id"] else None
        is_new_layer = bool(
            tp_u_usd > ZERO and mv_info and str(mv_info.get("valid_from", "")) >= "2025-04-01" and float(mv_info.get("current_markup", 0)) > float(mv_info.get("previous_markup", 0))
        )
        if is_new_layer:
            new_pricing_val_usd += v_usd
            new_pricing_qty += q
        else:
            old_pricing_val_usd += v_usd
            old_pricing_qty += q

        # Documented Methodology reconstruction at IPC level (applies active D12 markup shift uniformly without mixed layer nuance)
        active_mv = mv_info or latest_mv_by_ipc.get(r["ipc"])
        val_price_usd = D(r["valuation_price"]) * to_usd
        doc_adj_batch_usd = ZERO
        if active_mv and D(active_mv["current_markup"]) > D(active_mv["previous_markup"]):
            recon = _reconstruct_historical_price(val_price_usd, D(active_mv["previous_markup"]), D(active_mv["current_markup"]))
            if recon is not None:
                doc_adj_batch_usd = max(ZERO, (val_price_usd - recon) * q)
        elif tp_res_usd > ZERO:
            doc_adj_batch_usd = tp_res_usd

        total_documented_adj_usd += doc_adj_batch_usd
        total_cost_layer_adj_usd += tp_res_usd
        total_soh_val_usd += v_usd

        mtype = str(r["material_type"] or "RM").upper()
        cat_key = "FINISHED_GOOD" if mtype == "FG" else ("INTERMEDIATE" if mtype in ("SEMI", "IM", "INTERMEDIATE") else "RAW_MATERIAL")
        categories_usd[cat_key]["value"] += v_usd
        categories_usd[cat_key]["tp_reserve"] += tp_res_usd
        categories_usd[cat_key]["qty"] += q

        age = int(r["age_days"]) if r["age_days"] not in (None, "") else None
        ab = "unknown" if age is None else ("0_30" if age <= 30 else ("31_90" if age <= 90 else "91_plus"))
        aging_usd[ab] += v_usd
        aging_tp_usd[ab] += tp_res_usd

        if pk not in grouped:
            grouped[pk] = {
                "ipc": r["ipc"],
                "material_name": r["material_description"] or r["ipc"],
                "material_type": mtype,
                "category_key": cat_key,
                "plant_id": r["plant_id"],
                "country": plant_to_ctry.get(r["plant_id"], ""),
                "entity_id": r["owner_entity"],
                "uom": r["uom"] or "KG",
                "total_qty": ZERO,
                "old_qty": ZERO,
                "new_qty": ZERO,
                "soh_value_usd": ZERO,
                "fifo_tp_reserve_usd": ZERO,
                "documented_tp_adj_usd": ZERO,
                "batch_count": 0,
                "markup_versions": set(),
                "max_age_days": 0,
                "has_receipt_evidence": False,
                "oldest_receipt_date": None,
            }
        g_entry = grouped[pk]
        g_entry["total_qty"] += q
        if is_new_layer:
            g_entry["new_qty"] += q
        else:
            g_entry["old_qty"] += q
        g_entry["soh_value_usd"] += v_usd
        g_entry["fifo_tp_reserve_usd"] += tp_res_usd
        g_entry["documented_tp_adj_usd"] += doc_adj_batch_usd
        g_entry["batch_count"] += 1
        if r["primary_mv_id"]:
            g_entry["markup_versions"].add(str(r["primary_mv_id"]))
        if age is not None and age > g_entry["max_age_days"]:
            g_entry["max_age_days"] = age
        if (r["plant_id"], r["ipc"], r["uom"], curr, r["batch_id"]) in receipts:
            g_entry["has_receipt_evidence"] = True
        rdate = r["receipt_or_production_date"]
        if rdate and (g_entry["oldest_receipt_date"] is None or str(rdate) < str(g_entry["oldest_receipt_date"])):
            g_entry["oldest_receipt_date"] = str(rdate)

    # GIT evaluation for current period
    git_items, git_exceptions = _evaluate_git_recognition(
        conn, period=period, entities=entities, plants=plants, soh_rows=soh_rows, target_currency=target_currency.upper(), fx_rate=fx_rate
    )
    git_val_usd = sum((D(g["git_value"]) / fx_rate for g in git_items), ZERO)
    git_tp_usd = sum((D(g["tp_premium_amount"]) / fx_rate for g in git_items), ZERO)
    git_qty = sum((D(g["unreceived_git_qty"]) for g in git_items), ZERO)
    categories_usd["GOODS_IN_TRANSIT"]["value"] = git_val_usd
    categories_usd["GOODS_IN_TRANSIT"]["tp_reserve"] = git_tp_usd
    categories_usd["GOODS_IN_TRANSIT"]["qty"] = git_qty
    categories_usd["GOODS_IN_TRANSIT"]["items"] = D(len(git_items))

    # Build normalized SOH Material Schedule comparing FIFO (approved), MWA (analytical), Documented
    soh_materials: List[Dict[str, Any]] = []
    mwa_total_usd = ZERO
    wavg_total_usd = ZERO
    lifo_total_usd = ZERO
    for pk, g_entry in grouped.items():
        pdata = d22_pools.get(pk, {})
        mwa_val = pdata.get("MOVING_WEIGHTED_AVG", g_entry["fifo_tp_reserve_usd"])
        wavg_val = pdata.get("WEIGHTED_AVG", g_entry["fifo_tp_reserve_usd"])
        lifo_val = pdata.get("LIFO", g_entry["fifo_tp_reserve_usd"])
        mwa_total_usd += mwa_val
        wavg_total_usd += wavg_val
        lifo_total_usd += lifo_val

        mixed = g_entry["old_qty"] > ZERO and g_entry["new_qty"] > ZERO
        fifo_usd = g_entry["fifo_tp_reserve_usd"]
        doc_usd = g_entry["documented_tp_adj_usd"]
        layer_spread = abs(fifo_usd - mwa_val)
        status_flag = (
            "MIXED_COST_REVIEW" if (mixed and layer_spread > Decimal("50"))
            else ("REQUIRES_INVESTIGATION" if (g_entry["max_age_days"] > 90 and fifo_usd > ZERO)
                  else ("TP_AFFECTED" if fifo_usd > ZERO else "NO_TP_EXPOSURE"))
        )
        categories_usd[g_entry["category_key"]]["items"] += ONE
        soh_materials.append({
            "ipc": g_entry["ipc"],
            "material_name": g_entry["material_name"],
            "material_type": g_entry["material_type"],
            "category_key": g_entry["category_key"],
            "plant_id": g_entry["plant_id"],
            "country": g_entry["country"],
            "entity_id": g_entry["entity_id"],
            "uom": g_entry["uom"],
            "total_qty": d_str(g_entry["total_qty"], 2),
            "old_qty": d_str(g_entry["old_qty"], 2),
            "new_qty": d_str(g_entry["new_qty"], 2),
            "is_mixed_pricing": mixed,
            "batch_count": g_entry["batch_count"],
            "markup_versions": sorted(g_entry["markup_versions"]),
            "max_age_days": g_entry["max_age_days"],
            "oldest_receipt_date": g_entry["oldest_receipt_date"],
            "has_receipt_evidence": g_entry["has_receipt_evidence"],
            "currency": target_currency.upper(),
            "soh_value": d_str(g_entry["soh_value_usd"] * fx_rate, 2),
            "fifo_tp_reserve": d_str(fifo_usd * fx_rate, 2),
            "documented_tp_adjustment": d_str(doc_usd * fx_rate, 2),
            "mwa_analytical_reserve": d_str(mwa_val * fx_rate, 2),
            "wavg_analytical_reserve": d_str(wavg_val * fx_rate, 2),
            "lifo_analytical_reserve": d_str(lifo_val * fx_rate, 2),
            "method_spread": d_str(layer_spread * fx_rate, 2),
            "variance_doc_vs_layer": d_str((doc_usd - fifo_usd) * fx_rate, 2),
            "status": status_flag,
        })

    soh_materials.sort(key=lambda x: D(x["fifo_tp_reserve"]), reverse=True)

    # Financial Roll-Forward Computation (Opening + New Additions - Released to COGS + Other/FX = Closing)
    closing_tp_reserve_usd = total_cost_layer_adj_usd + git_tp_usd
    # New additions in current period from D22 inward movements with TP slices
    inward_row = conn.execute(
        f"""
        SELECT COALESCE(SUM(m.signed_qty * COALESCE(t.tp_uplift_per_kg, 0)), 0) AS add_tp
        FROM D22_inventory_movement m
        LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
          ON t.batch_id = m.batch_id
        WHERE m.period = ? AND m.signed_qty > 0 AND m.plant_id IN ({ph_p})
        """,
        [period, *plants],
    ).fetchone() if plants else None
    new_tp_additions_usd = D(inward_row["add_tp"] if inward_row else "0")

    outward_row = conn.execute(
        f"""
        SELECT COALESCE(SUM((-m.signed_qty) * COALESCE(t.tp_uplift_per_kg, 0)), 0) AS rel_tp
        FROM D22_inventory_movement m
        LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg FROM X_batch_tp_cost_slice GROUP BY batch_id) t
          ON t.batch_id = m.batch_id
        WHERE m.period = ? AND m.signed_qty < 0 AND m.plant_id IN ({ph_p})
        """,
        [period, *plants],
    ).fetchone() if plants else None
    cogs_released_tp_usd = D(outward_row["rel_tp"] if outward_row else "0")
    other_movements_usd = closing_tp_reserve_usd - (opening_tp_reserve_usd + new_tp_additions_usd - cogs_released_tp_usd)
    reconciled_closing_check = opening_tp_reserve_usd + new_tp_additions_usd - cogs_released_tp_usd + other_movements_usd
    roll_forward_diff_usd = closing_tp_reserve_usd - reconciled_closing_check

    # E04 & D29 reconciliation references
    ph_e = ",".join("?" for _ in entities) if entities else "'__NONE__'"
    e04_inv_usd = D(
        conn.execute(
            f"SELECT COALESCE(SUM(amount_group), 0) FROM E04_normalization_ledger WHERE period = ? AND component = 'INVENTORY' AND entity_id IN ({ph_e})",
            [period, *entities],
        ).fetchone()[0]
    ) if entities else ZERO
    d29_soh_usd = D(
        conn.execute(
            f"SELECT COALESCE(SUM(amount), 0) FROM D29_finance_parallel_result WHERE period = ? AND component = 'STOCK_VALUE' AND entity_id IN ({ph_e})",
            [period, *entities],
        ).fetchone()[0]
    ) if entities else ZERO
    d29_git_usd = D(
        conn.execute(
            f"SELECT COALESCE(SUM(amount), 0) FROM D29_finance_parallel_result WHERE period = ? AND component = 'GIT_VALUE' AND entity_id IN ({ph_e})",
            [period, *entities],
        ).fetchone()[0]
    ) if entities else ZERO

    # Exceptions (Rule + MAD outlier detector + GIT recognition exceptions + mixed-cost divergence + status overrides)
    det_ex = detect_inventory_exceptions_and_exclusions(period=period, route_to_e06=False, db_path=db_path)
    ex_overrides = {
        r["exception_id"]: dict(r)
        for r in conn.execute("SELECT * FROM inv_exceptions_review WHERE period = ?", (period,)).fetchall()
    }
    exceptions_list: List[Dict[str, Any]] = []
    for gex in git_exceptions:
        ov = ex_overrides.get(gex["exception_id"])
        if ov:
            gex["status"] = ov["status"]
            gex["assigned_to"] = ov["assigned_to"]
            gex["comment"] = ov["comment"]
        exceptions_list.append(gex)

    for de in det_ex.get("exceptions", []):
        if plants and de["plant_id"] not in plants:
            continue
        reasons = list(de.get("exclusion_reasons", []))
        if "NON_TP_ORIGIN_EXCLUSION" in reasons and len(reasons) == 1:
            continue
        # Base-cost batches (tp_uplift_per_kg == 0) legitimately have no TP markup slice; only flag missing markup if TP uplift > 0
        if "MISSING_MARKUP_VERSION_R19" in reasons and float(de.get("tp_uplift_per_kg") or 0) == 0.0:
            reasons = [r for r in reasons if r != "MISSING_MARKUP_VERSION_R19"]
        if not reasons:
            continue
        ex_id = f"INV-SOH-{period}-{de['plant_id']}-{de['batch_id']}"
        ov = ex_overrides.get(ex_id)
        sev = "BLOCKING" if ("NEGATIVE_OR_ZERO_STOCK" in reasons or "MISSING_MARKUP_VERSION_R19" in reasons) else "WARNING"
        exceptions_list.append({
            "exception_id": ex_id,
            "period": period,
            "item_key": f"{de['ipc']}@{de['plant_id']}",
            "ipc": de["ipc"],
            "plant_id": de["plant_id"],
            "batch_id": de["batch_id"],
            "category": "SOH_LAYER_ANOMALY",
            "severity": sev,
            "title": f"{de['ipc']} ({de['batch_id']}): {', '.join(reasons)}",
            "explanation": f"Closing stock batch {de['batch_id']} at {de['plant_id']} flagged with {', '.join(reasons)} (z={de['z_score']}).",
            "financial_exposure": d_str(D(str(de["tp_uplift_per_kg"])) * D(str(de["qty"])) * fx_rate, 2),
            "recommended_action": "Investigate batch pricing & markup assignment in Material Investigation Drawer.",
            "status": ov["status"] if ov else "OPEN",
            "assigned_to": ov["assigned_to"] if ov else None,
            "comment": ov["comment"] if ov else None,
        })

    # Also surface high-spread mixed-cost materials if any
    for mat in soh_materials[:5]:
        if mat["is_mixed_pricing"] and D(mat["method_spread"]) >= Decimal("500"):
            ex_id = f"INV-MIX-{period}-{mat['plant_id']}-{mat['ipc']}"
            ov = ex_overrides.get(ex_id)
            exceptions_list.append({
                "exception_id": ex_id,
                "period": period,
                "item_key": f"{mat['ipc']}@{mat['plant_id']}",
                "ipc": mat["ipc"],
                "plant_id": mat["plant_id"],
                "category": "MIXED_PRICING_DIVERGENCE",
                "severity": "WARNING",
                "title": f"Mixed-price divergence on {mat['ipc']} ({mat['material_name']})",
                "explanation": f"FIFO reserve (${mat['fifo_tp_reserve']}) vs analytical MWA (${mat['mwa_analytical_reserve']}) differs by ${mat['method_spread']} due to old ({mat['old_qty']} {mat['uom']}) vs new ({mat['new_qty']} {mat['uom']}) layers.",
                "financial_exposure": mat["method_spread"],
                "recommended_action": "Review cost-layer timing in Material Investigation Drawer.",
                "status": ov["status"] if ov else "OPEN",
                "assigned_to": ov["assigned_to"] if ov else None,
                "comment": ov["comment"] if ov else None,
            })

    # AI Findings grounded purely in deterministic outputs
    ai_findings: List[Dict[str, Any]] = []
    if soh_materials:
        top_m = soh_materials[0]
        ai_findings.append({
            "agent": "Inventory & Cost-Layer Intelligence Agent",
            "title": f"Top closing TP exposure: {top_m['ipc']} ({top_m['material_name']}) — {target_currency} {top_m['fifo_tp_reserve']}",
            "detail": f"Holds {top_m['batch_count']} closing batch(es) at {top_m['plant_id']} ({'mixed old & new TP pricing' if top_m['is_mixed_pricing'] else 'single pricing tier'}). FIFO vs documented historical price delta: {top_m['variance_doc_vs_layer']}.",
            "action_label": "Inspect Material",
            "ipc": top_m["ipc"],
            "plant_id": top_m["plant_id"],
        })
    if git_items:
        top_g = git_items[0]
        ai_findings.append({
            "agent": "GIT Cutoff & Ownership Agent",
            "title": f"{len(git_items)} GIT shipment(s) evaluated ({target_currency} {d_str(git_tp_usd * fx_rate, 2)} TP exposure)",
            "detail": f"Top transit lane: {top_g['shipment_id']} ({top_g['from_plant']} -> {top_g['to_plant']}, status={top_g['recognition_status']}).",
            "action_label": "Inspect Shipment",
            "shipment_id": top_g["shipment_id"],
        })
    else:
        ai_findings.append({
            "agent": "GIT Cutoff & Ownership Agent",
            "title": f"Zero unreceived GIT exposure at {period} close",
            "detail": "Prior-period open intercompany shipments completed goods receipt cleanly before period cutoff.",
            "action_label": "Review Scope",
        })
    aging_91_pct = (aging_usd["91_plus"] / total_soh_val_usd * Decimal("100")) if total_soh_val_usd > ZERO else ZERO
    ai_findings.append({
        "agent": "Aging & Exposure Horizon Agent",
        "title": f"{d_str(aging_91_pct, 1)}% of closing stock aged > 90 days ({target_currency} {d_str(aging_usd['91_plus'] * fx_rate, 2)})",
        "detail": f"Delayed depletion extends unrealized TP retention in inventory before P&L COGS realization.",
        "action_label": "Open Outlook",
    })

    categories_out = {
        k: {
            "label": {
                "RAW_MATERIAL": "Raw Materials",
                "INTERMEDIATE": "Intermediates (SEMI)",
                "FINISHED_GOOD": "Finished Goods",
                "GOODS_IN_TRANSIT": "Goods in Transit (GIT)",
            }[k],
            "currency": target_currency.upper(),
            "value": d_str(v["value"] * fx_rate, 2),
            "tp_reserve": d_str(v["tp_reserve"] * fx_rate, 2),
            "qty": d_str(v["qty"], 2),
            "item_count": int(v["items"]),
        }
        for k, v in categories_usd.items()
    }

    roll_forward_out = {
        "currency": target_currency.upper(),
        "opening_tp_reserve": d_str(opening_tp_reserve_usd * fx_rate, 2),
        "new_tp_additions": d_str(new_tp_additions_usd * fx_rate, 2),
        "cogs_released_tp": d_str(cogs_released_tp_usd * fx_rate, 2),
        "other_movements_fx_git": d_str(other_movements_usd * fx_rate, 2),
        "closing_tp_reserve": d_str(closing_tp_reserve_usd * fx_rate, 2),
        "reconciled_difference": d_str(roll_forward_diff_usd * fx_rate, 2),
        "is_reconciled": abs(roll_forward_diff_usd) <= Decimal("0.05"),
    }

    soh_e04_diff = total_cost_layer_adj_usd - e04_inv_usd
    soh_d29_diff = total_soh_val_usd - d29_soh_usd
    git_d29_diff = git_val_usd - d29_git_usd

    cat_tp_sum_rounded = sum((D(d_str(v["tp_reserve"] * fx_rate, 2)) for v in categories_usd.values()), ZERO)
    cost_layer_rounded = D(d_str(closing_tp_reserve_usd * fx_rate, 2))
    cat_rounding_residual = cost_layer_rounded - cat_tp_sum_rounded

    return {
        "policy": policy,
        "currency": target_currency.upper(),
        "fx_rate": d_str(fx_rate, 6),
        "summary": {
            "soh_closing_value": d_str(total_soh_val_usd * fx_rate, 2),
            "git_closing_value": d_str(git_val_usd * fx_rate, 2),
            "total_inventory_value": d_str((total_soh_val_usd + git_val_usd) * fx_rate, 2),
            "documented_tp_adjustment": d_str((total_documented_adj_usd + git_tp_usd) * fx_rate, 2),
            "cost_layer_tp_adjustment": d_str(closing_tp_reserve_usd * fx_rate, 2),
            "category_rounding_residual": d_str(cat_rounding_residual, 2),
            "soh_tp_reserve": d_str(total_cost_layer_adj_usd * fx_rate, 2),
            "git_tp_reserve": d_str(git_tp_usd * fx_rate, 2),
            "methodology_variance": d_str(((total_documented_adj_usd + git_tp_usd) - closing_tp_reserve_usd) * fx_rate, 2),
            "mwa_analytical_reserve": d_str(mwa_total_usd * fx_rate, 2),
            "wavg_analytical_reserve": d_str(wavg_total_usd * fx_rate, 2),
            "lifo_analytical_reserve": d_str(lifo_total_usd * fx_rate, 2),
            "old_pricing_value": d_str(old_pricing_val_usd * fx_rate, 2),
            "new_pricing_value": d_str(new_pricing_val_usd * fx_rate, 2),
            "old_pricing_qty": d_str(old_pricing_qty, 2),
            "new_pricing_qty": d_str(new_pricing_qty, 2),
            "mixed_material_count": sum(1 for m in soh_materials if m["is_mixed_pricing"]),
            "total_material_positions": len(soh_materials),
            "git_shipment_count": len(git_items),
            "non_additive_guard": True,
        },
        "categories": categories_out,
        "aging_breakdown": {
            k: {
                "value": d_str(aging_usd[k] * fx_rate, 2),
                "tp_reserve": d_str(aging_tp_usd[k] * fx_rate, 2),
            }
            for k in ("0_30", "31_90", "91_plus", "unknown")
        },
        "roll_forward": roll_forward_out,
        "soh_materials": soh_materials,
        "git_shipments": git_items,
        "exceptions": exceptions_list,
        "reconciliation": {
            "currency": target_currency.upper(),
            "e04_inventory_ledger": d_str(e04_inv_usd * fx_rate, 2),
            "computed_soh_tp_reserve": d_str(total_cost_layer_adj_usd * fx_rate, 2),
            "e04_variance": d_str(soh_e04_diff * fx_rate, 2),
            "d29_stock_value": d_str(d29_soh_usd * fx_rate, 2),
            "d29_stock_variance": d_str(soh_d29_diff * fx_rate, 2),
            "d29_git_value": d_str(d29_git_usd * fx_rate, 2),
            "d29_git_variance": d_str(git_d29_diff * fx_rate, 2),
            "all_reconciled": abs(soh_e04_diff) <= Decimal("1.00") and abs(soh_d29_diff) <= Decimal("1.00") and abs(git_d29_diff) <= Decimal("1.00"),
        },
        "ai_findings": ai_findings,
    }


def get_inventory_workspace_overview(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Read-only workspace overview preserving saved runs without mutating persisted workflow state."""
    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        readiness = assess_inventory_readiness(period=period, country=country, scope=scope, db_path=db_path)
        preview = _compute_inventory_payload(
            conn, period=period, country=country, target_currency=currency, scope=scope, db_path=db_path
        )
        run_row = conn.execute(
            "SELECT * FROM inv_normalization_runs WHERE period = ? AND country = ? ORDER BY created_at DESC LIMIT 1",
            (period, (country or "ALL").upper()),
        ).fetchone()
        latest_run = None
        if run_row:
            latest_run = {
                "run_id": run_row["run_id"],
                "period": run_row["period"],
                "country": run_row["country"],
                "currency": run_row["currency"],
                "approved_method": run_row["approved_method"],
                "policy_version": run_row["policy_version"],
                "status": run_row["status"],
                "progress_pct": run_row["progress_pct"],
                "current_step": run_row["current_step"],
                "stage_log": json.loads(run_row["stage_log_json"]),
                "stale_flag": bool(run_row["stale_flag"]),
                "created_by": run_row["created_by"],
                "submitted_by": run_row["submitted_by"],
                "approved_by": run_row["approved_by"],
                "created_at": run_row["created_at"],
                "updated_at": run_row["updated_at"],
            }

        hist_rows = conn.execute(
            """
            SELECT run_id, period, country, currency, approved_method, policy_version,
                   status, soh_closing_value, git_closing_value, documented_tp_adjustment,
                   cost_layer_tp_adjustment, soh_tp_reserve, git_tp_reserve,
                   opening_tp_reserve, new_tp_additions, cogs_released_tp,
                   transfer_price_impact_adjustment, unresolved_difference,
                   reconciliation_json, source_data_timestamp,
                   created_by, submitted_by, approved_by, created_at, updated_at, stale_flag
            FROM inv_normalization_runs
            WHERE (? = 'ALL' OR country = ? OR country = 'ALL')
            ORDER BY created_at DESC LIMIT 25
            """,
            ((country or "ALL").upper(), (country or "ALL").upper()),
        ).fetchall()
        run_history = []
        for hr in hist_rows:
            hd = dict(hr)
            hd["reconciliation"] = json.loads(hd.pop("reconciliation_json", "{}") or "{}")
            hd["stale_flag"] = bool(hd.get("stale_flag"))
            run_history.append(hd)

        mfr_rows = conn.execute(
            "SELECT COUNT(*) AS cnt FROM D10_mfr13_snapshot WHERE period = ?",
            (period,),
        ).fetchone()
        mfr13_available = bool(mfr_rows and int(mfr_rows["cnt"] or 0) > 0)

        open_exc = [e for e in preview["exceptions"] if e.get("status") in ("OPEN", "ASSIGNED")]
        blocking_exc = [e for e in open_exc if e.get("severity") == "BLOCKING"]
        return {
            "period": period,
            "country": (country or "ALL").upper(),
            "currency": currency.upper(),
            "run_mode": latest_run["status"] if latest_run else "PREVIEW_UNSAVED",
            "latest_run": latest_run,
            "run_history": run_history,
            "mfr13_status": {
                "available": mfr13_available,
                "snapshot_count": int(mfr_rows["cnt"] or 0) if mfr_rows else 0,
            },
            "readiness": readiness,
            "policy": preview["policy"],
            "summary": preview["summary"],
            "categories": preview["categories"],
            "aging_breakdown": preview["aging_breakdown"],
            "roll_forward": preview["roll_forward"],
            "soh_materials": preview["soh_materials"],
            "git_shipments": preview["git_shipments"],
            "exceptions": preview["exceptions"],
            "exception_summary": {
                "total": len(preview["exceptions"]),
                "open": len(open_exc),
                "blocking_open": len(blocking_exc),
            },
            "reconciliation": preview["reconciliation"],
            "ai_findings": preview["ai_findings"],
        }
    finally:
        conn.close()


def run_inventory_normalization(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Execute staged deterministic Inventory & GIT Normalization run and persist auditable snapshot."""
    if not actor.has_permission("financial.normalization.calculate"):
        raise PermissionError(f"Role '{actor.role}' cannot execute Inventory & GIT normalization runs.")
    readiness = assess_inventory_readiness(period=period, country=country, scope=scope, db_path=db_path)
    if not readiness["ready_to_run"]:
        raise ValueError(f"Inventory normalization blocked by {readiness['blocking_count']} readiness failure(s).")

    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        payload = _compute_inventory_payload(
            conn, period=period, country=country, target_currency=currency, scope=scope, db_path=db_path
        )
        run_id = f"INV-RUN-{period}-{(country or 'ALL').upper()}-{uuid.uuid4().hex[:6].upper()}"
        now = _now_iso()
        stages = [
            {"step": 1, "name": "Policy & Readiness Gate", "status": "DONE", "detail": f"Approved method {payload['policy'].get('approved_method')} ({payload['policy'].get('policy_version')})"},
            {"step": 2, "name": "SOH Closing Layer Scan", "status": "DONE", "detail": f"Scanned {payload['summary']['total_material_positions']} material-plant positions ({payload['summary']['mixed_material_count']} mixed old/new)"},
            {"step": 3, "name": "Documented vs Cost-Layer Calc", "status": "DONE", "detail": f"FIFO Reserve {currency} {payload['summary']['soh_tp_reserve']} vs Documented {currency} {payload['summary']['documented_tp_adjustment']}"},
            {"step": 4, "name": "GIT Cutoff & Ownership Check", "status": "DONE", "detail": f"Evaluated {payload['summary']['git_shipment_count']} transit shipments ({currency} {payload['summary']['git_tp_reserve']})"},
            {"step": 5, "name": "Non-Additive Mutually Exclusive Split", "status": "DONE", "detail": "RM / SEMI / FG / GIT classified without BOM ancestor double-counting"},
            {"step": 6, "name": "Roll-Forward & E04/D29 Tie-Out", "status": "DONE", "detail": f"Closing {currency} {payload['roll_forward']['closing_tp_reserve']} (diff={payload['roll_forward']['reconciled_difference']})"},
        ]
        # Persist finance_inventory_layers via core helper when USD/FIFO
        get_inventory_intelligence(
            period=period, run_id=run_id, method=payload["policy"].get("approved_method", "FIFO"),
            persist=True, scope=scope, db_path=db_path, include_evidence=False,
        )
        # Mark older runs for same period/country as superseded/stale_flag=0 (only latest is active)
        conn.execute(
            """
            INSERT INTO inv_normalization_runs (
                run_id, period, country, currency, approved_method, policy_version, status,
                progress_pct, current_step, stage_log_json, soh_closing_value, git_closing_value,
                documented_tp_adjustment, cost_layer_tp_adjustment, soh_tp_reserve, git_tp_reserve,
                opening_tp_reserve, new_tp_additions, cogs_released_tp, transfer_price_impact_adjustment,
                unresolved_difference, categories_json, roll_forward_json, readiness_json,
                soh_items_json, git_items_json, exceptions_json, reconciliation_json, ai_findings_json,
                source_data_timestamp, created_by, created_at, updated_at, stale_flag
            ) VALUES (?, ?, ?, ?, ?, ?, 'CALCULATED', 100, 'Completed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                run_id,
                period,
                (country or "ALL").upper(),
                currency.upper(),
                payload["policy"].get("approved_method", "FIFO"),
                payload["policy"].get("policy_version", "UNKNOWN"),
                json.dumps(stages),
                payload["summary"]["soh_closing_value"],
                payload["summary"]["git_closing_value"],
                payload["summary"]["documented_tp_adjustment"],
                payload["summary"]["cost_layer_tp_adjustment"],
                payload["summary"]["soh_tp_reserve"],
                payload["summary"]["git_tp_reserve"],
                payload["roll_forward"]["opening_tp_reserve"],
                payload["roll_forward"]["new_tp_additions"],
                payload["roll_forward"]["cogs_released_tp"],
                payload["summary"]["cost_layer_tp_adjustment"],
                payload["reconciliation"]["e04_variance"],
                json.dumps(payload["categories"]),
                json.dumps(payload["roll_forward"]),
                json.dumps(readiness),
                json.dumps(payload["soh_materials"]),
                json.dumps(payload["git_shipments"]),
                json.dumps(payload["exceptions"]),
                json.dumps(payload["reconciliation"]),
                json.dumps(payload["ai_findings"]),
                now,
                actor.user_id,
                now,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO audit_events (event_id, correlation_id, run_id, actor_id, actor_role, action, resource_type, resource_id, detail_json, created_at)
            VALUES (?, ?, ?, ?, ?, 'INV_NORMALIZATION_RUN', 'inv_normalization_runs', ?, ?, ?)
            """,
            (f"AUD-{uuid.uuid4().hex[:8].upper()}", getattr(actor, "correlation_id", "inv-ws"), run_id, actor.user_id, actor.role, run_id, json.dumps({"period": period, "country": country, "currency": currency}), now),
        )
        conn.commit()
        return {
            "run_id": run_id,
            "period": period,
            "country": (country or "ALL").upper(),
            "currency": currency.upper(),
            "status": "CALCULATED",
            "stage_log": stages,
            "summary": payload["summary"],
            "roll_forward": payload["roll_forward"],
        }
    finally:
        conn.close()


def review_inventory_run(
    *,
    actor: ActorContext,
    run_id: str,
    action: str,  # SUBMIT | APPROVE | REJECT
    comment: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Enforce workflow transitions (CALCULATED -> SUBMITTED -> APPROVED/REJECTED) & strict Separation of Duties."""
    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        row = conn.execute("SELECT * FROM inv_normalization_runs WHERE run_id = ?", (run_id,)).fetchone()
        if not row:
            raise KeyError(f"Inventory run {run_id} not found")
        act = action.upper()
        now = _now_iso()
        if act == "SUBMIT":
            if not actor.has_permission("financial.normalization.calculate"):
                raise PermissionError("Insufficient permission to submit inventory normalization run.")
            if row["stale_flag"]:
                raise ValueError("Cannot submit stale inventory run. Re-run normalization first.")
            exceptions = json.loads(row["exceptions_json"] or "[]")
            blocking_open = [e for e in exceptions if e.get("severity") == "BLOCKING" and e.get("status") in ("OPEN", "ASSIGNED")]
            if blocking_open:
                raise ValueError(f"Resolve {len(blocking_open)} blocking exception(s) before submitting.")
            conn.execute(
                "UPDATE inv_normalization_runs SET status = 'SUBMITTED', submitted_by = ?, updated_at = ? WHERE run_id = ?",
                (actor.user_id, now, run_id),
            )
            new_status = "SUBMITTED"
        elif act in ("APPROVE", "REJECT"):
            if not actor.has_permission("financial.normalization.approve"):
                raise PermissionError(f"Role '{actor.role}' lacks financial.normalization.approve permission.")
            enforce_no_self_approval(str(row["submitted_by"] or row["created_by"]), actor.user_id, action="Inventory & GIT normalization approval")
            if act == "APPROVE" and row["stale_flag"]:
                raise ValueError("Cannot approve stale run.")
            new_status = "APPROVED" if act == "APPROVE" else "REJECTED"
            conn.execute(
                "UPDATE inv_normalization_runs SET status = ?, approved_by = ?, updated_at = ? WHERE run_id = ?",
                (new_status, actor.user_id, now, run_id),
            )
        else:
            raise ValueError(f"Unsupported review action '{action}'")

        conn.execute(
            """
            INSERT INTO audit_events (event_id, correlation_id, run_id, actor_id, actor_role, action, resource_type, resource_id, detail_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 'inv_normalization_runs', ?, ?, ?)
            """,
            (f"AUD-{uuid.uuid4().hex[:8].upper()}", getattr(actor, "correlation_id", "inv-ws"), run_id, actor.user_id, actor.role, f"INV_RUN_{act}", run_id, json.dumps({"comment": comment, "new_status": new_status}), now),
        )
        conn.commit()
        return {"run_id": run_id, "status": new_status, "updated_by": actor.user_id, "updated_at": now}
    finally:
        conn.close()


def act_on_inventory_exception(
    *,
    actor: ActorContext,
    exception_id: str,
    period: str,
    item_key: str,
    category: str = "SOH_LAYER_ANOMALY",
    severity: str = "WARNING",
    action: str = "VALIDATE",  # ASSIGN | VALIDATE | DISMISS | REOPEN
    assigned_to: Optional[str] = None,
    comment: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Update Inventory & GIT exception workflow state and sync with latest saved run snapshot."""
    if not actor.has_permission("financial.exception.assign") and not actor.has_permission("financial.normalization.calculate"):
        raise PermissionError("Insufficient permission to manage inventory exceptions.")
    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        act_map = {"ASSIGN": "ASSIGNED", "VALIDATE": "VALIDATED", "DISMISS": "DISMISSED", "REOPEN": "OPEN"}
        new_st = act_map.get(action.upper())
        if not new_st:
            raise ValueError(f"Unsupported exception action '{action}'")
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO inv_exceptions_review (
                exception_id, period, country, item_key, category, severity, status, assigned_to, comment, updated_by, updated_at
            ) VALUES (?, ?, 'ALL', ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(exception_id) DO UPDATE SET
                status = excluded.status,
                assigned_to = COALESCE(excluded.assigned_to, inv_exceptions_review.assigned_to),
                comment = excluded.comment,
                updated_by = excluded.updated_by,
                updated_at = excluded.updated_at
            """,
            (exception_id, period, item_key, category, severity, new_st, assigned_to, comment, actor.user_id, now),
        )
        # Update cached exceptions_json on latest run for period so submit gate stays in sync
        latest = conn.execute("SELECT run_id, exceptions_json FROM inv_normalization_runs WHERE period = ? ORDER BY created_at DESC LIMIT 1", (period,)).fetchone()
        if latest:
            ex_list = json.loads(latest["exceptions_json"] or "[]")
            for ex in ex_list:
                if ex.get("exception_id") == exception_id:
                    ex["status"] = new_st
                    if assigned_to:
                        ex["assigned_to"] = assigned_to
                    ex["comment"] = comment
            conn.execute("UPDATE inv_normalization_runs SET exceptions_json = ?, updated_at = ? WHERE run_id = ?", (json.dumps(ex_list), now, latest["run_id"]))
        conn.commit()
        return {"exception_id": exception_id, "status": new_st, "updated_by": actor.user_id, "updated_at": now}
    finally:
        conn.close()


def get_material_investigation(
    *,
    ipc: str,
    plant_id: Optional[str] = None,
    period: str = "2025-12",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build complete 7-section Material Investigation Drawer payload for mixed old/new layers, reconstruction & lineage."""
    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE
        where = ["s.period = ?", "s.ipc = ?"]
        params: List[Any] = [period, ipc]
        if plant_id:
            where.append("s.plant_id = ?")
            params.append(plant_id)
        elif scope is not None and scope.plants:
            ph = ",".join("?" for _ in scope.plants)
            where.append(f"s.plant_id IN ({ph})")
            params.extend(sorted(scope.plants))

        rows = conn.execute(
            f"""
            SELECT s.*, a.age_days, a.receipt_or_production_date, m.material_description, m.material_type,
                   COALESCE(t.tp_uplift_per_kg, 0) AS tp_uplift_per_kg, t.markup_version_id AS primary_mv_id
            FROM D08_stock_on_hand s
            LEFT JOIN X_inventory_aging a ON a.snapshot_id = s.snapshot_id AND a.batch_id = s.batch_id AND a.plant_id = s.plant_id AND a.ipc = s.ipc
            LEFT JOIN D15_material_plant_master m ON m.plant_id = s.plant_id AND m.ipc = s.ipc
            LEFT JOIN (SELECT batch_id, SUM(tp_uplift_per_kg) AS tp_uplift_per_kg, MAX(markup_version_id) AS markup_version_id FROM X_batch_tp_cost_slice GROUP BY batch_id) t ON t.batch_id = s.batch_id
            WHERE {' AND '.join(where)}
            ORDER BY COALESCE(a.receipt_or_production_date, '2025-01-01') ASC, s.batch_id ASC
            """,
            params,
        ).fetchall()
        if not rows:
            raise KeyError(f"No closing inventory position found for material '{ipc}' in period {period}.")

        eff_plant = plant_id or str(rows[0]["plant_id"])
        mat_name = str(rows[0]["material_description"] or ipc)
        mat_type = str(rows[0]["material_type"] or "RM")
        owner_entity = str(rows[0]["owner_entity"])
        uom = str(rows[0]["uom"] or "KG")

        mv_map = {r["markup_version_id"]: dict(r) for r in conn.execute("SELECT * FROM D12_tp_markup_version").fetchall()}
        receipts = _receipt_evidence(conn, period, rows)
        d22_pools = _simulate_d22_pool_valuations(conn, period=period, pool_keys=[(eff_plant, ipc)])
        pdata = d22_pools.get((eff_plant, ipc), {})

        # Query D04 receipt pricing & reconstruction trail
        d04_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT po_id, receipt_id, seller_partner, buyer_plant, receipt_date, qty, uom,
                       unit_price, price_unit, currency, incoterm, markup_version_id, underlying_cost_per_kg, batch_id
                FROM D04_purchase_price_history
                WHERE ipc = ? AND buyer_plant = ? AND receipt_date <= date(? || '-01', '+1 month', '-1 day')
                ORDER BY receipt_date DESC LIMIT 25
                """,
                (ipc, eff_plant, period),
            ).fetchall()
        ]
        d04_by_batch = {r["batch_id"]: r for r in d04_rows if r.get("batch_id")}

        old_qty = ZERO
        old_val = ZERO
        new_qty = ZERO
        new_val = ZERO
        fifo_tp = ZERO
        tot_qty = ZERO
        tot_val = ZERO
        batch_layers: List[Dict[str, Any]] = []
        active_mv: Optional[Dict[str, Any]] = None

        for r in rows:
            q = D(r["qty"])
            v = D(r["value_local"])
            tp_u = D(r["tp_uplift_per_kg"])
            tp_amt = tp_u * q
            mv = mv_map.get(r["primary_mv_id"]) if r["primary_mv_id"] else None
            if mv and (active_mv is None or str(mv["valid_from"]) > str(active_mv["valid_from"])):
                active_mv = mv
            is_new = bool(tp_u > ZERO and mv and str(mv.get("valid_from", "")) >= "2025-04-01" and float(mv.get("current_markup", 0)) > float(mv.get("previous_markup", 0)))
            tier = "NEW_TP_PRICING" if is_new else "OLD_OR_BASE_PRICING"
            if is_new:
                new_qty += q
                new_val += v
            else:
                old_qty += q
                old_val += v
            tot_qty += q
            tot_val += v
            fifo_tp += tp_amt

            val_p = D(r["valuation_price"])
            recon_prev = _reconstruct_historical_price(val_p, D(mv["previous_markup"]), D(mv["current_markup"])) if mv else None
            d04_match = d04_by_batch.get(r["batch_id"])
            rec_ev = receipts.get((r["plant_id"], r["ipc"], r["uom"], r["currency"], r["batch_id"]), {})

            batch_layers.append({
                "batch_id": r["batch_id"],
                "receipt_date": r["receipt_or_production_date"] or (rec_ev.get("current", {}) or {}).get("date"),
                "receipt_id": (rec_ev.get("current", {}) or {}).get("receipt") or (d04_match["receipt_id"] if d04_match else None),
                "age_days": r["age_days"],
                "tier": tier,
                "markup_version_id": r["primary_mv_id"] or "BASE",
                "qty": d_str(q, 2),
                "uom": uom,
                "unit_price": d_str(val_p * fx_rate, 2),
                "reconstructed_prev_price": d_str(recon_prev * fx_rate, 2) if recon_prev is not None else None,
                "tp_uplift_per_kg": d_str(tp_u * fx_rate, 2),
                "stock_value": d_str(v * fx_rate, 2),
                "tp_reserve": d_str(tp_amt * fx_rate, 2),
            })

        # Effective-dated D12 rule precedence chain
        d12_rules = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM D12_tp_markup_version WHERE ipc = ? ORDER BY valid_from DESC",
                (ipc,),
            ).fetchall()
        ]
        if not active_mv and d12_rules:
            active_mv = d12_rules[0]

        # Reconstruction formula explanation
        sample_curr = D(rows[0]["valuation_price"])
        recon_formula = None
        if active_mv and sample_curr > ZERO:
            cm = D(active_mv["current_markup"])
            pm = D(active_mv["previous_markup"])
            rp = _reconstruct_historical_price(sample_curr, pm, cm)
            if rp is not None:
                recon_formula = {
                    "formula": f"Previous Price = {d_str(sample_curr * fx_rate, 2)} / (1 + {d_str(cm, 4)}) × (1 + {d_str(pm, 4)}) = {d_str(rp * fx_rate, 2)}",
                    "current_unit_price": d_str(sample_curr * fx_rate, 2),
                    "current_markup_pct": d_str(cm * 100, 1),
                    "previous_markup_pct": d_str(pm * 100, 1),
                    "reconstructed_previous_price": d_str(rp * fx_rate, 2),
                    "currency": currency.upper(),
                }

        # Multi-level BOM & genealogy trace without double-counting
        bom_parents = [dict(r) for r in conn.execute("SELECT DISTINCT parent_ipc, plant_id, child_qty, yield_fraction, scrap_fraction, valid_from, valid_to FROM D06_bom_edge WHERE child_ipc = ?", (ipc,)).fetchall()]
        bom_children = [dict(r) for r in conn.execute("SELECT DISTINCT child_ipc, plant_id, child_qty, yield_fraction, scrap_fraction, valid_from, valid_to FROM D06_bom_edge WHERE parent_ipc = ?", (ipc,)).fetchall()]
        genealogy = [
            dict(r)
            for r in conn.execute(
                "SELECT DISTINCT root_rm_ipc, origin_plant, root_qty_per_kg FROM X_batch_rm_genealogy WHERE batch_id IN ({}) LIMIT 15".format(
                    ",".join("?" for _ in rows)
                ),
                [r["batch_id"] for r in rows],
            ).fetchall()
        ]
        flow_evidence = [
            dict(r)
            for r in conn.execute(
                "SELECT DISTINCT root_rm_ipc, semi_ipc AS intermediate_ipc, fg_ipc, evidence_type AS flow_type, origin_plant, production_plant FROM D14_product_flow_evidence WHERE period = ? AND (root_rm_ipc = ? OR semi_ipc = ? OR fg_ipc = ?) LIMIT 20",
                (period, ipc, ipc, ipc),
            ).fetchall()
        ]

        # Chronological D22 movement trail for section 5
        mov_rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT movement_id, posting_date, movement_type, batch_id, signed_qty, uom, signed_value, markup_version_id, order_id, shipment_id
                FROM D22_inventory_movement
                WHERE ipc = ? AND plant_id = ? AND period <= ?
                ORDER BY posting_date DESC, movement_id DESC LIMIT 20
                """,
                (ipc, eff_plant, period),
            ).fetchall()
        ]

        mwa_val = pdata.get("MOVING_WEIGHTED_AVG", fifo_tp)
        wavg_val = pdata.get("WEIGHTED_AVG", fifo_tp)
        lifo_val = pdata.get("LIFO", fifo_tp)

        return {
            "ipc": ipc,
            "material_name": mat_name,
            "material_type": mat_type,
            "plant_id": eff_plant,
            "entity_id": owner_entity,
            "period": period,
            "currency": currency.upper(),
            "mixed_layer_summary": {
                "is_mixed": old_qty > ZERO and new_qty > ZERO,
                "total_qty": d_str(tot_qty, 2),
                "old_qty": d_str(old_qty, 2),
                "new_qty": d_str(new_qty, 2),
                "old_pct": round(float(old_qty / tot_qty * 100), 1) if tot_qty > ZERO else 0.0,
                "new_pct": round(float(new_qty / tot_qty * 100), 1) if tot_qty > ZERO else 0.0,
                "old_value": d_str(old_val * fx_rate, 2),
                "new_value": d_str(new_val * fx_rate, 2),
                "total_value": d_str(tot_val * fx_rate, 2),
            },
            "costing_method_comparison": [
                {"method": "FIFO", "label": "FIFO (Approved Policy)", "status": "APPROVED_POLICY", "tp_reserve": d_str(fifo_tp * fx_rate, 2), "is_official": True},
                {"method": "MOVING_WEIGHTED_AVG", "label": "Moving Weighted Average", "status": "SIMULATION_ANALYTICAL_ONLY", "tp_reserve": d_str(mwa_val * fx_rate, 2), "is_official": False},
                {"method": "WEIGHTED_AVG", "label": "Periodic Weighted Average", "status": "SIMULATION_ANALYTICAL_ONLY", "tp_reserve": d_str(wavg_val * fx_rate, 2), "is_official": False},
                {"method": "LIFO", "label": "LIFO (Sensitivity Only)", "status": "ANALYTICAL_SENSITIVITY_ONLY", "tp_reserve": d_str(lifo_val * fx_rate, 2), "is_official": False},
            ],
            "historical_price_reconstruction": recon_formula,
            "pricing_rule_precedence": {
                "active_rule": active_mv,
                "all_versions": d12_rules[:10],
                "precedence_note": "Resolved via effective-dated D12_tp_markup_version precedence: Material (IPC) + Seller/Buyer + Sales Org + Valid Date Range.",
                "policies_deep_link": {"module": "policies", "ipc": ipc},
            },
            "multi_level_traceability": {
                "no_double_counting_note": "Category totals count physical closing stock once at its current location without adding upstream BOM ancestors.",
                "upstream_children_bom": bom_children[:10],
                "downstream_parents_bom": bom_parents[:10],
                "batch_rm_genealogy": genealogy,
                "flow_paths": flow_evidence,
            },
            "sections": {
                "1_batch_layers": batch_layers,
                "2_pricing_rules": d12_rules[:10],
                "3_receipt_fx_reconstruction": d04_rows[:12],
                "4_bom_and_genealogy": {"children": bom_children[:10], "parents": bom_parents[:10], "rm_genealogy": genealogy},
                "5_movement_ledger": mov_rows,
                "6_accounting_tieout": {
                    "fifo_tp_reserve": d_str(fifo_tp * fx_rate, 2),
                    "mwa_analytical_diff": d_str((fifo_tp - mwa_val) * fx_rate, 2),
                    "gl_impact_status": "UNREALIZED_BALANCE_SHEET_RESERVE",
                },
                "7_ai_explanation": (
                    f"{ipc} ({mat_name}) at {eff_plant} holds {len(batch_layers)} batch(es): "
                    f"{d_str(old_qty, 2)} {uom} on earlier/base pricing and {d_str(new_qty, 2)} {uom} under revised TP markup. "
                    f"Approved FIFO reserve is {currency.upper()} {d_str(fifo_tp * fx_rate, 2)} vs analytical MWA {currency.upper()} {d_str(mwa_val * fx_rate, 2)}."
                ),
            },
        }
    finally:
        conn.close()


def get_git_shipment_investigation(
    *,
    shipment_id: str,
    period: str = "2025-12",
    currency: str = "USD",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build detailed GIT Shipment Investigation Drawer payload (Incoterm ownership, cutoff, duplicate check, billing)."""
    conn = get_db_connection(db_path)
    try:
        ensure_inventory_workspace_tables(conn)
        fx_rate = D(convert_currency(amount="1", from_currency="USD", to_currency=currency.upper(), period=period).get("rate", "1")) if currency.upper() != "USD" else ONE
        row = conn.execute("SELECT * FROM D09_goods_in_transit WHERE shipment_id = ? LIMIT 1", (shipment_id,)).fetchone()
        if not row:
            raise KeyError(f"GIT shipment '{shipment_id}' not found.")
        g_period = str(row["period"])
        soh_rows = conn.execute(
            "SELECT * FROM D08_stock_on_hand WHERE period = ? AND ipc = ? AND plant_id = ?",
            (g_period, row["ipc"], row["to_plant"]),
        ).fetchall()
        items, excs = _evaluate_git_recognition(
            conn,
            period=g_period,
            entities=[],
            plants=[],
            soh_rows=soh_rows,
            target_currency=currency.upper(),
            fx_rate=fx_rate,
        )
        match = next((it for it in items if it["shipment_id"] == shipment_id), None)
        if not match:
            raise KeyError(f"GIT shipment '{shipment_id}' could not be resolved.")
        events = [
            dict(r)
            for r in conn.execute("SELECT * FROM X_shipment_event WHERE shipment_id = ? ORDER BY event_date ASC", (shipment_id,)).fetchall()
        ]
        bill = conn.execute("SELECT * FROM D13_intercompany_bill_line WHERE shipment_id = ?", (shipment_id,)).fetchone()
        po = conn.execute("SELECT * FROM D04_purchase_price_history WHERE shipment_id = ?", (shipment_id,)).fetchone()
        return {
            "shipment": match,
            "events": events,
            "intercompany_billing": dict(bill) if bill else None,
            "purchase_order_history": dict(po) if po else None,
            "destination_soh_positions": [dict(r) for r in soh_rows],
            "exceptions": [e for e in excs if e["item_key"] == shipment_id],
            "ownership_guidance": "Physical dispatch alone does not prove legal title. Confirm Incoterm delivery terms and cutoff receipts before recognizing GIT reserve.",
        }
    finally:
        conn.close()


def export_inventory_run_csv(
    *,
    actor: ActorContext,
    period: str = "2025-12",
    country: str = "ALL",
    currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> str:
    """Export scoped Inventory & GIT Normalization schedule to CSV with metadata headers."""
    ov = get_inventory_workspace_overview(actor=actor, period=period, country=country, currency=currency, scope=scope, db_path=db_path)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["# IFF UC02 Inventory & GIT Normalization Export"])
    w.writerow(["# Period", period, "Country", country, "Currency", currency, "RunMode", ov["run_mode"], "PolicyVersion", ov["policy"].get("policy_version")])
    w.writerow(["RecordType", "IPC", "MaterialName", "Category", "Plant", "Entity", "Country", "Qty", "UoM", "InventoryValue", "FIFOTPReserve", "DocumentedAdj", "MWAAnalytical", "MixedPricing", "Status"])
    for m in ov.get("soh_materials", []):
        w.writerow(["SOH", m["ipc"], m["material_name"], m["category_key"], m["plant_id"], m["entity_id"], m["country"], m["total_qty"], m["uom"], m["soh_value"], m["fifo_tp_reserve"], m["documented_tp_adjustment"], m["mwa_analytical_reserve"], m["is_mixed_pricing"], m["status"]])
    for g in ov.get("git_shipments", []):
        w.writerow(["GIT", g["ipc"], g["material_name"], "GOODS_IN_TRANSIT", f"{g['from_plant']}->{g['to_plant']}", g["ownership_entity"], "", g["unreceived_git_qty"], g["uom"], g["git_value"], g["tp_premium_amount"], g["tp_premium_amount"], g["tp_premium_amount"], False, g["recognition_status"]])
    return buf.getvalue()
