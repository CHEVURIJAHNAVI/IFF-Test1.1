"""Transfer-price dependency impact identification service."""

from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any, Dict, List, Optional, Set, Tuple

from app.schemas.models import (
    AffectedProductRow,
    GraphEdge,
    GraphNode,
    ImpactAnalysisRequest,
    ImpactAnalysisResponse,
    SupportingRecordRow,
    TraceSummary,
    TransferPriceEvent,
)
from app.services.data_loader import DatasetBundle
from app.services.graph_builder import ProductFlowGraph, make_edge_id, make_node_id
from app.services.tracing_engine import (
    LABEL_BY_REL,
    compute_path_stage_metrics,
    filter_edge_records,
    resolve_period_bounds,
)


class ImpactAnalyzer:
    """Identifies potentially affected downstream products for a transfer-price change."""

    def list_transfer_price_events(
        self, bundle: DatasetBundle, pfg: ProductFlowGraph
    ) -> List[TransferPriceEvent]:
        countries = {r["country_id"]: r for r in bundle.raw_records.get("countries", [])}
        entities = {r["entity_id"]: r for r in bundle.raw_records.get("entities", [])}
        plants = {r["plant_id"]: r for r in bundle.raw_records.get("plants", [])}
        materials = {r["material_id"]: r for r in bundle.raw_records.get("materials", [])}
        txns = bundle.raw_records.get("intercompany_transactions", [])

        # Map (material, seller, buyer) -> observed plants
        lane_plants: Dict[Tuple[str, str, str], Tuple[str, str]] = {}
        txn_counts_by_tp: Dict[str, int] = defaultdict(int)
        for txn in txns:
            txn_counts_by_tp[txn["transfer_price_id"]] += 1
            lane_plants[(txn["material_id"], txn["seller_entity_id"], txn["buyer_entity_id"])] = (
                txn["source_plant_id"],
                txn["destination_plant_id"],
            )

        # Group TP history by lane and sort chronologically
        by_lane: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
        for tp in bundle.raw_records.get("transfer_price_history", []):
            by_lane[(tp["material_id"], tp["seller_entity_id"], tp["buyer_entity_id"])].append(tp)

        events: List[TransferPriceEvent] = []
        for lane, rows in by_lane.items():
            rows.sort(key=lambda r: r["valid_from"])
            mat_id, seller_id, buyer_id = lane
            mat = materials.get(mat_id, {})
            seller = entities.get(seller_id, {})
            buyer = entities.get(buyer_id, {})
            src_pid, dst_pid = lane_plants.get(lane, (None, None))
            src_c = countries.get(seller.get("country_id", ""), {})
            dst_c = countries.get(buyer.get("country_id", ""), {})

            for idx, row in enumerate(rows):
                prev_row = rows[idx - 1] if idx > 0 else None
                curr_price = float(row["unit_transfer_price"])
                prev_price = float(prev_row["unit_transfer_price"]) if prev_row else None
                has_change = prev_price is not None and abs(curr_price - prev_price) > 1e-9
                delta = round(curr_price - prev_price, 4) if prev_price is not None else None
                delta_pct = (
                    round((delta / prev_price) * 100, 2)
                    if (delta is not None and prev_price)
                    else None
                )
                events.append(
                    TransferPriceEvent(
                        event_id=row["transfer_price_id"],
                        transfer_price_id=row["transfer_price_id"],
                        previous_transfer_price_id=prev_row["transfer_price_id"] if prev_row else None,
                        material_id=mat_id,
                        material_name=mat.get("material_name", mat_id),
                        seller_entity_id=seller_id,
                        seller_entity_name=seller.get("entity_name", seller_id),
                        buyer_entity_id=buyer_id,
                        buyer_entity_name=buyer.get("entity_name", buyer_id),
                        source_plant_id=src_pid,
                        source_plant_name=plants.get(src_pid, {}).get("plant_name") if src_pid else None,
                        destination_plant_id=dst_pid,
                        destination_plant_name=plants.get(dst_pid, {}).get("plant_name") if dst_pid else None,
                        source_country_id=seller.get("country_id", ""),
                        source_country_name=src_c.get("country_name", seller.get("country_id", "")),
                        destination_country_id=buyer.get("country_id", ""),
                        destination_country_name=dst_c.get("country_name", buyer.get("country_id", "")),
                        previous_price=prev_price,
                        current_price=curr_price,
                        price_delta=delta,
                        price_delta_pct=delta_pct,
                        currency=row["currency"],
                        effective_date=row["valid_from"],
                        valid_to=row["valid_to"],
                        price_change_reason=row.get("price_change_reason", ""),
                        has_price_change=has_change,
                        matching_transactions_count=txn_counts_by_tp.get(row["transfer_price_id"], 0),
                    )
                )

        # Put actual price-change events first, sorted by effective_date desc (or RM001 Apr change first)
        events.sort(key=lambda e: (not e.has_price_change, e.material_id, e.effective_date))
        return events

    def analyze(
        self,
        bundle: DatasetBundle,
        pfg: ProductFlowGraph,
        request: ImpactAnalysisRequest,
    ) -> ImpactAnalysisResponse:
        t0 = time.perf_counter()
        events = {e.transfer_price_id: e for e in self.list_transfer_price_events(bundle, pfg)}
        if request.transfer_price_id not in events:
            raise ValueError(f"Unknown transfer_price_id: {request.transfer_price_id}")

        event = events[request.transfer_price_id]
        eff_date = request.effective_date or event.effective_date
        period_start, period_end = resolve_period_bounds(request.reporting_period)
        # Ensure we never look before effective_date
        effective_start = eff_date
        if period_start and period_start > effective_start:
            effective_start = period_start

        src_plant = request.source_plant_id or event.source_plant_id
        dst_plant = request.destination_plant_id or event.destination_plant_id
        seller_id = request.seller_entity_id or event.seller_entity_id
        buyer_id = request.buyer_entity_id or event.buyer_entity_id
        mat_id = request.material_id or event.material_id

        warnings: List[str] = []
        if not src_plant or not dst_plant:
            raise ValueError("Source and destination plants could not be resolved for this transfer-price event.")

        src_nid = make_node_id(mat_id, seller_id, src_plant)
        dst_nid = make_node_id(mat_id, buyer_id, dst_plant)
        if src_nid not in pfg.nodes_meta or dst_nid not in pfg.nodes_meta:
            raise ValueError(f"Transfer lane {src_nid} -> {dst_nid} not found in product network.")

        trigger_eid = make_edge_id("intercompany_transfer", src_nid, dst_nid)
        trigger_edge_meta = pfg.edges_meta.get(trigger_eid)
        if not trigger_edge_meta:
            raise ValueError(f"No intercompany transfer relationship exists on {trigger_eid}.")

        # Find transactions matching this transfer-price window (>= effective_start and <= valid_to/period_end)
        end_bound = event.valid_to
        if period_end and period_end < end_bound:
            end_bound = period_end

        trigger_records = [
            r
            for r in trigger_edge_meta["records"]
            if effective_start <= r["date"] <= end_bound
            and (
                r["transfer_price_id"] == event.transfer_price_id
                or request.effective_date is not None
            )
        ]

        earliest_receipt_date: Optional[str] = None
        batch_linked_nodes: Set[str] = set()
        batch_linked_edges: Set[str] = set()
        if trigger_records:
            earliest_receipt_date = min(r["receipt_date"] for r in trigger_records)
            # Propagate batch lineage forward from destination batches of affected transactions
            batch_queue = deque(
                (dst_plant, r["destination_batch_id"])
                for r in trigger_records
                if r.get("destination_batch_id")
            )
            seen_batches: Set[Tuple[str, str]] = set(batch_queue)
            batch_linked_nodes.add(dst_nid)
            while batch_queue:
                b_plant, b_id = batch_queue.popleft()
                for bev in pfg.batch_forward_index.get((b_plant, b_id), []):
                    if bev["date"] < earliest_receipt_date:
                        continue
                    if period_end and bev["date"] > period_end:
                        continue
                    batch_linked_edges.add(bev["edge_id"])
                    batch_linked_nodes.add(bev["next_node_id"])
                    nxt_key = (bev["next_plant_id"], bev["next_batch_id"])
                    if nxt_key not in seen_batches:
                        seen_batches.add(nxt_key)
                        batch_queue.append(nxt_key)
        else:
            warnings.append(
                f"No recorded intercompany transactions exist for {event.transfer_price_id} ({mat_id}, {seller_id}->{buyer_id}) in the selected period ({effective_start} to {end_bound}). Downstream paths reflect planned BOM / structural exposure only."
            )

        # Traverse downstream from dst_nid, keeping chronological order for actual events
        visited_nodes: Dict[str, int] = {src_nid: 0, dst_nid: 1}
        collected_edges: Dict[str, Tuple[Dict[str, Any], List[Dict[str, Any]]]] = {}
        if trigger_records:
            collected_edges[trigger_eid] = (trigger_edge_meta, trigger_records)
        else:
            # Keep structural trigger edge with latest lane metadata marked planned/potential
            collected_edges[trigger_eid] = (trigger_edge_meta, [])

        # BFS downstream from dst_nid
        # Track earliest date a node can be impacted by this price change
        node_earliest_date: Dict[str, str] = {
            dst_nid: earliest_receipt_date or effective_start
        }
        queue = deque([(dst_nid, 1)])
        seen_bfs: Set[str] = {src_nid, dst_nid}

        while queue:
            curr, depth = queue.popleft()
            if depth >= request.max_depth:
                continue
            curr_earliest = node_earliest_date.get(curr, effective_start)
            for u, v, eid in pfg.graph.out_edges(curr, keys=True):
                em = pfg.edges_meta[eid]
                rel_type = em["relationship_type"]
                if request.relationship_view == "actual" and rel_type == "planned_bom":
                    continue
                if request.relationship_view == "planned" and rel_type not in ("planned_bom", "intercompany_transfer"):
                    continue

                if rel_type == "planned_bom":
                    recs = filter_edge_records(
                        em,
                        relationship_view=request.relationship_view,
                        allowed_rel_types=None,
                        start_date=effective_start,
                        end_date=period_end,
                    )
                else:
                    # Actual transfer or manufacturing: only events occurring on or after curr_earliest
                    # AND only if trigger_records actually occurred!
                    if not trigger_records:
                        recs = []
                    else:
                        recs = filter_edge_records(
                            em,
                            relationship_view=request.relationship_view,
                            allowed_rel_types=None,
                            start_date=curr_earliest,
                            end_date=period_end,
                        )

                if not recs:
                    continue

                collected_edges[eid] = (em, recs)
                if rel_type != "planned_bom":
                    nxt_date = min(r.get("receipt_date") or r.get("date") for r in recs)
                    if v not in node_earliest_date or nxt_date < node_earliest_date[v]:
                        node_earliest_date[v] = nxt_date
                elif v not in node_earliest_date:
                    node_earliest_date[v] = curr_earliest

                if v not in visited_nodes:
                    visited_nodes[v] = depth + 1
                if v not in seen_bfs:
                    seen_bfs.add(v)
                    queue.append((v, depth + 1))

        # Check intermediate fixed-price caveat
        if any(
            em["relationship_type"] == "intercompany_transfer" and em["source"] != src_nid
            for em, _ in collected_edges.values()
        ):
            warnings.append(
                "Note: Downstream intermediate transfer prices (e.g. IM001) are fixed in transfer_price_history.csv across periods; downstream entities face structural/cost exposure rather than automatic IM purchase-price changes in the synthetic ledger."
            )

        # Build GraphNodes
        graph_nodes: List[GraphNode] = []
        for nid, lvl in visited_nodes.items():
            m = pfg.nodes_meta[nid]
            in_cnt = sum(1 for em, _ in collected_edges.values() if em["target"] == nid)
            out_cnt = sum(1 for em, _ in collected_edges.values() if em["source"] == nid)
            ic_cnt = sum(
                len(recs)
                for em, recs in collected_edges.values()
                if (em["source"] == nid or em["target"] == nid)
                and em["relationship_type"] == "intercompany_transfer"
            )
            graph_nodes.append(
                GraphNode(
                    node_id=nid,
                    material_id=m["material_id"],
                    material_name=m["material_name"],
                    material_type=m["material_type"],
                    entity_id=m["entity_id"],
                    entity_name=m["entity_name"],
                    plant_id=m["plant_id"],
                    plant_name=m["plant_name"],
                    plant_type=m["plant_type"],
                    country_id=m["country_id"],
                    country_name=m["country_name"],
                    region=m["region"],
                    uom=m["uom"],
                    stage_level=lvl,
                    is_origin=(nid == src_nid),
                    is_selected=(nid == dst_nid),
                    is_active_in_flows=m["is_active_in_flows"],
                    upstream_links=in_cnt,
                    downstream_links=out_cnt,
                    ic_transfers=ic_cnt,
                )
            )
        graph_nodes.sort(key=lambda n: (n.stage_level, n.country_id, n.material_id))

        # Build GraphEdges & SupportingRecords
        graph_edges: List[GraphEdge] = []
        supporting_rows: List[SupportingRecordRow] = []
        for eid, (em, recs) in collected_edges.items():
            rel_type = em["relationship_type"]
            exp_cls = (
                "batch_linked"
                if eid in batch_linked_edges or (eid == trigger_eid and bool(trigger_records))
                else ("planned_only" if (rel_type == "planned_bom" or not recs) else "recorded")
            )
            dates = [r.get("date") for r in recs if r.get("date")]
            prices = sorted({r["unit_transfer_price"] for r in recs if r.get("unit_transfer_price") is not None})
            currencies = sorted({r["currency"] for r in recs if r.get("currency")})
            total_qty = sum(r.get("quantity", 0.0) for r in recs)
            rec_ids = list(dict.fromkeys(r["record_id"] for r in recs)) if recs else [em["primary_record_id"]]
            returned_ids = rec_ids[:25]

            graph_edges.append(
                GraphEdge(
                    edge_id=eid,
                    source=em["source"],
                    target=em["target"],
                    relationship_type=rel_type,
                    label=LABEL_BY_REL[rel_type],
                    source_material_id=em["source_material_id"],
                    source_material_name=em["source_material_name"],
                    target_material_id=em["target_material_id"],
                    target_material_name=em["target_material_name"],
                    source_country_name=em["source_country_name"],
                    target_country_name=em["target_country_name"],
                    source_plant_id=em["source_plant_id"],
                    target_plant_id=em["target_plant_id"],
                    source_entity_id=em["source_entity_id"],
                    target_entity_id=em["target_entity_id"],
                    record_count=len(recs),
                    primary_record_id=rec_ids[0],
                    supporting_record_ids=returned_ids,
                    total_supporting_records=len(recs),
                    returned_supporting_records=len(returned_ids),
                    records_truncated=len(rec_ids) > len(returned_ids) or len(recs) > 30,
                    min_date=min(dates) if dates else em.get("min_date"),
                    max_date=max(dates) if dates else em.get("max_date"),
                    total_quantity=round(total_qty, 4),
                    uom=em["uom"],
                    unit_transfer_prices=prices,
                    currency=currencies[0] if currencies else em.get("currency"),
                    bom_id=em.get("bom_id"),
                    bom_version=em.get("bom_version"),
                    is_planned_only=(exp_cls == "planned_only"),
                    exposure_classification=exp_cls,  # type: ignore[arg-type]
                )
            )

            src_m = pfg.nodes_meta[em["source"]]
            dst_m = pfg.nodes_meta[em["target"]]
            for idx, r in enumerate(recs[:30]):
                supporting_rows.append(
                    SupportingRecordRow(
                        row_id=f"{eid}::{r['record_id']}::{idx}",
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
                        supporting_record_id=r["record_id"],
                        supporting_record_type=r["record_type"],
                        record_date=r.get("date") or r.get("valid_from"),
                        quantity=r.get("quantity"),
                        uom=r.get("uom", "kg"),
                        status="Planned" if rel_type == "planned_bom" else "Recorded",
                        source_table=r["source_table"],
                        details=r,
                    )
                )

        # Build AffectedProductRows for all downstream nodes beyond src_nid/dst_nid (or include dst_nid if needed; list products manufactured/received downstream)
        affected_rows: List[AffectedProductRow] = []
        # Shortest path per node from dst_nid within collected_edges
        path_by_node: Dict[str, Tuple[List[str], List[str]]] = {dst_nid: ([src_nid, dst_nid], [trigger_eid])}
        p_queue = deque([dst_nid])
        edges_by_src: Dict[str, List[GraphEdge]] = defaultdict(list)
        for ge in graph_edges:
            edges_by_src[ge.source].append(ge)

        while p_queue:
            curr = p_queue.popleft()
            c_nodes, c_edges = path_by_node[curr]
            for ge in edges_by_src.get(curr, []):
                if ge.target not in path_by_node:
                    path_by_node[ge.target] = (c_nodes + [ge.target], c_edges + [ge.edge_id])
                    p_queue.append(ge.target)

        exposure_summary = {"batch_linked": 0, "recorded_and_bom": 0, "recorded_only": 0, "planned_only": 0}
        for nid, (p_nodes, p_edges) in path_by_node.items():
            if nid in (src_nid, dst_nid):
                continue
            m = pfg.nodes_meta[nid]
            # Check what edge types hit nid
            incoming_to_nid = [ge for ge in graph_edges if ge.target == nid]
            has_actual = any(ge.relationship_type != "planned_bom" and ge.record_count > 0 for ge in incoming_to_nid)
            has_bom = any(ge.relationship_type == "planned_bom" for ge in incoming_to_nid)
            is_batch = nid in batch_linked_nodes

            if is_batch and has_actual:
                exp_type = "batch_linked"
                ev_label = "Confirmed batch-linked + BOM" if has_bom else "Confirmed batch-linked"
            elif has_actual and has_bom:
                exp_type = "recorded_and_bom"
                ev_label = "Potential (chronological + BOM)"
            elif has_actual:
                exp_type = "recorded_only"
                ev_label = "Potential (chronological, unlinked batch)"
            else:
                exp_type = "planned_only"
                ev_label = "Planned BOM only"

            exposure_summary[exp_type] += 1
            supp_ids: List[str] = []
            for eid in p_edges:
                if eid in collected_edges:
                    _, recs = collected_edges[eid]
                    for r in recs[:3]:
                        if r["record_id"] not in supp_ids:
                            supp_ids.append(r["record_id"])

            path_str = " → ".join(
                dict.fromkeys(pfg.nodes_meta[pn]["material_id"] for pn in p_nodes)
            )
            affected_rows.append(
                AffectedProductRow(
                    node_id=nid,
                    material_id=m["material_id"],
                    material_name=m["material_name"],
                    material_type=m["material_type"],
                    country_id=m["country_id"],
                    country_name=m["country_name"],
                    entity_id=m["entity_id"],
                    entity_name=m["entity_name"],
                    plant_id=m["plant_id"],
                    plant_name=m["plant_name"],
                    dependency_path=path_str,
                    path_node_ids=p_nodes,
                    path_edge_ids=p_edges,
                    level=len(p_nodes) - 1,
                    exposure_type=exp_type,  # type: ignore[arg-type]
                    evidence_label=ev_label,
                    supporting_record_ids=supp_ids,
                )
            )

        affected_rows.sort(key=lambda r: (r.level, r.material_id, r.country_id))

        max_mfg_stages, max_rel_depth = compute_path_stage_metrics(
            graph_nodes, graph_edges, start_nid=src_nid, direction="forward"
        )
        summary = TraceSummary(
            countries=len({n.country_id for n in graph_nodes}),
            entities=len({n.entity_id for n in graph_nodes}),
            plants=len({n.plant_id for n in graph_nodes}),
            raw_materials=len({n.material_id for n in graph_nodes if n.material_type == "raw material"}),
            intermediates=len({n.material_id for n in graph_nodes if n.material_type == "intermediate product"}),
            finished_products=len({n.material_id for n in graph_nodes if n.material_type == "finished product"}),
            manufacturing_levels=max_mfg_stages,
            max_relationship_depth=max_rel_depth,
            total_nodes=len(graph_nodes),
            total_edges=len(graph_edges),
            ic_transfers=sum(1 for e in graph_edges if e.relationship_type == "intercompany_transfer"),
            manufacturing_relationships=sum(1 for e in graph_edges if e.relationship_type == "manufacturing"),
            planned_bom_relationships=sum(1 for e in graph_edges if e.relationship_type == "planned_bom"),
        )

        trace_granularity = (
            "batch_linked_exposure" if exposure_summary["batch_linked"] > 0 else "material_location_dependency"
        )
        scope_note = (
            "This analysis identifies potentially affected product relationships starting on or after "
            f"{effective_start} (pre-change production is excluded). Confirmed batch-linked paths require "
            "matching transfer-to-consumption batch IDs; chronological paths without batch match are labeled "
            "as potential dependency exposure. Monetary cost and country profitability belong to P05 and P03."
        )
        elapsed = round((time.perf_counter() - t0) * 1000, 2)

        return ImpactAnalysisResponse(
            event=event,
            applied_filters=request.model_dump(),
            summary=summary,
            affected_products=affected_rows,
            nodes=graph_nodes,
            edges=graph_edges,
            supporting_records=supporting_rows,
            warnings=warnings,
            scope_note=scope_note,
            trace_granularity=trace_granularity,  # type: ignore[arg-type]
            exposure_summary=exposure_summary,
            query_time_ms=elapsed,
        )


_impact_singleton: Optional[ImpactAnalyzer] = None


def get_impact_analyzer() -> ImpactAnalyzer:
    global _impact_singleton
    if _impact_singleton is None:
        _impact_singleton = ImpactAnalyzer()
    return _impact_singleton
