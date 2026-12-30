"""Comprehensive functional validation test suite (F01-F20) for UC02 P02 NetworkX engine."""

from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest

from app.config import WORKSPACE_ROOT
from app.schemas.models import ImpactAnalysisRequest, TraceRequest
from app.services.data_loader import DataLoader
from app.services.data_validator import DataValidator
from app.services.graph_builder import GraphBuilder, make_node_id
from app.services.impact_analyzer import ImpactAnalyzer
from app.services.source_record_service import SourceRecordService
from app.services.tracing_engine import TracingEngine

FOUNDATION_DATA_ROOT = WORKSPACE_ROOT / "uc02-data-foundation" / "data"
GROUND_TRUTH = json.loads((Path(__file__).parent / "ground_truth_cases.json").read_text(encoding="utf-8"))


def _load_engine(mode: str = "demo"):
    bundle = DataLoader().load_mode(mode)
    pfg = GraphBuilder().build(bundle, force_rebuild=True)
    return bundle, pfg, TracingEngine(), ImpactAnalyzer(), SourceRecordService(), DataValidator()


def _create_custom_dataset(tmp_path: Path, overrides: dict[str, list[dict]]) -> Path:
    """Create an isolated custom CSV fixture based on foundation demo schemas without touching original data."""
    demo_dir = FOUNDATION_DATA_ROOT / "demo"
    target = tmp_path / "custom_fixture"
    shutil.copytree(demo_dir, target)
    for table_name, rows in overrides.items():
        csv_path = target / f"{table_name}.csv"
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            fieldnames = list(reader.fieldnames or [])
        with csv_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)
    return target


# ---------------------------------------------------------------------------
# Graph Construction Verification
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["demo", "extended"])
def test_graph_construction_against_ground_truth(mode: str):
    bundle, pfg, _, _, _, _ = _load_engine(mode)
    gt = GROUND_TRUTH["graph_totals"][mode]
    assert pfg.graph.is_directed() is True
    assert pfg.graph.is_multigraph() is True
    assert pfg.graph.number_of_nodes() == gt["nodes"]
    assert pfg.graph.number_of_edges() == gt["edges"]

    # Every node uses composite MAT::ENT::PLANT identity
    for nid, meta in pfg.nodes_meta.items():
        assert nid == f"{meta['material_id']}::{meta['entity_id']}::{meta['plant_id']}"

    # Every edge has supporting records that exist in source tables
    ic_ids = {r["transaction_id"] for r in bundle.raw_records["intercompany_transactions"]}
    po_ids = {r["process_order_id"] for r in bundle.raw_records["process_orders"]}
    bom_ids = {r["bom_id"] for r in bundle.raw_records["bom_headers"]}
    for eid, em in pfg.edges_meta.items():
        assert len(em["records"]) >= 1
        if em["relationship_type"] == "intercompany_transfer":
            assert em["source_material_id"] == em["target_material_id"]
            assert em["source_plant_id"] != em["target_plant_id"]
            assert all(r["record_id"] in ic_ids for r in em["records"])
        elif em["relationship_type"] == "manufacturing":
            assert em["source_plant_id"] == em["target_plant_id"]
            assert all(r["record_id"] in po_ids for r in em["records"])
        elif em["relationship_type"] == "planned_bom":
            assert em["source_plant_id"] == em["target_plant_id"]
            assert all(r["record_id"] in bom_ids for r in em["records"])


# ---------------------------------------------------------------------------
# F01 - Material Search
# ---------------------------------------------------------------------------

def test_f01_material_search_and_nonexistent():
    bundle, pfg, _, _, src_svc, _ = _load_engine("demo")
    by_id = src_svc.list_materials(bundle, pfg, search="rm001")
    assert len(by_id) == 1
    assert by_id[0].material_id == "RM001"
    assert {l.plant_id for l in by_id[0].locations} == {"P01", "P03"}

    by_name = src_svc.list_materials(bundle, pfg, search="Orange Beverage")
    assert any(m.material_id == "FG001" for m in by_name)

    missing = src_svc.list_materials(bundle, pfg, search="DOES_NOT_EXIST_999")
    assert missing == []

    with pytest.raises(KeyError):
        src_svc.get_material_detail(bundle, pfg, "NONEXISTENT_MAT")


# ---------------------------------------------------------------------------
# F02, F04, F05, F06 - Forward Tracing, Cross-Country, Multi-Level, Branching
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["demo", "extended"])
def test_f02_f04_f05_f06_forward_trace_rm001(mode: str):
    _, pfg, engine, _, _, _ = _load_engine(mode)
    gt = GROUND_TRUTH["f02_forward_rm001_p01"]
    res = engine.trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id=gt["start_node"],
            direction="forward",
            relationship_view="combined",
            max_depth=6,
        ),
    )
    actual_nodes = {n.node_id for n in res.nodes}
    assert actual_nodes == set(gt["expected_nodes"])
    for ex_mat in gt["expected_excluded_materials"]:
        assert all(n.material_id != ex_mat for n in res.nodes)

    assert {n.country_id for n in res.nodes} == set(gt["expected_countries"])
    assert {n.entity_id for n in res.nodes} == set(gt["expected_entities"])
    assert {n.plant_id for n in res.nodes} == set(gt["expected_plants"])

    actual_edge_ids = {e.edge_id for e in res.edges}
    assert actual_edge_ids == set(gt["expected_actual_edges"] + gt["expected_planned_edges"])

    # F06 branching: both FG001 (SG) and FG002 (TH) reached
    fg_mats = {n.material_id for n in res.nodes if n.material_type == "finished product"}
    assert fg_mats == set(gt["expected_finished_products"])


