"""C7 - Country Profitability, Bearing-Entity Attribution, Net-to-Zero Invariance & Group Elimination Engine."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from app.core.decimal_utils import D, ZERO, d_str, q_precision
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection


def compute_bilateral_tp_profit_shift(
    *,
    supplying_entity: str,
    receiving_entity: str,
    supplying_reported_profit: Any,
    receiving_reported_profit: Any,
    tp_shift_amount: Any,
    bearing_rule: str = "OPERATING_EXPOSURE_OFFSET",
) -> Dict[str, Any]:
    """Verify G05 bilateral normalization and net-to-zero group invariance.
    When NL increases TP by +30: NL reported=50, ID reported=20, Group=70.
    Normalizing shifts -30 on NL and +30 on ID -> Normalized NL=20, Normalized ID=50, Group=70, sum(adj)=0.
    """
    sup_rep = D(supplying_reported_profit)
    rec_rep = D(receiving_reported_profit)
    shift = D(tp_shift_amount)

    sup_adj = -shift
    rec_adj = shift
    sup_norm = sup_rep + sup_adj
    rec_norm = rec_rep + rec_adj
    group_rep = sup_rep + rec_rep
    group_norm = sup_norm + rec_norm
    net_adj = sup_adj + rec_adj

    return {
        "bearing_rule": bearing_rule,
        "entities": [
            {
                "entity_id": supplying_entity,
                "reported_profit": d_str(sup_rep, 2),
                "tp_adjustment": d_str(sup_adj, 2),
                "normalized_profit": d_str(sup_norm, 2),
            },
            {
                "entity_id": receiving_entity,
                "reported_profit": d_str(rec_rep, 2),
                "tp_adjustment": d_str(rec_adj, 2),
                "normalized_profit": d_str(rec_norm, 2),
            },
        ],
        "group_reported_profit": d_str(group_rep, 2),
        "group_normalized_profit": d_str(group_norm, 2),
        "net_tp_adjustment": d_str(net_adj, 2),
        "net_to_zero_verified": q_precision(net_adj) == ZERO and q_precision(group_rep - group_norm) == ZERO,
    }


def compute_country_profitability_bridge(
    *,
    period: str,
    run_id: Optional[str] = None,
    allocation_mode: str = "OFFICIAL",  # OFFICIAL | HISTORICAL_FIXED_MARGIN | PROPOSED_FIXED_MARGIN_SCENARIO
    persist: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Compute entity/country Reported Profit -> TP Adjustments -> External Duties -> Normalized Profit & Bearing Attribution."""
    mode_u = str(allocation_mode or "OFFICIAL").upper()
    if mode_u not in ("OFFICIAL", "HISTORICAL_FIXED_MARGIN", "PROPOSED_FIXED_MARGIN_SCENARIO"):
        raise ValueError(f"Unsupported allocation_mode: {allocation_mode}")

    conn = get_db_connection(db_path)
    try:
        org_rows = conn.execute(
            "SELECT DISTINCT entity_id, country, entity_role FROM D16_organization_master"
        ).fetchall()
        entity_meta = {r["entity_id"]: dict(r) for r in org_rows}

        margin_policies = {
            r["entity_id"]: dict(r)
            for r in conn.execute("SELECT * FROM D25_entity_margin_policy").fetchall()
        }

        # Reported financial lines from D23_financial_reporting
        d23_rows = conn.execute(
            "SELECT entity_id, line_code, amount_local, currency FROM D23_financial_reporting WHERE period = ?",
            (period,),
        ).fetchall()
        rep_by_ent: Dict[str, Dict[str, Decimal]] = {}
        raw_lines_by_ent: Dict[str, Dict[str, Decimal]] = {}
        for r in d23_rows:
            ent = r["entity_id"]
            lc = str(r["line_code"] or "").upper()
            amt = D(r["amount_local"])
            raw_lines_by_ent.setdefault(ent, {})[lc] = raw_lines_by_ent.get(ent, {}).get(lc, ZERO) + amt
            d = rep_by_ent.setdefault(ent, {"REVENUE": ZERO, "COGS": ZERO, "OPEX": ZERO, "GP": ZERO, "EBIT": ZERO})
            if "REV" in lc or "SALES" in lc:
                d["REVENUE"] += amt
            elif "COGS" in lc:
                d["COGS"] += amt
            elif "EBIT" in lc or "PBT" in lc or "PROFIT" in lc:
                d["EBIT"] += amt
            elif "GP" in lc or "GROSS" in lc:
                d["GP"] += amt
            else:
                d["OPEX"] += amt

        # External duties / non-eliminable landed costs from D21_landed_cost_line (R25)
        d21_rows = conn.execute(
            "SELECT bearing_entity, SUM(amount) AS duties, SUM(extra_tp_duty) AS extra_tp_duty FROM D21_landed_cost_line WHERE period = ? GROUP BY bearing_entity",
            (period,),
        ).fetchall()
        duties_by_ent = {r["bearing_entity"]: D(r["duties"]) for r in d21_rows}
        extra_duty_by_ent = {r["bearing_entity"]: D(r["extra_tp_duty"]) for r in d21_rows}

        # Compute TP adjustment per entity independently from D13 intercompany billing vs baseline/std
        mat_names = {
            r["ipc"]: r["material_description"]
            for r in conn.execute("SELECT DISTINCT ipc, material_description FROM D15_material_plant_master").fetchall()
        }
        ic_bill_rows = conn.execute(
            """
            SELECT b.billing_id, b.seller_entity, b.buyer_entity, b.ipc, b.qty, b.net_value,
                   b.unit_price, b.markup_version_id,
                   m.previous_markup, m.current_markup, m.valid_from
            FROM D13_intercompany_bill_line b
            JOIN D12_tp_markup_version m ON m.markup_version_id = b.markup_version_id
            WHERE b.period = ?
            """,
            (period,),
        ).fetchall()

        raw_shift_by_ent: Dict[str, Decimal] = {}
        tp_events_map: Dict[tuple, Dict[str, Any]] = {}
        for ic in ic_bill_rows:
            prev_m = D(ic["previous_markup"])
            curr_m = D(ic["current_markup"])
            net_val = D(ic["net_value"])
            if curr_m != prev_m and (Decimal("1") + curr_m) > ZERO:
                base_cost = net_val / (Decimal("1") + curr_m)
                tp_delta = base_cost * (curr_m - prev_m)
                seller = ic["seller_entity"]
                buyer = ic["buyer_entity"]
                raw_shift_by_ent[seller] = raw_shift_by_ent.get(seller, ZERO) - tp_delta
                raw_shift_by_ent[buyer] = raw_shift_by_ent.get(buyer, ZERO) + tp_delta
                ev_key = (ic["ipc"], seller, buyer, ic["markup_version_id"])
                if ev_key not in tp_events_map:
                    tp_events_map[ev_key] = {
                        "ipc": ic["ipc"],
                        "material_name": mat_names.get(ic["ipc"], ic["ipc"]),
                        "seller_entity": seller,
                        "seller_country": entity_meta.get(seller, {}).get("country", ""),
                        "buyer_entity": buyer,
                        "buyer_country": entity_meta.get(buyer, {}).get("country", ""),
                        "markup_version_id": ic["markup_version_id"],
                        "valid_from": ic["valid_from"],
                        "previous_markup_pct": d_str(prev_m * Decimal("100"), 2),
                        "current_markup_pct": d_str(curr_m * Decimal("100"), 2),
                        "qty": ZERO,
                        "net_value": ZERO,
                        "tp_shift_amount": ZERO,
                    }
                tp_events_map[ev_key]["qty"] += D(ic["qty"])
                tp_events_map[ev_key]["net_value"] += net_val
                tp_events_map[ev_key]["tp_shift_amount"] += tp_delta

        tp_events = sorted(
            [
                {
                    **ev,
                    "qty": d_str(ev["qty"], 2),
                    "net_value": d_str(ev["net_value"], 2),
                    "tp_shift_amount": d_str(ev["tp_shift_amount"], 2),
                }
                for ev in tp_events_map.values()
            ],
            key=lambda x: abs(D(x["tp_shift_amount"])),
            reverse=True,
        )

        # Evaluate D25 fixed-margin bearing-entity reallocation (e.g., ID 7.4% net sales -> NL counterparty)
        scenario_shift_by_ent: Dict[str, Decimal] = dict(raw_shift_by_ent)
        bearing_attributions: List[Dict[str, Any]] = []
        for ent, pol in sorted(margin_policies.items()):
            fm = D(pol.get("fixed_margin") or 0)
            if fm <= ZERO:
                continue
            counterparty = pol.get("counterparty_entity") or ent
            ent_sales = rep_by_ent.get(ent, {}).get("REVENUE", ZERO)
            rep_d = rep_by_ent.get(ent, {"REVENUE": ZERO, "COGS": ZERO, "GP": ZERO, "EBIT": ZERO})
            rep_ebit = rep_d["EBIT"] if rep_d["EBIT"] != ZERO else (rep_d["GP"] if rep_d["GP"] != ZERO else rep_d["REVENUE"] - rep_d["COGS"])
            base_tp_adj = raw_shift_by_ent.get(ent, ZERO)
            target_fixed_ebit = ent_sales * fm
            if mode_u == "HISTORICAL_FIXED_MARGIN":
                # Contractual fixed margin guarantee: counterparty compensates entity to earn fixed_margin * net_sales
                desired_adj = target_fixed_ebit - rep_ebit
                delta_reallocation = desired_adj - base_tp_adj
                retained_impact = target_fixed_ebit
                passed_through = desired_adj
            elif mode_u == "PROPOSED_FIXED_MARGIN_SCENARIO":
                # Pure TP pass-through scenario: originating entity keeps zero TP adjustment; bearing counterparty absorbs base_tp_adj
                delta_reallocation = -base_tp_adj
                retained_impact = ZERO
                passed_through = base_tp_adj
            else:
                delta_reallocation = ZERO
                retained_impact = base_tp_adj
                passed_through = ZERO

            if mode_u != "OFFICIAL" and counterparty != ent and delta_reallocation != ZERO:
                scenario_shift_by_ent[ent] = scenario_shift_by_ent.get(ent, ZERO) + delta_reallocation
                scenario_shift_by_ent[counterparty] = scenario_shift_by_ent.get(counterparty, ZERO) - delta_reallocation

            bearing_attributions.append(
                {
                    "margin_policy_id": pol.get("margin_policy_id"),
                    "originating_entity": ent,
                    "bearing_entity": counterparty,
                    "fixed_margin_pct": d_str(fm * Decimal("100"), 2),
                    "margin_base": pol.get("margin_base", "NET_SALES"),
                    "net_sales": d_str(ent_sales, 2),
                    "target_fixed_profit": d_str(target_fixed_ebit, 2),
                    "standard_tp_adjustment": d_str(base_tp_adj, 2),
                    "retained_impact": d_str(retained_impact, 2),
                    "passed_through_impact": d_str(passed_through, 2),
                    "allocation_method": pol.get("allocation_method", "SCENARIO_ONLY"),
                    "approval_status": pol.get("approval_status", "DRAFT"),
                    "applied_to_bridge": mode_u != "OFFICIAL",
                }
            )

        effective_shift_by_ent = raw_shift_by_ent if mode_u == "OFFICIAL" else scenario_shift_by_ent

        # Consolidation oracle from X_group_consolidation (for reconciliation verification, G09)
        cons_row = conn.execute(
            "SELECT * FROM X_group_consolidation WHERE period = ? LIMIT 1", (period,)
        ).fetchone()
        cons_dict = dict(cons_row) if cons_row else {}

        active_run = run_id or f"RUN-CTRY-{period}"
        if persist:
            conn.execute("DELETE FROM finance_country_bridge WHERE run_id = ?", (active_run,))

        country_rows: List[Dict[str, Any]] = []
        total_reported = ZERO
        total_tp_adj = ZERO
        total_duties = ZERO
        total_normalized = ZERO

        for ent in sorted(entity_meta.keys()):
            em = entity_meta[ent]
            rep_d = rep_by_ent.get(ent, {"REVENUE": ZERO, "COGS": ZERO, "GP": ZERO, "EBIT": ZERO})
            reported_ebit = rep_d["EBIT"] if rep_d["EBIT"] != ZERO else (
                rep_d["GP"] if rep_d["GP"] != ZERO else rep_d["REVENUE"] - rep_d["COGS"]
            )
            tp_adj = effective_shift_by_ent.get(ent, ZERO)
            duties = duties_by_ent.get(ent, ZERO)
            extra_duty = extra_duty_by_ent.get(ent, ZERO)
            normalized_ebit = reported_ebit + tp_adj

            total_reported += reported_ebit
            total_tp_adj += tp_adj
            total_duties += duties
            total_normalized += normalized_ebit

            pol = margin_policies.get(ent, {})
            has_fm = D(pol.get("fixed_margin") or 0) > ZERO
            margin_label = (
                f"FIXED_{d_str(D(pol['fixed_margin']) * Decimal('100'), 1)}%__{pol.get('allocation_method', 'SCENARIO_ONLY')}"
                if has_fm
                else "VARIABLE"
            )
            rl = raw_lines_by_ent.get(ent, {})
            rev = rep_d["REVENUE"]
            rep_margin = (reported_ebit / rev * Decimal("100")) if rev > ZERO else ZERO
            norm_margin = (normalized_ebit / rev * Decimal("100")) if rev > ZERO else ZERO
            row_out = {
                "entity_id": ent,
                "country": em.get("country", "UNKNOWN"),
                "entity_role": em.get("entity_role", ""),
                "margin_policy": margin_label,
                "margin_policy_status": pol.get("approval_status", "NONE"),
                "bearing_counterparty": pol.get("counterparty_entity") if has_fm else None,
                "net_sales": d_str(rep_d["REVENUE"], 2),
                "internal_net_sales": d_str(rl.get("INTERNAL_NET_SALES", ZERO), 2),
                "external_net_sales": d_str(rl.get("EXTERNAL_NET_SALES", ZERO), 2),
                "actual_cogs": d_str(rl.get("ACTUAL_COGS", ZERO), 2),
                "standard_cogs": d_str(rl.get("STANDARD_COGS", ZERO), 2),
                "manufacturing_variance": d_str(rl.get("MANUFACTURING_VARIANCE", ZERO), 2),
                "stock_value": d_str(rl.get("STOCK_VALUE", ZERO), 2),
                "git_value": d_str(rl.get("GIT_VALUE", ZERO), 2),
                "freight": d_str(rl.get("FREIGHT", ZERO), 2),
                "duty": d_str(rl.get("DUTY", ZERO), 2),
                "reported_profit": d_str(reported_ebit, 2),
                "reported_margin_pct": d_str(rep_margin, 2),
                "tp_adjustment": d_str(tp_adj, 2),
                "external_duties_non_eliminable": d_str(duties, 2),
                "extra_tp_duty": d_str(extra_duty, 2),
                "normalized_profit": d_str(normalized_ebit, 2),
                "normalized_margin_pct": d_str(norm_margin, 2),
                "currency": "USD",
            }
            country_rows.append(row_out)

            if persist:
                conn.execute(
                    """
                    INSERT INTO finance_country_bridge (
                        id, run_id, period, entity_id, country, reported_ebit,
                        tp_adjustment, external_duties, normalized_ebit, currency
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'USD')
                    """,
                    (
                        f"CTRY-{uuid.uuid4().hex[:10].upper()}",
                        active_run,
                        period,
                        ent,
                        row_out["country"],
                        row_out["reported_profit"],
                        row_out["tp_adjustment"],
                        row_out["external_duties_non_eliminable"],
                        row_out["normalized_profit"],
                    ),
                )

        if persist:
            conn.commit()

        net_zero = q_precision(total_tp_adj) == ZERO
        cons_gp = D(cons_dict.get("consolidated_gp", "0"))
        bridge_gp = D(cons_dict.get("bridge_gp", "0"))
        cons_diff = D(cons_dict.get("reconciliation_difference", "0"))

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS country_profitability_validations (
                validation_id TEXT PRIMARY KEY,
                period TEXT NOT NULL,
                country TEXT NOT NULL,
                status TEXT NOT NULL,
                validated_by TEXT NOT NULL,
                comment TEXT,
                validated_at TEXT NOT NULL
            )
            """
        )
        val_rows = conn.execute(
            "SELECT country, status, validated_by, comment, validated_at FROM country_profitability_validations WHERE period = ? ORDER BY validated_at DESC",
            (period,),
        ).fetchall()
        validations = {r["country"]: dict(r) for r in val_rows}

        return {
            "run_id": active_run,
            "period": period,
            "allocation_mode": mode_u,
            "mode_governance_note": (
                "Official statutory bridge (D25 fixed-margin DRAFT/SCENARIO_ONLY rules held separate)."
                if mode_u == "OFFICIAL"
                else f"Analytical {mode_u} scenario applying governed D25 fixed-margin bearing reallocation."
            ),
            "currency": "USD",
            "country_rows": country_rows,
            "bearing_attributions": bearing_attributions,
            "tp_events": tp_events,
            "validations": validations,
            "group_totals": {
                "total_reported_profit": d_str(total_reported, 2),
                "net_tp_adjustment": d_str(total_tp_adj, 2),
                "total_external_duties_non_eliminable": d_str(total_duties, 2),
                "total_normalized_profit": d_str(total_normalized, 2),
                "net_to_zero_verified": net_zero,
            },
            "group_consolidation": {
                "external_revenue": d_str(cons_dict.get("external_revenue", "0"), 2),
                "external_cogs": d_str(cons_dict.get("external_cost_of_goods", "0"), 2),
                "internal_revenue_elimination": d_str(cons_dict.get("internal_revenue_elimination", "0"), 2),
                "internal_cogs_elimination": d_str(cons_dict.get("internal_cogs_elimination", "0"), 2),
                "opening_unrealized_profit": d_str(cons_dict.get("opening_unrealized_profit", "0"), 2),
                "closing_unrealized_profit": d_str(cons_dict.get("closing_unrealized_profit", "0"), 2),
                "external_freight_and_duty": d_str(cons_dict.get("external_freight_and_duty", "0"), 2),
                "consolidated_gp": d_str(cons_gp, 2),
                "bridge_gp": d_str(bridge_gp, 2),
                "reconciliation_difference": d_str(cons_diff, 4),
            },
        }
    finally:
        conn.close()


def detect_country_adjustment_anomalies(
    *,
    anchor_period: str = "2025-12",
    z_threshold: float = 2.0,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC6/4 ML/Statistical Anomaly Detection comparing country TP adjustments against own history & cross-country peers."""
    import numpy as np

    conn = get_db_connection(db_path)
    try:
        periods = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT period FROM D13_intercompany_bill_line WHERE period <= ? ORDER BY period ASC",
                (anchor_period,),
            ).fetchall()
        ]
    finally:
        conn.close()

    if len(periods) < 4:
        return {"anchor_period": anchor_period, "evaluated_periods": len(periods), "anomalies": [], "peer_summary": []}

    hist_by_ent: Dict[str, List[Dict[str, Any]]] = {}
    for p in periods:
        res = compute_country_profitability_bridge(period=p, persist=False, db_path=db_path)
        for cr in res.get("country_rows", []):
            adj = float(D(cr["tp_adjustment"]))
            sales = max(float(D(cr["net_sales"])), 1.0)
            ratio = adj / sales
            hist_by_ent.setdefault(cr["entity_id"], []).append({
                "period": p,
                "entity_id": cr["entity_id"],
                "country": cr["country"],
                "tp_adjustment": adj,
                "net_sales": sales,
                "tp_to_sales_ratio": ratio,
            })

    # Compute peer distribution at anchor_period
    anchor_ratios = [
        rows[-1]["tp_to_sales_ratio"]
        for rows in hist_by_ent.values()
        if rows and rows[-1]["period"] == anchor_period
    ]
    peer_med = float(np.median(anchor_ratios)) if anchor_ratios else 0.0
    peer_mad = float(np.median(np.abs(np.asarray(anchor_ratios) - peer_med))) if anchor_ratios else 0.0
    peer_scale = 1.4826 * peer_mad if peer_mad > 1e-6 else (float(np.std(anchor_ratios)) if anchor_ratios else 1.0)
    if peer_scale <= 1e-6:
        peer_scale = 1.0

    anomalies: List[Dict[str, Any]] = []
    entity_diagnostics: List[Dict[str, Any]] = []
    for ent, series in sorted(hist_by_ent.items()):
        vals = np.asarray([s["tp_adjustment"] for s in series], dtype=float)
        med = float(np.median(vals))
        mad = float(np.median(np.abs(vals - med)))
        std = float(np.std(vals))
        scale = 1.4826 * mad if mad > 1e-6 else (std if std > 1e-6 else 1.0)
        curr = series[-1]
        z_hist = (curr["tp_adjustment"] - med) / scale
        z_peer = (curr["tp_to_sales_ratio"] - peer_med) / peer_scale
        composite = float(np.hypot(z_hist, z_peer))
        is_anom = abs(z_hist) >= z_threshold or abs(z_peer) >= z_threshold
        diag = {
            "entity_id": ent,
            "country": curr["country"],
            "period": curr["period"],
            "current_tp_adjustment": round(curr["tp_adjustment"], 2),
            "historical_median_tp_adj": round(med, 2),
            "tp_to_sales_pct": round(curr["tp_to_sales_ratio"] * 100.0, 2),
            "z_score_vs_history": round(float(z_hist), 2),
            "z_score_vs_peers": round(float(z_peer), 2),
            "composite_score": round(composite, 2),
            "is_anomaly": bool(is_anom),
            "severity": "HIGH" if composite >= 3.5 else ("MEDIUM" if is_anom else "LOW"),
        }
        entity_diagnostics.append(diag)
        if is_anom:
            anomalies.append(diag)

    anomalies.sort(key=lambda x: x["composite_score"], reverse=True)
    return {
        "uc_step": "UC6/4",
        "anchor_period": anchor_period,
        "model": "Historical Robust-MAD + Cross-Country Peer Ratio Outlier Detector",
        "periods_evaluated": len(periods),
        "z_threshold": z_threshold,
        "anomaly_count": len(anomalies),
        "anomalies": anomalies,
        "entity_diagnostics": entity_diagnostics,
    }


