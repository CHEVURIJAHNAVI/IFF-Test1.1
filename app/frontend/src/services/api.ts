import type {
  AssistantChatResponse,
  DataQualityReport,
  DatasetMode,
  DatasetPreviewResponse,
  HealthStatus,
  ImpactAnalysisResponse,
  MaterialDetailResponse,
  MaterialSummary,
  OverviewResponse,
  TraceRequest,
  TraceResponse,
  TransferPriceEvent,
} from '../types/api';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path}`;
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const body = await res.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore non-json
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: (mode?: DatasetMode) =>
    apiFetch<HealthStatus>(`/api/health${mode ? `?mode=${mode}` : ''}`),

  setDatasetMode: (mode: DatasetMode) =>
    apiFetch<{ mode: DatasetMode; graph_nodes: number; graph_edges: number }>('/api/dataset/mode', {
      method: 'POST',
      body: JSON.stringify({ mode }),
    }),

  getPeriods: (mode?: DatasetMode) =>
    apiFetch<Array<{ id: string; label: string }>>(`/api/periods${mode ? `?mode=${mode}` : ''}`),

  getCountries: (mode?: DatasetMode) =>
    apiFetch<Array<{ country_id: string; country_name: string; region: string }>>(
      `/api/countries${mode ? `?mode=${mode}` : ''}`
    ),

  getEntities: (mode?: DatasetMode) =>
    apiFetch<Array<{ entity_id: string; entity_name: string; country_id: string }>>(
      `/api/entities${mode ? `?mode=${mode}` : ''}`
    ),

  getPlants: (mode?: DatasetMode) =>
    apiFetch<Array<{ plant_id: string; plant_name: string; entity_id: string; location: string; plant_type: string }>>(
      `/api/plants${mode ? `?mode=${mode}` : ''}`
    ),

  getOverview: (reportingPeriod: string, mode?: DatasetMode) =>
    apiFetch<OverviewResponse>(
      `/api/overview?reporting_period=${encodeURIComponent(reportingPeriod)}${mode ? `&mode=${mode}` : ''}`
    ),

  getMaterials: (params?: { search?: string; material_type?: string; active_only?: boolean; mode?: DatasetMode }) => {
    const qs = new URLSearchParams();
    if (params?.search) qs.set('search', params.search);
    if (params?.material_type) qs.set('material_type', params.material_type);
    if (params?.active_only) qs.set('active_only', 'true');
    if (params?.mode) qs.set('mode', params.mode);
    const s = qs.toString();
    return apiFetch<MaterialSummary[]>(`/api/materials${s ? `?${s}` : ''}`);
  },

  getMaterialDetail: (materialId: string, mode?: DatasetMode) =>
    apiFetch<MaterialDetailResponse>(
      `/api/materials/${encodeURIComponent(materialId)}${mode ? `?mode=${mode}` : ''}`
    ),

  getTransferPriceChanges: (onlyChanges = false, mode?: DatasetMode) =>
    apiFetch<TransferPriceEvent[]>(
      `/api/transfer-price-changes?only_changes=${onlyChanges}${mode ? `&mode=${mode}` : ''}`
    ),

  trace: (request: TraceRequest, mode?: DatasetMode) => {
    const endpoint =
      request.direction === 'backward'
        ? '/api/trace/backward'
        : request.direction === 'both'
          ? '/api/trace/both'
          : '/api/trace/forward';
    return apiFetch<TraceResponse>(`${endpoint}${mode ? `?mode=${mode}` : ''}`, {
      method: 'POST',
      body: JSON.stringify(request),
    });
  },

  runImpactAnalysis: (
    payload: {
      transfer_price_id: string;
      reporting_period?: string;
      relationship_view?: 'combined' | 'actual' | 'planned';
      effective_date?: string;
    },
    mode?: DatasetMode
  ) =>
    apiFetch<ImpactAnalysisResponse>(`/api/impact-analysis${mode ? `?mode=${mode}` : ''}`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  getNodeDetails: (nodeId: string, mode?: DatasetMode) =>
    apiFetch<Record<string, unknown>>(
      `/api/graph/nodes/${encodeURIComponent(nodeId)}${mode ? `?mode=${mode}` : ''}`
    ),

  getEdgeDetails: (edgeId: string, mode?: DatasetMode) =>
    apiFetch<Record<string, unknown>>(
      `/api/graph/edges/${encodeURIComponent(edgeId)}${mode ? `?mode=${mode}` : ''}`
    ),

  getEdgeRecords: (
    edgeId: string,
    params?: { offset?: number; limit?: number; reporting_period?: string; relationship_view?: string; mode?: DatasetMode }
  ) => {
    const qs = new URLSearchParams();
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    if (params?.limit !== undefined) qs.set('limit', String(params.limit));
    if (params?.reporting_period) qs.set('reporting_period', params.reporting_period);
    if (params?.relationship_view) qs.set('relationship_view', params.relationship_view);
    if (params?.mode) qs.set('mode', params.mode);
    const s = qs.toString();
    return apiFetch<{
      edge_id: string;
      relationship_type: string;
      total_records: number;
      returned_records: number;
      offset: number;
      limit: number;
      has_more: boolean;
      records: Array<{ record_id: string; date?: string; valid_from?: string }>;
    }>(`/api/graph/edges/${encodeURIComponent(edgeId)}/records${s ? `?${s}` : ''}`);
  },

  getTransactionDetail: (txnId: string, mode?: DatasetMode) =>
    apiFetch<Record<string, unknown>>(
      `/api/transactions/${encodeURIComponent(txnId)}${mode ? `?mode=${mode}` : ''}`
    ),

  getProcessOrderDetail: (orderId: string, mode?: DatasetMode) =>
    apiFetch<Record<string, unknown>>(
      `/api/process-orders/${encodeURIComponent(orderId)}${mode ? `?mode=${mode}` : ''}`
    ),

  getDataQuality: (mode?: DatasetMode) =>
    apiFetch<DataQualityReport>(`/api/data-quality${mode ? `?mode=${mode}` : ''}`),

  previewDataset: (datasetName: string, limit = 20, offset = 0, mode?: DatasetMode) =>
    apiFetch<DatasetPreviewResponse>(
      `/api/data-sources/${encodeURIComponent(datasetName)}/preview?limit=${limit}&offset=${offset}${mode ? `&mode=${mode}` : ''}`
    ),

  chatAssistant: (payload: {
    message: string;
    history: Array<{ role: 'user' | 'assistant'; content: string }>;
    reporting_period: string;
    dataset_mode: DatasetMode;
    active_material_id?: string | null;
    active_node_id?: string | null;
  }) =>
    apiFetch<AssistantChatResponse>('/api/assistant/chat', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
};
