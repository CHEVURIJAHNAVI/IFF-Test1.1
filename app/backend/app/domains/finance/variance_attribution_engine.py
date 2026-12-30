"""Deterministic Manufacturing Variance & Intercompany Transfer-Price Attribution Engine.

Implements governed multi-factor variance decomposition:
  Total Variance = TP Markup Variance
                 + Underlying Material Cost Variance
                 + Material Consumption Variance
                 + Work-Centre Variance
                 + FX Translation Variance
                 + Other / Pre-existing Std Gap Variance
                 + Unexplained Variance
  Grouped: Total Variance = TP-Related + Non-TP + Unexplained (100% reconciled).

Strictly separates deterministic financial math from AI explanations and never
fabricates missing source evidence: gaps stay explicitly in unexplained_variance.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.finance.scope import FinanceScope


VALID_MODES = ("cost_first", "markup_first", "symmetric")
VALID_BASES = ("actual_qty", "planned_qty", "symmetric")


def get_governed_variance_policy(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Load official variance attribution settings from governed config_policies table."""
    policy = {
        "official_decomposition_mode": "cost_first",
        "official_variance_basis": "actual_qty",
        "gl_tie_tolerance_usd": Decimal("1.00"),
        "policy_version": "TP-POL-2025.01",
    }
    try:
        conn = get_db_connection(db_path)
        try:
            for r in conn.execute("SELECT policy_key, policy_value, policy_version FROM config_policies").fetchall():
                k, v = r["policy_key"], str(r["policy_value"]).strip()
                if k == "default_decomposition_mode" and v in VALID_MODES:
                    policy["official_decomposition_mode"] = v
                    policy["policy_version"] = r["policy_version"]
                elif k == "default_variance_basis" and v in VALID_BASES:
                    policy["official_variance_basis"] = v
                elif k == "gl_tie_tolerance_usd":
                    policy["gl_tie_tolerance_usd"] = D(v)
        finally:
            conn.close()
    except Exception:
        pass
    return policy


def compute_allowed_standard_qty(
    *,
    planned_qty: Any,
    planned_output_qty: Any = None,
    actual_output_qty: Any = None,
) -> Decimal:
    """Compute standard allowed input quantity scaled to actual order output quantity when yield differs."""
    pq = D(planned_qty)
    if planned_output_qty is None or actual_output_qty is None:
        return pq
    poq = D(planned_output_qty)
    aoq = D(actual_output_qty)
    if poq <= ZERO or poq == aoq:
        return pq
    return pq * (aoq / poq)


