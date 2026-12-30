"""Tests for NetworkX material-location graph and forward/backward/both tracing."""

from __future__ import annotations

import networkx as nx

from app.schemas.models import TraceRequest
from app.services.data_loader import DataLoader
from app.services.graph_builder import GraphBuilder, ProductFlowGraph, make_node_id
from app.services.tracing_engine import TracingEngine


def _build_demo_graph() -> ProductFlowGraph:
    bundle = DataLoader().load_mode("demo")
    return GraphBuilder().build(bundle, force_rebuild=True)


def test_composite_node_identity_separates_plants():
    pfg = _build_demo_graph()
    assert make_node_id("IM001", "E03", "P03") in pfg.nodes_meta
    assert make_node_id("IM001", "E04", "P04") in pfg.nodes_meta
    assert make_node_id("IM001", "E05", "P05") in pfg.nodes_meta
    assert pfg.nodes_meta[make_node_id("IM001", "E03", "P03")]["country_id"] == "ID"
    assert pfg.nodes_meta[make_node_id("IM001", "E04", "P04")]["country_id"] == "SG"
    assert pfg.nodes_meta[make_node_id("IM001", "E05", "P05")]["country_id"] == "TH"


def test_forward_trace_rm001_excludes_co_inputs_and_fg003():
    pfg = _build_demo_graph()
    engine = TracingEngine()
    res = engine.trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id="RM001::E01::P01",
            direction="forward",
            relationship_view="combined",
        ),
    )
    mat_ids = {n.material_id for n in res.nodes}
    fg_ids = {n.material_id for n in res.nodes if n.material_type == "finished product"}
    assert fg_ids == {"FG001", "FG002"}
    assert "FG003" not in mat_ids
    # Co-inputs must NOT appear in forward trace from RM001
    for co_input in ("RM002", "RM003", "RM004", "RM005", "RM006"):
        assert co_input not in mat_ids
    assert res.summary.countries == 4  # US, ID, SG, TH
    assert res.summary.ic_transfers >= 3
    assert res.summary.manufacturing_relationships >= 4
    assert res.summary.planned_bom_relationships >= 4


def test_backward_trace_fg001_finds_all_upstream_contributors():
    pfg = _build_demo_graph()
    engine = TracingEngine()
    res = engine.trace(
        pfg,
        TraceRequest(
            material_id="FG001",
            node_id="FG001::E04::P04",
            direction="backward",
            relationship_view="actual",
        ),
    )
    node_ids = {n.node_id for n in res.nodes}
    assert "RM001::E01::P01" in node_ids
    assert "RM002::E02::P02" in node_ids
    assert "RM003::E04::P04" in node_ids
    assert "RM004::E04::P04" in node_ids
    assert "IM001::E03::P03" in node_ids
    assert "IM002::E04::P04" in node_ids
    # Unrelated Thailand/Malaysia branches must be excluded
    assert "FG002::E05::P05" not in node_ids
    assert "FG003::E07::P07" not in node_ids
    assert "RM005::E05::P05" not in node_ids
    assert res.summary.planned_bom_relationships == 0


def test_both_directions_trace_im001_indonesia():
    pfg = _build_demo_graph()
    engine = TracingEngine()
    res = engine.trace(
        pfg,
        TraceRequest(
            material_id="IM001",
            node_id="IM001::E03::P03",
            direction="both",
            relationship_view="actual",
        ),
    )
    mat_ids = {n.material_id for n in res.nodes}
    assert {"RM001", "RM002", "IM001", "IM002", "FG001", "FG002"}.issubset(mat_ids)
    assert "FG003" not in mat_ids


def test_period_filtering_excludes_out_of_range_months():
    pfg = _build_demo_graph()
    engine = TracingEngine()
    # Demo dataset only covers 2026-01..2026-06, so 2026-09 actual trace must have 0 actual edges
    res = engine.trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id="RM001::E01::P01",
            direction="forward",
            relationship_view="actual",
            reporting_period="2026-09",
        ),
    )
    assert len(res.edges) == 0


def test_ambiguous_strict_location_returns_candidates():
    pfg = _build_demo_graph()
    engine = TracingEngine()
    res = engine.trace(
        pfg,
        TraceRequest(material_id="IM001", direction="forward"),
        strict_location=True,
    )
    assert res.ambiguous is True
    assert len(res.candidate_nodes) == 3
    assert res.selected_node is None


def test_cycle_safe_traversal():
    pfg = _build_demo_graph()
    # Inject a synthetic cycle in a copy of the graph to verify traversal terminates safely
    g_copy = pfg.graph.copy()
    n1 = "RM001::E01::P01"
    n2 = "RM001::E03::P03"
    cycle_eid = "intercompany_transfer::RM001::E03::P03->RM001::E01::P01"
    edges_copy = dict(pfg.edges_meta)
    edges_copy[cycle_eid] = {
        **pfg.edges_meta["intercompany_transfer::RM001::E01::P01->RM001::E03::P03"],
        "edge_id": cycle_eid,
        "source": n2,
        "target": n1,
    }
    g_copy.add_edge(n2, n1, key=cycle_eid, **edges_copy[cycle_eid])
    cyclic_pfg = ProductFlowGraph(
        mode=pfg.mode,
        graph=g_copy,
        nodes_meta=pfg.nodes_meta,
        edges_meta=edges_copy,
        active_node_ids=pfg.active_node_ids,
    )
    res = TracingEngine().trace(
        cyclic_pfg,
        TraceRequest(material_id="RM001", node_id=n1, direction="forward", max_depth=6),
    )
    assert res.summary.total_nodes >= 2
