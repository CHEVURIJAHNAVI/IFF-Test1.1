export type DatasetMode = 'demo' | 'extended';
export type TraceDirection = 'forward' | 'backward' | 'both';
export type RelationshipView = 'combined' | 'actual' | 'planned';
export type NavPage = 'overview' | 'explorer' | 'materials' | 'impact' | 'datasources';

export interface HealthStatus {
  status: string;
  dataset_mode: DatasetMode;
  assistant_configured: boolean;
  assistant_model: string;
  assistant_provider: string;
  datasets_loaded: number;
  graph_nodes: number;
  graph_edges: number;
  version: string;
}

export interface MaterialLocation {
  node_id: string;
  material_id: string;
  material_name: string;
  material_type: string;
  entity_id: string;
  entity_name: string;
  plant_id: string;
  plant_name: string;
  plant_type: string;
  country_id: string;
  country_name: string;
  region: string;
  uom: string;
  procurement_type?: string | null;
  manufacturing_enabled?: boolean | null;
  is_active_in_flows: boolean;
  upstream_count: number;
  downstream_count: number;
  transfer_count: number;
  manufacturing_count: number;
}

export interface MaterialSummary {
  material_id: string;
  material_name: string;
  material_type: string;
  material_group: string;
  base_uom: string;
  active_status: boolean;
  is_active_in_flows: boolean;
  location_count: number;
  locations: MaterialLocation[];
}

export interface TransferPriceEvent {
  event_id: string;
  transfer_price_id: string;
  previous_transfer_price_id?: string | null;
  material_id: string;
  material_name: string;
  seller_entity_id: string;
  seller_entity_name: string;
  buyer_entity_id: string;
  buyer_entity_name: string;
  source_plant_id?: string | null;
  source_plant_name?: string | null;
  destination_plant_id?: string | null;
  destination_plant_name?: string | null;
  source_country_id: string;
  source_country_name: string;
  destination_country_id: string;
  destination_country_name: string;
  previous_price?: number | null;
  current_price: number;
  price_delta?: number | null;
  price_delta_pct?: number | null;
  currency: string;
  effective_date: string;
  valid_to: string;
  price_change_reason: string;
  has_price_change: boolean;
  matching_transactions_count: number;
}

export interface OverviewResponse {
  dataset_mode: DatasetMode;
  reporting_period: string;
  total_countries: number;
  active_countries: number;
  total_entities: number;
  active_entities: number;
  total_plants: number;
  active_plants: number;
  total_materials: number;
  active_materials: number;
  ic_transfer_lanes: number;
  ic_transfer_records: number;
  manufacturing_links: number;
  process_order_records: number;
  material_distribution: Record<string, number>;
  active_material_distribution: Record<string, number>;
  country_nodes: Array<{
    country_id: string;
    country_name: string;
    region: string;
    active: boolean;
    plant_count: number;
    entity_count: number;
  }>;
  country_links: Array<{
    source_country_id: string;
    target_country_id: string;
    relationship_types: string[];
    transaction_count: number;
  }>;
  recent_transfer_price_changes: TransferPriceEvent[];
  limitations: string[];
}

export interface GraphNode {
  node_id: string;
  material_id: string;
  material_name: string;
  material_type: string;
  entity_id: string;
  entity_name: string;
  plant_id: string;
  plant_name: string;
  plant_type: string;
  country_id: string;
  country_name: string;
  region: string;
  uom: string;
  stage_level: number;
  is_origin: boolean;
  is_selected: boolean;
  is_active_in_flows: boolean;
  upstream_links: number;
  downstream_links: number;
  ic_transfers: number;
  supporting_record_ids: string[];
}

export interface GraphEdge {
  edge_id: string;
  source: string;
  target: string;
  relationship_type: 'intercompany_transfer' | 'manufacturing' | 'planned_bom';
  label: string;
  source_material_id: string;
  source_material_name: string;
  target_material_id: string;
  target_material_name: string;
  source_country_name: string;
  target_country_name: string;
  source_plant_id: string;
  target_plant_id: string;
  source_entity_id: string;
  target_entity_id: string;
  record_count: number;
  primary_record_id: string;
  supporting_record_ids: string[];
  total_supporting_records?: number;
  returned_supporting_records?: number;
  records_truncated?: boolean;
  min_date?: string | null;
  max_date?: string | null;
  total_quantity?: number | null;
  uom: string;
  unit_transfer_prices: number[];
  currency?: string | null;
  bom_id?: string | null;
  bom_version?: string | null;
  is_planned_only: boolean;
  is_inferred_sourcing?: boolean;
  exposure_classification?: 'recorded' | 'planned_only' | 'inferred_tp_sourcing' | 'batch_linked' | null;
}

export interface TraceSummary {
  countries: number;
  entities: number;
  plants: number;
  raw_materials: number;
  intermediates: number;
  finished_products: number;
  manufacturing_levels: number;
  max_relationship_depth?: number;
  total_nodes: number;
  total_edges: number;
  ic_transfers: number;
  manufacturing_relationships: number;
  planned_bom_relationships: number;
}

export interface DependencyPath {
  path_id: string;
  node_ids: string[];
  labels: string[];
  relationship_types: string[];
  depth: number;
  terminal_material_id: string;
  terminal_material_name: string;
  terminal_country: string;
  evidence_status: string;
}

