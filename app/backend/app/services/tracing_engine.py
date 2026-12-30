"""Cycle-safe forward, backward, and bidirectional tracing engine."""

from __future__ import annotations

import time
from collections import deque
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from app.schemas.models import (
    DependencyPath,
    GraphEdge,
    GraphNode,
    MaterialLocation,
    SupportingRecordRow,
    TraceRequest,
    TraceResponse,
    TraceSummary,
)
from app.services.graph_builder import ProductFlowGraph

LABEL_BY_REL = {
    "intercompany_transfer": "IC transfer",
    "manufacturing": "Manufacturing",
    "planned_bom": "Planned BOM",
}


def parse_period_bounds(period: Optional[str]) -> Tuple[Optional[str], Optional[str], bool]:
    """Parse reporting period into (start_date, end_date, is_valid)."""
    if not period or period.lower() in ("all", "fy 2026", "all 2026", "fy2026"):
        return None, None, True
    p = period.strip()
    if len(p) == 7 and p[4] == "-" and p[:4].isdigit() and p[5:].isdigit():
        m = int(p[5:])
        if 1 <= m <= 12:
            return f"{p}-01", f"{p}-31", True
        return None, None, False
    if ".." in p:
        parts = [x.strip() for x in p.split("..", 1)]
        if len(parts) == 2 and len(parts[0]) == 10 and len(parts[1]) == 10 and parts[0] <= parts[1]:
            return parts[0], parts[1], True
        return None, None, False
    if p in ("Q1 2026", "2026-Q1"):
        return "2026-01-01", "2026-03-31", True
    if p in ("Q2 2026", "2026-Q2"):
        return "2026-04-01", "2026-06-30", True
    if p in ("Q3 2026", "2026-Q3"):
        return "2026-07-01", "2026-09-30", True
    if p in ("Q4 2026", "2026-Q4"):
        return "2026-10-01", "2026-12-31", True
    if p in ("H1 2026", "2026-H1"):
        return "2026-01-01", "2026-06-30", True
    if p in ("H2 2026", "2026-H2"):
        return "2026-07-01", "2026-12-31", True
    month_map = {
        "jan": "01", "feb": "02", "mar": "03", "apr": "04",
        "may": "05", "jun": "06", "jul": "07", "aug": "08",
        "sep": "09", "oct": "10", "nov": "11", "dec": "12",
    }
    parts = p.lower().split()
    if len(parts) == 2 and parts[0][:3] in month_map and parts[1].isdigit() and len(parts[1]) == 4:
        ym = f"{parts[1]}-{month_map[parts[0][:3]]}"
        return f"{ym}-01", f"{ym}-31", True
    return None, None, False