# ---------------------------------------------------------------------------
# F03, F07 - Backward Tracing & Merging
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["demo", "extended"])
def test_f03_f07_backward_trace_fg001(mode: str):
    _, pfg, engine, _, _, _ = _load_engine(mode)
    gt = GROUND_TRUTH["f03_backward_fg001_p04"]
    res = engine.trace(
        pfg,
        TraceRequest(
            material_id="FG001",
            node_id=gt["start_node"],
            direction="backward",
            relationship_view="actual",
            max_depth=6,
        ),
    )
    assert {n.node_id for n in res.nodes} == set(gt["expected_nodes"])
    assert {n.country_id for n in res.nodes} == set(gt["expected_countries"])
    assert {n.entity_id for n in res.nodes} == set(gt["expected_entities"])
    assert {n.plant_id for n in res.nodes} == set(gt["expected_plants"])
    for ex_mat in gt["expected_excluded_materials"]:
        assert all(n.material_id != ex_mat for n in res.nodes)


# ---------------------------------------------------------------------------
# F08, F09 - Same Material Different Locations & Unrelated Product Exclusion
# ---------------------------------------------------------------------------

def test_f08_f09_same_material_locations_and_unrelated_fg003():
    _, pfg, engine, _, _, _ = _load_engine("demo")
    # F08: IM001 at P04 (SG) forward trace must ONLY reach IM002/FG001 in SG, NOT FG002 in TH
    sg_res = engine.trace(
        pfg,
        TraceRequest(material_id="IM001", node_id="IM001::E04::P04", direction="forward", relationship_view="actual"),
    )
    assert {n.node_id for n in sg_res.nodes} == {"IM001::E04::P04", "IM002::E04::P04", "FG001::E04::P04"}
    assert "FG002::E05::P05" not in {n.node_id for n in sg_res.nodes}

    # F09: FG003 backward trace must only touch MY P07
    gt_fg3 = GROUND_TRUTH["f09_unrelated_fg003_p07"]
    fg3_res = engine.trace(
        pfg,
        TraceRequest(material_id="FG003", node_id=gt_fg3["start_node"], direction="backward"),
    )
    assert {n.node_id for n in fg3_res.nodes} == set(gt_fg3["expected_nodes"])
    assert {n.country_id for n in fg3_res.nodes} == set(gt_fg3["expected_countries"])


# ---------------------------------------------------------------------------
# F10 - Transfer-Price Dependency Impact
# ---------------------------------------------------------------------------

def test_f10_transfer_price_impact_tp000002():
    bundle, pfg, _, impact, _, _ = _load_engine("demo")
    gt = GROUND_TRUTH["f10_tp000002_impact"]
    res = impact.analyze(bundle, pfg, ImpactAnalysisRequest(transfer_price_id=gt["transfer_price_id"]))
    assert res.event.material_id == gt["material_id"]
    assert res.event.seller_entity_id == gt["seller_entity_id"]
    assert res.event.buyer_entity_id == gt["buyer_entity_id"]
    assert res.event.source_plant_id == gt["source_plant_id"]
    assert res.event.destination_plant_id == gt["destination_plant_id"]
    assert res.event.effective_date == gt["effective_date"]

    affected_nids = {r.node_id for r in res.affected_products}
    assert affected_nids == set(gt["expected_affected_nodes"])
    for ex_nid in gt["expected_excluded_nodes"]:
        assert ex_nid not in affected_nids

    # Pre-change Q1 transactions must be excluded
    for rec in res.supporting_records:
        if rec.relationship_type != "planned_bom" and rec.record_date:
            assert rec.record_date >= gt["demo_min_transaction_date"]


# ---------------------------------------------------------------------------
# F11 - Reporting-Period Filtering
# ---------------------------------------------------------------------------

def test_f11_reporting_period_filtering():
    _, pfg, engine, _, _, _ = _load_engine("demo")
    q1 = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="actual", reporting_period="Q1 2026"),
    )
    assert len(q1.edges) == 7
    for rec in q1.supporting_records:
        assert "2026-01-01" <= (rec.record_date or "") <= "2026-03-31"

    q3 = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="actual", reporting_period="Q3 2026"),
    )
    assert len(q3.edges) == 0


# ---------------------------------------------------------------------------
# F12 - Temporal Relationship Accuracy (Custom Chronology Fixture)
# ---------------------------------------------------------------------------

def test_f12_temporal_order_blocks_manufacturing_before_receipt(tmp_path: Path):
    """If manufacturing at P03 happened on 2026-01-05 BEFORE IC transfer on 2026-02-10, forward trace must NOT link them."""
    fixture_dir = _create_custom_dataset(
        tmp_path,
        {
            "intercompany_transactions": [
                {
                    "transaction_id": "IC_LATE",
                    "transaction_date": "2026-02-10",
                    "shipment_date": "2026-02-10",
                    "receipt_date": "2026-02-10",
                    "seller_entity_id": "E01",
                    "buyer_entity_id": "E03",
                    "source_plant_id": "P01",
                    "destination_plant_id": "P03",
                    "material_id": "RM001",
                    "quantity": "100",
                    "uom": "kg",
                    "transfer_price_id": "TP000001",
                    "unit_transfer_price": "100.00",
                    "transaction_currency": "USD",
                    "transaction_amount": "10000.00",
                    "transaction_status": "completed",
                    "source_batch_id": "B_SRC_1",
                    "destination_batch_id": "B_DST_LATE",
                }
            ],
            "process_orders": [
                {
                    "process_order_id": "PO_EARLY",
                    "plant_id": "P03",
                    "entity_id": "E03",
                    "output_material_id": "IM001",
                    "bom_id": "BOM000001",
                    "planned_output_quantity": "200",
                    "planned_start_date": "2026-01-05",
                    "actual_start_date": "2026-01-05",
                    "completion_date": "2026-01-05",
                    "order_status": "completed",
                }
            ],
            "material_consumption": [
                {
                    "consumption_id": "MC_EARLY",
                    "process_order_id": "PO_EARLY",
                    "input_material_id": "RM001",
                    "plant_id": "P03",
                    "consumption_date": "2026-01-05",
                    "planned_quantity": "100",
                    "actual_quantity": "100",
                    "uom": "kg",
                    "inventory_batch_id": "B_OTHER_OLD",
                    "actual_unit_cost": "100.00",
                    "cost_currency": "USD",
                    "actual_consumption_cost": "10000.00",
                    "baseline_unit_cost": "100",
                }
            ],
            "production_output": [
                {
                    "production_output_id": "OUT_EARLY",
                    "process_order_id": "PO_EARLY",
                    "material_id": "IM001",
                    "plant_id": "P03",
                    "production_date": "2026-01-05",
                    "output_batch_id": "B_IM_EARLY",
                    "actual_output_quantity": "200",
                    "uom": "kg",
                    "yield_percentage": "100",
                }
            ],
        },
    )
    bundle = DataLoader().load_directory(fixture_dir, mode="demo")
    pfg = GraphBuilder().build(bundle, force_rebuild=True)
    res = TracingEngine().trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id="RM001::E01::P01",
            direction="forward",
            relationship_view="actual",
        ),
    )
    # IC_LATE (2026-02-10) should appear, but PO_EARLY (2026-01-05) happened BEFORE IC_LATE receipt so it must NOT be linked!
    edge_ids = {e.edge_id for e in res.edges}
    assert "intercompany_transfer::RM001::E01::P01->RM001::E03::P03" in edge_ids
    assert "manufacturing::RM001::E03::P03->IM001::E03::P03" not in edge_ids