def decompose_variance_line(
    *,
    planned_qty: Any,
    actual_qty: Any,
    std_unit_cost: Any,
    actual_unit_cost: Any,
    planned_output_qty: Any = None,
    actual_output_qty: Any = None,
    c0: Any = None,
    c1: Any = None,
    m0: Any = None,
    m1: Any = None,
    p0: Any = None,
    p1: Any = None,
    batch_tp_uplift_per_kg: Any = None,
    fx0: Any = None,
    fx1: Any = None,
    local_unit_price_1: Any = None,
    work_centre_variance: Any = ZERO,
    other_variance: Any = ZERO,
    variance_basis: str = "actual_qty",
    decomposition_mode: str = "cost_first",
    has_pricing_evidence: bool = True,
) -> Dict[str, Any]:
    """Deterministically split and attribute a single process order / input line.

    Supports:
    - Cost-first (official), markup-first, and symmetric interaction conventions
    - Standard vs prior purchase price separation (p0 != std_unit_cost)
    - Actual-output-adjusted standard allowed quantity
    - FX translation effect isolation when local price & fx rates are provided
    - Multi-hop carried TP slices via batch_tp_uplift_per_kg
    - Explicit unexplained residual when price variance lacks pricing evidence
    """
    basis = variance_basis if variance_basis in VALID_BASES else "actual_qty"
    mode = decomposition_mode if decomposition_mode in VALID_MODES else "cost_first"

    q_std = compute_allowed_standard_qty(
        planned_qty=planned_qty,
        planned_output_qty=planned_output_qty,
        actual_output_qty=actual_output_qty,
    )
    q_act = D(actual_qty)
    s_cost = D(std_unit_cost)
    a_cost = D(actual_unit_cost)

    if basis == "actual_qty":
        price_qty = q_act
        usage_unit_cost = s_cost
    elif basis == "planned_qty":
        price_qty = q_std
        usage_unit_cost = a_cost
    else:
        price_qty = (q_std + q_act) / Decimal("2")
        usage_unit_cost = (s_cost + a_cost) / Decimal("2")

    price_variance = (a_cost - s_cost) * price_qty
    consumption_variance = (q_act - q_std) * usage_unit_cost
    wc_var = D(work_centre_variance)
    oth_var = D(other_variance)

    tp_markup_var = ZERO
    underlying_cost_var = ZERO
    fx_var = ZERO
    std_gap_var = ZERO
    unexplained_var = ZERO
    evidence_status = "COMPLETE"
    confidence_notes: List[str] = []

    if fx0 is not None and fx1 is not None and local_unit_price_1 is not None:
        r0, r1 = D(fx0), D(fx1)
        lp1 = D(local_unit_price_1)
        if r0 != r1:
            fx_var = lp1 * (r1 - r0) * price_qty

    remaining_pv = price_variance - fx_var

    if price_variance == ZERO:
        evidence_status = "NO_PRICE_VARIANCE"
    elif c0 is not None and c1 is not None and m0 is not None and m1 is not None:
        dc0, dc1 = D(c0), D(c1)
        dm0, dm1 = D(m0), D(m1)
        dp0 = D(p0) if p0 is not None else dc0 * (Decimal("1") + dm0)
        dp1 = D(p1) if p1 is not None else dc1 * (Decimal("1") + dm1)

        if mode == "cost_first":
            raw_tp_unit = (dm1 - dm0) * dc1
            raw_cost_unit = (dc1 - dc0) * (Decimal("1") + dm0)
        elif mode == "markup_first":
            raw_tp_unit = (dm1 - dm0) * dc0
            raw_cost_unit = (dc1 - dc0) * (Decimal("1") + dm1)
        else:
            raw_tp_unit = (dm1 - dm0) * ((dc0 + dc1) / Decimal("2"))
            raw_cost_unit = (dc1 - dc0) * (Decimal("1") + (dm0 + dm1) / Decimal("2"))

        raw_tp_total = raw_tp_unit * price_qty
        raw_cost_total = raw_cost_unit * price_qty

        # Handle case where standard_unit_cost != p0 or fx already separated
        if fx_var != ZERO:
            residual_after_decomp = remaining_pv - (raw_tp_total + raw_cost_total)
            tp_markup_var = raw_tp_total
            underlying_cost_var = raw_cost_total
            if residual_after_decomp != ZERO:
                std_gap_var = residual_after_decomp
                confidence_notes.append("Pre-existing std-to-baseline delta isolated from FX/TP.")
        elif dp0 != s_cost:
            std_gap_var = (dp0 - s_cost) * price_qty
            tp_markup_var = raw_tp_total
            underlying_cost_var = raw_cost_total
            diff_check = remaining_pv - (tp_markup_var + underlying_cost_var + std_gap_var)
            if abs(diff_check) > Decimal("0.01"):
                unexplained_var += diff_check
                evidence_status = "PARTIAL_BASELINE_GAP"
                confidence_notes.append("Actual unit cost differs from documented PO transition p1.")
            else:
                confidence_notes.append("Pre-existing baseline price gap (p0 vs standard cost) separated into other/std-gap.")
        else:
            diff_check = remaining_pv - (raw_tp_total + raw_cost_total)
            tp_markup_var = raw_tp_total
            underlying_cost_var = raw_cost_total
            if abs(diff_check) > Decimal("0.01"):
                unexplained_var += diff_check
                evidence_status = "PARTIAL_PRICE_MISMATCH"
                confidence_notes.append("Unreconciled delta between D03 actual cost and D04/D12 price math.")
    elif batch_tp_uplift_per_kg is not None and D(batch_tp_uplift_per_kg) != ZERO:
        # Multi-hop intermediate or direct TP slice present
        raw_tp = D(batch_tp_uplift_per_kg) * price_qty
        if remaining_pv != ZERO:
            signed_tp = raw_tp if (raw_tp * remaining_pv) >= ZERO else -raw_tp
            tp_cap = min(abs(remaining_pv), abs(signed_tp))
            tp_markup_var = tp_cap if remaining_pv >= ZERO else -tp_cap
            rem = remaining_pv - tp_markup_var
            if has_pricing_evidence:
                underlying_cost_var = rem
            else:
                unexplained_var += rem
                evidence_status = "PARTIAL_UPSTREAM_COST_UNVERIFIED"
                confidence_notes.append("Remaining price variance lacks complete upstream RM purchase match.")
    elif has_pricing_evidence:
        # PO history exists with no markup change -> underlying material cost variance
        underlying_cost_var = remaining_pv
    else:
        # Explicit rule: never invent Non-TP or TP when pricing evidence is missing
        unexplained_var = remaining_pv
        evidence_status = "MISSING_PRICING_EVIDENCE"
        confidence_notes.append("No D04/D12/batch TP cost evidence available for price difference.")

    # Quantize consistently to 2 decimals while preserving identity Total = TP + Non-TP + Unexplained
    tp_q = tp_markup_var.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    und_q = underlying_cost_var.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    cons_q = consumption_variance.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    wc_q = wc_var.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    fx_q = fx_var.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    oth_q = (oth_var + std_gap_var).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    exact_total = (price_variance + consumption_variance + wc_var + oth_var).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sum_explained = tp_q + und_q + cons_q + wc_q + fx_q + oth_q
    unexp_q = (exact_total - sum_explained).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if unexp_q != ZERO and evidence_status in ("COMPLETE", "NO_PRICE_VARIANCE") and abs(unexp_q) <= Decimal("0.02"):
        # Micro-rounding residual of <= $0.02 stays explicitly adjusted on underlying cost only if tiny rounding artifact
        und_q += unexp_q
        unexp_q = ZERO

    non_tp_q = und_q + cons_q + wc_q + fx_q + oth_q
    return {
        "basis": basis,
        "decomposition_mode": mode,
        "std_qty_allowed": d_str(q_std, 4),
        "actual_qty": d_str(q_act, 4),
        "std_unit_cost": d_str(s_cost, 4),
        "actual_unit_cost": d_str(a_cost, 4),
        "price_variance": d_str(price_variance, 2),
        "tp_markup_variance": d_str(tp_q, 2),
        "underlying_cost_variance": d_str(und_q, 2),
        "consumption_variance": d_str(cons_q, 2),
        "work_centre_variance": d_str(wc_q, 2),
        "fx_variance": d_str(fx_q, 2),
        "other_variance": d_str(oth_q, 2),
        "unexplained_variance": d_str(unexp_q, 2),
        "non_tp_variance": d_str(non_tp_q, 2),
        "total_variance": d_str(exact_total, 2),
        "reconciled": (tp_q + non_tp_q + unexp_q) == exact_total,
        "evidence_status": evidence_status,
        "confidence_notes": confidence_notes,
    }


