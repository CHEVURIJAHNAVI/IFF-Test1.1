"""Unified Financial & Product-Flow Knowledge Graph + CK13N Multi-Level Cost Estimate Drilldown."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional
import networkx as nx

from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection


def build_unified_knowledge_graph(
    *,
    period: str = "2025-12",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Connect D14 product flows, D05 CK13N cost hierarchy, E05 lineage, X_recognition_link, and D12/D13 TP links."""
    conn = get_db_connection(db_path)
    g = nx.MultiDiGraph()
    try:
        # 1. Material nodes & entity ownership
        for m in conn.execute("SELECT DISTINCT ipc, material_description AS material_name, material_type FROM D15_material_plant_master").fetchall():
            g.add_node(f"MAT:{m['ipc']}", node_type="MATERIAL", label=m["material_name"], classification=m["material_type"])
        for o in conn.execute("SELECT DISTINCT plant_id, entity_id, country FROM D16_organization_master").fetchall():
            g.add_node(f"PLANT:{o['plant_id']}", node_type="PLANT", entity_id=o["entity_id"], country=o["country"])
            g.add_node(f"ENT:{o['entity_id']}", node_type="ENTITY", country=o["country"])
            g.add_edge(f"PLANT:{o['plant_id']}", f"ENT:{o['entity_id']}", rel_type="BELONGS_TO")

        # 2. D14 end-to-end product flow evidence in period
        d14_rows = conn.execute(
            """
            SELECT flow_id, root_rm_ipc, semi_ipc, fg_ipc, origin_plant, production_plant,
                   destination_entity, input_qty_kg, output_qty, order_id, billing_id, path_id
            FROM D14_product_flow_evidence
            WHERE period = ?
            LIMIT 300
            """,
            (period,),
        ).fetchall()
        for r in d14_rows:
            rm = f"MAT:{r['root_rm_ipc']}"
            fg = f"MAT:{r['fg_ipc']}"
            semi = f"MAT:{r['semi_ipc']}" if r["semi_ipc"] else None
            if semi:
                g.add_edge(rm, semi, rel_type="TRANSFORMS_TO", flow_id=r["flow_id"], order_id=r["order_id"], plant=r["production_plant"])
                g.add_edge(semi, fg, rel_type="TRANSFORMS_TO", flow_id=r["flow_id"], order_id=r["order_id"], plant=r["production_plant"])
            else:
                g.add_edge(rm, fg, rel_type="TRANSFORMS_TO", flow_id=r["flow_id"], order_id=r["order_id"], plant=r["production_plant"])
            g.add_edge(fg, f"ENT:{r['destination_entity']}", rel_type="SOLD_TO_ENTITY", billing_id=r["billing_id"])

        # 3. D05 CK13N standard cost rollup edges
        for c in conn.execute("SELECT estimate_id, parent_ipc, component_ipc, plant_id, cost_type, amount FROM D05_cost_estimate_component").fetchall():
            g.add_edge(
                f"MAT:{c['component_ipc']}",
                f"MAT:{c['parent_ipc']}",
                rel_type="CK13N_COST_COMPONENT",
                estimate_id=c["estimate_id"],
                plant_id=c["plant_id"],
                amount=str(c["amount"]),
            )

        # 4. Intercompany policy & billing edges
        for mv in conn.execute(
            "SELECT markup_version_id, seller_entity, buyer_entity, ipc, current_markup FROM D12_tp_markup_version WHERE approval_status='APPROVED'"
        ).fetchall():
            g.add_edge(
                f"ENT:{mv['seller_entity']}",
                f"ENT:{mv['buyer_entity']}",
                rel_type="GOVERNED_BY_TP_RULE",
                ipc=mv["ipc"],
                markup_version_id=mv["markup_version_id"],
                markup=mv["current_markup"],
            )

        e05_cnt = conn.execute("SELECT COUNT(*) FROM E05_lineage_evidence").fetchone()[0]
        xrec_cnt = conn.execute("SELECT COUNT(*) FROM X_recognition_link").fetchone()[0]
        xmcb_cnt = conn.execute("SELECT COUNT(*) FROM X_movement_cost_basis").fetchone()[0]

        rel_counts: Dict[str, int] = {}
        for _, _, data in g.edges(data=True):
            rt = data.get("rel_type", "UNKNOWN")
            rel_counts[rt] = rel_counts.get(rt, 0) + 1

        return {
            "period": period,
            "node_count": g.number_of_nodes(),
            "edge_count": g.number_of_edges(),
            "relationship_counts": rel_counts,
            "backing_tables": {
                "D14_product_flow_evidence_period_sampled": len(d14_rows),
                "E05_lineage_evidence_total": int(e05_cnt),
                "X_recognition_link_total": int(xrec_cnt),
                "X_movement_cost_basis_total": int(xmcb_cnt),
            },
        }
    finally:
        conn.close()