# ---------------------------------------------------------------------------
# F13 - Batch-Level Traceability
# ---------------------------------------------------------------------------

def test_f13_batch_lineage_distinguishes_confirmed_vs_unlinked(tmp_path: Path):
    """When IC transfer delivers B_X but process order consumes unrelated B_Y on a later date, edge cannot be batch_linked."""
    fixture_dir = _create_custom_dataset(
        tmp_path,
        {
            "intercompany_transactions": [
                {
                    "transaction_id": "IC_BX",
                    "transaction_date": "2026-01-10",
                    "shipment_date": "2026-01-10",
                    "receipt_date": "2026-01-10",
                    "seller_entity_id": "E01",
                    "buyer_entity_id": "E03",
                    "source_plant_id": "P01",
                    "destination_plant_id": "P03",
                    "material_id": "RM001",
                    "quantity": "100",
                    "uom": "kg",
                    "transfer_price_id": "TP000001",
                    "unit_transfer_price": "100.00",
                    "transaction_currency": "USD",
                    "transaction_amount": "10000.00",
                    "transaction_status": "completed",
                    "source_batch_id": "B_SRC_X",
                    "destination_batch_id": "B_X",
                }
            ],
            "process_orders": [
                {
                    "process_order_id": "PO_BY",
                    "plant_id": "P03",
                    "entity_id": "E03",
                    "output_material_id": "IM001",
                    "bom_id": "BOM000001",
                    "planned_output_quantity": "200",
                    "planned_start_date": "2026-01-15",
                    "actual_start_date": "2026-01-15",
                    "completion_date": "2026-01-15",
                    "order_status": "completed",
                }
            ],
            "material_consumption": [
                {
                    "consumption_id": "MC_BY",
                    "process_order_id": "PO_BY",
                    "input_material_id": "RM001",
                    "plant_id": "P03",
                    "consumption_date": "2026-01-15",
                    "planned_quantity": "100",
                    "actual_quantity": "100",
                    "uom": "kg",
                    "inventory_batch_id": "B_UNRELATED_Y",
                    "actual_unit_cost": "100.00",
                    "cost_currency": "USD",
                    "actual_consumption_cost": "10000.00",
                    "baseline_unit_cost": "100",
                }
            ],
            "production_output": [
                {
                    "production_output_id": "OUT_BY",
                    "process_order_id": "PO_BY",
                    "material_id": "IM001",
                    "plant_id": "P03",
                    "production_date": "2026-01-15",
                    "output_batch_id": "B_OUT_Y",
                    "actual_output_quantity": "200",
                    "uom": "kg",
                    "yield_percentage": "100",
                }
            ],
        },
    )
    bundle = DataLoader().load_directory(fixture_dir, mode="demo")
    pfg = GraphBuilder().build(bundle, force_rebuild=True)
    imp = ImpactAnalyzer().analyze(
        bundle, pfg, ImpactAnalysisRequest(transfer_price_id="TP000001", reporting_period="all")
    )
    # IM001 is only chronologically/locationally exposed, NOT batch-linked!
    im_row = next(r for r in imp.affected_products if r.material_id == "IM001")
    assert im_row.exposure_type != "batch_linked"


# ---------------------------------------------------------------------------
# F14 - Planned Versus Actual Relationships
# ---------------------------------------------------------------------------

def test_f14_planned_vs_actual_separation():
    _, pfg, engine, _, _, _ = _load_engine("demo")
    # Even in 2026-09 (no actual transactions in demo), planned trace should still find BOMs & inferred TP sourcing lanes
    planned = engine.trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id="RM001::E01::P01",
            direction="forward",
            relationship_view="planned",
            reporting_period="2026-09",
        ),
    )
    assert len(planned.edges) >= 4
    assert planned.summary.manufacturing_relationships == 0
    assert all(e.relationship_type != "manufacturing" for e in planned.edges)
    ic_planned = [e for e in planned.edges if e.relationship_type == "intercompany_transfer"]
    assert len(ic_planned) >= 1
    assert all(e.is_inferred_sourcing is True for e in ic_planned)
    assert all(e.label == "Inferred sourcing (TP)" for e in ic_planned)
    assert all(e.exposure_classification == "inferred_tp_sourcing" for e in ic_planned)
    assert any("inferred pricing-based potential routes" in w.lower() for w in planned.warnings)


# ---------------------------------------------------------------------------
# F15 - Source-Record Traceability
# ---------------------------------------------------------------------------

def test_f15_source_record_traceability():
    bundle, pfg, engine, _, src_svc, _ = _load_engine("demo")
    res = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="combined"),
    )
    for row in res.supporting_records:
        if row.relationship_type == "intercompany_transfer":
            txn = src_svc.get_transaction(bundle, pfg, row.supporting_record_id)
            assert txn["transaction"]["material_id"] == row.from_material_id
        elif row.relationship_type == "manufacturing":
            po = src_svc.get_process_order(bundle, pfg, row.supporting_record_id)
            assert po["process_order"]["output_material_id"] == row.to_material_id
        elif row.relationship_type == "planned_bom":
            assert row.supporting_record_id.startswith("BOM")


