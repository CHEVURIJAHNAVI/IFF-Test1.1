"""C2 - Dynamic Intercompany Master, Effective Dating, Rule Precedence & Change Detection."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid

from app.auth.rbac import enforce_no_self_approval
from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_intercompany_intelligence(
    *,
    period: Optional[str] = None,
    material_id: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Inspect effective-dated IC versions, detect supplier/price/cost shifts, and isolate affected lanes."""
    conn = get_db_connection(db_path)
    try:
        where = ["1=1"]
        params: List[Any] = []
        if material_id:
            where.append("ipc = ?")
            params.append(material_id)
        versions = [
            dict(r)
            for r in conn.execute(
                f"SELECT * FROM D12_tp_markup_version WHERE {' AND '.join(where)} ORDER BY valid_from DESC, markup_version_id",
                params,
            ).fetchall()
        ]
        custom_rules = [
            dict(r)
            for r in conn.execute("SELECT * FROM canonical_tp_rules ORDER BY created_at DESC").fetchall()
        ]

        # Summarize active revisions & detect price, markup, underlying cost, and supplier changes
        lane_rows = conn.execute(
            """
            SELECT b.ipc, b.seller_entity, b.buyer_entity, b.seller_plant, b.buyer_plant,
                   b.markup_version_id, b.pricing_group, b.sales_org,
                   COUNT(*) AS bill_count,
                   SUM(b.qty) AS total_qty,
                   AVG(b.unit_price / CASE WHEN b.price_unit > 0 THEN b.price_unit ELSE 1 END) AS avg_unit_price,
                   MIN(b.billing_date) AS first_bill_date,
                   MAX(b.billing_date) AS last_bill_date
            FROM D13_intercompany_bill_line b
            GROUP BY b.ipc, b.seller_entity, b.buyer_entity, b.seller_plant, b.buyer_plant, b.markup_version_id, b.pricing_group, b.sales_org
            ORDER BY last_bill_date DESC
            LIMIT 120
            """
        ).fetchall()

        cost_shifts = [
            dict(r)
            for r in conn.execute(
                """
                SELECT ipc, seller_partner, buyer_plant, markup_version_id,
                       MIN(underlying_cost_per_kg) AS min_underlying_cost,
                       MAX(underlying_cost_per_kg) AS max_underlying_cost,
                       MIN(unit_price / CASE WHEN price_unit > 0 THEN price_unit ELSE 1 END) AS min_unit_price,
                       MAX(unit_price / CASE WHEN price_unit > 0 THEN price_unit ELSE 1 END) AS max_unit_price,
                       COUNT(*) AS receipt_count
                FROM D04_purchase_price_history
                GROUP BY ipc, seller_partner, buyer_plant, markup_version_id
                ORDER BY ipc
                LIMIT 100
                """
            ).fetchall()
        ]

        detected_changes: List[Dict[str, Any]] = []
        for v in versions:
            prev_m = D(v.get("previous_markup"))
            curr_m = D(v.get("current_markup"))
            delta = curr_m - prev_m
            change_types = []
            if delta != ZERO:
                change_types.append("MARKUP_CHANGE")
            if str(v.get("valid_to", "")) <= "2024-12-31":
                change_types.append("EXPIRED_RELATIONSHIP")
            else:
                change_types.append("ACTIVE_RELATIONSHIP")
            detected_changes.append(
                {
                    "markup_version_id": v["markup_version_id"],
                    "ipc": v["ipc"],
                    "seller_entity": v["seller_entity"],
                    "buyer_entity": v["buyer_entity"],
                    "sales_org": v["sales_org"],
                    "pricing_group": v["pricing_group"],
                    "previous_markup_pct": d_str(prev_m * Decimal("100"), places=2),
                    "current_markup_pct": d_str(curr_m * Decimal("100"), places=2),
                    "markup_delta_pct": d_str(delta * Decimal("100"), places=2),
                    "valid_from": v["valid_from"],
                    "valid_to": v["valid_to"],
                    "approval_status": v["approval_status"],
                    "approved_by": v["approved_by"],
                    "policy_id": v["policy_id"],
                    "change_types": change_types,
                }
            )

        # Lane isolation indicator (e.g. NL revised vs US unchanged vs External non-IC)
        supplier_lanes = conn.execute(
            """
            SELECT p.ipc, p.buyer_plant, p.seller_partner, pm.entity_id AS seller_entity,
                   pm.intercompany, pm.country,
                   COUNT(*) AS receipts,
                   MIN(p.unit_price) AS min_price, MAX(p.unit_price) AS max_price,
                   MIN(p.underlying_cost_per_kg) AS min_cost, MAX(p.underlying_cost_per_kg) AS max_cost,
                   GROUP_CONCAT(DISTINCT p.markup_version_id) AS markup_versions
            FROM D04_purchase_price_history p
            LEFT JOIN D17_partner_master pm ON pm.partner_id = p.seller_partner
            GROUP BY p.ipc, p.buyer_plant, p.seller_partner, pm.entity_id, pm.intercompany, pm.country
            ORDER BY p.ipc, p.buyer_plant
            LIMIT 80
            """
        ).fetchall()

        return {
            "total_versions": len(versions),
            "custom_rules_count": len(custom_rules),
            "detected_changes": detected_changes,
            "custom_rules": custom_rules,
            "intercompany_lanes": [dict(r) for r in lane_rows],
            "supplier_lane_isolation": [dict(r) for r in supplier_lanes],
            "underlying_cost_shifts": cost_shifts,
        }
    finally:
        conn.close()


