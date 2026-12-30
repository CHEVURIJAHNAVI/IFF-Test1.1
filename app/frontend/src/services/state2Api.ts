const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

async function s2Fetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!res.ok) {
    throw new Error(`API error (${res.status})`);
  }
  return res.json() as Promise<T>;
}

function buildQs(params: Record<string, string | undefined | null>) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') qs.set(k, v);
  });
  const s = qs.toString();
  return s ? `?${s}` : '';
}

export interface State2Bootstrap {
  defaultPeriod: string;
  periods: Array<{
    id: string;
    label: string;
    shortLabel: string;
    asOf: string;
    runCode: string;
  }>;
  countries: string[];
  entities: string[];
  plants: string[];
  materials: Array<{ ipc: string; description: string; type: string; label: string }>;
  revisions: string[];
  metrics: Record<string, number>;
}

export interface State2CloseResponse {
  period: string;
  kpis: {
    sourcesLoaded: number;
    validationPassed: number;
    reconciledPct: number;
    glResolved: boolean;
    reportApproved: boolean;
    affectedMaterials: number;
    activeRevisions: number;
    openExceptions: number;
    glNet: number;
    calcVar: number;
    glDiff: number;
  };
  stages: Array<{
    stepNum: number;
    shortLabel: string;
    task: string;
    owner: string;
    status: string;
    dueDate: string;
    dependency: string;
    relatedModule: string;
    relatedTab: number;
  }>;
  trend: Array<{ period: string; label: string; value: number; highlight: boolean }>;
  recentActivity: Array<{ runId: string; period: string; org: string; status: string; remark: string }>;
  sourceReadiness: Array<{ source: string; records: string; readiness: string; detail: string }>;
  exceptions: Array<{ exceptionId: string; severity: string; description: string; owner: string; status: string }>;
  auditTimeline: Array<{ timestamp: string; message: string }>;
  comments: Array<{ author: string; role: string; timestamp: string; text: string }>;
  normalizedCogsImpact: number;
  inventoryExposure: number;
}

export interface State2FlowResponse {
  period: string;
  direction: string;
  nxNodeCount: number;
  nxEdgeCount: number;
  nodes: Array<{
    id: string;
    country: string;
    code: string;
    materialId: string;
    materialName: string;
    plant: string;
    entityId: string;
    qty: string;
    productType: string;
    leftPct: number;
    topPct: number;
    kind: 'material' | 'plant' | 'customer';
    active: boolean;
  }>;
  edges: Array<{
    id: string;
    from: string;
    to: string;
    title: string;
    materialId: string;
    qty: string;
    kind: string;
    confidence: 'Confirmed' | 'Inferred';
    sampleOrder: string;
    sampleBilling: string;
    active: boolean;
  }>;
  corridors: Array<{ fromCountry: string; toCountry: string; qtyKg: number; paths: number }>;
  bomTree: Array<{
    ipc: string;
    description: string;
    plant: string;
    components: Array<{
      ipc: string;
      description: string;
      plant: string;
      qty: string;
      revision: string;
      components: Array<{
        ipc: string;
        description: string;
        plant: string;
        qty: string;
        revision: string;
      }>;
    }>;
  }>;
  transactions: Array<{
    record: string;
    type: string;
    material: string;
    shipment: string;
    quantity: string;
    plant: string;
    country: string;
    status: string;
  }>;
}

export const state2Api = {
  bootstrap: () => s2Fetch<State2Bootstrap>('/api/state2/bootstrap'),

  getClose: (params: { period: string; country?: string; entity?: string; plant?: string }) =>
    s2Fetch<State2CloseResponse>(`/api/state2/close${buildQs(params)}`),

  startRun: (period: string) =>
    s2Fetch<{ runId: string; refreshedAt: string }>('/api/state2/close/run', {
      method: 'POST',
      body: JSON.stringify({ period }),
    }),

  addComment: (payload: { period: string; author: string; role: string; text: string }) =>
    s2Fetch<{ status: string }>('/api/state2/close/comment', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  setExceptionResolved: (period: string, resolved: boolean) =>
    s2Fetch<{ resolved: boolean }>('/api/state2/close/exception', {
      method: 'POST',
      body: JSON.stringify({ period, resolved }),
    }),

  setReportApproved: (period: string, approved: boolean) =>
    s2Fetch<{ reportApproved: boolean }>('/api/state2/close/report', {
      method: 'POST',
      body: JSON.stringify({ period, approved }),
    }),

  getFlow: (params: {
    period: string;
    country?: string;
    entity?: string;
    plant?: string;
    material?: string;
    product_type?: string;
    revision?: string;
    direction?: string;
  }) => s2Fetch<State2FlowResponse>(`/api/state2/flow${buildQs(params)}`),

  getMaterialDetail: (ipc: string) =>
    s2Fetch<{ title: string; subtitle: string; fields: Array<{ label: string; value: string }> }>(
      `/api/state2/material/${encodeURIComponent(ipc)}`
    ),

  getPricing: (params: { period: string; country?: string; entity?: string; plant?: string }) =>
    s2Fetch<any>(`/api/state2/pricing${buildQs(params)}`),

  decideRevision: (markupVersionId: string, decision: string) =>
    s2Fetch<{ markup_version_id: string; status: string }>(
      `/api/state2/pricing/revision/${encodeURIComponent(markupVersionId)}/decision`,
      { method: 'POST', body: JSON.stringify({ decision }) }
    ),

  getFinance: (params: { period: string; country?: string; entity?: string; plant?: string }) =>
    s2Fetch<any>(`/api/state2/finance${buildQs(params)}`),

  getInventory: (params: { period: string; country?: string; entity?: string; plant?: string }) =>
    s2Fetch<any>(`/api/state2/inventory${buildQs(params)}`),

  getOptimization: (period: string) =>
    s2Fetch<any>(`/api/state2/optimization${buildQs({ period })}`),

  getCountry: (params: { period: string; country?: string; entity?: string; plant?: string }) =>
    s2Fetch<any>(`/api/state2/country${buildQs(params)}`),

  getMaster: () => s2Fetch<any>('/api/state2/master'),
};

export function niceChartMax(values: number[], fallback = 100): number {
  const m = Math.max(0, ...values);
  if (m <= 0) return fallback;
  const exp = Math.pow(10, Math.floor(Math.log10(m)));
  const norm = m / exp;
  let step = 1;
  if (norm <= 1.2) step = 1.2;
  else if (norm <= 1.5) step = 1.6;
  else if (norm <= 2) step = 2;
  else if (norm <= 3) step = 3.2;
  else if (norm <= 4) step = 4;
  else if (norm <= 5) step = 5;
  else if (norm <= 8) step = 8;
  else step = 10;
  return step * exp;
}

export function fourTicks(maxVal: number): number[] {
  return [0, maxVal * 0.25, maxVal * 0.5, maxVal * 0.75, maxVal].map((x) => Math.round(x));
}

export function compactCurrency(v: number): string {
  if (Math.abs(v) >= 1_000_000) return `$${(v / 1_000_000).toFixed(1)}M`;
  if (Math.abs(v) >= 1_000) return `$${Math.round(v / 1_000)}k`;
  return `$${Math.round(v)}`;
}