def _compute_downstream_fg_shares(
    conn,
    period: str,
) -> Tuple[Dict[str, List[Tuple[str, str, Decimal]]], Dict[str, str], Dict[str, str]]:
    """Trace X_batch_lineage downstream (`child_batch_id` -> `parent_batch_id`) to apportion SEMI variance
    to downstream Finished Products without double-counting.
    Returns:
      batch_to_fg_shares: semi_output_batch_id -> list of (fg_ipc, fg_plant_id, share_fraction)
      batch_to_output_ipc: batch_id -> output_ipc
      ipc_names: ipc -> material_description
    """
    lin_rows = conn.execute(
        "SELECT parent_batch_id, child_batch_id, input_qty_kg, relationship FROM X_batch_lineage"
    ).fetchall()
    children_map: Dict[str, List[Tuple[str, Decimal]]] = {}
    for r in lin_rows:
        children_map.setdefault(r["child_batch_id"], []).append((r["parent_batch_id"], D(r["input_qty_kg"])))

    prod_out: Dict[str, Tuple[str, str, Decimal]] = {}
    for r in conn.execute("SELECT batch_id, ipc, plant_id, qty FROM X_production_output").fetchall():
        prod_out[r["batch_id"]] = (r["ipc"], r["plant_id"], D(r["qty"]))

    ipc_names: Dict[str, str] = {}
    ipc_types: Dict[str, str] = {}
    for r in conn.execute("SELECT DISTINCT ipc, material_description, material_type FROM D15_material_plant_master").fetchall():
        if r["ipc"] not in ipc_names:
            ipc_names[r["ipc"]] = r["material_description"]
        ipc_types[r["ipc"]] = r["material_type"]

    # Map batch -> downstream FG weights recursively with cycle protection
    def _resolve(batch_id: str, weight: Decimal, visited: frozenset[str]) -> List[Tuple[str, str, Decimal]]:
        if batch_id in visited or weight <= ZERO:
            return []
        meta = prod_out.get(batch_id)
        if meta and ipc_types.get(meta[0]) == "FG":
            return [(meta[0], meta[1], weight)]
        edges = children_map.get(batch_id, [])
        if not edges:
            return []
        total_out_qty = sum((q for _, q in edges), ZERO)
        if total_out_qty <= ZERO:
            return []
        out_list: List[Tuple[str, str, Decimal]] = []
        nxt_vis = visited | {batch_id}
        for nxt_b, qty in edges:
            share = weight * (qty / total_out_qty)
            out_list.extend(_resolve(nxt_b, share, nxt_vis))
        return out_list

    batch_to_fg_shares: Dict[str, List[Tuple[str, str, Decimal]]] = {}
    for b_id, (ipc, _pl, _q) in prod_out.items():
        if ipc_types.get(ipc) != "FG":
            resolved = _resolve(b_id, Decimal("1"), frozenset())
            agg: Dict[Tuple[str, str], Decimal] = {}
            for fg, fpl, w in resolved:
                agg[(fg, fpl)] = agg.get((fg, fpl), ZERO) + w
            if agg:
                batch_to_fg_shares[b_id] = [(fg, fpl, w) for (fg, fpl), w in agg.items()]

    batch_to_ipc = {b: meta[0] for b, meta in prod_out.items()}
    return batch_to_fg_shares, batch_to_ipc, ipc_names