def validate_country_profitability(
    *,
    period: str,
    country: str,
    actor_id: str,
    comment: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Validate and persist readiness status for Country Profitability into the reporting package."""
    from datetime import datetime, timezone

    bridge = compute_country_profitability_bridge(period=period, allocation_mode="OFFICIAL", persist=False, db_path=db_path)
    if not bridge["group_totals"]["net_to_zero_verified"]:
        raise ValueError("Cannot validate: group net-to-zero TP elimination check did not pass.")
    if abs(D(bridge["group_consolidation"]["reconciliation_difference"])) > Decimal("1.00"):
        raise ValueError("Cannot validate: group consolidation reconciliation difference exceeds tolerance.")

    now = datetime.now(timezone.utc).isoformat()
    val_id = f"CVAL-{period}-{(country or 'ALL').upper()}"
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS country_profitability_validations (
                validation_id TEXT PRIMARY KEY,
                period TEXT NOT NULL,
                country TEXT NOT NULL,
                status TEXT NOT NULL,
                validated_by TEXT NOT NULL,
                comment TEXT,
                validated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            INSERT OR REPLACE INTO country_profitability_validations (
                validation_id, period, country, status, validated_by, comment, validated_at
            ) VALUES (?, ?, ?, 'VALIDATED', ?, ?, ?)
            """,
            (val_id, period, (country or "ALL").upper(), actor_id, comment or "Validated by Finance Analyst", now),
        )
        conn.commit()
    finally:
        conn.close()
    return {
        "validation_id": val_id,
        "period": period,
        "country": (country or "ALL").upper(),
        "status": "VALIDATED",
        "validated_by": actor_id,
        "validated_at": now,
    }


