"""REST API router for UC02 P02 Product Flow Explorer."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.config import DATASET_SPEC_MAP, get_settings
from app.schemas.models import (
    AssistantChatRequest,
    AssistantChatResponse,
    DataQualityReport,
    DatasetMode,
    DatasetModeRequest,
    DatasetPreviewResponse,
    HealthResponse,
    ImpactAnalysisRequest,
    ImpactAnalysisResponse,
    MaterialDetailResponse,
    MaterialLocation,
    MaterialSummary,
    OverviewCountryLink,
    OverviewCountryNode,
    OverviewResponse,
    TraceRequest,
    TraceResponse,
    TransferPriceEvent,
)
from app.services.gemini_service import get_gemini_service
from app.services.data_loader import get_data_loader
from app.services.data_validator import get_data_validator
from app.services.graph_builder import get_graph_builder
from app.services.impact_analyzer import get_impact_analyzer
from app.services.source_record_service import get_source_record_service
from app.services.tracing_engine import get_tracing_engine, resolve_period_bounds

router = APIRouter(prefix="/api")

# Active runtime dataset mode (switchable via /api/dataset/mode or per-request query param)
_runtime_state: Dict[str, str] = {"mode": get_settings().default_dataset}


def _resolve_context(mode: Optional[DatasetMode] = None):
    active_mode = mode or _runtime_state["mode"]
    loader = get_data_loader()
    builder = get_graph_builder()
    bundle = loader.load_mode(active_mode)
    pfg = builder.build(bundle)
    return bundle, pfg


@router.get("/health", response_model=HealthResponse, tags=["System"])
def health(mode: Optional[DatasetMode] = None) -> HealthResponse:
    bundle, pfg = _resolve_context(mode)
    gemini = get_gemini_service()
    settings = get_settings()
    return HealthResponse(
        status="ok",
        dataset_mode=bundle.mode,  # type: ignore[arg-type]
        assistant_configured=gemini.is_configured(),
        assistant_model=settings.gemini_model,
        assistant_provider="gemini",
        datasets_loaded=len(bundle.tables),
        graph_nodes=pfg.graph.number_of_nodes(),
        graph_edges=pfg.graph.number_of_edges(),
    )


@router.get("/dataset/mode", tags=["System"])
def get_dataset_mode() -> Dict[str, str]:
    return {"mode": _runtime_state["mode"]}


@router.post("/dataset/mode", tags=["System"])
def set_dataset_mode(req: DatasetModeRequest) -> Dict[str, Any]:
    _runtime_state["mode"] = req.mode
    bundle, pfg = _resolve_context(req.mode)
    return {
        "mode": bundle.mode,
        "graph_nodes": pfg.graph.number_of_nodes(),
        "graph_edges": pfg.graph.number_of_edges(),
    }


@router.get("/periods", tags=["Metadata"])
def list_periods(mode: Optional[DatasetMode] = None) -> List[Dict[str, str]]:
    _, pfg = _resolve_context(mode)
    periods = [
        {"id": "all", "label": "FY 2026 (All)"},
        {"id": "Q1 2026", "label": "Q1 2026 (Jan–Mar)"},
        {"id": "Q2 2026", "label": "Q2 2026 (Apr–Jun)"},
    ]
    if any(m >= "2026-07" for m in pfg.available_months):
        periods.extend(
            [
                {"id": "Q3 2026", "label": "Q3 2026 (Jul–Sep)"},
                {"id": "Q4 2026", "label": "Q4 2026 (Oct–Dec)"},
            ]
        )
    for ym in pfg.available_months:
        periods.append({"id": ym, "label": ym})
    return periods


@router.get("/countries", tags=["Metadata"])
def list_countries(mode: Optional[DatasetMode] = None) -> List[Dict[str, Any]]:
    bundle, _ = _resolve_context(mode)
    return bundle.raw_records.get("countries", [])


@router.get("/entities", tags=["Metadata"])
def list_entities(mode: Optional[DatasetMode] = None) -> List[Dict[str, Any]]:
    bundle, _ = _resolve_context(mode)
    return bundle.raw_records.get("entities", [])


@router.get("/plants", tags=["Metadata"])
def list_plants(mode: Optional[DatasetMode] = None) -> List[Dict[str, Any]]:
    bundle, _ = _resolve_context(mode)
    return bundle.raw_records.get("plants", [])


@router.get("/overview", response_model=OverviewResponse, tags=["Overview"])
def get_overview(
    reporting_period: str = Query(default="all"),
    mode: Optional[DatasetMode] = None,
) -> OverviewResponse:
    bundle, pfg = _resolve_context(mode)
    start_date, end_date = resolve_period_bounds(reporting_period)

    countries = bundle.raw_records.get("countries", [])
    entities = bundle.raw_records.get("entities", [])
    plants = bundle.raw_records.get("plants", [])
    materials = bundle.raw_records.get("materials", [])
    txns = bundle.raw_records.get("intercompany_transactions", [])
    orders = bundle.raw_records.get("process_orders", [])

    if start_date or end_date:
        txns = [
            t for t in txns
            if (not start_date or t["transaction_date"] >= start_date)
            and (not end_date or t["transaction_date"] <= end_date)
        ]
        orders = [
            o for o in orders
            if (not start_date or o["completion_date"] >= start_date)
            and (not end_date or o["completion_date"] <= end_date)
        ]

    active_countries = {pfg.nodes_meta[nid]["country_id"] for nid in pfg.active_node_ids}
    active_entities = {pfg.nodes_meta[nid]["entity_id"] for nid in pfg.active_node_ids}
    active_plants = {pfg.nodes_meta[nid]["plant_id"] for nid in pfg.active_node_ids}
    active_mats = {pfg.nodes_meta[nid]["material_id"] for nid in pfg.active_node_ids}

    mat_dist: Dict[str, int] = {"raw material": 0, "intermediate product": 0, "finished product": 0}
    active_mat_dist: Dict[str, int] = {"raw material": 0, "intermediate product": 0, "finished product": 0}
    for m in materials:
        mt = m["material_type"]
        mat_dist[mt] = mat_dist.get(mt, 0) + 1
        if m["material_id"] in active_mats:
            active_mat_dist[mt] = active_mat_dist.get(mt, 0) + 1

    country_nodes = [
        OverviewCountryNode(
            country_id=c["country_id"],
            country_name=c["country_name"],
            region=c["region"],
            active=c["country_id"] in active_countries,
            plant_count=sum(1 for p in plants if p["location"] == c["country_id"]),
            entity_count=sum(1 for e in entities if e["country_id"] == c["country_id"]),
        )
        for c in countries
    ]

    link_agg: Dict[tuple, Dict[str, Any]] = {}
    for eid, em in pfg.edges_meta.items():
        if em["relationship_type"] == "planned_bom":
            continue
        sc = pfg.nodes_meta[em["source"]]["country_id"]
        tc = pfg.nodes_meta[em["target"]]["country_id"]
        if sc == tc:
            continue
        key = (sc, tc)
        if key not in link_agg:
            link_agg[key] = {"rels": set(), "count": 0}
        link_agg[key]["rels"].add(em["relationship_type"])
        link_agg[key]["count"] += em["record_count"]

    country_links = [
        OverviewCountryLink(
            source_country_id=sc,
            target_country_id=tc,
            relationship_types=sorted(v["rels"]),
            transaction_count=v["count"],
        )
        for (sc, tc), v in link_agg.items()
    ]

    tp_events = get_impact_analyzer().list_transfer_price_events(bundle, pfg)
    ic_lanes = sum(1 for em in pfg.edges_meta.values() if em["relationship_type"] == "intercompany_transfer")
    mfg_lanes = sum(1 for em in pfg.edges_meta.values() if em["relationship_type"] == "manufacturing")

    return OverviewResponse(
        dataset_mode=bundle.mode,  # type: ignore[arg-type]
        reporting_period=reporting_period,
        total_countries=len(countries),
        active_countries=len(active_countries),
        total_entities=len(entities),
        active_entities=len(active_entities),
        total_plants=len(plants),
        active_plants=len(active_plants),
        total_materials=len(materials),
        active_materials=len(active_mats),
        ic_transfer_lanes=ic_lanes,
        ic_transfer_records=len(txns),
        manufacturing_links=mfg_lanes,
        process_order_records=len(orders),
        material_distribution=mat_dist,
        active_material_distribution=active_mat_dist,
        country_nodes=country_nodes,
        country_links=country_links,
        recent_transfer_price_changes=tp_events,
        limitations=list(bundle.scenario_catalog.get("limitations", [])),
    )


@router.get("/materials", response_model=List[MaterialSummary], tags=["Materials"])
def list_materials(
    search: Optional[str] = None,
    material_type: Optional[str] = None,
    active_only: bool = False,
    mode: Optional[DatasetMode] = None,
) -> List[MaterialSummary]:
    bundle, pfg = _resolve_context(mode)
    return get_source_record_service().list_materials(
        bundle, pfg, search=search, material_type=material_type, active_only=active_only
    )


@router.get("/materials/{material_id}", response_model=MaterialDetailResponse, tags=["Materials"])
def get_material_detail(material_id: str, mode: Optional[DatasetMode] = None) -> MaterialDetailResponse:
    bundle, pfg = _resolve_context(mode)
    try:
        return get_source_record_service().get_material_detail(bundle, pfg, material_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/materials/{material_id}/locations", response_model=List[MaterialLocation], tags=["Materials"])
def get_material_locations(material_id: str, mode: Optional[DatasetMode] = None) -> List[MaterialLocation]:
    bundle, pfg = _resolve_context(mode)
    try:
        return get_source_record_service().get_material_detail(bundle, pfg, material_id).locations
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/transfer-price-changes", response_model=List[TransferPriceEvent], tags=["Impact Analysis"])
def list_transfer_price_changes(
    only_changes: bool = False,
    mode: Optional[DatasetMode] = None,
) -> List[TransferPriceEvent]:
    bundle, pfg = _resolve_context(mode)
    events = get_impact_analyzer().list_transfer_price_events(bundle, pfg)
    if only_changes:
        return [e for e in events if e.has_price_change]
    return events


@router.post("/trace/forward", response_model=TraceResponse, tags=["Tracing"])
def trace_forward(
    request: TraceRequest,
    strict_location: bool = Query(default=False),
    mode: Optional[DatasetMode] = None,
) -> TraceResponse:
    _, pfg = _resolve_context(mode)
    req = request.model_copy(update={"direction": "forward"})
    return get_tracing_engine().trace(pfg, req, strict_location=strict_location)


@router.post("/trace/backward", response_model=TraceResponse, tags=["Tracing"])
def trace_backward(
    request: TraceRequest,
    strict_location: bool = Query(default=False),
    mode: Optional[DatasetMode] = None,
) -> TraceResponse:
    _, pfg = _resolve_context(mode)
    req = request.model_copy(update={"direction": "backward"})
    return get_tracing_engine().trace(pfg, req, strict_location=strict_location)


@router.post("/trace/both", response_model=TraceResponse, tags=["Tracing"])
def trace_both(
    request: TraceRequest,
    strict_location: bool = Query(default=False),
    mode: Optional[DatasetMode] = None,
) -> TraceResponse:
    _, pfg = _resolve_context(mode)
    req = request.model_copy(update={"direction": "both"})
    return get_tracing_engine().trace(pfg, req, strict_location=strict_location)


@router.post("/impact-analysis", response_model=ImpactAnalysisResponse, tags=["Impact Analysis"])
def run_impact_analysis(
    request: ImpactAnalysisRequest,
    mode: Optional[DatasetMode] = None,
) -> ImpactAnalysisResponse:
    bundle, pfg = _resolve_context(mode)
    try:
        return get_impact_analyzer().analyze(bundle, pfg, request)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/graph/nodes/{node_id:path}", tags=["Graph"])
def get_graph_node(node_id: str, mode: Optional[DatasetMode] = None) -> Dict[str, Any]:
    _, pfg = _resolve_context(mode)
    try:
        return get_source_record_service().get_node_details(pfg, node_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/graph/edges/{edge_id:path}/records", tags=["Graph"])
def get_graph_edge_records(
    edge_id: str,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=500),
    reporting_period: str = Query(default="all"),
    relationship_view: str = Query(default="combined"),
    mode: Optional[DatasetMode] = None,
) -> Dict[str, Any]:
    _, pfg = _resolve_context(mode)
    try:
        return get_source_record_service().get_edge_records_paginated(
            pfg,
            edge_id,
            offset=offset,
            limit=limit,
            reporting_period=reporting_period,
            relationship_view=relationship_view,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/graph/edges/{edge_id:path}", tags=["Graph"])
def get_graph_edge(edge_id: str, mode: Optional[DatasetMode] = None) -> Dict[str, Any]:
    _, pfg = _resolve_context(mode)
    try:
        return get_source_record_service().get_edge_details(pfg, edge_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/transactions/{transaction_id}", tags=["Source Records"])
def get_transaction_detail(transaction_id: str, mode: Optional[DatasetMode] = None) -> Dict[str, Any]:
    bundle, pfg = _resolve_context(mode)
    try:
        return get_source_record_service().get_transaction(bundle, pfg, transaction_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/process-orders/{process_order_id}", tags=["Source Records"])
def get_process_order_detail(process_order_id: str, mode: Optional[DatasetMode] = None) -> Dict[str, Any]:
    bundle, pfg = _resolve_context(mode)
    try:
        return get_source_record_service().get_process_order(bundle, pfg, process_order_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/data-sources", response_model=DataQualityReport, tags=["Data Quality"])
def get_data_sources(mode: Optional[DatasetMode] = None) -> DataQualityReport:
    bundle, _ = _resolve_context(mode)
    return get_data_validator().validate(bundle)


@router.get("/data-quality", response_model=DataQualityReport, tags=["Data Quality"])
def get_data_quality(mode: Optional[DatasetMode] = None) -> DataQualityReport:
    bundle, _ = _resolve_context(mode)
    return get_data_validator().validate(bundle)


@router.get("/data-sources/{dataset_name}/preview", response_model=DatasetPreviewResponse, tags=["Data Quality"])
def preview_dataset(
    dataset_name: str,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    mode: Optional[DatasetMode] = None,
) -> DatasetPreviewResponse:
    bundle, _ = _resolve_context(mode)
    clean_name = dataset_name.replace(".csv", "")
    spec = DATASET_SPEC_MAP.get(clean_name)
    if not spec:
        raise HTTPException(status_code=404, detail=f"Unknown dataset: {dataset_name}")

    df = bundle.tables.get(clean_name)
    rows_all = bundle.raw_records.get(clean_name, [])
    dq = get_data_validator().validate(bundle)
    related_checks = [c for c in dq.checks if clean_name in c.check.lower() or not c.passed]

    return DatasetPreviewResponse(
        dataset_name=clean_name,
        filename=spec.filename,
        business_purpose=spec.business_purpose,
        total_rows=len(rows_all),
        columns=list(df.columns) if df is not None else spec.required_columns,
        rows=rows_all[offset : offset + limit],
        dictionary=bundle.data_dictionary.get(clean_name, []),
        quality_checks=related_checks[:15],
    )


@router.post("/assistant/chat", response_model=AssistantChatResponse, tags=["Gemini Assistant"])
def assistant_chat(request: AssistantChatRequest) -> AssistantChatResponse:
    bundle, pfg = _resolve_context(request.dataset_mode)
    return get_gemini_service().chat(bundle, pfg, request)