def resolve_tp_rule_precedence(
    *,
    material_id: str,
    material_group: Optional[str],
    supplying_entity: str,
    receiving_entity: str,
    as_of_date: str,
    sales_org: Optional[str] = None,
    candidates: Optional[List[Dict[str, Any]]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Resolve intercompany pricing rule with strict precedence:
    1. Approved material-specific rule
    2. Approved material-group rule
    3. Explicitly configured fallback rule
    Ambiguous ties within highest matching precedence level are flagged AMBIGUOUS_REVIEW.
    """
    pool: List[Dict[str, Any]] = []
    resolved_source = "CANDIDATES"
    if candidates is not None:
        pool = candidates
    else:
        resolved_source = "DATABASE"
        conn = get_db_connection(db_path)
        try:
            # Read approved D12 rules (using half-open [valid_from, valid_to) boundary when valid_to > valid_from)
            # and approved custom canonical_tp_rules. Level is classified below (L1 IPC > L2 Pricing Group > L3 Route Default).
            d12 = conn.execute(
                """
                SELECT markup_version_id AS rule_id, 0 AS precedence_level, ipc AS material_id,
                       pricing_group AS material_group, COALESCE(sales_org, '') AS sales_org,
                       seller_entity AS supplying_entity, buyer_entity AS receiving_entity,
                       current_markup AS markup_pct, valid_from AS effective_from,
                       valid_to AS effective_to, approval_status, 'D12' AS rule_source
                FROM D12_tp_markup_version
                WHERE approval_status = 'APPROVED'
                  AND seller_entity = ? AND buyer_entity = ?
                  AND valid_from <= ? AND (valid_to > ? OR valid_from = valid_to)
                """,
                (supplying_entity, receiving_entity, as_of_date, as_of_date),
            ).fetchall()
            custom = conn.execute(
                """
                SELECT rule_id, precedence_level, material_id, material_group, '' AS sales_org,
                       supplying_entity, receiving_entity, markup_pct,
                       effective_from, effective_to, approval_status, 'CANONICAL' AS rule_source
                FROM canonical_tp_rules
                WHERE approval_status = 'APPROVED'
                  AND supplying_entity = ? AND receiving_entity = ?
                  AND effective_from <= ? AND effective_to >= ?
                """,
                (supplying_entity, receiving_entity, as_of_date, as_of_date),
            ).fetchall()
            pool = [dict(r) for r in d12] + [dict(r) for r in custom]
        finally:
            conn.close()

    # Filter matching rules by date, approval, route, sales_org, and classify true L1 > L2 > L3 precedence
    eligible: List[Dict[str, Any]] = []
    for r in pool:
        if str(r.get("approval_status", "")).upper() != "APPROVED":
            continue
        if r.get("supplying_entity") != supplying_entity or r.get("receiving_entity") != receiving_entity:
            continue
        eff_from = str(r.get("effective_from", "1900-01-01"))
        eff_to = str(r.get("effective_to", "2999-12-31"))
        if r.get("rule_source") == "D12" and eff_to > eff_from:
            if not (eff_from <= as_of_date < eff_to):
                continue
        elif not (eff_from <= as_of_date <= eff_to):
            continue

        row_sales_org = str(r.get("sales_org") or "").strip()
        if sales_org and row_sales_org and row_sales_org != str(sales_org).strip():
            continue

        explicit_lvl = r.get("precedence_level")
        row_mat = r.get("material_id")
        row_grp = r.get("material_group")
        if r.get("rule_source") == "D12" or explicit_lvl in (None, 0):
            if row_mat == material_id:
                eligible.append(r | {"precedence_level": 1, "match_basis": "IPC_EXACT"})
            elif material_group and row_grp == material_group:
                eligible.append(r | {"precedence_level": 2, "match_basis": "PRICING_GROUP_FALLBACK"})
            elif row_mat in (None, "", "*") and row_grp in (None, "", "*"):
                eligible.append(r | {"precedence_level": 3, "match_basis": "ROUTE_DEFAULT"})
        else:
            lvl = int(explicit_lvl)
            if lvl == 1 and row_mat == material_id:
                eligible.append(r | {"precedence_level": 1, "match_basis": "IPC_EXACT"})
            elif lvl == 2 and material_group and row_grp == material_group:
                eligible.append(r | {"precedence_level": 2, "match_basis": "PRICING_GROUP_FALLBACK"})
            elif lvl == 3:
                eligible.append(r | {"precedence_level": 3, "match_basis": "ROUTE_DEFAULT"})

    if not eligible:
        return {
            "status": "NO_MATCH",
            "selected_rule": None,
            "ambiguous": False,
            "missing_policy_flag": True,
            "matched_count": 0,
            "reason": "No approved rule matches entity pair, effective date, and material/group.",
        }

    best_level = min(int(r["precedence_level"]) for r in eligible)
    top_matches = [r for r in eligible if int(r["precedence_level"]) == best_level]

    # At Level 2 D12 fallback (derived across IPCs sharing a pricing_group + sales_org),
    # collapse identical markup consensus cleanly while flagging differing markups as AMBIGUOUS_REVIEW.
    if (
        resolved_source == "DATABASE"
        and best_level == 2
        and len(top_matches) > 1
        and all(r.get("rule_source") == "D12" for r in top_matches)
    ):
        distinct_markups = {round(float(r.get("markup_pct") or 0.0), 6) for r in top_matches}
        if len(distinct_markups) == 1:
            representative = dict(top_matches[0])
            representative["resolved_via"] = "D12_PRICING_GROUP_CONSENSUS"
            representative["matched_ipc_count"] = len(top_matches)
            return {
                "status": "RESOLVED",
                "selected_rule": representative,
                "ambiguous": False,
                "missing_policy_flag": False,
                "matched_count": 1,
                "precedence_level": best_level,
            }
        # Deduplicate conflicting markups so reviewer sees each distinct policy rate
        seen_rates = set()
        conflicts = []
        for r in top_matches:
            key = (round(float(r.get("markup_pct") or 0.0), 6), str(r.get("sales_org") or ""))
            if key not in seen_rates:
                seen_rates.add(key)
                conflicts.append(r)
        return {
            "status": "AMBIGUOUS_REVIEW",
            "selected_rule": None,
            "ambiguous": True,
            "missing_policy_flag": False,
            "matched_count": len(conflicts),
            "candidates": conflicts,
            "reason": f"Conflicting markups at pricing group {material_group} ({len(conflicts)} distinct rates). Sent for Tax Approver review.",
        }

    if len(top_matches) > 1:
        return {
            "status": "AMBIGUOUS_REVIEW",
            "selected_rule": None,
            "ambiguous": True,
            "missing_policy_flag": False,
            "matched_count": len(top_matches),
            "candidates": top_matches,
            "reason": f"Ambiguous tie: {len(top_matches)} approved rules at precedence level {best_level}. Sent for Tax Approver review.",
        }

    return {
        "status": "RESOLVED",
        "selected_rule": top_matches[0],
        "ambiguous": False,
        "missing_policy_flag": False,
        "matched_count": 1,
        "precedence_level": best_level,
    }


def isolate_affected_transactions(
    *,
    revised_seller_entity: str,
    material_id: str,
    revised_markup_version_id: str,
    transactions: Optional[List[Dict[str, Any]]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Ensure only transactions matching the revised supplier/material/version are marked affected.
    Other suppliers (e.g. USA unchanged, External supplier) remain unaffected (G11 / H01).
    """
    if transactions is None:
        conn = get_db_connection(db_path)
        try:
            rows = conn.execute(
                """
                SELECT p.po_id, p.receipt_id, p.ipc, p.buyer_plant, p.seller_partner,
                       pm.entity_id AS seller_entity, pm.intercompany,
                       p.unit_price, p.qty, p.uom, p.markup_version_id, p.receipt_date
                FROM D04_purchase_price_history p
                LEFT JOIN D17_partner_master pm ON pm.partner_id = p.seller_partner
                WHERE p.ipc = ?
                ORDER BY p.receipt_date DESC
                LIMIT 200
                """,
                (material_id,),
            ).fetchall()
            transactions = [dict(r) for r in rows]
        finally:
            conn.close()

    affected: List[Dict[str, Any]] = []
    unaffected: List[Dict[str, Any]] = []
    for tx in transactions:
        is_ic = str(tx.get("intercompany", "1")).lower() in ("1", "true", "yes")
        matches_seller = tx.get("seller_entity") == revised_seller_entity
        matches_mat = tx.get("ipc") == material_id
        matches_ver = (
            not revised_markup_version_id
            or tx.get("markup_version_id") == revised_markup_version_id
            or str(tx.get("markup_version_id", "")).startswith(revised_markup_version_id)
        )
        if is_ic and matches_seller and matches_mat and matches_ver:
            affected.append(tx | {"tp_affected": True, "exclusion_reason": None})
        else:
            reason = (
                "External third-party supplier (non-intercompany)"
                if not is_ic
                else f"Unchanged supplying entity ({tx.get('seller_entity')})"
            )
            unaffected.append(tx | {"tp_affected": False, "exclusion_reason": reason})

    return {
        "material_id": material_id,
        "revised_seller_entity": revised_seller_entity,
        "revised_markup_version_id": revised_markup_version_id,
        "affected_count": len(affected),
        "unaffected_count": len(unaffected),
        "affected_transactions": affected,
        "unaffected_transactions": unaffected,
    }


def propose_tp_rule(
    *,
    precedence_level: int,
    material_id: Optional[str],
    material_group: Optional[str],
    supplying_entity: str,
    receiving_entity: str,
    supplying_plant: str,
    receiving_plant: str,
    markup_pct: str,
    unit_price: str,
    effective_from: str,
    effective_to: str,
    submitted_by: str,
    policy_version: str = "TP-POL-2025.01",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    if effective_from > effective_to:
        raise ValueError("effective_from cannot exceed effective_to")
    if D(markup_pct) < ZERO or D(unit_price) < ZERO:
        raise ValueError("markup_pct and unit_price must be non-negative")
    rule_id = f"RULE-{uuid.uuid4().hex[:8].upper()}"
    now = _now_iso()
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO canonical_tp_rules (
                rule_id, precedence_level, material_id, material_group,
                supplying_entity, receiving_entity, supplying_plant, receiving_plant,
                markup_pct, unit_price, currency, effective_from, effective_to,
                approval_status, submitted_by, policy_version, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'USD', ?, ?, 'PENDING_APPROVAL', ?, ?, ?, ?)
            """,
            (
                rule_id,
                precedence_level,
                material_id,
                material_group,
                supplying_entity,
                receiving_entity,
                supplying_plant,
                receiving_plant,
                d_str(markup_pct, places=4),
                d_str(unit_price, places=4),
                effective_from,
                effective_to,
                submitted_by,
                policy_version,
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM canonical_tp_rules WHERE rule_id = ?", (rule_id,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def review_tp_rule(
    *,
    rule_id: str,
    decision: str,
    approver_id: str,
    reason: str = "",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    decision_norm = decision.upper()
    if decision_norm not in ("APPROVED", "REJECTED"):
        raise ValueError("Decision must be APPROVED or REJECTED")
    conn = get_db_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM canonical_tp_rules WHERE rule_id = ?", (rule_id,)).fetchone()
        if not row:
            raise ValueError(f"Rule {rule_id} not found")
        enforce_no_self_approval(row["submitted_by"], approver_id, action=f"TP rule {decision_norm.lower()}")
        conn.execute(
            """
            UPDATE canonical_tp_rules
            SET approval_status = ?, approved_by = ?, rejection_reason = ?, updated_at = ?
            WHERE rule_id = ?
            """,
            (decision_norm, approver_id, reason if decision_norm == "REJECTED" else None, _now_iso(), rule_id),
        )
        conn.commit()
        return dict(conn.execute("SELECT * FROM canonical_tp_rules WHERE rule_id = ?", (rule_id,)).fetchone())
    finally:
        conn.close()


def _char_ngrams(text: str, n: int = 3) -> Dict[str, float]:
    s = f" {str(text or '').lower().strip()} "
    if len(s) < n:
        return {s: 1.0}
    counts: Dict[str, float] = {}
    for i in range(len(s) - n + 1):
        g = s[i : i + n]
        counts[g] = counts.get(g, 0.0) + 1.0
    return counts


def _cosine_dict(a: Dict[str, float], b: Dict[str, float]) -> float:
    import math
    na = math.sqrt(sum(v * v for v in a.values())) or 1.0
    nb = math.sqrt(sum(v * v for v in b.values())) or 1.0
    dot = sum(v * b.get(k, 0.0) for k, v in a.items())
    return dot / (na * nb)


def resolve_erp_identity_candidates(
    *,
    source_keys: List[str],
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC1/2 E01 Statistical/TF-IDF Entity Resolution with explicit human-in-the-loop governance (never auto-merges uncertain keys)."""
    conn = get_db_connection(db_path)
    try:
        e01_rows = conn.execute(
            "SELECT mapping_id, source_system, source_object, source_key, canonical_id, match_method, confidence, approval_status FROM E01_erp_identity_mapping"
        ).fetchall()
        mat_rows = conn.execute(
            "SELECT DISTINCT ipc AS canonical_id, material_description AS desc FROM D15_material_plant_master"
        ).fetchall()
        ent_rows = conn.execute(
            "SELECT DISTINCT entity_id AS canonical_id, country AS desc FROM D16_organization_master"
        ).fetchall()

        exact_map = {str(r["source_key"]).upper(): dict(r) for r in e01_rows}
        corpus = [
            {"canonical_id": r["canonical_id"], "text": f"{r['canonical_id']} {r['desc']}", "vec": _char_ngrams(f"{r['canonical_id']} {r['desc']}")}
            for r in list(mat_rows) + list(ent_rows)
        ]

        resolved: List[Dict[str, Any]] = []
        for raw_key in source_keys:
            k_up = str(raw_key or "").strip().upper()
            if k_up in exact_map:
                m = exact_map[k_up]
                resolved.append({
                    "source_key": raw_key,
                    "canonical_id": m["canonical_id"],
                    "match_method": m["match_method"] or "EXACT",
                    "confidence": float(m["confidence"] or 1.0),
                    "classification": "EXACT_APPROVED",
                    "requires_human_review": False,
                })
                continue

            q_vec = _char_ngrams(raw_key.replace("_", " ").replace("-", " "))
            scored = sorted(
                ((max(_cosine_dict(q_vec, c["vec"]),
                      _cosine_dict(q_vec, _char_ngrams(c["canonical_id"].replace("-", " ").replace("_", " ")))),
                  c["canonical_id"], c["text"]) for c in corpus),
                key=lambda x: x[0],
                reverse=True,
            )[:3]
            best_score, best_id, best_text = scored[0] if scored else (0.0, None, "")
            second_score = scored[1][0] if len(scored) > 1 else 0.0
            ambiguous_gap = (best_score - second_score) < 0.06 and len(scored) > 1

            if best_score >= 0.72 and not ambiguous_gap:
                cls = "HIGH_CONFIDENCE_DRAFT_CANDIDATE"
            elif best_score >= 0.35:
                cls = "AMBIGUOUS_HUMAN_REVIEW"
            else:
                cls = "UNMAPPED_NEW_ENTITY"

            resolved.append({
                "source_key": raw_key,
                "canonical_id": best_id,
                "candidate_description": best_text,
                "match_method": "CHAR_NGRAM_COSINE",
                "confidence": round(best_score, 4),
                "classification": cls,
                "requires_human_review": True,
                "top_candidates": [{"canonical_id": cid, "score": round(sc, 4)} for sc, cid, _ in scored],
            })

        return {
            "total_e01_mappings": len(e01_rows),
            "evaluated_count": len(resolved),
            "results": resolved,
        }
    finally:
        conn.close()


def detect_dynamic_ic_changes(
    *,
    period: str = "2025-12",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC1/4 Scan period D04 receipts & D13 IC billings to detect unmapped IC lanes, new materials, or markup shifts."""
    conn = get_db_connection(db_path)
    try:
        ic_lanes = conn.execute(
            """
            SELECT DISTINCT b.seller_entity, b.buyer_entity, b.ipc, b.markup_version_id,
                   m.previous_markup, m.current_markup, m.approval_status, m.policy_id,
                   SUM(b.net_value) AS total_net_value, COUNT(*) AS tx_count
            FROM D13_intercompany_bill_line b
            LEFT JOIN D12_tp_markup_version m ON m.markup_version_id = b.markup_version_id
            WHERE b.period = ?
            GROUP BY b.seller_entity, b.buyer_entity, b.ipc, b.markup_version_id, m.previous_markup, m.current_markup, m.approval_status, m.policy_id
            """,
            (period,),
        ).fetchall()

        markup_changes: List[Dict[str, Any]] = []
        missing_master: List[Dict[str, Any]] = []
        for r in ic_lanes:
            prev_m = float(r["previous_markup"] or 0.0)
            curr_m = float(r["current_markup"] or 0.0)
            if not r["markup_version_id"] or str(r["approval_status"] or "").upper() != "APPROVED":
                missing_master.append({
                    "seller_entity": r["seller_entity"],
                    "buyer_entity": r["buyer_entity"],
                    "ipc": r["ipc"],
                    "markup_version_id": r["markup_version_id"],
                    "total_net_value": round(float(r["total_net_value"] or 0.0), 2),
                    "issue": "UNAPPROVED_OR_MISSING_D12_RULE",
                    "recommended_draft_rule": True,
                })
            elif abs(curr_m - prev_m) > 1e-6:
                markup_changes.append({
                    "seller_entity": r["seller_entity"],
                    "buyer_entity": r["buyer_entity"],
                    "ipc": r["ipc"],
                    "markup_version_id": r["markup_version_id"],
                    "previous_markup": prev_m,
                    "current_markup": curr_m,
                    "delta_pct_pts": round((curr_m - prev_m) * 100.0, 2),
                    "total_net_value": round(float(r["total_net_value"] or 0.0), 2),
                    "tx_count": int(r["tx_count"]),
                })

        # Also check D04 IC purchases lacking E01 mapping
        d04_ic_ipcs = {
            r["ipc"]
            for r in conn.execute(
                """
                SELECT DISTINCT p.ipc FROM D04_purchase_price_history p
                JOIN D17_partner_master pm ON pm.partner_id = p.seller_partner
                WHERE substr(p.receipt_date, 1, 7) = ? AND LOWER(COALESCE(pm.intercompany, 'false')) IN ('1', 'true', 'yes')
                """,
                (period,),
            ).fetchall()
        }
        e01_mapped = {
            r["canonical_id"]
            for r in conn.execute("SELECT DISTINCT canonical_id FROM E01_erp_identity_mapping WHERE approval_status='APPROVED'").fetchall()
        }
        unmapped_ic_ipcs = sorted(d04_ic_ipcs - e01_mapped)

        # R06: Detect newly introduced IC IPCs or new supplying entities in period vs all prior months
        prior_pairs = {
            (r["ipc"], r["seller_entity"])
            for r in conn.execute(
                "SELECT DISTINCT ipc, seller_entity FROM D13_intercompany_bill_line WHERE period < ?",
                (period,),
            ).fetchall()
        }
        curr_pairs = conn.execute(
            """
            SELECT ipc, seller_entity, buyer_entity, SUM(net_value) AS net_val, COUNT(*) AS tx_cnt
            FROM D13_intercompany_bill_line
            WHERE period = ?
            GROUP BY ipc, seller_entity, buyer_entity
            """,
            (period,),
        ).fetchall()
        new_ic_ipcs = [
            {
                "ipc": r["ipc"],
                "seller_entity": r["seller_entity"],
                "buyer_entity": r["buyer_entity"],
                "tx_count": int(r["tx_cnt"]),
                "net_value_usd": round(float(r["net_val"] or 0.0), 2),
                "rule_id": "R06",
            }
            for r in curr_pairs
            if (r["ipc"], r["seller_entity"]) not in prior_pairs
        ]

        # R07: Detect MoM IC unit-price steps >= 10% lacking an updated active D12 markup version
        price_step_rows = conn.execute(
            """
            WITH cur AS (
                SELECT ipc, seller_entity, buyer_entity,
                       AVG(unit_price / CASE WHEN price_unit > 0 THEN price_unit ELSE 1 END) AS cur_p,
                       MAX(markup_version_id) AS mv_id
                FROM D13_intercompany_bill_line WHERE period = ?
                GROUP BY ipc, seller_entity, buyer_entity
            ),
            prv AS (
                SELECT ipc, seller_entity, buyer_entity,
                       AVG(unit_price / CASE WHEN price_unit > 0 THEN price_unit ELSE 1 END) AS prev_p
                FROM D13_intercompany_bill_line WHERE period < ?
                GROUP BY ipc, seller_entity, buyer_entity
            )
            SELECT cur.ipc, cur.seller_entity, cur.buyer_entity, cur.cur_p, prv.prev_p, cur.mv_id
            FROM cur JOIN prv ON cur.ipc = prv.ipc AND cur.seller_entity = prv.seller_entity AND cur.buyer_entity = prv.buyer_entity
            WHERE prv.prev_p > 0 AND ABS(cur.cur_p - prv.prev_p) / prv.prev_p >= 0.10
            """,
            (period, period),
        ).fetchall()
        price_step_anomalies = []
        for ps in price_step_rows:
            step_pct = ((float(ps["cur_p"]) - float(ps["prev_p"])) / float(ps["prev_p"])) * 100.0
            price_step_anomalies.append({
                "ipc": ps["ipc"],
                "seller_entity": ps["seller_entity"],
                "buyer_entity": ps["buyer_entity"],
                "prev_avg_unit_price": round(float(ps["prev_p"]), 4),
                "current_avg_unit_price": round(float(ps["cur_p"]), 4),
                "price_step_pct": round(step_pct, 2),
                "markup_version_id": ps["mv_id"],
                "rule_id": "R07",
                "requires_review": not bool(ps["mv_id"]),
            })

        return {
            "period": period,
            "active_ic_lanes_count": len(ic_lanes),
            "markup_shifts_detected": markup_changes,
            "missing_or_unapproved_rules": missing_master,
            "unmapped_e01_ic_materials": unmapped_ic_ipcs,
            "new_ic_ipcs_detected": new_ic_ipcs,
            "price_step_anomalies": price_step_anomalies,
        }
    finally:
        conn.close()


def classify_tp_relevant_materials(
    *,
    period: str = "2025-12",
    confidence_threshold: float = 0.75,
    route_low_confidence: bool = True,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC1/2 ML/Statistical Material Classification & TP-Relevance Scorer (Rules R05, R08, R36)."""
    conn = get_db_connection(db_path)
    try:
        mats = conn.execute(
            """
            SELECT DISTINCT m.ipc, m.material_description, m.material_type, m.plant_id,
                   o.entity_id, o.country
            FROM D15_material_plant_master m
            LEFT JOIN D16_organization_master o ON o.plant_id = m.plant_id
            ORDER BY m.ipc, m.plant_id
            """
        ).fetchall()
        ic_bills = conn.execute(
            """
            SELECT ipc, buyer_plant, seller_entity, sales_org, pricing_group, markup_version_id,
                   COUNT(*) AS bill_cnt, SUM(net_value) AS net_val
            FROM D13_intercompany_bill_line
            WHERE period <= ?
            GROUP BY ipc, buyer_plant, seller_entity, sales_org, pricing_group, markup_version_id
            """,
            (period,),
        ).fetchall()
        ic_by_ipc_plant: Dict[tuple, List[Dict[str, Any]]] = {}
        for b in ic_bills:
            ic_by_ipc_plant.setdefault((b["ipc"], b["buyer_plant"]), []).append(dict(b))

        d12_approved = {
            r["ipc"]
            for r in conn.execute("SELECT DISTINCT ipc FROM D12_tp_markup_version WHERE approval_status='APPROVED'").fetchall()
        }
        ic_purch = {
            (r["ipc"], r["buyer_plant"])
            for r in conn.execute(
                """
                SELECT DISTINCT p.ipc, p.buyer_plant
                FROM D04_purchase_price_history p
                JOIN D17_partner_master pm ON pm.partner_id = p.seller_partner
                WHERE LOWER(COALESCE(pm.intercompany, 'false')) IN ('1', 'true', 'yes')
                """
            ).fetchall()
        }

        classifications: List[Dict[str, Any]] = []
        low_conf_queue: List[Dict[str, Any]] = []
        tp_relevant_total = 0
        auto_identified_total = 0

        for m in mats:
            ipc = m["ipc"]
            pl = m["plant_id"]
            mtype = str(m["material_type"] or ("RM" if "RM" in ipc else "SEMI" if "SEMI" in ipc else "FG")).upper()
            lanes = ic_by_ipc_plant.get((ipc, pl), [])
            has_ic_purch = (ipc, pl) in ic_purch or len(lanes) > 0
            has_d12 = ipc in d12_approved

            # R05 exact pricing group + sales org rule match
            r05_match = any(
                (str(l.get("sales_org") or "") == "013" and str(l.get("pricing_group") or "") in ("05", "06", "08"))
                or (str(l.get("sales_org") or "") == "0373" and str(l.get("pricing_group") or "") in ("05", "06"))
                for l in lanes
            )
            # Statistical feature-weighted confidence probability (logistic-like calibrated score 0..1)
            score = 0.15
            if has_ic_purch:
                score += 0.35
            if r05_match:
                score += 0.30
            if has_d12:
                score += 0.15
            if mtype == "RM":
                score += 0.04
            elif not has_ic_purch and not has_d12:
                score = 0.94  # high confidence NOT TP-relevant (local external or finished step)
            confidence = round(min(0.99, score), 4)
            is_tp_rel = bool(has_ic_purch or has_d12 or r05_match)
            r36_flag = is_tp_rel and (confidence < confidence_threshold or not has_d12)

            if is_tp_rel:
                tp_relevant_total += 1
                if not r36_flag:
                    auto_identified_total += 1

            rec = {
                "ipc": ipc,
                "plant_id": pl,
                "entity_id": m["entity_id"],
                "country": m["country"],
                "material_role": mtype,
                "tp_relevant": is_tp_rel,
                "r05_pricing_group_match": r05_match,
                "has_approved_d12_master": has_d12,
                "confidence_score": confidence,
                "classification": (
                    "TP_RELEVANT_CONFIRMED" if (is_tp_rel and not r36_flag)
                    else ("TP_RELEVANT_REVIEW_REQUIRED" if is_tp_rel else "NON_TP_LOCAL")
                ),
                "r36_review_required": r36_flag,
            }
            classifications.append(rec)
            if r36_flag:
                low_conf_queue.append(rec)

        if route_low_confidence and low_conf_queue:
            now = _now_iso()
            for item in low_conf_queue[:25]:
                ex_id = f"EXC-R36-UC1-{item['ipc']}-{item['plant_id']}"
                conn.execute(
                    """
                    INSERT OR IGNORE INTO E06_review_exception (
                        exception_id, run_id, object_type, object_id, code, severity,
                        owner_role, status, message, created_at
                    ) VALUES (?, ?, 'MATERIAL_IPC', ?, 'R36_LOW_CONFIDENCE_CLASSIFICATION', 'HIGH',
                              'Tax Approver', 'OPEN', ?, ?)
                    """,
                    (
                        ex_id,
                        f"AUTO-UC1-{period}",
                        f"{item['ipc']}@{item['plant_id']}",
                        f"Confidence {item['confidence_score']} below {confidence_threshold} or missing D12 master (R08/R36).",
                        now,
                    ),
                )
            conn.commit()

        auto_rate = round((auto_identified_total / tp_relevant_total * 100.0), 2) if tp_relevant_total else 100.0
        return {
            "period": period,
            "model": "R05/D17/D12 Multi-Feature Calibrated Classifier",
            "confidence_threshold": confidence_threshold,
            "total_evaluated": len(classifications),
            "tp_relevant_count": tp_relevant_total,
            "auto_identified_count": auto_identified_total,
            "auto_identification_rate_pct": auto_rate,
            "r36_review_queue_count": len(low_conf_queue),
            "low_confidence_items": low_conf_queue,
            "classifications": classifications,
        }
    finally:
        conn.close()
