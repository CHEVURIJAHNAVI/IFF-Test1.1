"""API request and response Pydantic schemas."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

TraceDirection = Literal["forward", "backward", "both"]
RelationshipView = Literal["combined", "actual", "planned"]
DatasetMode = Literal["demo", "extended"]


class HealthResponse(BaseModel):
    status: str
    dataset_mode: DatasetMode
    assistant_configured: bool
    assistant_model: str
    assistant_provider: str = "gemini"
    datasets_loaded: int
    graph_nodes: int
    graph_edges: int
    version: str = "1.0.0"


class DatasetModeRequest(BaseModel):
    mode: DatasetMode


class MaterialLocation(BaseModel):
    node_id: str
    material_id: str
    material_name: str
    material_type: str
    entity_id: str
    entity_name: str
    plant_id: str
    plant_name: str
    plant_type: str
    country_id: str
    country_name: str
    region: str
    uom: str
    procurement_type: Optional[str] = None
    manufacturing_enabled: Optional[bool] = None
    is_active_in_flows: bool = True
    upstream_count: int = 0
    downstream_count: int = 0
    transfer_count: int = 0
    manufacturing_count: int = 0


class MaterialSummary(BaseModel):
    material_id: str
    material_name: str
    material_type: str
    material_group: str
    base_uom: str
    active_status: bool
    is_active_in_flows: bool
    location_count: int
    locations: List[MaterialLocation] = Field(default_factory=list)


class TransferPriceEvent(BaseModel):
    event_id: str
    transfer_price_id: str
    previous_transfer_price_id: Optional[str] = None
    material_id: str
    material_name: str
    seller_entity_id: str
    seller_entity_name: str
    buyer_entity_id: str
    buyer_entity_name: str
    source_plant_id: Optional[str] = None
    source_plant_name: Optional[str] = None
    destination_plant_id: Optional[str] = None
    destination_plant_name: Optional[str] = None
    source_country_id: str
    source_country_name: str
    destination_country_id: str
    destination_country_name: str
    previous_price: Optional[float] = None
    current_price: float
    price_delta: Optional[float] = None
    price_delta_pct: Optional[float] = None
    currency: str
    effective_date: str
    valid_to: str
    price_change_reason: str
    has_price_change: bool
    matching_transactions_count: int = 0


class OverviewCountryNode(BaseModel):
    country_id: str
    country_name: str
    region: str
    active: bool
    plant_count: int
    entity_count: int


class OverviewCountryLink(BaseModel):
    source_country_id: str
    target_country_id: str
    relationship_types: List[str]
    transaction_count: int


class OverviewResponse(BaseModel):
    dataset_mode: DatasetMode
    reporting_period: str
    total_countries: int
    active_countries: int
    total_entities: int
    active_entities: int
    total_plants: int
    active_plants: int
    total_materials: int
    active_materials: int
    ic_transfer_lanes: int
    ic_transfer_records: int
    manufacturing_links: int
    process_order_records: int
    material_distribution: Dict[str, int]
    active_material_distribution: Dict[str, int]
    country_nodes: List[OverviewCountryNode]
    country_links: List[OverviewCountryLink]
    recent_transfer_price_changes: List[TransferPriceEvent]
    limitations: List[str] = Field(default_factory=list)


class GraphNode(BaseModel):
    node_id: str
    material_id: str
    material_name: str
    material_type: str
    entity_id: str
    entity_name: str
    plant_id: str
    plant_name: str
    plant_type: str
    country_id: str
    country_name: str
    region: str
    uom: str
    stage_level: int = 0
    is_origin: bool = False
    is_selected: bool = False
    is_active_in_flows: bool = True
    upstream_links: int = 0
    downstream_links: int = 0
    ic_transfers: int = 0
    supporting_record_ids: List[str] = Field(default_factory=list)


class GraphEdge(BaseModel):
    edge_id: str
    source: str
    target: str
    relationship_type: Literal["intercompany_transfer", "manufacturing", "planned_bom"]
    label: str
    source_material_id: str
    source_material_name: str
    target_material_id: str
    target_material_name: str
    source_country_name: str
    target_country_name: str
    source_plant_id: str
    target_plant_id: str
    source_entity_id: str
    target_entity_id: str
    record_count: int
    primary_record_id: str
    supporting_record_ids: List[str]
    total_supporting_records: int = 0
    returned_supporting_records: int = 0
    records_truncated: bool = False
    min_date: Optional[str] = None
    max_date: Optional[str] = None
    total_quantity: Optional[float] = None
    uom: str = "kg"
    unit_transfer_prices: List[float] = Field(default_factory=list)
    currency: Optional[str] = None
    bom_id: Optional[str] = None
    bom_version: Optional[str] = None
    is_planned_only: bool = False
    is_inferred_sourcing: bool = False
    exposure_classification: Optional[Literal["recorded", "planned_only", "inferred_tp_sourcing", "batch_linked"]] = None


class TraceSummary(BaseModel):
    countries: int
    entities: int
    plants: int
    raw_materials: int
    intermediates: int
    finished_products: int
    manufacturing_levels: int
    max_relationship_depth: int = 0
    total_nodes: int
    total_edges: int
    ic_transfers: int
    manufacturing_relationships: int
    planned_bom_relationships: int


class DependencyPath(BaseModel):
    path_id: str
    node_ids: List[str]
    labels: List[str]
    relationship_types: List[str]
    depth: int
    terminal_material_id: str
    terminal_material_name: str
    terminal_country: str
    evidence_status: str


class SupportingRecordRow(BaseModel):
    row_id: str
    edge_id: str
    relationship_type: Literal["intercompany_transfer", "manufacturing", "planned_bom"]
    from_material_id: str
    from_material_name: str
    from_location: str
    from_country: str
    to_material_id: str
    to_material_name: str
    to_location: str
    to_country: str
    supporting_record_id: str
    supporting_record_type: str
    record_date: Optional[str] = None
    quantity: Optional[float] = None
    uom: str = "kg"
    status: str
    source_table: str
    details: Dict[str, Any] = Field(default_factory=dict)


class TraceRequest(BaseModel):
    material_id: str
    node_id: Optional[str] = None
    country_id: Optional[str] = None
    entity_id: Optional[str] = None
    plant_id: Optional[str] = None
    material_type: Optional[str] = None
    reporting_period: Optional[str] = "all"
    relationship_view: RelationshipView = "combined"
    relationship_types: Optional[List[Literal["intercompany_transfer", "manufacturing", "planned_bom"]]] = None
    max_depth: int = Field(default=6, ge=1, le=12)
    direction: TraceDirection = "forward"


class TraceResponse(BaseModel):
    selected_node: Optional[GraphNode] = None
    candidate_nodes: List[MaterialLocation] = Field(default_factory=list)
    ambiguous: bool = False
    direction: TraceDirection
    relationship_view: RelationshipView
    applied_filters: Dict[str, Any]
    summary: TraceSummary
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    dependency_paths: List[DependencyPath]
    supporting_records: List[SupportingRecordRow]
    total_supporting_records: int = 0
    returned_supporting_records: int = 0
    supporting_records_truncated: bool = False
    trace_granularity: Literal["material_location_dependency", "chronological_event_path", "batch_linked_exposure"] = "material_location_dependency"
    warnings: List[str] = Field(default_factory=list)
    trace_completeness: str
    query_time_ms: float


class ImpactAnalysisRequest(BaseModel):
    transfer_price_id: str
    material_id: Optional[str] = None
    seller_entity_id: Optional[str] = None
    buyer_entity_id: Optional[str] = None
    source_plant_id: Optional[str] = None
    destination_plant_id: Optional[str] = None
    effective_date: Optional[str] = None
    reporting_period: Optional[str] = "all"
    relationship_view: RelationshipView = "combined"
    max_depth: int = Field(default=6, ge=1, le=12)


class AffectedProductRow(BaseModel):
    node_id: str
    material_id: str
    material_name: str
    material_type: str
    country_id: str
    country_name: str
    entity_id: str
    entity_name: str
    plant_id: str
    plant_name: str
    dependency_path: str
    path_node_ids: List[str]
    path_edge_ids: List[str]
    level: int
    exposure_type: Literal["recorded_and_bom", "recorded_only", "planned_only", "batch_linked"]
    evidence_label: str
    supporting_record_ids: List[str]


class ImpactAnalysisResponse(BaseModel):
    event: TransferPriceEvent
    applied_filters: Dict[str, Any]
    summary: TraceSummary
    affected_products: List[AffectedProductRow]
    nodes: List[GraphNode]
    edges: List[GraphEdge]
    supporting_records: List[SupportingRecordRow]
    warnings: List[str] = Field(default_factory=list)
    scope_note: str
    trace_granularity: Literal["material_location_dependency", "chronological_event_path", "batch_linked_exposure"] = "material_location_dependency"
    exposure_summary: Dict[str, int]
    query_time_ms: float


class MaterialDetailResponse(BaseModel):
    material: MaterialSummary
    locations: List[MaterialLocation]
    stats: Dict[str, int]
    upstream_relationships: List[SupportingRecordRow]
    downstream_relationships: List[SupportingRecordRow]
    intercompany_transfers: List[Dict[str, Any]]
    manufacturing_records: List[Dict[str, Any]]
    transfer_price_history: List[Dict[str, Any]]


class ValidationCheckResult(BaseModel):
    check: str
    severity: Literal["critical", "warning", "info"]
    passed: bool
    message: str
    affected_count: int = 0


class DatasetSummaryItem(BaseModel):
    name: str
    filename: str
    business_purpose: str
    record_count: int
    validation_status: Literal["Validated", "Warning", "Incomplete", "Error"]
    last_loaded: str
    columns: List[str]
    primary_key: str
    core_p02: bool


class DataQualityReport(BaseModel):
    dataset_mode: DatasetMode
    passed: bool
    total_datasets: int
    critical_error_count: int
    warning_count: int
    incomplete_dataset_count: int
    checks: List[ValidationCheckResult]
    warnings: List[str]
    missing_relationships: List[str]
    excluded_records: List[Dict[str, Any]]
    limitations: List[str]
    datasets: List[DatasetSummaryItem]


class DatasetPreviewResponse(BaseModel):
    dataset_name: str
    filename: str
    business_purpose: str
    total_rows: int
    columns: List[str]
    rows: List[Dict[str, Any]]
    dictionary: List[Dict[str, str]]
    quality_checks: List[ValidationCheckResult]


class AssistantMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AssistantChatRequest(BaseModel):
    message: str
    history: List[AssistantMessage] = Field(default_factory=list)
    reporting_period: str = "all"
    dataset_mode: DatasetMode = "demo"
    active_material_id: Optional[str] = None
    active_node_id: Optional[str] = None


class AssistantGraphHighlight(BaseModel):
    material_id: Optional[str] = None
    node_id: Optional[str] = None
    direction: TraceDirection = "forward"
    reporting_period: str = "all"
    relationship_view: RelationshipView = "combined"
    highlight_node_ids: List[str] = Field(default_factory=list)
    highlight_edge_ids: List[str] = Field(default_factory=list)


class AssistantChatResponse(BaseModel):
    mode: Literal["gemini", "fallback_unconfigured", "fallback_error"]
    answer: str
    fact_pills: List[str] = Field(default_factory=list)
    relevant_materials: List[str] = Field(default_factory=list)
    related_countries: List[str] = Field(default_factory=list)
    related_entities: List[str] = Field(default_factory=list)
    supporting_records: List[Dict[str, str]] = Field(default_factory=list)
    tools_used: List[str] = Field(default_factory=list)
    graph_highlight: Optional[AssistantGraphHighlight] = None
    warnings: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