def get_product_profitability_journey(
    *,
    period: str = "2025-12",
    fg_ipc: Optional[str] = None,
    allowed_countries: Optional[set[str]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Trace country-wise reported vs normalized profitability contribution for a finished product."""
    conn = get_db_connection(db_path)
    try:
        mat_rows = conn.execute(
            "SELECT DISTINCT ipc, material_description, material_type FROM D15_material_plant_master"
        ).fetchall()
        mat_desc = {r["ipc"]: r["material_description"] for r in mat_rows}

        org_rows = conn.execute("SELECT DISTINCT entity_id, country, plant_id, entity_role FROM D16_organization_master").fetchall()
        plant_to_ctry = {r["plant_id"]: r["country"] for r in org_rows}
        plant_to_ent = {r["plant_id"]: r["entity_id"] for r in org_rows}
        ent_to_ctry = {r["entity_id"]: r["country"] for r in org_rows}

        # All external FG sales in period
        d20_all = conn.execute(
            """
            SELECT fg_ipc, entity_id, plant_id, SUM(qty) AS qty, SUM(net_revenue) AS rev,
                   SUM(standard_cogs) AS std_cogs, GROUP_CONCAT(DISTINCT billing_id) AS billings,
                   GROUP_CONCAT(DISTINCT order_id) AS orders
            FROM D20_sales_billing_line
            WHERE period = ? AND LOWER(COALESCE(is_intercompany, 'false')) IN ('false', '0', '')
            GROUP BY fg_ipc, entity_id, plant_id
            ORDER BY rev DESC
            """,
            (period,),
        ).fetchall()

        products_map: Dict[str, Dict[str, Any]] = {}
        for r in d20_all:
            ctry = ent_to_ctry.get(r["entity_id"], "")
            if allowed_countries is not None and ctry not in allowed_countries:
                continue
            fg = r["fg_ipc"]
            p = products_map.setdefault(
                fg,
                {
                    "fg_ipc": fg,
                    "product_name": mat_desc.get(fg, fg),
                    "external_revenue": ZERO,
                    "standard_cogs": ZERO,
                    "qty": ZERO,
                    "selling_countries": set(),
                    "selling_entities": set(),
                },
            )
            p["external_revenue"] += D(r["rev"])
            p["standard_cogs"] += D(r["std_cogs"])
            p["qty"] += D(r["qty"])
            if ctry:
                p["selling_countries"].add(ctry)
            p["selling_entities"].add(r["entity_id"])

        products_list = [
            {
                "fg_ipc": p["fg_ipc"],
                "product_name": p["product_name"],
                "external_revenue": d_str(p["external_revenue"], 2),
                "standard_cogs": d_str(p["standard_cogs"], 2),
                "qty": d_str(p["qty"], 2),
                "selling_countries": sorted(p["selling_countries"]),
                "selling_entities": sorted(p["selling_entities"]),
            }
            for p in sorted(products_map.values(), key=lambda x: x["external_revenue"], reverse=True)
        ]

        selected_fg = fg_ipc if (fg_ipc and fg_ipc in products_map) else (products_list[0]["fg_ipc"] if products_list else None)
        if not selected_fg:
            return {
                "period": period,
                "products": [],
                "selected_product": None,
                "journey_stages": [],
                "country_profitability": [],
                "group_product_summary": {
                    "external_revenue": "0.00",
                    "group_reported_profit": "0.00",
                    "group_normalized_profit": "0.00",
                    "group_net_tp_adjustment": "0.00",
                },
            }

        # Flow evidence for selected FG
        flow_rows = conn.execute(
            "SELECT * FROM D14_product_flow_evidence WHERE period = ? AND fg_ipc = ?",
            (period, selected_fg),
        ).fetchall()

        # Index D13 intercompany billing + D12 markup shift per (ipc, seller_plant) and per (ipc, buyer_plant)
        ic_rows = conn.execute(
            """
            SELECT b.seller_entity, b.buyer_entity, b.seller_plant, b.buyer_plant, b.ipc,
                   b.qty, b.net_value, b.unit_price, b.duty_amount, b.billing_id, b.markup_version_id,
                   m.previous_markup, m.current_markup
            FROM D13_intercompany_bill_line b
            JOIN D12_tp_markup_version m ON m.markup_version_id = b.markup_version_id
            WHERE b.period = ?
            """,
            (period,),
        ).fetchall()

        ic_rate_by_ipc_seller: Dict[tuple, Dict[str, Any]] = {}
        for ic in ic_rows:
            qty_ic = D(ic["qty"])
            net_v = D(ic["net_value"])
            prev_m = D(ic["previous_markup"])
            curr_m = D(ic["current_markup"])
            unit_p = (net_v / qty_ic) if qty_ic > ZERO else D(ic["unit_price"])
            tp_delta_total = (net_v / (Decimal("1") + curr_m)) * (curr_m - prev_m) if (Decimal("1") + curr_m) > ZERO else ZERO
            tp_delta_per_unit = (tp_delta_total / qty_ic) if qty_ic > ZERO else ZERO
            margin_per_unit = unit_p * (curr_m / (Decimal("1") + curr_m)) if (Decimal("1") + curr_m) > ZERO else ZERO
            k = (ic["ipc"], ic["seller_plant"])
            if k not in ic_rate_by_ipc_seller:
                ic_rate_by_ipc_seller[k] = {
                    "seller_entity": ic["seller_entity"],
                    "buyer_entity": ic["buyer_entity"],
                    "unit_price": unit_p,
                    "margin_per_unit": margin_per_unit,
                    "tp_delta_per_unit": tp_delta_per_unit,
                    "duty_per_unit": D(ic["duty_amount"]) / qty_ic if qty_ic > ZERO else ZERO,
                    "markup_version_id": ic["markup_version_id"],
                }

        # Aggregate country nodes involved in this product's journey
        ctry_data: Dict[str, Dict[str, Any]] = {}

        def _ensure_ctry(ctry: str, ent: str, plant: str, role: str) -> Dict[str, Any]:
            if ctry not in ctry_data:
                ctry_data[ctry] = {
                    "country": ctry,
                    "entity_id": ent,
                    "plant_id": plant,
                    "role": role,
                    "external_revenue": ZERO,
                    "intercompany_revenue": ZERO,
                    "manufacturing_cost": ZERO,
                    "logistics_duties": ZERO,
                    "reported_profit": ZERO,
                    "tp_adjustment": ZERO,
                    "materials": set(),
                    "supporting_orders": set(),
                    "supporting_billings": set(),
                }
            return ctry_data[ctry]

        seen_orders = set()
        semi_ipcs = set()
        prod_plants = set()
        for fr in flow_rows:
            orig_p = fr["origin_plant"]
            orig_c = plant_to_ctry.get(orig_p, "")
            orig_e = plant_to_ent.get(orig_p, "")
            rm = fr["root_rm_ipc"]
            in_q = D(fr["input_qty_kg"])
            if fr["semi_ipc"]:
                semi_ipcs.add(fr["semi_ipc"])
            if fr["production_plant"]:
                prod_plants.add(fr["production_plant"])
            if fr["order_id"]:
                seen_orders.add(fr["order_id"])

            if orig_c:
                node_o = _ensure_ctry(orig_c, orig_e, orig_p, "Raw material sourcing")
                node_o["materials"].add(f"{rm} ({mat_desc.get(rm, rm)})")
                rate_info = ic_rate_by_ipc_seller.get((rm, orig_p))
                if rate_info:
                    ic_rev = rate_info["unit_price"] * in_q
                    ic_prof = rate_info["margin_per_unit"] * in_q
                    tp_shift = rate_info["tp_delta_per_unit"] * in_q
                    node_o["intercompany_revenue"] += ic_rev
                    node_o["manufacturing_cost"] += (ic_rev - ic_prof)
                    node_o["reported_profit"] += ic_prof
                    node_o["tp_adjustment"] -= tp_shift
                    # Receiving intermediate/production node bears +tp_shift
                    rec_e = rate_info["buyer_entity"]
                    rec_c = ent_to_ctry.get(rec_e, "")
                    if rec_c:
                        rec_p = f"DEMO-P-{rec_c}1"
                        node_r = _ensure_ctry(rec_c, rec_e, rec_p, "Intermediate production" if rec_c == "ID" else "Final production")
                        if fr["semi_ipc"]:
                            node_r["materials"].add(f"{fr['semi_ipc']} ({mat_desc.get(fr['semi_ipc'], fr['semi_ipc'])})")
                        node_r["manufacturing_cost"] += ic_rev
                        node_r["reported_profit"] -= tp_shift
                        node_r["tp_adjustment"] += tp_shift

        # Intermediate ID -> TH/PH semi-finished shipment if any
        for semi in semi_ipcs:
            id_rate = ic_rate_by_ipc_seller.get((semi, "DEMO-P-ID1")) or ic_rate_by_ipc_seller.get((semi, "DEMO-P-ID2"))
            if id_rate:
                id_node = _ensure_ctry("ID", id_rate["seller_entity"], "DEMO-P-ID1", "Flavor production")
                id_node["materials"].add(f"{semi} ({mat_desc.get(semi, semi)})")
                # Estimate intermediate shipped qty proportionally to FG output
                fg_qty = products_map[selected_fg]["qty"]
                semi_rev = id_rate["unit_price"] * fg_qty * Decimal("0.25")
                semi_prof = id_rate["margin_per_unit"] * fg_qty * Decimal("0.25")
                semi_tp = id_rate["tp_delta_per_unit"] * fg_qty * Decimal("0.25")
                id_node["intercompany_revenue"] += semi_rev
                id_node["reported_profit"] += semi_prof
                id_node["tp_adjustment"] -= semi_tp
                for pp in prod_plants:
                    dc = plant_to_ctry.get(pp, "")
                    de = plant_to_ent.get(pp, "")
                    if dc and dc != "ID":
                        dn = _ensure_ctry(dc, de, pp, "External sale")
                        dn["tp_adjustment"] += semi_tp

        # Downstream external sales lines (D20)
        for r in d20_all:
            if r["fg_ipc"] != selected_fg:
                continue
            ctry = ent_to_ctry.get(r["entity_id"], "")
            if not ctry:
                continue
            dn = _ensure_ctry(ctry, r["entity_id"], r["plant_id"], "External sale")
            ext_rev = D(r["rev"])
            std_c = D(r["std_cogs"])
            dn["external_revenue"] += ext_rev
            dn["manufacturing_cost"] += std_c
            dn["reported_profit"] += (ext_rev - std_c)
            dn["materials"].add(f"{selected_fg} ({mat_desc.get(selected_fg, selected_fg)})")
            for b in str(r["billings"] or "").split(","):
                if b:
                    dn["supporting_billings"].add(b)
            for o in str(r["orders"] or "").split(","):
                if o:
                    dn["supporting_orders"].add(o)

        # Order manufacturing variance & landed duties if available
        if seen_orders:
            ph = ",".join("?" for _ in seen_orders)
            mv_rows = conn.execute(
                f"SELECT plant_id, SUM(amount_local) AS var_amt FROM D01_manufacturing_variance WHERE period = ? AND order_id IN ({ph}) GROUP BY plant_id",
                (period, *sorted(seen_orders)),
            ).fetchall()
            for mr in mv_rows:
                mc = plant_to_ctry.get(mr["plant_id"], "")
                if mc and mc in ctry_data:
                    ctry_data[mc]["reported_profit"] -= D(mr["var_amt"])

        # Order stages logically: Sourcing (NL, US) -> Intermediate (ID) -> External sale (TH, PH)
        role_order = {"Raw material sourcing": 1, "Intermediate production": 2, "Flavor production": 2, "Final production": 3, "External sale": 4}
        ordered_ctrys = sorted(ctry_data.values(), key=lambda x: (role_order.get(x["role"], 9), x["country"]))

        country_prof_rows = []
        tot_ext_rev = ZERO
        tot_rep = ZERO
        tot_tp = ZERO
        tot_norm = ZERO
        for cd in ordered_ctrys:
            if allowed_countries is not None and cd["country"] not in allowed_countries:
                continue
            norm_p = cd["reported_profit"] + cd["tp_adjustment"]
            tot_ext_rev += cd["external_revenue"]
            tot_rep += cd["reported_profit"]
            tot_tp += cd["tp_adjustment"]
            tot_norm += norm_p
            country_prof_rows.append({
                "country": cd["country"],
                "entity_id": cd["entity_id"],
                "plant_id": cd["plant_id"],
                "role": cd["role"],
                "external_revenue": d_str(cd["external_revenue"], 2),
                "intercompany_revenue": d_str(cd["intercompany_revenue"], 2),
                "manufacturing_cost": d_str(cd["manufacturing_cost"], 2),
                "logistics_duties": d_str(cd["logistics_duties"], 2),
                "reported_profit": d_str(cd["reported_profit"], 2),
                "tp_adjustment": d_str(cd["tp_adjustment"], 2),
                "normalized_profit": d_str(norm_p, 2),
                "materials": sorted(cd["materials"]),
                "supporting_orders": sorted(cd["supporting_orders"] or seen_orders)[:10],
                "supporting_billings": sorted(cd["supporting_billings"])[:10],
                "estimation_note": "Estimated product contribution (common operating expenses not allocated at SKU level).",
            })

        return {
            "period": period,
            "products": products_list,
            "selected_product": products_map[selected_fg] | {
                "external_revenue": d_str(products_map[selected_fg]["external_revenue"], 2),
                "standard_cogs": d_str(products_map[selected_fg]["standard_cogs"], 2),
                "qty": d_str(products_map[selected_fg]["qty"], 2),
                "selling_countries": sorted(products_map[selected_fg]["selling_countries"]),
                "selling_entities": sorted(products_map[selected_fg]["selling_entities"]),
            },
            "journey_stages": [{"country": r["country"], "role": r["role"], "entity_id": r["entity_id"]} for r in country_prof_rows],
            "country_profitability": country_prof_rows,
            "group_product_summary": {
                "external_revenue": d_str(tot_ext_rev, 2),
                "group_reported_profit": d_str(tot_rep, 2),
                "group_normalized_profit": d_str(tot_norm, 2),
                "group_net_tp_adjustment": d_str(tot_tp, 2),
                "net_to_zero_verified": q_precision(tot_tp) == ZERO,
            },
        }
    finally:
        conn.close()