export interface SupportingRecordRow {
  row_id: string;
  edge_id: string;
  relationship_type: 'intercompany_transfer' | 'manufacturing' | 'planned_bom';
  from_material_id: string;
  from_material_name: string;
  from_location: string;
  from_country: string;
  to_material_id: string;
  to_material_name: string;
  to_location: string;
  to_country: string;
  supporting_record_id: string;
  supporting_record_type: string;
  record_date?: string | null;
  quantity?: number | null;
  uom: string;
  status: string;
  source_table: string;
  details: Record<string, unknown>;
}

export interface TraceRequest {
  material_id: string;
  node_id?: string | null;
  country_id?: string | null;
  entity_id?: string | null;
  plant_id?: string | null;
  material_type?: string | null;
  reporting_period?: string;
  relationship_view?: RelationshipView;
  relationship_types?: Array<'intercompany_transfer' | 'manufacturing' | 'planned_bom'>;
  max_depth?: number;
  direction: TraceDirection;
}

export interface TraceResponse {
  selected_node?: GraphNode | null;
  candidate_nodes: MaterialLocation[];
  ambiguous: boolean;
  direction: TraceDirection;
  relationship_view: RelationshipView;
  applied_filters: Record<string, unknown>;
  summary: TraceSummary;
  nodes: GraphNode[];
  edges: GraphEdge[];
  dependency_paths: DependencyPath[];
  supporting_records: SupportingRecordRow[];
  total_supporting_records?: number;
  returned_supporting_records?: number;
  supporting_records_truncated?: boolean;
  trace_granularity?: 'material_location_dependency' | 'chronological_event_path' | 'batch_linked_exposure';
  warnings: string[];
  trace_completeness: string;
  query_time_ms: number;
}

export interface AffectedProductRow {
  node_id: string;
  material_id: string;
  material_name: string;
  material_type: string;
  country_id: string;
  country_name: string;
  entity_id: string;
  entity_name: string;
  plant_id: string;
  plant_name: string;
  dependency_path: string;
  path_node_ids: string[];
  path_edge_ids: string[];
  level: number;
  exposure_type: 'recorded_and_bom' | 'recorded_only' | 'planned_only' | 'batch_linked';
  evidence_label: string;
  supporting_record_ids: string[];
}

export interface ImpactAnalysisResponse {
  event: TransferPriceEvent;
  applied_filters: Record<string, unknown>;
  summary: TraceSummary;
  affected_products: AffectedProductRow[];
  nodes: GraphNode[];
  edges: GraphEdge[];
  supporting_records: SupportingRecordRow[];
  warnings: string[];
  scope_note: string;
  trace_granularity?: 'material_location_dependency' | 'chronological_event_path' | 'batch_linked_exposure';
  exposure_summary: Record<string, number>;
  query_time_ms: number;
}

export interface MaterialDetailResponse {
  material: MaterialSummary;
  locations: MaterialLocation[];
  stats: Record<string, number>;
  upstream_relationships: SupportingRecordRow[];
  downstream_relationships: SupportingRecordRow[];
  intercompany_transfers: Array<Record<string, string>>;
  manufacturing_records: Array<Record<string, unknown>>;
  transfer_price_history: Array<Record<string, string>>;
}

export interface ValidationCheckResult {
  check: string;
  severity: 'critical' | 'warning' | 'info';
  passed: boolean;
  message: string;
  affected_count: number;
}

export interface DatasetSummaryItem {
  name: string;
  filename: string;
  business_purpose: string;
  record_count: number;
  validation_status: 'Validated' | 'Warning' | 'Incomplete' | 'Error';
  last_loaded: string;
  columns: string[];
  primary_key: string;
  core_p02: boolean;
}

export interface DataQualityReport {
  dataset_mode: DatasetMode;
  passed: boolean;
  total_datasets: number;
  critical_error_count: number;
  warning_count: number;
  incomplete_dataset_count: number;
  checks: ValidationCheckResult[];
  warnings: string[];
  missing_relationships: string[];
  excluded_records: Array<Record<string, unknown>>;
  limitations: string[];
  datasets: DatasetSummaryItem[];
}

export interface DatasetPreviewResponse {
  dataset_name: string;
  filename: string;
  business_purpose: string;
  total_rows: number;
  columns: string[];
  rows: Array<Record<string, string>>;
  dictionary: Array<{ field: string; example: string }>;
  quality_checks: ValidationCheckResult[];
}

export interface AssistantGraphHighlight {
  material_id?: string | null;
  node_id?: string | null;
  direction: TraceDirection;
  reporting_period: string;
  relationship_view: RelationshipView;
  highlight_node_ids: string[];
  highlight_edge_ids: string[];
}

export interface AssistantChatResponse {
  mode: 'gemini' | 'fallback_unconfigured' | 'fallback_error';
  answer: string;
  fact_pills: string[];
  relevant_materials: string[];
  related_countries: string[];
  related_entities: string[];
  supporting_records: Array<{ record_id: string; type: string; route: string; date: string }>;
  tools_used: string[];
  graph_highlight?: AssistantGraphHighlight | null;
  warnings: string[];
  limitations: string[];
}