# ---------------------------------------------------------------------------
# F16 - Cycle Handling (Manufacturing Cycle vs Retransfer Cycle)
# ---------------------------------------------------------------------------

def test_f16_cycle_handling_distinguishes_retransfer_vs_mfg_cycle(tmp_path: Path):
    # 1. Legitimate material retransfer cycle: RM001 P01 -> P03 -> P01
    demo_dir = FOUNDATION_DATA_ROOT / "demo"
    with (demo_dir / "intercompany_transactions.csv").open(encoding="utf-8") as f:
        base_ic = list(csv.DictReader(f))
    retransfer_row = {
        **base_ic[0],
        "transaction_id": "IC_RETRANSFER",
        "transaction_date": "2026-01-10",
        "shipment_date": "2026-01-10",
        "receipt_date": "2026-01-10",
        "seller_entity_id": "E03",
        "buyer_entity_id": "E01",
        "source_plant_id": "P03",
        "destination_plant_id": "P01",
        "source_batch_id": "B000002",
        "destination_batch_id": "B_RET_1",
    }
    dir_retransfer = _create_custom_dataset(tmp_path / "ret", {"intercompany_transactions": base_ic[:4] + [retransfer_row]})
    b_ret = DataLoader().load_directory(dir_retransfer, mode="demo")
    dq_ret = DataValidator().validate(b_ret)
    # BOM & Manufacturing acyclicity must still pass even when a material retransfer exists!
    assert next(c for c in dq_ret.checks if c.check == "Actual manufacturing relationships acyclic").passed is True
    pfg_ret = GraphBuilder().build(b_ret, force_rebuild=True)
    trace_ret = TracingEngine().trace(
        pfg_ret,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="actual"),
    )
    assert trace_ret.summary.total_nodes >= 2
    assert any("retransfer" in w.lower() or "cycle" in w.lower() for w in trace_ret.warnings)

    # 2. Invalid manufacturing cycle: RM001 -> IM001 -> RM001 at P03
    with (demo_dir / "bom_headers.csv").open(encoding="utf-8") as f:
        base_bh = list(csv.DictReader(f))
    with (demo_dir / "bom_components.csv").open(encoding="utf-8") as f:
        base_bc = list(csv.DictReader(f))
    dir_mfg_cyc = _create_custom_dataset(
        tmp_path / "mfgcyc",
        {
            "bom_headers": base_bh
            + [
                {
                    "bom_id": "BOM_CYCLE",
                    "parent_material_id": "RM001",
                    "plant_id": "P03",
                    "bom_version": "1",
                    "base_output_quantity": "100",
                    "output_uom": "kg",
                    "valid_from": "2026-01-01",
                    "valid_to": "2026-12-31",
                    "active_status": "True",
                }
            ],
            "bom_components": base_bc
            + [
                {
                    "bom_component_id": "BC_CYCLE",
                    "bom_id": "BOM_CYCLE",
                    "component_material_id": "IM001",
                    "required_quantity": "100",
                    "component_uom": "kg",
                    "expected_scrap_percentage": "0",
                }
            ],
        },
    )
    b_cyc = DataLoader().load_directory(dir_mfg_cyc, mode="demo")
    dq_cyc = DataValidator().validate(b_cyc)
    assert next(c for c in dq_cyc.checks if c.check == "BOM manufacturing relationships acyclic").passed is False


# ---------------------------------------------------------------------------
# F17 - Duplicate / Repeated Transactions Preserved
# ---------------------------------------------------------------------------

def test_f17_repeated_transactions_and_orders_preserved():
    bundle, pfg, engine, _, _, _ = _load_engine("demo")
    res = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="actual"),
    )
    ic_edge = next(e for e in res.edges if e.edge_id == "intercompany_transfer::RM001::E01::P01->RM001::E03::P03")
    assert ic_edge.record_count == 18
    assert ic_edge.total_quantity == 1800.0
    # In extended mode, verify all 600 repeated transactions are preserved in graph edge metadata
    ext_bundle, ext_pfg, _, _, _, _ = _load_engine("extended")
    ext_edge = ext_pfg.edges_meta["intercompany_transfer::RM001::E01::P01->RM001::E03::P03"]
    assert ext_edge["record_count"] == 600
    assert len(ext_edge["records"]) == 600


# ---------------------------------------------------------------------------
# F18 - Missing and Invalid Data Handling
# ---------------------------------------------------------------------------

def test_f18_missing_invalid_and_empty_data(tmp_path: Path):
    _, pfg, engine, _, _, _ = _load_engine("demo")

    # Missing material
    miss_mat = engine.trace(pfg, TraceRequest(material_id="NO_SUCH_MAT", direction="forward"))
    assert miss_mat.summary.total_nodes == 0
    assert len(miss_mat.warnings) >= 1

    # Invalid plant ID
    bad_plant = engine.trace(pfg, TraceRequest(material_id="RM001", plant_id="P999", direction="forward"))
    assert bad_plant.summary.total_nodes == 0
    assert len(bad_plant.warnings) >= 1

    # Invalid reporting period must warn rather than silently returning unfiltered data
    bad_period = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", reporting_period="2026-99"),
    )
    assert any("invalid" in w.lower() or "unrecognized" in w.lower() for w in bad_period.warnings)

    # Empty dataset (headers only, 0 rows)
    empty_dir = _create_custom_dataset(
        tmp_path / "empty",
        {
            "intercompany_transactions": [],
            "process_orders": [],
            "material_consumption": [],
            "production_output": [],
            "bom_headers": [],
            "bom_components": [],
            "material_plant_master": [],
        },
    )
    b_empty = DataLoader().load_directory(empty_dir, mode="demo")
    dq_empty = DataValidator().validate(b_empty)
    assert dq_empty.total_datasets == 23
    pfg_empty = GraphBuilder().build(b_empty, force_rebuild=True)
    assert pfg_empty.graph.number_of_nodes() == 0
    tr_empty = engine.trace(pfg_empty, TraceRequest(material_id="RM001", direction="forward"))
    assert tr_empty.summary.total_nodes == 0


