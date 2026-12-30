"""Tests for transfer-price dependency impact identification."""

from __future__ import annotations

from app.schemas.models import ImpactAnalysisRequest
from app.services.data_loader import DataLoader
from app.services.graph_builder import GraphBuilder
from app.services.impact_analyzer import ImpactAnalyzer


def test_rm001_april_price_change_impact_demo():
    loader = DataLoader()
    bundle = loader.load_mode("demo")
    pfg = GraphBuilder().build(bundle)
    analyzer = ImpactAnalyzer()

    res = analyzer.analyze(
        bundle,
        pfg,
        ImpactAnalysisRequest(transfer_price_id="TP000002", reporting_period="all"),
    )
    assert res.event.material_id == "RM001"
    assert res.event.previous_price == 100.0
    assert res.event.current_price == 120.0
    assert res.event.effective_date == "2026-04-01"

    affected_mats = {r.material_id for r in res.affected_products}
    assert affected_mats == {"IM001", "IM002", "FG001", "FG002"}
    assert "FG003" not in affected_mats
    assert "RM002" not in affected_mats

    # Verify chronological filtering: no supporting record before 2026-04-01
    for rec in res.supporting_records:
        if rec.relationship_type != "planned_bom" and rec.record_date:
            assert rec.record_date >= "2026-04-01"

    # Batch lineage should be confirmed on downstream nodes in demo
    assert res.exposure_summary["batch_linked"] >= 1


def test_july_price_change_planned_only_in_demo_and_recorded_in_extended():
    loader = DataLoader()
    analyzer = ImpactAnalyzer()

    demo_bundle = loader.load_mode("demo")
    demo_pfg = GraphBuilder().build(demo_bundle)
    demo_res = analyzer.analyze(
        demo_bundle,
        demo_pfg,
        ImpactAnalysisRequest(transfer_price_id="TP000003", reporting_period="all"),
    )
    # Demo only runs Jan-Jun 2026, so Jul 2026 change has no recorded transactions -> planned_only only
    assert demo_res.exposure_summary["batch_linked"] == 0
    assert demo_res.exposure_summary["recorded_only"] == 0
    assert demo_res.exposure_summary["planned_only"] >= 1
    assert len(demo_res.warnings) >= 1

    ext_bundle = loader.load_mode("extended")
    ext_pfg = GraphBuilder().build(ext_bundle)
    ext_res = analyzer.analyze(
        ext_bundle,
        ext_pfg,
        ImpactAnalysisRequest(transfer_price_id="TP000003", reporting_period="all"),
    )
    assert ext_res.exposure_summary["batch_linked"] >= 1
