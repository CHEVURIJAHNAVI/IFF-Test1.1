"""NetworkX MultiDiGraph builder for material-entity-plant product flows."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from app.services.data_loader import DatasetBundle


def make_node_id(material_id: str, entity_id: str, plant_id: str) -> str:
    return f"{material_id}::{entity_id}::{plant_id}"


def make_edge_id(rel_type: str, src_node_id: str, dst_node_id: str) -> str:
    return f"{rel_type}::{src_node_id}->{dst_node_id}"


@dataclass
class ProductFlowGraph:
    """Cached NetworkX MultiDiGraph and supporting indexes for a dataset bundle."""

    mode: str
    graph: nx.MultiDiGraph
    nodes_meta: Dict[str, Dict[str, Any]]
    edges_meta: Dict[str, Dict[str, Any]]
    active_node_ids: Set[str]
    batch_forward_index: Dict[Tuple[str, str], List[Dict[str, Any]]] = field(default_factory=dict)
    orders_by_id: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    transactions_by_id: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    consumption_by_order: Dict[str, List[Dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))
    output_by_order: Dict[str, List[Dict[str, Any]]] = field(default_factory=lambda: defaultdict(list))
    logistics_by_txn: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    available_months: List[str] = field(default_factory=list)


class GraphBuilder:
    """Builds and caches material-location directed multigraphs."""

    def __init__(self) -> None:
        self._cache: Dict[str, ProductFlowGraph] = {}

    def clear_cache(self) -> None:
        self._cache.clear()

    def build(self, bundle: DatasetBundle, force_rebuild: bool = False) -> ProductFlowGraph:
        if not force_rebuild and bundle.mode in self._cache:
            return self._cache[bundle.mode]

        countries = {r["country_id"]: r for r in bundle.raw_records.get("countries", [])}
        entities = {r["entity_id"]: r for r in bundle.raw_records.get("entities", [])}
        plants = {r["plant_id"]: r for r in bundle.raw_records.get("plants", [])}
        materials = {r["material_id"]: r for r in bundle.raw_records.get("materials", [])}
        boms = {r["bom_id"]: r for r in bundle.raw_records.get("bom_headers", [])}
        orders = {r["process_order_id"]: r for r in bundle.raw_records.get("process_orders", [])}
        txns = {r["transaction_id"]: r for r in bundle.raw_records.get("intercompany_transactions", [])}
        logistics = {r["transaction_id"]: r for r in bundle.raw_records.get("logistics_customs_costs", [])}
        tp_windows_by_lane: Dict[Tuple[str, str, str], List[Dict[str, str]]] = defaultdict(list)
        for tp in bundle.raw_records.get("transfer_price_history", []):
            tp_windows_by_lane[(tp["material_id"], tp["seller_entity_id"], tp["buyer_entity_id"])].append(
                {
                    "transfer_price_id": tp["transfer_price_id"],
                    "valid_from": tp["valid_from"],
                    "valid_to": tp["valid_to"],
                    "unit_transfer_price": tp["unit_transfer_price"],
                    "currency": tp["currency"],
                }
            )

        mp_lookup: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for r in bundle.raw_records.get("material_plant_master", []):
            mp_lookup[(r["material_id"], r["plant_id"])] = r

        g = nx.MultiDiGraph()
        nodes_meta: Dict[str, Dict[str, Any]] = {}
        edges_meta: Dict[str, Dict[str, Any]] = {}
        active_node_ids: Set[str] = set()
        months: Set[str] = set()

        def ensure_node(material_id: str, plant_id: str, entity_id: Optional[str] = None, active: bool = False) -> Optional[str]:
            plant = plants.get(plant_id)
            mat = materials.get(material_id)
            if not plant or not mat:
                return None
            ent_id = entity_id or plant["entity_id"]
            ent = entities.get(ent_id)
            if not ent:
                return None
            c_id = ent["country_id"]
            ctry = countries.get(c_id, {})
            nid = make_node_id(material_id, ent_id, plant_id)
            if nid not in nodes_meta:
                mp = mp_lookup.get((material_id, plant_id), {})
                meta = {
                    "node_id": nid,
                    "material_id": material_id,
                    "material_name": mat["material_name"],
                    "material_type": mat["material_type"],
                    "material_group": mat.get("material_group", ""),
                    "uom": mat.get("base_uom", "kg"),
                    "entity_id": ent_id,
                    "entity_name": ent["entity_name"],
                    "plant_id": plant_id,
                    "plant_name": plant["plant_name"],
                    "plant_type": plant.get("plant_type", ""),
                    "country_id": c_id,
                    "country_name": ctry.get("country_name", c_id),
                    "region": ctry.get("region", ""),
                    "procurement_type": mp.get("procurement_type"),
                    "manufacturing_enabled": (
                        mp.get("manufacturing_enabled", "").lower() == "true"
                        if mp.get("manufacturing_enabled")
                        else None
                    ),
                    "is_active_in_flows": active,
                }
                nodes_meta[nid] = meta
                g.add_node(nid, **meta)
            if active:
                active_node_ids.add(nid)
                nodes_meta[nid]["is_active_in_flows"] = True
                g.nodes[nid]["is_active_in_flows"] = True
            return nid

        # Register master material-plant combinations first
        for r in bundle.raw_records.get("material_plant_master", []):
            ensure_node(r["material_id"], r["plant_id"], active=False)

        # Edge aggregation buckets keyed by edge_id
        edge_records: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        edge_headers: Dict[str, Dict[str, Any]] = {}

        def add_edge_record(
            rel_type: str,
            src_nid: str,
            dst_nid: str,
            record: Dict[str, Any],
            extra_header: Optional[Dict[str, Any]] = None,
        ) -> None:
            eid = make_edge_id(rel_type, src_nid, dst_nid)
            if eid not in edge_headers:
                src_m = nodes_meta[src_nid]
                dst_m = nodes_meta[dst_nid]
                edge_headers[eid] = {
                    "edge_id": eid,
                    "source": src_nid,
                    "target": dst_nid,
                    "relationship_type": rel_type,
                    "source_material_id": src_m["material_id"],
                    "source_material_name": src_m["material_name"],
                    "target_material_id": dst_m["material_id"],
                    "target_material_name": dst_m["material_name"],
                    "source_country_name": src_m["country_name"],
                    "target_country_name": dst_m["country_name"],
                    "source_plant_id": src_m["plant_id"],
                    "target_plant_id": dst_m["plant_id"],
                    "source_entity_id": src_m["entity_id"],
                    "target_entity_id": dst_m["entity_id"],
                    "uom": src_m["uom"],
                    **(extra_header or {}),
                }
            edge_records[eid].append(record)

        # Batch forward index: (plant_id, batch_id) -> list of downstream batch events
        batch_forward_index: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)

        # 1. Intercompany transfers (actual)
        for txn in txns.values():
            src_nid = ensure_node(txn["material_id"], txn["source_plant_id"], txn["seller_entity_id"], active=True)
            dst_nid = ensure_node(txn["material_id"], txn["destination_plant_id"], txn["buyer_entity_id"], active=True)
            if not src_nid or not dst_nid:
                continue
            t_date = txn["transaction_date"]
            if len(t_date) >= 7:
                months.add(t_date[:7])
            rec = {
                "record_id": txn["transaction_id"],
                "record_type": "intercompany_transaction",
                "source_table": "intercompany_transactions.csv",
                "date": t_date,
                "shipment_date": txn["shipment_date"],
                "receipt_date": txn["receipt_date"],
                "quantity": float(txn["quantity"]),
                "uom": txn["uom"],
                "transfer_price_id": txn["transfer_price_id"],
                "unit_transfer_price": float(txn["unit_transfer_price"]),
                "currency": txn["transaction_currency"],
                "transaction_amount": float(txn["transaction_amount"]),
                "status": txn["transaction_status"],
                "source_batch_id": txn["source_batch_id"],
                "destination_batch_id": txn["destination_batch_id"],
            }
            add_edge_record("intercompany_transfer", src_nid, dst_nid, rec)
            batch_forward_index[(txn["source_plant_id"], txn["source_batch_id"])].append(
                {
                    "type": "intercompany_transfer",
                    "edge_id": make_edge_id("intercompany_transfer", src_nid, dst_nid),
                    "record_id": txn["transaction_id"],
                    "date": t_date,
                    "next_plant_id": txn["destination_plant_id"],
                    "next_batch_id": txn["destination_batch_id"],
                    "next_node_id": dst_nid,
                    "transfer_price_id": txn["transfer_price_id"],
                }
            )

        # 2. Manufacturing transformations (actual: material_consumption + production_output joined by process_order_id)
        cons_by_order: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for mc in bundle.raw_records.get("material_consumption", []):
            cons_by_order[mc["process_order_id"]].append(mc)

        out_by_order: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for po in bundle.raw_records.get("production_output", []):
            out_by_order[po["process_order_id"]].append(po)

        for order_id, order in orders.items():
            inputs = cons_by_order.get(order_id, [])
            outputs = out_by_order.get(order_id, [])
            for out_row in outputs:
                dst_nid = ensure_node(out_row["material_id"], out_row["plant_id"], order["entity_id"], active=True)
                if not dst_nid:
                    continue
                p_date = out_row["production_date"]
                if len(p_date) >= 7:
                    months.add(p_date[:7])
                for in_row in inputs:
                    src_nid = ensure_node(in_row["input_material_id"], in_row["plant_id"], order["entity_id"], active=True)
                    if not src_nid:
                        continue
                    rec = {
                        "record_id": order_id,
                        "record_type": "process_order",
                        "source_table": "material_consumption.csv + production_output.csv",
                        "date": p_date,
                        "consumption_id": in_row["consumption_id"],
                        "production_output_id": out_row["production_output_id"],
                        "bom_id": order["bom_id"],
                        "quantity": float(in_row["actual_quantity"]),
                        "planned_quantity": float(in_row["planned_quantity"]),
                        "output_quantity": float(out_row["actual_output_quantity"]),
                        "uom": in_row["uom"],
                        "input_batch_id": in_row["inventory_batch_id"],
                        "output_batch_id": out_row["output_batch_id"],
                        "status": order["order_status"],
                        "yield_percentage": float(out_row.get("yield_percentage", 100)),
                    }
                    add_edge_record("manufacturing", src_nid, dst_nid, rec)
                    batch_forward_index[(in_row["plant_id"], in_row["inventory_batch_id"])].append(
                        {
                            "type": "manufacturing",
                            "edge_id": make_edge_id("manufacturing", src_nid, dst_nid),
                            "record_id": order_id,
                            "date": p_date,
                            "next_plant_id": out_row["plant_id"],
                            "next_batch_id": out_row["output_batch_id"],
                            "next_node_id": dst_nid,
                        }
                    )

        # 3. Planned BOM dependencies (planned_bom)
        for comp in bundle.raw_records.get("bom_components", []):
            hdr = boms.get(comp["bom_id"])
            if not hdr:
                continue
            src_nid = ensure_node(comp["component_material_id"], hdr["plant_id"], active=False)
            dst_nid = ensure_node(hdr["parent_material_id"], hdr["plant_id"], active=False)
            if not src_nid or not dst_nid:
                continue
            rec = {
                "record_id": hdr["bom_id"],
                "bom_component_id": comp["bom_component_id"],
                "record_type": "planned_bom",
                "source_table": "bom_headers.csv + bom_components.csv",
                "valid_from": hdr["valid_from"],
                "valid_to": hdr["valid_to"],
                "bom_version": hdr["bom_version"],
                "quantity": float(comp["required_quantity"]),
                "output_quantity": float(hdr["base_output_quantity"]),
                "uom": comp["component_uom"],
                "status": "Active BOM" if hdr.get("active_status", "").lower() == "true" else "Inactive BOM",
            }
            add_edge_record(
                "planned_bom",
                src_nid,
                dst_nid,
                rec,
                extra_header={"bom_id": hdr["bom_id"], "bom_version": hdr["bom_version"]},
            )

        # Finalize edges in NetworkX MultiDiGraph
        for eid, hdr in edge_headers.items():
            recs = edge_records[eid]
            rel_type = hdr["relationship_type"]
            dates = [r.get("date") for r in recs if r.get("date")]
            prices = sorted({r["unit_transfer_price"] for r in recs if r.get("unit_transfer_price") is not None})
            currencies = sorted({r["currency"] for r in recs if r.get("currency")})
            total_qty = sum(r.get("quantity", 0.0) for r in recs)
            meta = {
                **hdr,
                "records": recs,
                "tp_windows": tp_windows_by_lane.get(
                    (hdr["source_material_id"], hdr["source_entity_id"], hdr["target_entity_id"]),
                    [],
                )
                if rel_type == "intercompany_transfer"
                else [],
                "record_count": len(recs),
                "primary_record_id": recs[0]["record_id"],
                "supporting_record_ids": [r["record_id"] for r in recs],
                "min_date": min(dates) if dates else recs[0].get("valid_from"),
                "max_date": max(dates) if dates else recs[0].get("valid_to"),
                "total_quantity": round(total_qty, 4),
                "unit_transfer_prices": prices,
                "currency": currencies[0] if currencies else None,
                "is_planned_only": rel_type == "planned_bom",
            }
            edges_meta[eid] = meta
            g.add_edge(hdr["source"], hdr["target"], key=eid, **meta)

        built = ProductFlowGraph(
            mode=bundle.mode,
            graph=g,
            nodes_meta=nodes_meta,
            edges_meta=edges_meta,
            active_node_ids=active_node_ids,
            batch_forward_index=batch_forward_index,
            orders_by_id=orders,
            transactions_by_id=txns,
            consumption_by_order=cons_by_order,
            output_by_order=out_by_order,
            logistics_by_txn=logistics,
            available_months=sorted(months),
        )
        self._cache[bundle.mode] = built
        return built


_graph_builder_singleton: Optional[GraphBuilder] = None


def get_graph_builder() -> GraphBuilder:
    global _graph_builder_singleton
    if _graph_builder_singleton is None:
        _graph_builder_singleton = GraphBuilder()
    return _graph_builder_singleton