# ---------------------------------------------------------------------------
# F19 - Trace Depth and Relationship Filters
# ---------------------------------------------------------------------------

def test_f19_depth_truncation_and_relationship_filters():
    _, pfg, engine, _, _, _ = _load_engine("demo")
    shallow = engine.trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id="RM001::E01::P01",
            direction="forward",
            relationship_view="actual",
            max_depth=2,
        ),
    )
    # Depth 2 reaches RM001@P01 (0) -> RM001@P03 (1) -> IM001@P03 (2), stopping before P04/P05
    assert "FG001::E04::P04" not in {n.node_id for n in shallow.nodes}
    assert "truncated" in shallow.trace_completeness.lower() or any("depth" in w.lower() for w in shallow.warnings)

    ic_only = engine.trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id="RM001::E01::P01",
            direction="forward",
            relationship_types=["intercompany_transfer"],
        ),
    )
    assert all(e.relationship_type == "intercompany_transfer" for e in ic_only.edges)


# ---------------------------------------------------------------------------
# F20 - Summary Metrics Reconciliation
# ---------------------------------------------------------------------------

def test_f20_summary_metrics_reconcile_with_graph():
    _, pfg, engine, _, _, _ = _load_engine("demo")
    res = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="combined"),
    )
    assert res.summary.total_nodes == len(res.nodes)
    assert res.summary.total_edges == len(res.edges)
    assert res.summary.countries == len({n.country_id for n in res.nodes})
    assert res.summary.entities == len({n.entity_id for n in res.nodes})
    assert res.summary.plants == len({n.plant_id for n in res.nodes})
    assert res.summary.raw_materials == len({n.material_id for n in res.nodes if n.material_type == "raw material"})
    assert res.summary.intermediates == len({n.material_id for n in res.nodes if n.material_type == "intermediate product"})
    assert res.summary.finished_products == len({n.material_id for n in res.nodes if n.material_type == "finished product"})
    assert res.summary.ic_transfers == sum(1 for e in res.edges if e.relationship_type == "intercompany_transfer")
    assert res.summary.manufacturing_relationships == sum(1 for e in res.edges if e.relationship_type == "manufacturing")
    assert res.summary.planned_bom_relationships == sum(1 for e in res.edges if e.relationship_type == "planned_bom")
    # Refinement 1: manufacturing_levels counts manufacturing stages ONLY (3: IM001, IM002, FG001),
    # while max_relationship_depth counts total directed hops along longest path (5).
    assert res.summary.manufacturing_levels == 3
    assert res.summary.max_relationship_depth == 5

    bwd = engine.trace(
        pfg,
        TraceRequest(material_id="FG001", node_id="FG001::E04::P04", direction="backward", relationship_view="actual"),
    )
    assert bwd.summary.manufacturing_levels == 3
    assert bwd.summary.max_relationship_depth == 5

    both = engine.trace(
        pfg,
        TraceRequest(material_id="IM001", node_id="IM001::E03::P03", direction="both", relationship_view="actual"),
    )
    assert both.summary.manufacturing_levels == 3
    assert both.summary.max_relationship_depth == 5


# ---------------------------------------------------------------------------
# Refinement 2 & 3 - Supporting Record Truncation Metadata, Pagination, Batch Distinctions
# ---------------------------------------------------------------------------

def test_refinement_supporting_record_truncation_and_pagination():
    _, ext_pfg, engine, _, src_svc, _ = _load_engine("extended")
    res = engine.trace(
        ext_pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="actual"),
    )
    # 7 actual edges x 600 cycles = 4,200 total records; 7 x 50 = 350 returned initially
    assert res.total_supporting_records == 4200
    assert res.returned_supporting_records == 350
    assert res.supporting_records_truncated is True
    assert res.trace_granularity == "material_location_dependency"

    ic_edge = next(e for e in res.edges if e.edge_id == "intercompany_transfer::RM001::E01::P01->RM001::E03::P03")
    assert ic_edge.total_supporting_records == 600
    assert ic_edge.returned_supporting_records == 25
    assert ic_edge.records_truncated is True

    # Paginate all 600 records via SourceRecordService
    collected_ids = []
    offset = 0
    while True:
        page = src_svc.get_edge_records_paginated(ext_pfg, ic_edge.edge_id, offset=offset, limit=200)
        collected_ids.extend(r["record_id"] for r in page["records"])
        if not page["has_more"]:
            break
        offset += 200
    assert len(collected_ids) == 600
    assert len(set(collected_ids)) == 600


def test_refinement_batch_granularity_distinctions():
    bundle, pfg, engine, impact, _, _ = _load_engine("demo")
    tr = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E01::P01", direction="forward", relationship_view="actual"),
    )
    assert tr.trace_granularity == "material_location_dependency"
    assert "not confirmed physical batch" in tr.trace_completeness.lower()

    imp = impact.analyze(bundle, pfg, ImpactAnalysisRequest(transfer_price_id="TP000002"))
    assert imp.trace_granularity == "batch_linked_exposure"
    assert imp.summary.manufacturing_levels == 3
    assert imp.summary.max_relationship_depth == 5


# ---------------------------------------------------------------------------
# Refinement 4 - Multi-Receipt, Mid-Manufacturing & Unlinked Batch Temporal Fixtures
# ---------------------------------------------------------------------------