def build_period_variance_attribution(
    *,
    period: str = "2025-12",
    variance_basis: str = "actual_qty",
    decomposition_mode: Optional[str] = None,
    country: Optional[str] = None,
    entity_id: Optional[str] = None,
    plant_id: Optional[str] = None,
    product_ipc: Optional[str] = None,
    material_ipc: Optional[str] = None,
    display_currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Build complete multi-factor, product-attributed, and GL-reconciled manufacturing variance package."""
    policy = get_governed_variance_policy(db_path=db_path)
    official_mode = policy["official_decomposition_mode"]
    active_mode = decomposition_mode if decomposition_mode in VALID_MODES else official_mode
    is_simulation_mode = active_mode != official_mode or variance_basis != policy["official_variance_basis"]

    conn = get_db_connection(db_path)
    try:
        org_rows = conn.execute(
            "SELECT DISTINCT entity_id, company_code, plant_id, country, functional_currency FROM D16_organization_master"
        ).fetchall()
        plant_meta = {r["plant_id"]: dict(r) for r in org_rows}

        filter_plants: Optional[List[str]] = None
        if scope is not None:
            filter_plants = sorted(scope.plants)
        elif plant_id and plant_id not in ("ALL", "All plants"):
            filter_plants = [plant_id]
        elif country and country not in ("ALL", "All"):
            filter_plants = [r["plant_id"] for r in org_rows if r["country"] == country]
        elif entity_id and entity_id not in ("ALL", "All entities"):
            filter_plants = [r["plant_id"] for r in org_rows if r["entity_id"] == entity_id]

        # Currency FX lookup (D18) from USD to requested display currency
        fx_rate_to_display = Decimal("1")
        if display_currency and display_currency.upper() != "USD":
            fx_row = conn.execute(
                "SELECT rate FROM D18_fx_rate WHERE period = ? AND from_currency = ? AND to_currency = 'USD' LIMIT 1",
                (period, display_currency.upper()),
            ).fetchone()
            if fx_row and D(fx_row["rate"]) > ZERO:
                fx_rate_to_display = Decimal("1") / D(fx_row["rate"])

        where_d03 = ["substr(COALESCE(finish_ts, start_ts), 1, 7) = ?"]
        params: List[Any] = [period]
        if filter_plants is not None:
            if not filter_plants:
                filter_plants = ["__NONE__"]
            ph = ",".join("?" for _ in filter_plants)
            where_d03.append(f"plant_id IN ({ph})")
            params.extend(filter_plants)

        po_rows = conn.execute(
            f"""
            SELECT order_id, component_line, plant_id, output_ipc, output_batch_id,
                   planned_output_qty, actual_output_qty, component_ipc, input_batch_id,
                   planned_qty, actual_qty, input_uom, standard_unit_cost, actual_unit_cost,
                   currency, conversion_cost_order, start_ts, finish_ts, status
            FROM D03_process_order_component
            WHERE {' AND '.join(where_d03)}
            """,
            params,
        ).fetchall()

        # Batch TP cost slice map & multi-version details
        batch_tp_sum: Dict[str, Decimal] = {}
        batch_mv_ids: Dict[str, List[str]] = {}
        for r in conn.execute("SELECT batch_id, markup_version_id, tp_uplift_per_kg FROM X_batch_tp_cost_slice").fetchall():
            batch_tp_sum[r["batch_id"]] = batch_tp_sum.get(r["batch_id"], ZERO) + D(r["tp_uplift_per_kg"])
            batch_mv_ids.setdefault(r["batch_id"], []).append(r["markup_version_id"])

        # D04 purchase price history lookup indexed by batch_id AND chronological per (buyer_plant, ipc)
        po_by_batch: Dict[str, Dict[str, Any]] = {}
        po_series: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = {}
        for r in conn.execute(
            """
            SELECT po_id, receipt_id, buyer_plant, seller_partner, ipc, order_date, receipt_date,
                   qty, uom, unit_price, currency, markup_version_id, underlying_cost_per_kg, batch_id
            FROM D04_purchase_price_history
            ORDER BY receipt_date ASC, receipt_id ASC
            """
        ).fetchall():
            row_d = dict(r)
            if r["batch_id"]:
                po_by_batch[r["batch_id"]] = row_d
            po_series.setdefault((r["buyer_plant"], r["ipc"], r["uom"]), []).append(row_d)

        # D12 markup versions
        mv_map = {
            r["markup_version_id"]: dict(r)
            for r in conn.execute("SELECT * FROM D12_tp_markup_version").fetchall()
        }

        # Work centre activity
        wc_rows = conn.execute(
            "SELECT order_id, plant_id, period, standard_conversion_cost, actual_conversion_cost, workcentre_variance, currency FROM X_workcentre_activity WHERE period = ?",
            (period,),
        ).fetchall()
        wc_by_order: Dict[str, Decimal] = {}
        for r in wc_rows:
            if filter_plants is None or r["plant_id"] in filter_plants:
                wc_by_order[r["order_id"]] = wc_by_order.get(r["order_id"], ZERO) + D(r["workcentre_variance"])

        # D01 & D02 for GL / recorded tie-out
        d01_where = ["period = ?"]
        d01_params: List[Any] = [period]
        if filter_plants is not None:
            ph = ",".join("?" for _ in filter_plants)
            d01_where.append(f"plant_id IN ({ph})")
            d01_params.extend(filter_plants)
        d01_rows = conn.execute(
            f"SELECT variance_id, company_code, plant_id, ipc, order_id, variance_type, amount_local, currency, source_doc_id FROM D01_manufacturing_variance WHERE {' AND '.join(d01_where)}",
            d01_params,
        ).fetchall()

        d02_rows: List[Any] = []
        if scope is None or (len(scope.companies) == 1 and "*" not in scope.companies) or scope.is_global_companies():
            # Load company-scoped GL rows matching filter
            allowed_cos = sorted({plant_meta[p]["company_code"] for p in (filter_plants or plant_meta.keys()) if p in plant_meta})
            if allowed_cos:
                ph = ",".join("?" for _ in allowed_cos)
                d02_rows = conn.execute(
                    f"SELECT gl_id, company_code, account_code, net_amount, currency, posting_date, document_id FROM D02_gl_variance WHERE period = ? AND account_code = '4010000' AND company_code IN ({ph})",
                    [period, *allowed_cos],
                ).fetchall()

        batch_to_fg_shares, _, ipc_names = _compute_downstream_fg_shares(conn, period)

        def _find_prior_po(curr_po: Dict[str, Any], s_cost: Decimal) -> Optional[Dict[str, Any]]:
            series = po_series.get((curr_po["buyer_plant"], curr_po["ipc"], curr_po["uom"]), [])
            for cand in series:
                if cand["receipt_date"] < curr_po["receipt_date"] and abs(D(cand["unit_price"]) - s_cost) <= Decimal("0.02"):
                    return cand
            return None

        line_details: List[Dict[str, Any]] = []
        order_agg: Dict[str, Dict[str, Any]] = {}

        totals = {
            "total": ZERO,
            "tp_markup": ZERO,
            "underlying_cost": ZERO,
            "consumption": ZERO,
            "work_centre": ZERO,
            "fx": ZERO,
            "other": ZERO,
            "unexplained": ZERO,
            "non_tp": ZERO,
        }

        for r in po_rows:
            in_batch = r["input_batch_id"]
            s_cost = D(r["standard_unit_cost"])
            a_cost = D(r["actual_unit_cost"])
            curr_po = po_by_batch.get(in_batch)
            b_uplift = batch_tp_sum.get(in_batch)
            c0 = c1 = m0 = m1 = p0 = p1 = None
            has_ev = False

            if b_uplift is not None and b_uplift != ZERO:
                has_ev = True
                # When simulation mode asks for markup_first / symmetric on a direct single-step RM purchase,
                # evaluate full (c0, c1, m0, m1) formula if exact std-cost baseline PO exists; otherwise use batch_tp_uplift_per_kg.
                if active_mode != "cost_first" and curr_po is not None and (str(r["component_ipc"]).startswith("DEMO-RM") or "-RM-" in str(r["component_ipc"])):
                    prior_po = _find_prior_po(curr_po, s_cost)
                    mv = mv_map.get(curr_po.get("markup_version_id") or "")
                    if prior_po is not None and mv is not None:
                        prior_mv = mv_map.get(prior_po.get("markup_version_id") or "")
                        c0 = prior_po.get("underlying_cost_per_kg") or s_cost
                        c1 = curr_po.get("underlying_cost_per_kg") or a_cost
                        m0 = prior_mv["current_markup"] if prior_mv else mv["previous_markup"]
                        m1 = mv["current_markup"]
                        p0 = s_cost
                        p1 = curr_po["unit_price"]
            elif curr_po is not None:
                has_ev = True
                mv = mv_map.get(curr_po.get("markup_version_id") or "")
                prior_po = _find_prior_po(curr_po, s_cost)
                if mv is not None and D(mv["previous_markup"]) == D(mv["current_markup"]):
                    # Markup constant (pure underlying supplier cost movement, e.g., DEMO-RM-057)
                    c0 = (prior_po.get("underlying_cost_per_kg") if prior_po else None) or (s_cost / (Decimal("1") + D(mv["current_markup"])))
                    c1 = curr_po.get("underlying_cost_per_kg") or (a_cost / (Decimal("1") + D(mv["current_markup"])))
                    m0 = mv["current_markup"]
                    m1 = mv["current_markup"]
                    p0 = s_cost
                    p1 = curr_po["unit_price"]
                elif prior_po is not None and mv is not None:
                    prior_mv = mv_map.get(prior_po.get("markup_version_id") or "")
                    c0 = prior_po.get("underlying_cost_per_kg") or s_cost
                    c1 = curr_po.get("underlying_cost_per_kg") or a_cost
                    m0 = prior_mv["current_markup"] if prior_mv else mv["previous_markup"]
                    m1 = mv["current_markup"]
                    p0 = s_cost
                    p1 = curr_po["unit_price"]

            # Use cumulative X_batch_tp_cost_slice when official cost_first and no single-step mismatch,
            # OR explicit formula decomposition when c0/c1/m0/m1 are populated.
            dec = decompose_variance_line(
                planned_qty=r["planned_qty"],
                actual_qty=r["actual_qty"],
                std_unit_cost=s_cost,
                actual_unit_cost=a_cost,
                planned_output_qty=r["planned_output_qty"],
                actual_output_qty=r["actual_output_qty"],
                c0=c0,
                c1=c1,
                m0=m0,
                m1=m1,
                p0=p0,
                p1=p1,
                batch_tp_uplift_per_kg=b_uplift,
                variance_basis=variance_basis,
                decomposition_mode=active_mode,
                has_pricing_evidence=has_ev,
            )

            # Determine affected downstream FGs for filtering & product attribution
            out_ipc = r["output_ipc"]
            out_batch = r["output_batch_id"]
            if str(out_ipc).startswith("DEMO-FG") or "-FG-" in str(out_ipc):
                fg_targets = [(out_ipc, r["plant_id"], Decimal("1"))]
            else:
                fg_targets = batch_to_fg_shares.get(out_batch, [])

            pmeta = plant_meta.get(r["plant_id"], {})
            item = {
                "order_id": r["order_id"],
                "component_line": r["component_line"],
                "plant_id": r["plant_id"],
                "entity_id": pmeta.get("entity_id", r["plant_id"]),
                "country": pmeta.get("country", ""),
                "output_ipc": out_ipc,
                "output_name": ipc_names.get(out_ipc, out_ipc),
                "output_batch_id": out_batch,
                "component_ipc": r["component_ipc"],
                "component_name": ipc_names.get(r["component_ipc"], r["component_ipc"]),
                "input_batch_id": in_batch,
                "po_id": curr_po["po_id"] if curr_po else None,
                "markup_version_ids": batch_mv_ids.get(in_batch, ([curr_po["markup_version_id"]] if curr_po and curr_po.get("markup_version_id") else [])),
                "downstream_fgs": [fg for fg, _pl, _w in fg_targets],
                "downstream_fg_shares": [(fg, fpl, d_str(w, 6)) for fg, fpl, w in fg_targets],
                **dec,
            }

            # Apply product/material drill filters if supplied
            if product_ipc and product_ipc not in ("ALL", ""):
                if out_ipc != product_ipc and product_ipc not in item["downstream_fgs"]:
                    continue
            if material_ipc and material_ipc not in ("ALL", ""):
                if r["component_ipc"] != material_ipc and out_ipc != material_ipc:
                    continue

            line_details.append(item)

            o_rec = order_agg.setdefault(
                r["order_id"],
                {
                    "order_id": r["order_id"],
                    "plant_id": r["plant_id"],
                    "entity_id": pmeta.get("entity_id", ""),
                    "country": pmeta.get("country", ""),
                    "output_ipc": out_ipc,
                    "output_name": ipc_names.get(out_ipc, out_ipc),
                    "output_batch_id": out_batch,
                    "planned_output_qty": d_str(r["planned_output_qty"], 2),
                    "actual_output_qty": d_str(r["actual_output_qty"], 2),
                    "fg_targets": fg_targets,
                    "tp_markup": ZERO,
                    "underlying_cost": ZERO,
                    "consumption": ZERO,
                    "work_centre": wc_by_order.get(r["order_id"], ZERO),
                    "fx": ZERO,
                    "other": ZERO,
                    "unexplained": ZERO,
                    "total": wc_by_order.get(r["order_id"], ZERO),
                    "component_count": 0,
                    "evidence_statuses": set(),
                },
            )
            o_rec["tp_markup"] += D(dec["tp_markup_variance"])
            o_rec["underlying_cost"] += D(dec["underlying_cost_variance"])
            o_rec["consumption"] += D(dec["consumption_variance"])
            o_rec["fx"] += D(dec["fx_variance"])
            o_rec["other"] += D(dec["other_variance"])
            o_rec["unexplained"] += D(dec["unexplained_variance"])
            o_rec["total"] += D(dec["total_variance"])
            o_rec["component_count"] += 1
            o_rec["evidence_statuses"].add(dec["evidence_status"])

        # Add D01 OTHER/UNRESOLVED residuals (when not covered by D03/WC) unless filtered to specific product/material
        residual_d01_rows: List[Dict[str, Any]] = []
        if not product_ipc and not material_ipc:
            for r in d01_rows:
                vt = str(r["variance_type"] or "UNRESOLVED").upper()
                if vt in ("OTHER", "UNRESOLVED"):
                    amt = D(r["amount_local"])
                    residual_d01_rows.append(dict(r))
                    if vt == "OTHER":
                        totals["other"] += amt
                    else:
                        totals["unexplained"] += amt
                    totals["total"] += amt

        for o in order_agg.values():
            totals["tp_markup"] += o["tp_markup"]
            totals["underlying_cost"] += o["underlying_cost"]
            totals["consumption"] += o["consumption"]
            totals["work_centre"] += o["work_centre"]
            totals["fx"] += o["fx"]
            totals["other"] += o["other"]
            totals["unexplained"] += o["unexplained"]
            totals["total"] += o["total"]

        # Reconcile D01/D02 GL only when unfiltered by single product/material slice
        d01_total = sum((D(r["amount_local"]) for r in d01_rows), ZERO)
        gl_total = sum((D(r["net_amount"]) for r in d02_rows), ZERO)
        is_slice_filter = bool((product_ipc and product_ipc != "ALL") or (material_ipc and material_ipc != "ALL"))
        gl_available = bool(not is_slice_filter and d01_rows and d02_rows and (scope is None or len(scope.companies) > 0))
        tol = policy["gl_tie_tolerance_usd"]
        gl_diff = (gl_total - d01_total) if gl_available else None
        computed_vs_gl = (totals["total"] - gl_total) if gl_available else None
        gl_reconciled = bool(
            gl_available
            and gl_diff is not None
            and computed_vs_gl is not None
            and abs(gl_diff) <= tol
            and abs(computed_vs_gl) <= tol
        )
        if gl_available and not gl_reconciled and computed_vs_gl is not None:
            totals["unexplained"] += computed_vs_gl
            totals["total"] += computed_vs_gl

        totals["non_tp"] = totals["underlying_cost"] + totals["consumption"] + totals["work_centre"] + totals["fx"] + totals["other"]

        # Build Finished-Product non-double-counted attribution with exact penny allocation
        prod_bucket: Dict[str, Dict[str, Any]] = {}
        unallocated_semi = ZERO
        for o in order_agg.values():
            targets = o["fg_targets"]
            is_direct = str(o["output_ipc"]).startswith("DEMO-FG") or "-FG-" in str(o["output_ipc"])
            if not targets:
                unallocated_semi += o["total"]
                continue
            weight_sum = sum((w for _fg, _fpl, w in targets), ZERO)
            if weight_sum <= ZERO:
                unallocated_semi += o["total"]
                continue
            # Allocate quantized cents across targets so order sum matches product shares to $0.00
            alloc_rows: List[Tuple[str, str, Dict[str, Decimal]]] = []
            for idx_t, (fg, fpl, w) in enumerate(targets):
                if product_ipc and fg != product_ipc:
                    continue
                share = w / weight_sum if not is_direct else Decimal("1")
                alloc_rows.append((fg, fpl, {
                    "tp": (o["tp_markup"] * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "und": (o["underlying_cost"] * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "con": (o["consumption"] * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "wc": (o["work_centre"] * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "fx": (o["fx"] * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "oth": (o["other"] * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                    "unex": (o["unexplained"] * share).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
                }))
            if alloc_rows and not product_ipc and len(alloc_rows) == len(targets):
                # Rebalance rounding penny on largest share
                for fld, orig_val in (("tp", o["tp_markup"]), ("und", o["underlying_cost"]), ("con", o["consumption"]), ("wc", o["work_centre"]), ("fx", o["fx"]), ("oth", o["other"]), ("unex", o["unexplained"])):
                    diff_c = orig_val - sum((a[2][fld] for a in alloc_rows), ZERO)
                    if diff_c != ZERO and abs(diff_c) <= Decimal("0.05"):
                        alloc_rows[0][2][fld] += diff_c
            for fg, fpl, shares in alloc_rows:
                pb = prod_bucket.setdefault(
                    fg,
                    {
                        "product_ipc": fg,
                        "product_name": ipc_names.get(fg, fg),
                        "plant_id": fpl,
                        "country": plant_meta.get(fpl, {}).get("country", ""),
                        "direct_fg_variance": ZERO,
                        "allocated_upstream_semi_variance": ZERO,
                        "tp_markup_variance": ZERO,
                        "underlying_cost_variance": ZERO,
                        "consumption_variance": ZERO,
                        "work_centre_variance": ZERO,
                        "fx_variance": ZERO,
                        "other_variance": ZERO,
                        "unexplained_variance": ZERO,
                        "total_variance": ZERO,
                        "direct_orders": [],
                        "upstream_orders": [],
                    },
                )
                tot_s = shares["tp"] + shares["und"] + shares["con"] + shares["wc"] + shares["fx"] + shares["oth"] + shares["unex"]
                if is_direct:
                    pb["direct_fg_variance"] += tot_s
                    pb["direct_orders"].append(o["order_id"])
                else:
                    pb["allocated_upstream_semi_variance"] += tot_s
                    pb["upstream_orders"].append(o["order_id"])
                pb["tp_markup_variance"] += shares["tp"]
                pb["underlying_cost_variance"] += shares["und"]
                pb["consumption_variance"] += shares["con"]
                pb["work_centre_variance"] += shares["wc"]
                pb["fx_variance"] += shares["fx"]
                pb["other_variance"] += shares["oth"]
                pb["unexplained_variance"] += shares["unex"]
                pb["total_variance"] += tot_s

        # When filtering to a single Finished Product, align headline summary/breakdown to exact FG share (no SEMI double-count)
        if product_ipc and product_ipc not in ("ALL", "") and product_ipc in prod_bucket:
            fpb = prod_bucket[product_ipc]
            totals["tp_markup"] = fpb["tp_markup_variance"]
            totals["underlying_cost"] = fpb["underlying_cost_variance"]
            totals["consumption"] = fpb["consumption_variance"]
            totals["work_centre"] = fpb["work_centre_variance"]
            totals["fx"] = fpb["fx_variance"]
            totals["other"] = fpb["other_variance"]
            totals["unexplained"] = fpb["unexplained_variance"]
            totals["total"] = fpb["total_variance"]
            totals["non_tp"] = totals["underlying_cost"] + totals["consumption"] + totals["work_centre"] + totals["fx"] + totals["other"]

        # Build Contributing Materials table (grouped by component_ipc)
        mat_bucket: Dict[str, Dict[str, Any]] = {}
        for ln in line_details:
            mipc = ln["component_ipc"]
            mb = mat_bucket.setdefault(
                mipc,
                {
                    "material_ipc": mipc,
                    "material_name": ln["component_name"],
                    "tp_markup_variance": ZERO,
                    "underlying_cost_variance": ZERO,
                    "consumption_variance": ZERO,
                    "other_variance": ZERO,
                    "unexplained_variance": ZERO,
                    "total_variance": ZERO,
                    "orders": set(),
                    "plants": set(),
                    "markup_versions": set(),
                },
            )
            mb["tp_markup_variance"] += D(ln["tp_markup_variance"])
            mb["underlying_cost_variance"] += D(ln["underlying_cost_variance"])
            mb["consumption_variance"] += D(ln["consumption_variance"])
            mb["other_variance"] += D(ln["other_variance"])
            mb["unexplained_variance"] += D(ln["unexplained_variance"])
            mb["total_variance"] += D(ln["total_variance"])
            mb["orders"].add(ln["order_id"])
            mb["plants"].add(ln["plant_id"])
            for mv_id in ln["markup_version_ids"]:
                mb["markup_versions"].add(mv_id)

        def _fx(val: Decimal) -> str:
            return d_str(val * fx_rate_to_display, 2)

        affected_products = sorted(
            [
                {
                    "product_ipc": pb["product_ipc"],
                    "product_name": pb["product_name"],
                    "plant_id": pb["plant_id"],
                    "country": pb["country"],
                    "direct_fg_variance": _fx(pb["direct_fg_variance"]),
                    "allocated_upstream_semi_variance": _fx(pb["allocated_upstream_semi_variance"]),
                    "tp_markup_variance": _fx(pb["tp_markup_variance"]),
                    "non_tp_variance": _fx(pb["underlying_cost_variance"] + pb["consumption_variance"] + pb["work_centre_variance"] + pb["fx_variance"] + pb["other_variance"]),
                    "underlying_cost_variance": _fx(pb["underlying_cost_variance"]),
                    "consumption_variance": _fx(pb["consumption_variance"]),
                    "unexplained_variance": _fx(pb["unexplained_variance"]),
                    "total_variance": _fx(pb["total_variance"]),
                    "tp_share_pct": float(round((pb["tp_markup_variance"] / pb["total_variance"]) * 100, 1)) if pb["total_variance"] != ZERO else 0.0,
                    "direct_orders": sorted(set(pb["direct_orders"])),
                    "upstream_orders": sorted(set(pb["upstream_orders"])),
                }
                for pb in prod_bucket.values()
            ],
            key=lambda x: -abs(float(x["total_variance"])),
        )

        affected_materials = sorted(
            [
                {
                    "material_ipc": mb["material_ipc"],
                    "material_name": mb["material_name"],
                    "tp_markup_variance": _fx(mb["tp_markup_variance"]),
                    "underlying_cost_variance": _fx(mb["underlying_cost_variance"]),
                    "consumption_variance": _fx(mb["consumption_variance"]),
                    "non_tp_variance": _fx(mb["underlying_cost_variance"] + mb["consumption_variance"] + mb["other_variance"]),
                    "unexplained_variance": _fx(mb["unexplained_variance"]),
                    "total_variance": _fx(mb["total_variance"]),
                    "order_count": len(mb["orders"]),
                    "plants": sorted(mb["plants"]),
                    "markup_versions": sorted(mb["markup_versions"]),
                }
                for mb in mat_bucket.values()
            ],
            key=lambda x: -abs(float(x["total_variance"])),
        )

        orders_list = sorted(
            [
                {
                    "order_id": o["order_id"],
                    "plant_id": o["plant_id"],
                    "entity_id": o["entity_id"],
                    "country": o["country"],
                    "output_ipc": o["output_ipc"],
                    "output_name": o["output_name"],
                    "output_batch_id": o["output_batch_id"],
                    "planned_output_qty": o["planned_output_qty"],
                    "actual_output_qty": o["actual_output_qty"],
                    "tp_markup_variance": _fx(o["tp_markup"]),
                    "underlying_cost_variance": _fx(o["underlying_cost"]),
                    "consumption_variance": _fx(o["consumption"]),
                    "work_centre_variance": _fx(o["work_centre"]),
                    "fx_variance": _fx(o["fx"]),
                    "other_variance": _fx(o["other"]),
                    "unexplained_variance": _fx(o["unexplained"]),
                    "non_tp_variance": _fx(o["underlying_cost"] + o["consumption"] + o["work_centre"] + o["fx"] + o["other"]),
                    "total_variance": _fx(o["total"]),
                    "component_count": o["component_count"],
                    "evidence_status": sorted(o["evidence_statuses"])[0] if len(o["evidence_statuses"]) == 1 else "MIXED",
                }
                for o in order_agg.values()
            ],
            key=lambda x: -abs(float(x["total_variance"])),
        )

        sum_products = sum((D(p["total_variance"]) for p in affected_products), ZERO)
        prod_tie_diff = abs((sum_products + unallocated_semi * fx_rate_to_display) - (totals["total"] * fx_rate_to_display))

        return {
            "period": period,
            "currency": display_currency.upper(),
            "fx_rate_from_usd": d_str(fx_rate_to_display, 6),
            "governance": {
                "official_decomposition_mode": official_mode,
                "active_decomposition_mode": active_mode,
                "official_variance_basis": policy["official_variance_basis"],
                "active_variance_basis": variance_basis,
                "is_simulation_mode": is_simulation_mode,
                "policy_version": policy["policy_version"],
            },
            "summary": {
                "total_variance": _fx(totals["total"]),
                "tp_related_variance": _fx(totals["tp_markup"]),
                "non_tp_variance": _fx(totals["non_tp"]),
                "unexplained_variance": _fx(totals["unexplained"]),
                "tp_share_pct": float(round((totals["tp_markup"] / totals["total"]) * 100, 1)) if totals["total"] != ZERO else 0.0,
                "non_tp_share_pct": float(round((totals["non_tp"] / totals["total"]) * 100, 1)) if totals["total"] != ZERO else 0.0,
                "unexplained_share_pct": float(round((totals["unexplained"] / totals["total"]) * 100, 1)) if totals["total"] != ZERO else 0.0,
                "distinct_order_count": len(orders_list),
                "component_line_count": len(line_details),
                "affected_product_count": len(affected_products),
                "affected_material_count": len(affected_materials),
            },
            "breakdown": {
                "tp_markup_variance": _fx(totals["tp_markup"]),
                "underlying_cost_variance": _fx(totals["underlying_cost"]),
                "consumption_variance": _fx(totals["consumption"]),
                "work_centre_variance": _fx(totals["work_centre"]),
                "fx_variance": _fx(totals["fx"]),
                "other_variance": _fx(totals["other"]),
                "unexplained_variance": _fx(totals["unexplained"]),
                "total_variance": _fx(totals["total"]),
            },
            "reconciliation": {
                "gl_available": gl_available,
                "gl_reconciled": gl_reconciled,
                "gl_tolerance": _fx(tol),
                "d01_recorded_total": _fx(d01_total),
                "gl_4010000_total": _fx(gl_total) if d02_rows else None,
                "gl_difference": _fx(gl_diff) if gl_diff is not None else None,
                "computed_vs_gl_difference": _fx(computed_vs_gl) if computed_vs_gl is not None else None,
                "product_allocation_total": d_str(sum_products, 2),
                "unallocated_semi_stock": _fx(unallocated_semi),
                "product_tieout_verified": prod_tie_diff <= Decimal("0.20") or bool(product_ipc),
                "total_identity_verified": abs((totals["tp_markup"] + totals["non_tp"] + totals["unexplained"]) - totals["total"]) <= Decimal("0.01"),
            },
            "affected_products": affected_products,
            "affected_materials": affected_materials,
            "orders": orders_list,
            "lines": line_details,
            "residual_d01_rows": residual_d01_rows,
        }
    finally:
        conn.close()


def compute_variance_trend(
    *,
    anchor_period: str = "2025-12",
    months: int = 12,
    decomposition_mode: Optional[str] = None,
    country: Optional[str] = None,
    entity_id: Optional[str] = None,
    plant_id: Optional[str] = None,
    product_ipc: Optional[str] = None,
    material_ipc: Optional[str] = None,
    display_currency: str = "USD",
    scope: Optional[FinanceScope] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Compute multi-month variance time series with TP policy effective-date annotations."""
    conn = get_db_connection(db_path)
    try:
        periods = [
            r["period"]
            for r in conn.execute(
                "SELECT DISTINCT substr(COALESCE(finish_ts, start_ts), 1, 7) AS period FROM D03_process_order_component WHERE substr(COALESCE(finish_ts, start_ts), 1, 7) <= ? ORDER BY period DESC LIMIT ?",
                (anchor_period, months),
            ).fetchall()
        ]
        periods = sorted(periods)
        tp_events = [
            {
                "effective_month": str(r["valid_from"])[:7],
                "valid_from": r["valid_from"],
                "rule_count": int(r["n"]),
                "summary": f"{int(r['n'])} TP markup transition(s) effective ({r['valid_from']})",
            }
            for r in conn.execute(
                "SELECT valid_from, COUNT(*) n FROM D12_tp_markup_version WHERE previous_markup != current_markup AND approval_status = 'APPROVED' GROUP BY valid_from ORDER BY valid_from"
            ).fetchall()
        ]
    finally:
        conn.close()

    series: List[Dict[str, Any]] = []
    for per in periods:
        res = build_period_variance_attribution(
            period=per,
            decomposition_mode=decomposition_mode,
            country=country,
            entity_id=entity_id,
            plant_id=plant_id,
            product_ipc=product_ipc,
            material_ipc=material_ipc,
            display_currency=display_currency,
            scope=scope,
            db_path=db_path,
        )
        ev_here = [e for e in tp_events if e["effective_month"] == per]
        series.append({
            "period": per,
            "total_variance": res["summary"]["total_variance"],
            "tp_related_variance": res["summary"]["tp_related_variance"],
            "non_tp_variance": res["summary"]["non_tp_variance"],
            "unexplained_variance": res["summary"]["unexplained_variance"],
            "tp_share_pct": res["summary"]["tp_share_pct"],
            "tp_events": ev_here,
        })

    return {
        "anchor_period": anchor_period,
        "currency": display_currency.upper(),
        "months": len(series),
        "series": series,
        "tp_events": tp_events,
    }