def resolve_period_bounds(period: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Convert reporting period selector into inclusive ISO date bounds."""
    s, e, _ = parse_period_bounds(period)
    return s, e


def filter_edge_records(
    edge_meta: Dict[str, Any],
    relationship_view: str,
    allowed_rel_types: Optional[Set[str]],
    start_date: Optional[str],
    end_date: Optional[str],
    min_effective_date: Optional[str] = None,
    max_effective_date: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Return supporting records on an edge that satisfy view, type, and chronological filters."""
    rel_type = edge_meta["relationship_type"]
    if allowed_rel_types and rel_type not in allowed_rel_types:
        return []
    if relationship_view == "actual" and rel_type == "planned_bom":
        return []
    if relationship_view == "planned":
        if rel_type == "manufacturing":
            return []
        if rel_type == "intercompany_transfer":
            # Planned view uses documented transfer-price sourcing lanes regardless of transaction presence
            tp_windows = edge_meta.get("tp_windows") or []
            if tp_windows:
                planned_lanes = []
                for w in tp_windows:
                    vf = w.get("valid_from", "0000-01-01")
                    vt = w.get("valid_to", "9999-12-31")
                    if start_date and vt < start_date:
                        continue
                    if end_date and vf > end_date:
                        continue
                    planned_lanes.append(
                        {
                            "record_id": w["transfer_price_id"],
                            "record_type": "inferred_tp_sourcing",
                            "source_table": "transfer_price_history.csv",
                            "valid_from": vf,
                            "valid_to": vt,
                            "unit_transfer_price": float(w["unit_transfer_price"]),
                            "currency": w["currency"],
                            "uom": edge_meta.get("uom", "kg"),
                            "status": "Inferred (TP-based)",
                        }
                    )
                return planned_lanes

    records = edge_meta["records"]
    if rel_type == "planned_bom":
        out = []
        for r in records:
            vf = r.get("valid_from", "0000-01-01")
            vt = r.get("valid_to", "9999-12-31")
            if start_date and vt < start_date:
                continue
            if end_date and vf > end_date:
                continue
            out.append(r)
        return out

    eff_start = start_date
    if min_effective_date and (not eff_start or min_effective_date > eff_start):
        eff_start = min_effective_date

    eff_end = end_date
    if max_effective_date and (not eff_end or max_effective_date < eff_end):
        eff_end = max_effective_date

    filtered = []
    for r in records:
        d = r.get("date", "")
        if eff_start and d < eff_start:
            continue
        if eff_end and d > eff_end:
            continue
        filtered.append(r)
    return filtered


def to_material_location(meta: Dict[str, Any], pfg: ProductFlowGraph) -> MaterialLocation:
    nid = meta["node_id"]
    in_edges = list(pfg.graph.in_edges(nid, keys=True))
    out_edges = list(pfg.graph.out_edges(nid, keys=True))
    ic_count = sum(
        1 for _, _, k in (in_edges + out_edges)
        if pfg.edges_meta[k]["relationship_type"] == "intercompany_transfer"
    )
    mfg_count = sum(
        1 for _, _, k in (in_edges + out_edges)
        if pfg.edges_meta[k]["relationship_type"] == "manufacturing"
    )
    return MaterialLocation(
        node_id=nid,
        material_id=meta["material_id"],
        material_name=meta["material_name"],
        material_type=meta["material_type"],
        entity_id=meta["entity_id"],
        entity_name=meta["entity_name"],
        plant_id=meta["plant_id"],
        plant_name=meta["plant_name"],
        plant_type=meta["plant_type"],
        country_id=meta["country_id"],
        country_name=meta["country_name"],
        region=meta["region"],
        uom=meta["uom"],
        procurement_type=meta.get("procurement_type"),
        manufacturing_enabled=meta.get("manufacturing_enabled"),
        is_active_in_flows=meta.get("is_active_in_flows", False),
        upstream_count=len(in_edges),
        downstream_count=len(out_edges),
        transfer_count=ic_count,
        manufacturing_count=mfg_count,
    )


def compute_path_stage_metrics(
    graph_nodes: List[GraphNode],
    graph_edges: List[GraphEdge],
    start_nid: Optional[str] = None,
    direction: str = "forward",
) -> Tuple[int, int]:
    """Compute (max_manufacturing_stages, max_relationship_depth) across valid simple paths.

    Intercompany transfers contribute 0 to manufacturing stages and 1 to relationship depth.
    Parallel manufacturing and planned_bom edges on the same (source, target) pair count as 1 stage.
    """
    if not graph_edges:
        return 0, 0

    pair_is_mfg: Dict[Tuple[str, str], int] = {}
    adj_fwd: Dict[str, List[str]] = {}
    adj_bwd: Dict[str, List[str]] = {}
    in_deg: Dict[str, int] = {n.node_id: 0 for n in graph_nodes}

    for e in graph_edges:
        pair = (e.source, e.target)
        is_mfg = 1 if e.relationship_type in ("manufacturing", "planned_bom") else 0
        if pair not in pair_is_mfg:
            pair_is_mfg[pair] = is_mfg
            adj_fwd.setdefault(e.source, []).append(e.target)
            adj_bwd.setdefault(e.target, []).append(e.source)
            in_deg[e.target] = in_deg.get(e.target, 0) + 1
        else:
            pair_is_mfg[pair] = max(pair_is_mfg[pair], is_mfg)

    def max_from_roots(roots: List[str], adj: Dict[str, List[str]], reverse: bool = False) -> Tuple[int, int]:
        dg = nx.DiGraph()
        for n in graph_nodes:
            dg.add_node(n.node_id)
        for u, vs in adj.items():
            for v in vs:
                dg.add_edge(u, v)

        if nx.is_directed_acyclic_graph(dg):
            topo = list(nx.topological_sort(dg))
            reach = {n: False for n in dg.nodes}
            best_mfg = {n: 0 for n in dg.nodes}
            best_dep = {n: 0 for n in dg.nodes}
            for r in roots:
                if r in reach:
                    reach[r] = True
            for u in topo:
                if not reach[u]:
                    continue
                for v in adj.get(u, []):
                    w = pair_is_mfg[(v, u) if reverse else (u, v)]
                    reach[v] = True
                    best_mfg[v] = max(best_mfg[v], best_mfg[u] + w)
                    best_dep[v] = max(best_dep[v], best_dep[u] + 1)
            return (max(best_mfg.values(), default=0), max(best_dep.values(), default=0))

        # Cycle-safe DFS fallback for graphs with retransfer/circular edges
        max_m = 0
        max_d = 0

        def dfs(curr: str, visited: Set[str], m_acc: int, d_acc: int) -> None:
            nonlocal max_m, max_d
            if m_acc > max_m:
                max_m = m_acc
            if d_acc > max_d:
                max_d = d_acc
            for nxt in adj.get(curr, []):
                if nxt in visited:
                    continue
                w = pair_is_mfg[(nxt, curr) if reverse else (curr, nxt)]
                visited.add(nxt)
                dfs(nxt, visited, m_acc + w, d_acc + 1)
                visited.remove(nxt)

        for r in roots:
            dfs(r, {r}, 0, 0)
        return max_m, max_d

    if direction == "backward" and start_nid:
        return max_from_roots([start_nid], adj_bwd, reverse=True)
    if direction == "forward" and start_nid:
        return max_from_roots([start_nid], adj_fwd, reverse=False)

    roots = [nid for nid, deg in in_deg.items() if deg == 0]
    if not roots and start_nid:
        roots = [start_nid]
    return max_from_roots(roots, adj_fwd, reverse=False)


class TracingEngine:
    """Deterministic NetworkX traversal engine for P02 forward/backward/both traces."""

    def resolve_candidate_nodes(
        self,
        pfg: ProductFlowGraph,
        material_id: str,
        node_id: Optional[str] = None,
        country_id: Optional[str] = None,
        entity_id: Optional[str] = None,
        plant_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if node_id:
            return [pfg.nodes_meta[node_id]] if node_id in pfg.nodes_meta else []
        candidates = [
            m
            for m in pfg.nodes_meta.values()
            if m["material_id"].upper() == material_id.strip().upper()
            and (not country_id or country_id == "all" or m["country_id"] == country_id)
            and (not entity_id or entity_id == "all" or m["entity_id"] == entity_id)
            and (not plant_id or plant_id == "all" or m["plant_id"] == plant_id)
        ]
        candidates.sort(key=lambda m: (not m["is_active_in_flows"], m["plant_id"]))
        return candidates

    def select_start_nodes(
        self,
        pfg: ProductFlowGraph,
        candidates: List[Dict[str, Any]],
        direction: str,
    ) -> Tuple[List[Dict[str, Any]], bool]:
        """Choose canonical start node(s) and report whether multiple independent locations exist."""
        if len(candidates) <= 1:
            return candidates, False

        active_cands = [c for c in candidates if c["is_active_in_flows"]]
        pool = active_cands if active_cands else candidates
        if len(pool) == 1:
            return pool, False

        if direction == "forward":
            origins = []
            for c in pool:
                nid = c["node_id"]
                has_same_mat_in = any(
                    pfg.edges_meta[k]["relationship_type"] == "intercompany_transfer"
                    for _, _, k in pfg.graph.in_edges(nid, keys=True)
                )
                if not has_same_mat_in:
                    origins.append(c)
            if len(origins) == 1:
                return origins, False
            if origins:
                return origins, len(origins) > 1
        elif direction == "backward":
            terminals = []
            for c in pool:
                nid = c["node_id"]
                has_same_mat_out = any(
                    pfg.edges_meta[k]["relationship_type"] == "intercompany_transfer"
                    for _, _, k in pfg.graph.out_edges(nid, keys=True)
                )
                if not has_same_mat_out:
                    terminals.append(c)
            if len(terminals) == 1:
                return terminals, False
            if terminals:
                return terminals, len(terminals) > 1

        return [pool[0]], len(pool) > 1

    def _empty_response(
        self,
        request: TraceRequest,
        candidate_locs: List[MaterialLocation],
        ambiguous: bool,
        warnings: List[str],
        completeness: str,
        t0: float,
    ) -> TraceResponse:
        elapsed = round((time.perf_counter() - t0) * 1000, 2)
        return TraceResponse(
            selected_node=None,
            candidate_nodes=candidate_locs,
            ambiguous=ambiguous,
            direction=request.direction,
            relationship_view=request.relationship_view,
            applied_filters=request.model_dump(),
            summary=TraceSummary(
                countries=0, entities=0, plants=0, raw_materials=0,
                intermediates=0, finished_products=0, manufacturing_levels=0,
                total_nodes=0, total_edges=0, ic_transfers=0,
                manufacturing_relationships=0, planned_bom_relationships=0,
            ),
            nodes=[],
            edges=[],
            dependency_paths=[],
            supporting_records=[],
            warnings=warnings,
            trace_completeness=completeness,
            query_time_ms=elapsed,
        )

    def trace(
        self,
        pfg: ProductFlowGraph,
        request: TraceRequest,
        strict_location: bool = False,
    ) -> TraceResponse:
        t0 = time.perf_counter()
        warnings: List[str] = []
        start_date, end_date, is_valid_period = parse_period_bounds(request.reporting_period)
        allowed_rels = set(request.relationship_types) if request.relationship_types else None

        candidates = self.resolve_candidate_nodes(
            pfg,
            material_id=request.material_id,
            node_id=request.node_id,
            country_id=request.country_id,
            entity_id=request.entity_id,
            plant_id=request.plant_id,
        )
        candidate_locs = [to_material_location(c, pfg) for c in candidates]

        if not is_valid_period:
            warnings.append(
                f"Invalid or unrecognized reporting_period '{request.reporting_period}'. "
                "Use 'all', 'Q1 2026'..'Q4 2026', 'YYYY-MM', or 'YYYY-MM-DD..YYYY-MM-DD'."
            )
            return self._empty_response(
                request,
                candidate_locs,
                ambiguous=False,
                warnings=warnings,
                completeness="Invalid reporting period filter",
                t0=t0,
            )

        if not candidates:
            warnings.append(
                f"No material-location node matched material '{request.material_id}' with the applied location filters."
            )
            return self._empty_response(
                request,
                [],
                ambiguous=False,
                warnings=warnings,
                completeness="No matching material-location found",
                t0=t0,
            )

        if strict_location and not request.node_id and len(candidates) > 1:
            warnings.append(
                f"Multiple material locations match '{request.material_id}'. Select a specific plant/node_id to disambiguate."
            )
            return self._empty_response(
                request,
                candidate_locs,
                ambiguous=True,
                warnings=warnings,
                completeness="Ambiguous selection awaiting node disambiguation",
                t0=t0,
            )

        start_nodes, is_ambiguous = self.select_start_nodes(pfg, candidates, request.direction)
        primary_start = start_nodes[0]
        if is_ambiguous:
            warnings.append(
                f"Multiple active locations exist for {request.material_id}; starting from {primary_start['plant_name']} ({primary_start['plant_id']})."
            )

        start_nid = primary_start["node_id"]
        visited_nodes: Dict[str, int] = {start_nid: 0}
        collected_edges: Dict[str, Tuple[Dict[str, Any], List[Dict[str, Any]]]] = {}
        stage_offsets: Dict[str, int] = {start_nid: 0}
        truncated_by_depth = False

        def bfs(traverse_dir: str) -> None:
            nonlocal truncated_by_depth
            queue = deque([(start_nid, 0)])
            # Track best chronological boundary reached per node
            # Forward: earliest date material could arrive at node; Backward: latest date material could leave node
            node_bound_date: Dict[str, Optional[str]] = {start_nid: None}
            seen_dir: Set[str] = {start_nid}

            while queue:
                curr, depth = queue.popleft()
                curr_bound = node_bound_date.get(curr)
                incident = (
                    list(pfg.graph.out_edges(curr, keys=True))
                    if traverse_dir == "forward"
                    else list(pfg.graph.in_edges(curr, keys=True))
                )

                for u, v, eid in incident:
                    edge_meta = pfg.edges_meta[eid]
                    recs = filter_edge_records(
                        edge_meta,
                        relationship_view=request.relationship_view,
                        allowed_rel_types=allowed_rels,
                        start_date=start_date,
                        end_date=end_date,
                        min_effective_date=curr_bound if traverse_dir == "forward" else None,
                        max_effective_date=curr_bound if traverse_dir == "backward" else None,
                    )
                    if not recs:
                        continue

                    nxt = v if traverse_dir == "forward" else u
                    if depth >= request.max_depth:
                        if nxt not in visited_nodes:
                            truncated_by_depth = True
                        continue

                    collected_edges[eid] = (edge_meta, recs)
                    if nxt not in visited_nodes:
                        visited_nodes[nxt] = depth + 1
                    if nxt not in stage_offsets:
                        stage_offsets[nxt] = (depth + 1) if traverse_dir == "forward" else -(depth + 1)

                    # Propagate chronological bound for actual recorded flows
                    if edge_meta["relationship_type"] != "planned_bom" and request.relationship_view != "planned":
                        if traverse_dir == "forward":
                            nxt_dates = [r.get("receipt_date") or r.get("date") for r in recs if r.get("receipt_date") or r.get("date")]
                            if nxt_dates:
                                candidate_date = min(nxt_dates)
                                prev_bound = node_bound_date.get(nxt)
                                if prev_bound is None or candidate_date < prev_bound:
                                    node_bound_date[nxt] = candidate_date
                        else:
                            nxt_dates = [r.get("shipment_date") or r.get("date") for r in recs if r.get("shipment_date") or r.get("date")]
                            if nxt_dates:
                                candidate_date = max(nxt_dates)
                                prev_bound = node_bound_date.get(nxt)
                                if prev_bound is None or candidate_date > prev_bound:
                                    node_bound_date[nxt] = candidate_date

                    if nxt not in seen_dir:
                        seen_dir.add(nxt)
                        queue.append((nxt, depth + 1))

        if request.direction in ("forward", "both"):
            bfs("forward")
        if request.direction in ("backward", "both"):
            bfs("backward")

        # Cycle detection on collected subgraph (distinguishes retransfer cycles vs manufacturing cycles)
        sub_g = nx.MultiDiGraph()
        for nid in visited_nodes:
            sub_g.add_node(nid)
        for eid, (em, _) in collected_edges.items():
            sub_g.add_edge(em["source"], em["target"], key=eid, relationship_type=em["relationship_type"])

        cycles = list(nx.simple_cycles(nx.DiGraph(sub_g)))
        if cycles:
            for cyc in cycles:
                cyc_edges = []
                for idx in range(len(cyc)):
                    u = cyc[idx]
                    v = cyc[(idx + 1) % len(cyc)]
                    for k, data in sub_g.get_edge_data(u, v, default={}).items():
                        cyc_edges.append(data["relationship_type"])
                mats = [pfg.nodes_meta[n]["material_id"] for n in cyc]
                if all(rt == "intercompany_transfer" for rt in cyc_edges):
                    warnings.append(
                        f"Detected legitimate material retransfer cycle involving {', '.join(sorted(set(mats)))}; traversal terminated safely."
                    )
                else:
                    warnings.append(
                        f"Detected circular manufacturing dependency involving {', '.join(sorted(set(mats)))}; traversal terminated safely."
                    )

        if truncated_by_depth:
            warnings.append(
                f"Traversal depth limit (max_depth={request.max_depth}) reached; additional relationships exist beyond this limit."
            )

        min_stage = min(stage_offsets.values()) if stage_offsets else 0
        normalized_stages = {nid: stage_offsets[nid] - min_stage for nid in visited_nodes}

        graph_nodes: List[GraphNode] = []
        for nid in visited_nodes:
            m = pfg.nodes_meta[nid]
            in_cnt = sum(1 for eid, (em, _) in collected_edges.items() if em["target"] == nid)
            out_cnt = sum(1 for eid, (em, _) in collected_edges.items() if em["source"] == nid)
            ic_cnt = sum(
                len(recs)
                for eid, (em, recs) in collected_edges.items()
                if (em["source"] == nid or em["target"] == nid)
                and em["relationship_type"] == "intercompany_transfer"
            )
            supp_ids: List[str] = []
            for eid, (em, recs) in collected_edges.items():
                if em["source"] == nid or em["target"] == nid:
                    for r in recs[:5]:
                        if r["record_id"] not in supp_ids:
                            supp_ids.append(r["record_id"])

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
                    stage_level=normalized_stages[nid],
                    is_origin=nid == start_nid,
                    is_selected=nid == start_nid,
                    is_active_in_flows=m["is_active_in_flows"],
                    upstream_links=in_cnt,
                    downstream_links=out_cnt,
                    ic_transfers=ic_cnt,
                    supporting_record_ids=supp_ids[:10],
                )
            )

        graph_nodes.sort(key=lambda n: (n.stage_level, n.country_id, n.material_id))

        graph_edges: List[GraphEdge] = []
        supporting_rows: List[SupportingRecordRow] = []
        total_supporting_records = 0
        has_inferred_tp_sourcing = False
        for eid, (em, recs) in collected_edges.items():
            rel_type = em["relationship_type"]
            is_inferred_tp = (
                rel_type == "intercompany_transfer"
                and request.relationship_view == "planned"
                and recs[0].get("record_type") == "inferred_tp_sourcing"
            )
            if is_inferred_tp:
                has_inferred_tp_sourcing = True
            is_planned_edge = rel_type == "planned_bom" or is_inferred_tp
            dates = [r.get("date") for r in recs if r.get("date")]
            prices = sorted({r["unit_transfer_price"] for r in recs if r.get("unit_transfer_price") is not None})
            currencies = sorted({r["currency"] for r in recs if r.get("currency")})
            total_qty = sum(r.get("quantity", 0.0) for r in recs) if not is_inferred_tp else None
            rec_ids = list(dict.fromkeys(r["record_id"] for r in recs))
            returned_ids = rec_ids[:25]
            total_supporting_records += len(recs)

            graph_edges.append(
                GraphEdge(
                    edge_id=eid,
                    source=em["source"],
                    target=em["target"],
                    relationship_type=rel_type,
                    label="Inferred sourcing (TP)" if is_inferred_tp else LABEL_BY_REL[rel_type],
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
                    primary_record_id=recs[0]["record_id"],
                    supporting_record_ids=returned_ids,
                    total_supporting_records=len(recs),
                    returned_supporting_records=len(returned_ids),
                    records_truncated=len(rec_ids) > len(returned_ids) or len(recs) > 50,
                    min_date=min(dates) if dates else recs[0].get("valid_from"),
                    max_date=max(dates) if dates else recs[0].get("valid_to"),
                    total_quantity=round(total_qty, 4) if total_qty is not None else None,
                    uom=em["uom"],
                    unit_transfer_prices=prices,
                    currency=currencies[0] if currencies else None,
                    bom_id=em.get("bom_id"),
                    bom_version=em.get("bom_version"),
                    is_planned_only=is_planned_edge,
                    is_inferred_sourcing=is_inferred_tp,
                    exposure_classification=(
                        "inferred_tp_sourcing"
                        if is_inferred_tp
                        else ("planned_only" if is_planned_edge else "recorded")
                    ),
                )
            )

            src_m = pfg.nodes_meta[em["source"]]
            dst_m = pfg.nodes_meta[em["target"]]
            for idx, r in enumerate(recs[:50]):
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
                        status="Inferred (TP-based)" if is_inferred_tp else ("Planned" if is_planned_edge else "Recorded"),
                        source_table=r["source_table"],
                        details=r,
                    )
                )

        if has_inferred_tp_sourcing:
            warnings.append(
                "Planned sourcing links derived from transfer_price_history.csv are inferred pricing-based potential routes; they indicate documented pricing lanes rather than operationally approved sourcing master records."
            )

        dependency_paths = self._build_dependency_paths(start_nid, request.direction, graph_edges, pfg)

        countries_set = {n.country_id for n in graph_nodes}
        entities_set = {n.entity_id for n in graph_nodes}
        plants_set = {n.plant_id for n in graph_nodes}
        raw_mats = {n.material_id for n in graph_nodes if n.material_type == "raw material"}
        int_mats = {n.material_id for n in graph_nodes if n.material_type == "intermediate product"}
        fin_mats = {n.material_id for n in graph_nodes if n.material_type == "finished product"}
        max_mfg_stages, max_rel_depth = compute_path_stage_metrics(
            graph_nodes, graph_edges, start_nid=start_nid, direction=request.direction
        )

        summary = TraceSummary(
            countries=len(countries_set),
            entities=len(entities_set),
            plants=len(plants_set),
            raw_materials=len(raw_mats),
            intermediates=len(int_mats),
            finished_products=len(fin_mats),
            manufacturing_levels=max_mfg_stages,
            max_relationship_depth=max_rel_depth,
            total_nodes=len(graph_nodes),
            total_edges=len(graph_edges),
            ic_transfers=sum(1 for e in graph_edges if e.relationship_type == "intercompany_transfer"),
            manufacturing_relationships=sum(1 for e in graph_edges if e.relationship_type == "manufacturing"),
            planned_bom_relationships=sum(1 for e in graph_edges if e.relationship_type == "planned_bom"),
        )

        if len(graph_edges) == 0:
            warnings.append(
                f"No {request.direction} relationships found for {primary_start['material_id']} at {primary_start['plant_id']} under the selected filters."
            )
            completeness = "No matching relationships in selected scope"
        elif truncated_by_depth:
            completeness = (
                f"Partial trace (truncated at max_depth={request.max_depth}); "
                "material-location dependency scope only (not confirmed physical batch genealogy)."
            )
        else:
            completeness = (
                "Material-location dependencies verified against recorded transactions/process orders"
                + (" and planned BOMs" if summary.planned_bom_relationships > 0 else "")
                + ". Represents material-location dependency scope (not confirmed physical batch-to-batch genealogy)."
            )

        selected_graph_node = next((n for n in graph_nodes if n.node_id == start_nid), None)
        elapsed = round((time.perf_counter() - t0) * 1000, 2)

        return TraceResponse(
            selected_node=selected_graph_node,
            candidate_nodes=candidate_locs,
            ambiguous=is_ambiguous,
            direction=request.direction,
            relationship_view=request.relationship_view,
            applied_filters=request.model_dump(),
            summary=summary,
            nodes=graph_nodes,
            edges=graph_edges,
            dependency_paths=dependency_paths,
            supporting_records=supporting_rows,
            total_supporting_records=total_supporting_records,
            returned_supporting_records=len(supporting_rows),
            supporting_records_truncated=total_supporting_records > len(supporting_rows),
            trace_granularity="material_location_dependency",
            warnings=list(dict.fromkeys(warnings)),
            trace_completeness=completeness,
            query_time_ms=elapsed,
        )

    def _build_dependency_paths(
        self,
        start_nid: str,
        direction: str,
        graph_edges: List[GraphEdge],
        pfg: ProductFlowGraph,
    ) -> List[DependencyPath]:
        adj: Dict[str, List[GraphEdge]] = {}
        for e in graph_edges:
            key = e.source if direction != "backward" else e.target
            adj.setdefault(key, []).append(e)

        paths: List[DependencyPath] = []

        def dfs(curr: str, path_nodes: List[str], path_rels: List[str]) -> None:
            out = adj.get(curr, [])
            next_edges = [
                e for e in out
                if (e.target if direction != "backward" else e.source) not in path_nodes
            ]
            if not next_edges:
                if len(path_nodes) > 1:
                    end_nid = path_nodes[-1]
                    end_m = pfg.nodes_meta[end_nid]
                    labels = [
                        f"{pfg.nodes_meta[n]['material_id']} ({pfg.nodes_meta[n]['plant_id']})"
                        for n in path_nodes
                    ]
                    has_actual = any(r != "planned_bom" for r in path_rels)
                    has_planned = any(r == "planned_bom" for r in path_rels)
                    ev = "Recorded + BOM" if (has_actual and has_planned) else ("Planned BOM only" if has_planned else "Recorded")
                    paths.append(
                        DependencyPath(
                            path_id=f"PATH-{len(paths)+1:03d}",
                            node_ids=list(path_nodes),
                            labels=labels,
                            relationship_types=list(path_rels),
                            depth=len(path_nodes) - 1,
                            terminal_material_id=end_m["material_id"],
                            terminal_material_name=end_m["material_name"],
                            terminal_country=end_m["country_name"],
                            evidence_status=ev,
                        )
                    )
                return
            for e in next_edges:
                nxt = e.target if direction != "backward" else e.source
                dfs(nxt, path_nodes + [nxt], path_rels + [e.relationship_type])

        dfs(start_nid, [start_nid], [])
        deduped: List[DependencyPath] = []
        seen_chains: Set[Tuple[str, ...]] = set()
        for p in paths:
            key = tuple(p.node_ids)
            if key not in seen_chains:
                seen_chains.add(key)
                deduped.append(p)
        return deduped


_tracing_singleton: Optional[TracingEngine] = None


def get_tracing_engine() -> TracingEngine:
    global _tracing_singleton
    if _tracing_singleton is None:
        _tracing_singleton = TracingEngine()
    return _tracing_singleton