def test_refinement_multi_receipt_temporal_filtering_and_potential_exposure(tmp_path: Path):
    """Test multiple receipts on different dates, manufacturing between receipts, and unlinked batch classification."""
    demo_dir = FOUNDATION_DATA_ROOT / "demo"
    with (demo_dir / "transfer_price_history.csv").open(encoding="utf-8") as f:
        base_tp = list(csv.DictReader(f))

    fixture_dir = _create_custom_dataset(
        tmp_path,
        {
            "transfer_price_history": base_tp
            + [
                {
                    "transfer_price_id": "TP_P08_P03",
                    "material_id": "RM001",
                    "seller_entity_id": "E08",
                    "buyer_entity_id": "E03",
                    "pricing_group": "SYN",
                    "base_cost": "80",
                    "markup_percentage": "25",
                    "unit_transfer_price": "100.00",
                    "currency": "USD",
                    "valid_from": "2026-01-01",
                    "valid_to": "2026-12-31",
                    "price_change_reason": "Secondary US plant route",
                }
            ],
            "intercompany_transactions": [
                # Receipt 1 from P01 on Jan 05
                {
                    "transaction_id": "IC_R1",
                    "transaction_date": "2026-01-05",
                    "shipment_date": "2026-01-05",
                    "receipt_date": "2026-01-05",
                    "seller_entity_id": "E01",
                    "buyer_entity_id": "E03",
                    "source_plant_id": "P01",
                    "destination_plant_id": "P03",
                    "material_id": "RM001",
                    "quantity": "100",
                    "uom": "kg",
                    "transfer_price_id": "TP000001",
                    "unit_transfer_price": "100.00",
                    "transaction_currency": "USD",
                    "transaction_amount": "10000.00",
                    "transaction_status": "completed",
                    "source_batch_id": "B_P01_1",
                    "destination_batch_id": "B1",
                },
                # Receipt 2 from P08 on Feb 01
                {
                    "transaction_id": "IC_R2",
                    "transaction_date": "2026-02-01",
                    "shipment_date": "2026-02-01",
                    "receipt_date": "2026-02-01",
                    "seller_entity_id": "E08",
                    "buyer_entity_id": "E03",
                    "source_plant_id": "P08",
                    "destination_plant_id": "P03",
                    "material_id": "RM001",
                    "quantity": "100",
                    "uom": "kg",
                    "transfer_price_id": "TP_P08_P03",
                    "unit_transfer_price": "100.00",
                    "transaction_currency": "USD",
                    "transaction_amount": "10000.00",
                    "transaction_status": "completed",
                    "source_batch_id": "B_P08_1",
                    "destination_batch_id": "B2",
                },
                # Downstream transfer 1 (before Receipt 2!) on Jan 20 -> P04
                {
                    "transaction_id": "IC_D1",
                    "transaction_date": "2026-01-20",
                    "shipment_date": "2026-01-20",
                    "receipt_date": "2026-01-20",
                    "seller_entity_id": "E03",
                    "buyer_entity_id": "E04",
                    "source_plant_id": "P03",
                    "destination_plant_id": "P04",
                    "material_id": "IM001",
                    "quantity": "100",
                    "uom": "kg",
                    "transfer_price_id": "TP000007",
                    "unit_transfer_price": "108.00",
                    "transaction_currency": "USD",
                    "transaction_amount": "10800.00",
                    "transaction_status": "completed",
                    "source_batch_id": "B_IM_EXT",
                    "destination_batch_id": "B_IM_P04",
                },
                # Downstream transfer 2 (after PO_AFTER!) on Feb 20 -> P05
                {
                    "transaction_id": "IC_D2",
                    "transaction_date": "2026-02-20",
                    "shipment_date": "2026-02-20",
                    "receipt_date": "2026-02-20",
                    "seller_entity_id": "E03",
                    "buyer_entity_id": "E05",
                    "source_plant_id": "P03",
                    "destination_plant_id": "P05",
                    "material_id": "IM001",
                    "quantity": "100",
                    "uom": "kg",
                    "transfer_price_id": "TP000010",
                    "unit_transfer_price": "108.00",
                    "transaction_currency": "USD",
                    "transaction_amount": "10800.00",
                    "transaction_status": "completed",
                    "source_batch_id": "B_IM2",
                    "destination_batch_id": "B_IM_P05",
                },
            ],
            "process_orders": [
                {
                    "process_order_id": "PO_BETWEEN",
                    "plant_id": "P03",
                    "entity_id": "E03",
                    "output_material_id": "IM001",
                    "bom_id": "BOM000001",
                    "planned_output_quantity": "200",
                    "planned_start_date": "2026-01-15",
                    "actual_start_date": "2026-01-15",
                    "completion_date": "2026-01-15",
                    "order_status": "completed",
                },
                {
                    "process_order_id": "PO_AFTER",
                    "plant_id": "P03",
                    "entity_id": "E03",
                    "output_material_id": "IM001",
                    "bom_id": "BOM000001",
                    "planned_output_quantity": "200",
                    "planned_start_date": "2026-02-10",
                    "actual_start_date": "2026-02-10",
                    "completion_date": "2026-02-10",
                    "order_status": "completed",
                },
            ],
            "material_consumption": [
                # PO_BETWEEN uses an unrelated external batch B_EXT (NOT B1!)
                {
                    "consumption_id": "MC_BTW",
                    "process_order_id": "PO_BETWEEN",
                    "input_material_id": "RM001",
                    "plant_id": "P03",
                    "consumption_date": "2026-01-15",
                    "planned_quantity": "100",
                    "actual_quantity": "100",
                    "uom": "kg",
                    "inventory_batch_id": "B_EXT",
                    "actual_unit_cost": "100.00",
                    "cost_currency": "USD",
                    "actual_consumption_cost": "10000.00",
                    "baseline_unit_cost": "100",
                },
                # PO_AFTER uses B2 (from P08 receipt IC_R2)
                {
                    "consumption_id": "MC_AFT",
                    "process_order_id": "PO_AFTER",
                    "input_material_id": "RM001",
                    "plant_id": "P03",
                    "consumption_date": "2026-02-10",
                    "planned_quantity": "100",
                    "actual_quantity": "100",
                    "uom": "kg",
                    "inventory_batch_id": "B2",
                    "actual_unit_cost": "100.00",
                    "cost_currency": "USD",
                    "actual_consumption_cost": "10000.00",
                    "baseline_unit_cost": "100",
                },
            ],
            "production_output": [
                {
                    "production_output_id": "OUT_BTW",
                    "process_order_id": "PO_BETWEEN",
                    "material_id": "IM001",
                    "plant_id": "P03",
                    "production_date": "2026-01-15",
                    "output_batch_id": "B_IM_EXT",
                    "actual_output_quantity": "200",
                    "uom": "kg",
                    "yield_percentage": "100",
                },
                {
                    "production_output_id": "OUT_AFT",
                    "process_order_id": "PO_AFTER",
                    "material_id": "IM001",
                    "plant_id": "P03",
                    "production_date": "2026-02-10",
                    "output_batch_id": "B_IM2",
                    "actual_output_quantity": "200",
                    "uom": "kg",
                    "yield_percentage": "100",
                },
            ],
        },
    )
    bundle = DataLoader().load_directory(fixture_dir, mode="demo")
    pfg = GraphBuilder().build(bundle, force_rebuild=True)
    engine = TracingEngine()
    impact = ImpactAnalyzer()

    # 1) Forward trace from P08 (2026-02-01) must NOT reach P04 (IC_D1 was 2026-01-20 < 2026-02-01)
    p08_trace = engine.trace(
        pfg,
        TraceRequest(material_id="RM001", node_id="RM001::E08::P08", direction="forward", relationship_view="actual"),
    )
    p08_nodes = {n.node_id for n in p08_trace.nodes}
    assert "IM001::E05::P05" in p08_nodes
    assert "IM001::E04::P04" not in p08_nodes

    # 2) ImpactAnalysis on TP000001 (P01 -> P03, batch B1) must NOT claim confirmed batch linkage on IM001@P04 (B_EXT != B1)
    p01_imp = impact.analyze(
        bundle, pfg, ImpactAnalysisRequest(transfer_price_id="TP000001", relationship_view="actual")
    )
    p04_row = next(r for r in p01_imp.affected_products if r.node_id == "IM001::E04::P04")
    assert p04_row.exposure_type == "recorded_only"
    assert "potential" in p04_row.evidence_label.lower()