def trace_financial_lineage(
    *,
    target_id: str,
    period: str = "2025-12",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Resolve E05_lineage_evidence, X_recognition_link, and D14_product_flow_evidence provenance for an adjustment, batch, or IPC."""
    conn = get_db_connection(db_path)
    try:
        d14 = [
            dict(r)
            for r in conn.execute(
                """
                SELECT flow_id, period, root_rm_ipc, semi_ipc, fg_ipc, origin_plant, production_plant,
                       destination_entity, input_qty_kg, output_qty, order_id, billing_id, path_id, coverage_fraction
                FROM D14_product_flow_evidence
                WHERE period = ? AND (root_rm_ipc = ? OR semi_ipc = ? OR fg_ipc = ? OR order_id = ? OR billing_id = ?)
                LIMIT 100
                """,
                (period, target_id, target_id, target_id, target_id, target_id),
            ).fetchall()
        ]
        e05 = [
            dict(r)
            for r in conn.execute(
                """
                SELECT lineage_id, result_id, dataset_id, source_row_key, role, path_id, quantity_share, contribution, rule_id
                FROM E05_lineage_evidence
                WHERE result_id = ? OR source_row_key LIKE ? OR path_id LIKE ?
                LIMIT 100
                """,
                (target_id, f"%{target_id}%", f"%{target_id}%"),
            ).fetchall()
        ]
        adj_ids = sorted({r["result_id"] for r in e05 if r.get("result_id")})
        if target_id.startswith("DEMO-ADJ"):
            adj_ids = sorted(set(adj_ids + [target_id]))
        xrec: List[Dict[str, Any]] = []
        if adj_ids:
            ph = ",".join("?" for _ in adj_ids[:25])
            xrec = [
                dict(r)
                for r in conn.execute(
                    f"SELECT adjustment_id, evidence_type, evidence_key, rule_version FROM X_recognition_link WHERE adjustment_id IN ({ph}) LIMIT 100",
                    adj_ids[:25],
                ).fetchall()
            ]
        return {
            "target_id": target_id,
            "period": period,
            "d14_flow_paths": d14,
            "e05_lineage_records": e05,
            "recognition_links": xrec,
            "total_provenance_links": len(d14) + len(e05) + len(xrec),
        }
    finally:
        conn.close()


def ck13n_cost_component_drilldown(
    *,
    parent_ipc: str,
    plant_id: Optional[str] = None,
    period: str = "2025-12",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """UC2/4 CK13N Multi-Level Standard Cost Component Drilldown from D05_cost_estimate_component + live variance comparison."""
    conn = get_db_connection(db_path)
    try:
        where = ["parent_ipc = ?"]
        params: List[Any] = [parent_ipc]
        if plant_id and plant_id != "All plants":
            where.append("plant_id = ?")
            params.append(plant_id)
        rows = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT estimate_id, line_no, plant_id, parent_ipc, component_ipc, version,
                       valid_from, valid_to, cost_type, qty_per_output, uom, unit_cost, amount, currency, level
                FROM D05_cost_estimate_component
                WHERE {' AND '.join(where)}
                ORDER BY CAST(level AS INTEGER), CAST(line_no AS INTEGER)
                """,
                params,
            ).fetchall()
        ]
        # Expand semi-finished children recursively from D05
        child_breakdowns: Dict[str, List[Dict[str, Any]]] = {}
        for r in rows:
            comp = r["component_ipc"]
            if "SEMI" in comp or comp != parent_ipc:
                sub = [
                    dict(sr)
                    for sr in conn.execute(
                        "SELECT estimate_id, line_no, plant_id, parent_ipc, component_ipc, cost_type, qty_per_output, uom, unit_cost, amount, level FROM D05_cost_estimate_component WHERE parent_ipc = ? ORDER BY CAST(line_no AS INTEGER)",
                        (comp,),
                    ).fetchall()
                ]
                if sub:
                    child_breakdowns[comp] = sub

        # Compare against actual variance rows for parent/children in period
        act_vars = [
            dict(vr)
            for vr in conn.execute(
                "SELECT order_id, plant_id, ipc AS material_id, variance_type, amount_local AS variance_amount, account_code FROM D01_manufacturing_variance WHERE period = ? AND ipc = ? LIMIT 50",
                (period, parent_ipc),
            ).fetchall()
        ]
        if not act_vars and rows:
            comp_ids = sorted({r["component_ipc"] for r in rows})
            ph = ",".join("?" for _ in comp_ids)
            act_vars = [
                dict(vr)
                for vr in conn.execute(
                    f"SELECT order_id, plant_id, ipc AS material_id, variance_type, amount_local AS variance_amount, account_code FROM D01_manufacturing_variance WHERE period = ? AND ipc IN ({ph}) LIMIT 50",
                    [period, *comp_ids],
                ).fetchall()
            ]

        total_std_cost = sum((D(r["amount"]) for r in rows), ZERO)
        return {
            "parent_ipc": parent_ipc,
            "plant_id": plant_id or "ALL",
            "period": period,
            "standard_cost_total_per_unit": d_str(total_std_cost, 2),
            "currency": rows[0]["currency"] if rows else "USD",
            "level_1_components": rows,
            "sub_assembly_breakdowns": child_breakdowns,
            "related_period_variances": act_vars,
            "source_tcode": "CK13N (D05_cost_estimate_component)",
        }
    finally:
        conn.close()


