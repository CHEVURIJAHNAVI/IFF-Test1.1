"""Source-record lookup service for transactions, process orders, nodes, edges, and material details."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.schemas.models import (
    MaterialDetailResponse,
    MaterialLocation,
    MaterialSummary,
    SupportingRecordRow,
)
from app.services.data_loader import DatasetBundle
from app.services.graph_builder import ProductFlowGraph
from app.services.tracing_engine import filter_edge_records, parse_period_bounds, to_material_location


class SourceRecordService:
    """Provides detailed lookup across master data, transactions, process orders, and graph elements."""

    def list_materials(
        self,
        bundle: DatasetBundle,
        pfg: ProductFlowGraph,
        search: Optional[str] = None,
        material_type: Optional[str] = None,
        active_only: bool = False,
    ) -> List[MaterialSummary]:
        q = (search or "").strip().lower()
        mat_type = (material_type or "").strip().lower()
        locs_by_mat: Dict[str, List[MaterialLocation]] = {}
        for meta in pfg.nodes_meta.values():
            locs_by_mat.setdefault(meta["material_id"], []).append(to_material_location(meta, pfg))

        results: List[MaterialSummary] = []
        for row in bundle.raw_records.get("materials", []):
            mid = row["material_id"]
            mname = row["material_name"]
            mtype = row["material_type"]
            if mat_type and mat_type != "all" and mtype.lower() != mat_type:
                continue
            if q and q not in mid.lower() and q not in mname.lower():
                continue
            locs = sorted(locs_by_mat.get(mid, []), key=lambda l: (not l.is_active_in_flows, l.plant_id))
            is_active_flow = any(l.is_active_in_flows for l in locs)
            if active_only and not is_active_flow:
                continue
            results.append(
                MaterialSummary(
                    material_id=mid,
                    material_name=mname,
                    material_type=mtype,
                    material_group=row.get("material_group", ""),
                    base_uom=row.get("base_uom", "kg"),
                    active_status=row.get("active_status", "").lower() == "true",
                    is_active_in_flows=is_active_flow,
                    location_count=len(locs),
                    locations=locs,
                )
            )
        results.sort(key=lambda m: (not m.is_active_in_flows, m.material_id))
        return results

    def get_material_detail(
        self, bundle: DatasetBundle, pfg: ProductFlowGraph, material_id: str
    ) -> MaterialDetailResponse:
        mats = self.list_materials(bundle, pfg, search=None)
        mat = next((m for m in mats if m.material_id.upper() == material_id.upper()), None)
        if not mat:
            raise KeyError(f"Material not found: {material_id}")

        locs = mat.locations
        loc_ids = {l.node_id for l in locs}

        upstream: List[SupportingRecordRow] = []
        downstream: List[SupportingRecordRow] = []

        for eid, em in pfg.edges_meta.items():
            src_m = pfg.nodes_meta[em["source"]]
            dst_m = pfg.nodes_meta[em["target"]]
            rel_type = em["relationship_type"]
            sample = em["records"][0] if em["records"] else {}
            row_obj = SupportingRecordRow(
                row_id=eid,
                edge_id=eid,
                relationship_type=rel_type,
                from_material_id=src_m["material_id"],
                from_material_name=src_m["material_name"],
                from_location=f"{src_m['country_name']} · {src_m['plant_id']}",
                from_country=src_m["country_name"],
                to_material_id=dst_m["material_id"],
                to_material_name=dst_m["material_name"],
                to_location=f"{dst_m['country_name']} · {dst_m['plant_id']}",
                to_country=dst_m["country_name"],
                supporting_record_id=em["primary_record_id"],
                supporting_record_type=sample.get("record_type", rel_type),
                record_date=em.get("max_date"),
                quantity=em.get("total_quantity"),
                uom=em.get("uom", "kg"),
                status="Planned" if rel_type == "planned_bom" else "Recorded",
                source_table=sample.get("source_table", ""),
                details={"record_count": em["record_count"], "min_date": em.get("min_date"), "max_date": em.get("max_date")},
            )
            if em["target"] in loc_ids:
                upstream.append(row_obj)
            if em["source"] in loc_ids:
                downstream.append(row_obj)

        ic_transfers = [
            r for r in bundle.raw_records.get("intercompany_transactions", [])
            if r["material_id"] == mat.material_id
        ][:100]

        mfg_orders = []
        order_ids_seen = set()
        for mc in bundle.raw_records.get("material_consumption", []):
            if mc["input_material_id"] == mat.material_id and mc["process_order_id"] not in order_ids_seen:
                order_ids_seen.add(mc["process_order_id"])
                o = pfg.orders_by_id.get(mc["process_order_id"], {})
                mfg_orders.append({"role": "consumed_input", **o, "consumption": mc})
        for po in bundle.raw_records.get("production_output", []):
            if po["material_id"] == mat.material_id and po["process_order_id"] not in order_ids_seen:
                order_ids_seen.add(po["process_order_id"])
                o = pfg.orders_by_id.get(po["process_order_id"], {})
                mfg_orders.append({"role": "produced_output", **o, "output": po})
        mfg_orders = mfg_orders[:100]

        tp_history = [
            r for r in bundle.raw_records.get("transfer_price_history", [])
            if r["material_id"] == mat.material_id
        ]

        stats = {
            "countries": len({l.country_id for l in locs}),
            "entities": len({l.entity_id for l in locs}),
            "plants": len({l.plant_id for l in locs}),
            "related_records": len(ic_transfers) + len(mfg_orders),
        }

        return MaterialDetailResponse(
            material=mat,
            locations=locs,
            stats=stats,
            upstream_relationships=upstream,
            downstream_relationships=downstream,
            intercompany_transfers=ic_transfers,
            manufacturing_records=mfg_orders,
            transfer_price_history=tp_history,
        )

    def get_node_details(self, pfg: ProductFlowGraph, node_id: str) -> Dict[str, Any]:
        if node_id not in pfg.nodes_meta:
            raise KeyError(f"Graph node not found: {node_id}")
        meta = pfg.nodes_meta[node_id]
        loc = to_material_location(meta, pfg)
        supporting: List[Dict[str, Any]] = []
        for _, _, eid in list(pfg.graph.in_edges(node_id, keys=True)) + list(pfg.graph.out_edges(node_id, keys=True)):
            em = pfg.edges_meta[eid]
            for r in em["records"][:5]:
                supporting.append(
                    {
                        "edge_id": eid,
                        "relationship_type": em["relationship_type"],
                        "record_id": r["record_id"],
                        "date": r.get("date") or r.get("valid_from"),
                        "quantity": r.get("quantity"),
                        "uom": r.get("uom", "kg"),
                        "direction": "incoming" if em["target"] == node_id else "outgoing",
                    }
                )
        return {"node": loc.model_dump(), "supporting_records": supporting[:20]}

    def get_edge_details(self, pfg: ProductFlowGraph, edge_id: str) -> Dict[str, Any]:
        if edge_id not in pfg.edges_meta:
            raise KeyError(f"Graph edge not found: {edge_id}")
        em = pfg.edges_meta[edge_id]
        src_m = pfg.nodes_meta[em["source"]]
        dst_m = pfg.nodes_meta[em["target"]]
        return {
            "edge_id": edge_id,
            "relationship_type": em["relationship_type"],
            "source_node": src_m,
            "target_node": dst_m,
            "record_count": em["record_count"],
            "primary_record_id": em["primary_record_id"],
            "min_date": em.get("min_date"),
            "max_date": em.get("max_date"),
            "total_quantity": em.get("total_quantity"),
            "uom": em.get("uom"),
            "unit_transfer_prices": em.get("unit_transfer_prices", []),
            "currency": em.get("currency"),
            "bom_id": em.get("bom_id"),
            "bom_version": em.get("bom_version"),
            "records": em["records"][:50],
        }

    def get_edge_records_paginated(
        self,
        pfg: ProductFlowGraph,
        edge_id: str,
        offset: int = 0,
        limit: int = 50,
        reporting_period: str = "all",
        relationship_view: str = "combined",
    ) -> Dict[str, Any]:
        if edge_id not in pfg.edges_meta:
            raise KeyError(f"Graph edge not found: {edge_id}")
        em = pfg.edges_meta[edge_id]
        start_date, end_date, is_valid = parse_period_bounds(reporting_period)
        if not is_valid:
            filtered = []
        else:
            filtered = filter_edge_records(
                em,
                relationship_view=relationship_view,
                allowed_rel_types=None,
                start_date=start_date,
                end_date=end_date,
            )
        sliced = filtered[offset : offset + limit]
        return {
            "edge_id": edge_id,
            "relationship_type": em["relationship_type"],
            "total_records": len(filtered),
            "returned_records": len(sliced),
            "offset": offset,
            "limit": limit,
            "has_more": (offset + len(sliced)) < len(filtered),
            "records": sliced,
        }

    def get_transaction(self, bundle: DatasetBundle, pfg: ProductFlowGraph, txn_id: str) -> Dict[str, Any]:
        txn = pfg.transactions_by_id.get(txn_id)
        if not txn:
            raise KeyError(f"Transaction not found: {txn_id}")
        tp = next(
            (r for r in bundle.raw_records.get("transfer_price_history", []) if r["transfer_price_id"] == txn["transfer_price_id"]),
            None,
        )
        logistics = pfg.logistics_by_txn.get(txn_id)
        return {
            "transaction": txn,
            "transfer_price": tp,
            "logistics_customs": logistics,
            "source_table": "intercompany_transactions.csv",
        }

    def get_process_order(self, bundle: DatasetBundle, pfg: ProductFlowGraph, order_id: str) -> Dict[str, Any]:
        order = pfg.orders_by_id.get(order_id)
        if not order:
            raise KeyError(f"Process order not found: {order_id}")
        bom = next((r for r in bundle.raw_records.get("bom_headers", []) if r["bom_id"] == order["bom_id"]), None)
        return {
            "process_order": order,
            "bom_header": bom,
            "material_consumption": pfg.consumption_by_order.get(order_id, []),
            "production_output": pfg.output_by_order.get(order_id, []),
            "source_tables": ["process_orders.csv", "material_consumption.csv", "production_output.csv"],
        }


_source_record_singleton: Optional[SourceRecordService] = None


def get_source_record_service() -> SourceRecordService:
    global _source_record_singleton
    if _source_record_singleton is None:
        _source_record_singleton = SourceRecordService()
    return _source_record_singleton