# ---------------------------------------------------------------------------
# Refinement 6 - Complex Network Scale, Multi-Plant, 4-Stage Deep, Retransfer Cycle
# ---------------------------------------------------------------------------

def test_refinement_complex_network_topology(tmp_path: Path):
    """Verify graph construction, multi-plant same-country isolation, 4-stage depth, branching/merging, and cycles."""
    demo_dir = FOUNDATION_DATA_ROOT / "demo"
    with (demo_dir / "materials.csv").open(encoding="utf-8") as f:
        mats = list(csv.DictReader(f))
    with (demo_dir / "transfer_price_history.csv").open(encoding="utf-8") as f:
        tps = list(csv.DictReader(f))

    # Add IM003 (stage 3) and FG004 (stage 4) + multi-plant routes across P01,P08 (US), P03,P12 (ID), P04 (SG), P05 (TH)
    tps_extra = tps + [
        {
            "transfer_price_id": "TP_CX_1", "material_id": "RM001", "seller_entity_id": "E08",
            "buyer_entity_id": "E03", "pricing_group": "SYN", "base_cost": "80", "markup_percentage": "20",
            "unit_transfer_price": "96.00", "currency": "USD", "valid_from": "2026-01-01", "valid_to": "2026-12-31",
            "price_change_reason": "Complex network",
        },
        {
            "transfer_price_id": "TP_CX_2", "material_id": "RM001", "seller_entity_id": "E03",
            "buyer_entity_id": "E08", "pricing_group": "SYN", "base_cost": "80", "markup_percentage": "20",
            "unit_transfer_price": "96.00", "currency": "USD", "valid_from": "2026-01-01", "valid_to": "2026-12-31",
            "price_change_reason": "Retransfer",
        },
        {
            "transfer_price_id": "TP_CX_3", "material_id": "IM002", "seller_entity_id": "E04",
            "buyer_entity_id": "E05", "pricing_group": "SYN", "base_cost": "100", "markup_percentage": "10",
            "unit_transfer_price": "110.00", "currency": "USD", "valid_from": "2026-01-01", "valid_to": "2026-12-31",
            "price_change_reason": "Cross-hub IM002",
        },
    ]

    def mk_ic(tid, d, se, be, sp, dp, mid, tp_id, sb, db):
        return {
            "transaction_id": tid, "transaction_date": d, "shipment_date": d, "receipt_date": d,
            "seller_entity_id": se, "buyer_entity_id": be, "source_plant_id": sp, "destination_plant_id": dp,
            "material_id": mid, "quantity": "100", "uom": "kg", "transfer_price_id": tp_id,
            "unit_transfer_price": "100.00", "transaction_currency": "USD", "transaction_amount": "10000.00",
            "transaction_status": "completed", "source_batch_id": sb, "destination_batch_id": db,
        }

    def mk_po(pid, pl, ent, out_m, bom_id, d):
        return {
            "process_order_id": pid, "plant_id": pl, "entity_id": ent, "output_material_id": out_m,
            "bom_id": bom_id, "planned_output_quantity": "100", "planned_start_date": d,
            "actual_start_date": d, "completion_date": d, "order_status": "completed",
        }

    def mk_mc(cid, pid, in_m, pl, d, b):
        return {
            "consumption_id": cid, "process_order_id": pid, "input_material_id": in_m, "plant_id": pl,
            "consumption_date": d, "planned_quantity": "100", "actual_quantity": "100", "uom": "kg",
            "inventory_batch_id": b, "actual_unit_cost": "50.00", "cost_currency": "USD",
            "actual_consumption_cost": "5000.00", "baseline_unit_cost": "50",
        }

    def mk_out(oid, pid, m, pl, d, b):
        return {
            "production_output_id": oid, "process_order_id": pid, "material_id": m, "plant_id": pl,
            "production_date": d, "output_batch_id": b, "actual_output_quantity": "100", "uom": "kg",
            "yield_percentage": "100",
        }

    ic_rows = [
        mk_ic("IC_C1", "2026-01-02", "E01", "E03", "P01", "P03", "RM001", "TP000001", "BC1", "BC2"),
        # Chronologically valid retransfer cycle: P03 (Jan 2) -> P08 (Jan 4) -> P03 (Jan 5)
        mk_ic("IC_C2", "2026-01-05", "E08", "E03", "P08", "P03", "RM001", "TP_CX_1", "BC3", "BC4"),
        mk_ic("IC_C3", "2026-01-04", "E03", "E08", "P03", "P08", "RM001", "TP_CX_2", "BC2", "BC5"),
        mk_ic("IC_C4", "2026-01-02", "E02", "E03", "P02", "P03", "RM002", "TP000004", "BC6", "BC7"),
        mk_ic("IC_C5", "2026-01-06", "E03", "E04", "P03", "P04", "IM001", "TP000007", "BC8", "BC9"),
        mk_ic("IC_C6", "2026-01-06", "E03", "E05", "P03", "P05", "IM001", "TP000010", "BC8", "BC10"),
        mk_ic("IC_C7", "2026-01-08", "E04", "E05", "P04", "P05", "IM002", "TP_CX_3", "BC11", "BC12"),
    ]
    po_rows = [
        # Stage 1: RM001 + RM002 -> IM001 @ P03
        mk_po("PO_C1", "P03", "E03", "IM001", "BOM000001", "2026-01-05"),
        # Stage 2: IM001 + RM003 -> IM002 @ P04
        mk_po("PO_C2", "P04", "E04", "IM002", "BOM000002", "2026-01-07"),
        # Stage 3: IM002 + RM004 -> FG001 @ P04 (branch 1)
        mk_po("PO_C3", "P04", "E04", "FG001", "BOM000003", "2026-01-09"),
        # Stage 3b: IM002 + IM001 -> IM003 @ P05 (merging across hubs!)
        mk_po("PO_C4", "P05", "E05", "IM003", "BOM000004", "2026-01-09"),
        # Stage 4: IM003 + RM005 -> FG004 @ P05 (4 manufacturing stages deep!)
        mk_po("PO_C5", "P05", "E05", "FG004", "BOM000004", "2026-01-10"),
        # Isolated same-country plant P12 (ID): RM007 -> IM004 -> FG005 (must NOT mix with P03!)
        mk_po("PO_C6", "P12", "E03", "IM004", "BOM000001", "2026-01-05"),
        mk_po("PO_C7", "P12", "E03", "FG005", "BOM000001", "2026-01-06"),
        # Isolated P07 (MY): RM006 -> FG003
        mk_po("PO_C8", "P07", "E07", "FG003", "BOM000005", "2026-01-05"),
    ]
    mc_rows = [
        mk_mc("MC_C1", "PO_C1", "RM001", "P03", "2026-01-05", "BC2"),
        mk_mc("MC_C2", "PO_C1", "RM002", "P03", "2026-01-05", "BC7"),
        mk_mc("MC_C3", "PO_C2", "IM001", "P04", "2026-01-07", "BC9"),
        mk_mc("MC_C4", "PO_C2", "RM003", "P04", "2026-01-07", "BRM3"),
        mk_mc("MC_C5", "PO_C3", "IM002", "P04", "2026-01-09", "BC11"),
        mk_mc("MC_C6", "PO_C3", "RM004", "P04", "2026-01-09", "BRM4"),
        mk_mc("MC_C7", "PO_C4", "IM002", "P05", "2026-01-09", "BC12"),
        mk_mc("MC_C8", "PO_C4", "IM001", "P05", "2026-01-09", "BC10"),
        mk_mc("MC_C9", "PO_C5", "IM003", "P05", "2026-01-10", "BC13"),
        mk_mc("MC_C10", "PO_C5", "RM005", "P05", "2026-01-10", "BRM5"),
        mk_mc("MC_C11", "PO_C6", "RM007", "P12", "2026-01-05", "BRM7"),
        mk_mc("MC_C12", "PO_C7", "IM004", "P12", "2026-01-06", "BIM4"),
        mk_mc("MC_C13", "PO_C8", "RM006", "P07", "2026-01-05", "BRM6"),
    ]
    out_rows = [
        mk_out("OUT_C1", "PO_C1", "IM001", "P03", "2026-01-05", "BC8"),
        mk_out("OUT_C2", "PO_C2", "IM002", "P04", "2026-01-07", "BC11"),
        mk_out("OUT_C3", "PO_C3", "FG001", "P04", "2026-01-09", "BFG1"),
        mk_out("OUT_C4", "PO_C4", "IM003", "P05", "2026-01-09", "BC13"),
        mk_out("OUT_C5", "PO_C5", "FG004", "P05", "2026-01-10", "BFG4"),
        mk_out("OUT_C6", "PO_C6", "IM004", "P12", "2026-01-05", "BIM4"),
        mk_out("OUT_C7", "PO_C7", "FG005", "P12", "2026-01-06", "BFG5"),
        mk_out("OUT_C8", "PO_C8", "FG003", "P07", "2026-01-05", "BFG3"),
    ]

    cx_dir = _create_custom_dataset(
        tmp_path,
        {
            "materials": mats,
            "transfer_price_history": tps_extra,
            "intercompany_transactions": ic_rows,
            "process_orders": po_rows,
            "material_consumption": mc_rows,
            "production_output": out_rows,
        },
    )
    bundle = DataLoader().load_directory(cx_dir, mode="demo")
    pfg = GraphBuilder().build(bundle, force_rebuild=True)
    assert len(pfg.active_node_ids) >= 20

    engine = TracingEngine()
    res = engine.trace(
        pfg,
        TraceRequest(
            material_id="RM001",
            node_id="RM001::E01::P01",
            direction="forward",
            relationship_view="actual",
            max_depth=10,
        ),
    )
    fg_mats = {n.material_id for n in res.nodes if n.material_type == "finished product"}
    assert fg_mats == {"FG001", "FG004"}
    # Same-country plant P12 (FG005) and MY P07 (FG003) must remain isolated!
    assert "FG005" not in {n.material_id for n in res.nodes}
    assert "FG003" not in {n.material_id for n in res.nodes}
    # 4 manufacturing stages along path RM001->IM001->IM002->IM003->FG004 (cycles & IC hops must NOT inflate count!)
    assert res.summary.manufacturing_levels == 4
    # Legitimate retransfer cycle (P03 <-> P08) must be detected cleanly without infinite loop
    assert any("retransfer" in w.lower() for w in res.warnings)
    assert res.query_time_ms < 200.0