def trace_variance_investigation_graph(
    *,
    period: str = "2025-12",
    product_ipc: Optional[str] = None,
    material_ipc: Optional[str] = None,
    order_id: Optional[str] = None,
    allowed_plants: Optional[List[str]] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Construct a bounded NetworkX MultiDiGraph connecting PO -> TP Rule -> Batch -> ProcessOrder -> Product -> D01 -> GL 4010000."""
    conn = get_db_connection(db_path)
    try:
        where = ["substr(COALESCE(finish_ts, start_ts), 1, 7) = ?"]
        params: List[Any] = [period]
        if allowed_plants is not None:
            if not allowed_plants:
                return {"node_count": 0, "edge_count": 0, "nodes": [], "edges": [], "manufacturing_stages": 0}
            ph = ",".join("?" for _ in allowed_plants)
            where.append(f"plant_id IN ({ph})")
            params.extend(allowed_plants)
        if order_id:
            where.append("order_id = ?")
            params.append(order_id)
        if product_ipc:
            where.append("(output_ipc = ? OR output_batch_id IN (SELECT child_batch_id FROM X_batch_lineage WHERE parent_batch_id IN (SELECT output_batch_id FROM D03_process_order_component WHERE output_ipc=?)))")
            params.extend([product_ipc, product_ipc])
        if material_ipc:
            where.append("component_ipc = ?")
            params.append(material_ipc)

        rows = conn.execute(
            f"""
            SELECT order_id, plant_id, output_ipc, output_batch_id, component_ipc, input_batch_id,
                   planned_qty, actual_qty, standard_unit_cost, actual_unit_cost, finish_ts
            FROM D03_process_order_component
            WHERE {' AND '.join(where)}
            LIMIT 120
            """,
            params,
        ).fetchall()

        if not rows and product_ipc:
            # Fallback to all direct orders plus upstream SEMI orders via X_batch_lineage
            rows = conn.execute(
                "SELECT order_id, plant_id, output_ipc, output_batch_id, component_ipc, input_batch_id, planned_qty, actual_qty, standard_unit_cost, actual_unit_cost, finish_ts FROM D03_process_order_component WHERE substr(COALESCE(finish_ts, start_ts), 1, 7) = ? AND output_ipc = ? LIMIT 80",
                (period, product_ipc),
            ).fetchall()

        org_map = {
            r["plant_id"]: {"entity_id": r["entity_id"], "country": r["country"], "company_code": r["company_code"]}
            for r in conn.execute("SELECT DISTINCT plant_id, entity_id, country, company_code FROM D16_organization_master").fetchall()
        }
        po_map = {
            r["batch_id"]: dict(r)
            for r in conn.execute(
                "SELECT batch_id, po_id, receipt_id, seller_partner, buyer_plant, receipt_date, unit_price, markup_version_id, underlying_cost_per_kg FROM D04_purchase_price_history"
            ).fetchall()
            if r["batch_id"]
        }
        mv_map = {
            r["markup_version_id"]: dict(r)
            for r in conn.execute("SELECT markup_version_id, seller_entity, buyer_entity, previous_markup, current_markup, valid_from, valid_to, approval_status FROM D12_tp_markup_version").fetchall()
        }
        d01_map: Dict[str, List[Dict[str, Any]]] = {}
        for r in conn.execute("SELECT order_id, variance_id, variance_type, amount_local, account_code FROM D01_manufacturing_variance WHERE period = ?", (period,)).fetchall():
            d01_map.setdefault(r["order_id"], []).append(dict(r))

        G = nx.MultiDiGraph()
        def _add_node(nid: str, ntype: str, label: str, **props):
            if nid not in G:
                G.add_node(nid, node_id=nid, node_type=ntype, label=label, **props)

        seen_stages = set()
        for r in rows:
            pl = r["plant_id"]
            om = org_map.get(pl, {})
            if allowed_plants is not None and pl not in allowed_plants:
                continue
            ord_id = r["order_id"]
            out_ipc = r["output_ipc"]
            comp_ipc = r["component_ipc"]
            in_b = r["input_batch_id"]
            out_b = r["output_batch_id"]
            eff_date = str(r["finish_ts"] or period)[:10]

            comp_nid = f"MAT:{comp_ipc}@{pl}"
            out_nid = f"MAT:{out_ipc}@{pl}"
            ord_nid = f"ORD:{ord_id}"
            gl_nid = f"GL:4010000@{om.get('company_code', pl)}"

            _add_node(comp_nid, "INPUT_MATERIAL", comp_ipc, ipc=comp_ipc, plant_id=pl, country=om.get("country", ""), entity_id=om.get("entity_id", ""))
            _add_node(ord_nid, "PROCESS_ORDER", ord_id, order_id=ord_id, plant_id=pl, country=om.get("country", ""), output_ipc=out_ipc)
            _add_node(out_nid, "OUTPUT_PRODUCT", out_ipc, ipc=out_ipc, plant_id=pl, country=om.get("country", ""), entity_id=om.get("entity_id", ""))
            _add_node(gl_nid, "GL_ACCOUNT", f"GL 4010000 ({om.get('company_code', pl)})", account_code="4010000", company_code=om.get("company_code", ""))

            pv = (D(r["actual_unit_cost"]) - D(r["standard_unit_cost"])) * D(r["actual_qty"])
            uv = (D(r["actual_qty"]) - D(r["planned_qty"])) * D(r["standard_unit_cost"])
            G.add_edge(comp_nid, ord_nid, relationship="CONSUMED_IN_ORDER", is_actual=True, effective_date=eff_date,
                       source_table="D03_process_order_component", source_id=f"{ord_id}:{comp_ipc}",
                       batch_id=in_b, variance_usd=d_str(pv + uv, 2))
            G.add_edge(ord_nid, out_nid, relationship="PRODUCES_PRODUCT", is_actual=True, effective_date=eff_date,
                       source_table="X_production_output", source_id=out_b, batch_id=out_b)
            seen_stages.add((comp_ipc, out_ipc))

            po = po_map.get(in_b)
            if po:
                po_nid = f"PO:{po['po_id']}"
                _add_node(po_nid, "PURCHASE_ORDER", f"{po['po_id']} (${po['unit_price']})", po_id=po["po_id"], seller_partner=po["seller_partner"], plant_id=pl)
                G.add_edge(po_nid, comp_nid, relationship="PROCURES_BATCH", is_actual=True, effective_date=po["receipt_date"],
                           source_table="D04_purchase_price_history", source_id=po["receipt_id"], batch_id=in_b, unit_price=str(po["unit_price"]))
                mv_id = po.get("markup_version_id")
                if mv_id and mv_id in mv_map:
                    mv = mv_map[mv_id]
                    mv_nid = f"MV:{mv_id}"
                    _add_node(mv_nid, "TP_RULE", f"{mv_id} ({float(mv['previous_markup'])*100:.0f}%->{float(mv['current_markup'])*100:.0f}%)", **mv)
                    G.add_edge(mv_nid, po_nid, relationship="GOVERNS_IC_PRICE", is_actual=True, effective_date=mv["valid_from"],
                               source_table="D12_tp_markup_version", source_id=mv_id)

            for vr in d01_map.get(ord_id, [])[:3]:
                G.add_edge(ord_nid, gl_nid, relationship="POSTED_VARIANCE", is_actual=True, effective_date=eff_date,
                           source_table="D01_manufacturing_variance", source_id=vr["variance_id"],
                           variance_type=vr["variance_type"], amount_usd=str(vr["amount_local"]))

        nodes = [{"id": n, **G.nodes[n]} for n in G.nodes]
        edges = [{"source": u, "target": v, "key": k, **d} for u, v, k, d in G.edges(keys=True, data=True)]
        return {
            "period": period,
            "node_count": G.number_of_nodes(),
            "edge_count": G.number_of_edges(),
            "manufacturing_stages": len(seen_stages),
            "nodes": nodes[:150],
            "edges": edges[:250],
        }
    finally:
        conn.close()


def build_lot_level_trace(
    *,
    material_id: Optional[str] = None,
    order_id: Optional[str] = None,
    period: str = "2025-12",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Extend the unified knowledge graph to lot-level Supplier -> PO -> Batch/Lot -> Order -> Billing -> Recognition edges."""
    conn = get_db_connection(db_path)
    g = nx.MultiDiGraph()
    try:
        where_clauses = ["1=1"]
        params: List[Any] = []
        if order_id:
            where_clauses.append("d.order_id = ?")
            params.append(order_id)
        elif material_id:
            where_clauses.append("(d.component_ipc = ? OR d.output_ipc = ?)")
            params.extend([material_id, material_id])
        else:
            where_clauses.append("substr(COALESCE(d.finish_ts, d.start_ts), 1, 7) = ?")
            params.append(period)

        d03 = conn.execute(
            f"""
            SELECT d.order_id, d.plant_id, d.output_ipc, d.output_batch_id, d.component_ipc,
                   d.input_batch_id, d.actual_qty, d.actual_unit_cost, d.finish_ts
            FROM D03_process_order_component d
            WHERE {' AND '.join(where_clauses)}
            LIMIT 200
            """,
            params,
        ).fetchall()

        d04_by_batch = {
            r["batch_id"]: dict(r)
            for r in conn.execute("SELECT batch_id, seller_partner, po_id, order_date, unit_price, markup_version_id FROM D04_purchase_price_history WHERE batch_id IS NOT NULL").fetchall()
        }
        d20_by_batch = {
            r["batch_id"]: dict(r)
            for r in conn.execute("SELECT billing_id, batch_id, customer_id, net_revenue, fg_ipc FROM D20_sales_billing_line WHERE batch_id IS NOT NULL").fetchall()
        }

        def _add(nid: str, ntype: str, label: str, **kw):
            if nid not in g:
                g.add_node(nid, node_id=nid, node_type=ntype, label=label, **kw)

        for r in d03:
            in_b = r["input_batch_id"]
            out_b = r["output_batch_id"]
            ord_id = r["order_id"]
            in_nid = f"LOT:{in_b}"
            ord_nid = f"ORD:{ord_id}"
            out_nid = f"LOT:{out_b}"

            _add(in_nid, "INVENTORY_LOT", f"{in_b} ({r['component_ipc']})", ipc=r["component_ipc"], plant_id=r["plant_id"])
            _add(ord_nid, "PROCESS_ORDER", ord_id, output_ipc=r["output_ipc"], plant_id=r["plant_id"])
            _add(out_nid, "OUTPUT_LOT", f"{out_b} ({r['output_ipc']})", ipc=r["output_ipc"], plant_id=r["plant_id"])

            g.add_edge(in_nid, ord_nid, relationship="GOODS_ISSUE_TO_ORDER", is_actual=True, qty=str(r["actual_qty"]), unit_cost=str(r["actual_unit_cost"]), effective_date=str(r["finish_ts"])[:10])
            g.add_edge(ord_nid, out_nid, relationship="PRODUCTION_OUTPUT_LOT", is_actual=True, effective_date=str(r["finish_ts"])[:10])

            po = d04_by_batch.get(in_b)
            if po:
                sup_nid = f"SUP:{po['seller_partner']}"
                po_nid = f"PO:{po['po_id']}"
                _add(sup_nid, "SUPPLYING_ENTITY", po["seller_partner"])
                _add(po_nid, "PURCHASE_TX", po["po_id"], purchase_date=po["order_date"], unit_price=str(po["unit_price"]))
                g.add_edge(sup_nid, po_nid, relationship="SUPPLIES_TX", is_actual=True)
                g.add_edge(po_nid, in_nid, relationship="RECEIVES_LOT", is_actual=True, markup_version_id=po.get("markup_version_id"))

            sale = d20_by_batch.get(out_b)
            if sale:
                so_nid = f"SALE:{sale['billing_id']}"
                _add(so_nid, "SALES_ORDER", sale["billing_id"], customer=sale["customer_id"], revenue=str(sale["net_revenue"]))
                g.add_edge(out_nid, so_nid, relationship="FULFILLS_SALE", is_actual=True)

        return {
            "period": period,
            "node_count": g.number_of_nodes(),
            "edge_count": g.number_of_edges(),
            "is_dag": nx.is_directed_acyclic_graph(g),
            "nodes": [{"id": n, **g.nodes[n]} for n in g.nodes][:150],
            "edges": [{"source": u, "target": v, "key": k, **d} for u, v, k, d in g.edges(keys=True, data=True)][:250],
        }
    finally:
        conn.close()
