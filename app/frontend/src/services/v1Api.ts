/** Strongly typed HTTP client for RBAC-enforced Enterprise Backend (/api/v1/*). */

const API_BASE = (import.meta as any).env?.VITE_API_BASE_URL || '';

// Older API workers return calculated amounts without input coverage or R13 details.
export interface CogsLine {
  ipc: string;
  plant_id: string;
  phase_applied: 'PHASE_1' | 'PHASE_2';
  phase1_acc_amount: string | null;
  phase2_consumption_amount: string | null;
  selected_amount: string | null;
  estimate_available?: boolean;
  estimate_inputs?: { average_cost: number | null; baseline: number | null; sales_volume: string | null; unit: string } | null;
  consumption_available?: boolean;
  consumption_orders?: string[];
  source_references?: string[];
  transition?: { share: string; threshold: string; default_share: boolean };
}

export interface CogsSummary {
  lines: CogsLine[];
  total_lines: number;
  phase1_acc_total: string | null;
  phase2_consumption_total: string | null;
  selected_cogs_normalization: string | null;
  input_coverage?: {
    rows: number; average_cost_rows: number; estimate_rows: number;
    consumption_rows: number; selected_missing: number; reference_rows: number;
  };
}

export interface NavItem {
  group: string;
  page_id: string;
  label: string;
}

export interface ActorScope {
  regions: string[];
  countries: string[];
  entities: string[];
  plants: string[];
  business_units: string[];
  period_from: string;
  period_to: string;
  max_sensitivity: string;
  approval_limit_usd: string;
}

export interface ActorProfile {
  user_id: string;
  display_name: string;
  active_role: string;
  active_role_id: string;
  persona_key: string;
  authorized_roles: string[];
  permissions: string[];
  navigation: NavItem[];
  scope: ActorScope;
  acting_mode: string;
  proposed_persona_notice: string;
}

export interface DemoPersona {
  user_id: string;
  display_name: string;
  title: string;
  department: string;
  is_active: boolean;
  primary_role_id: string;
  primary_role: string;
  persona_key: string;
  description: string;
  roles: string[];
  scope_summary: {
    countries: string[];
    entities: string[];
    plants: string[];
    regions: string[];
    approval_limit_usd: string;
  };
}

let sessionToken = typeof window !== 'undefined' ? window.localStorage.getItem('uc02_session_token') || '' : '';

export function getSessionToken(): string {
  return sessionToken;
}

export function setSessionToken(token: string) {
  sessionToken = token;
  if (typeof window !== 'undefined') {
    if (token) window.localStorage.setItem('uc02_session_token', token);
    else window.localStorage.removeItem('uc02_session_token');
  }
}

function buildHeaders(extra?: Record<string, string>): Record<string, string> {
  const h: Record<string, string> = {
    'Content-Type': 'application/json',
    'X-Correlation-Id': `ui-${Date.now().toString(36)}`,
  };
  if (sessionToken) {
    h['Authorization'] = `Bearer ${sessionToken}`;
  }
  return { ...h, ...(extra || {}) };
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...buildHeaders(),
      ...(init?.headers as Record<string, string> | undefined),
    },
  });
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    const rawText = await res.text().catch(() => '');
    try {
      const err = rawText ? JSON.parse(rawText) : null;
      if (Array.isArray(err?.detail)) {
        msg = err.detail
          .map((d: any) => `${Array.isArray(d?.loc) ? d.loc.slice(-1)[0] : 'field'}: ${d?.msg || JSON.stringify(d)}`)
          .join('; ');
      } else if (err?.detail && typeof err.detail === 'object') {
        msg = err.detail.message || JSON.stringify(err.detail);
      } else if (err?.detail) {
        msg = String(err.detail);
      } else if (rawText) {
        msg = rawText;
      }
    } catch {
      if (rawText) msg = rawText;
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const v1Api = {
  pricing:(period:string,country:string,currency:string)=>req<any[]>('/api/v1/desk/pricing/records?'+new URLSearchParams({period,country,currency})),
  reviewPricing:(key:string,period:string,country:string)=>req<any>('/api/v1/desk/pricing/review/'+encodeURIComponent(key)+'?'+new URLSearchParams({period,country}),{method:'POST'}),
  desk:(period:string,country:string,ipc:string)=>req<any>('/api/v1/desk?'+new URLSearchParams({period,country,ipc})),
  deskAct:(body:any)=>req<any>('/api/v1/desk',{method:'POST',body:JSON.stringify(body)}),
  snapshot:(id:number)=>req<any>('/api/v1/desk/'+id),
  receipts: (period:string,country:string) => req<any[]>('/api/v1/finance/receipts?' + new URLSearchParams({period,country})),
  // Auth & RBAC
  authMe: () => req<ActorProfile>('/api/v1/auth/me'),
  demoPersonas: () => req<{ is_demo_switcher: boolean; demo_switcher_enabled?: boolean; notice: string; personas: DemoPersona[] }>('/api/v1/auth/demo-personas'),
  demoLogin: async (user_id: string, role_id?: string) => {
    const out = await req<{ session_token: string; actor: ActorProfile }>('/api/v1/auth/demo-login', {
      method: 'POST',
      body: JSON.stringify({ user_id, role_id }),
    });
    setSessionToken(out.session_token);
    return out;
  },
  logout: async () => {
    try {
      await req<any>('/api/v1/auth/logout', { method: 'POST' });
    } finally {
      setSessionToken('');
    }
  },
  switchWorkspace: async (target_role: string) => {
    const out = await req<{ session_token: string; actor: ActorProfile }>('/api/v1/auth/switch-workspace', {
      method: 'POST',
      body: JSON.stringify({ target_role }),
    });
    setSessionToken(out.session_token);
    return out;
  },

  // Intelligence & AI Copilot
  workspaceIntelligence: (params: {
    period: string;
    country?: string;
    currency?: string;
    run_id?: string;
    variance_basis?: string;
    decomposition_mode?: string;
    inventory_method?: string;
    phase_override?: string;
  }) => {
    const qs = new URLSearchParams();
    qs.set('period', params.period);
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    if (params.run_id) qs.set('run_id', params.run_id);
    if (params.variance_basis) qs.set('variance_basis', params.variance_basis);
    if (params.decomposition_mode) qs.set('decomposition_mode', params.decomposition_mode);
    if (params.inventory_method) qs.set('inventory_method', params.inventory_method);
    if (params.phase_override) qs.set('phase_override', params.phase_override);
    return req<any>(`/api/v1/intelligence/workspace?${qs.toString()}`);
  },
  askAi: (body: {
    question: string;
    period: string;
    active_page: string;
    active_country?: string;
    active_material?: string;
    run_id?: string;
  }) => req<any>('/api/v1/intelligence/ask', { method: 'POST', body: JSON.stringify(body) }),

  health: () => req<any>('/api/v1/health'),
  commandCentre: (params: {
    period: string;
    run_id?: string;
    variance_basis?: string;
    decomposition_mode?: string;
    inventory_method?: string;
  }) => {
    const qs = new URLSearchParams({ period: params.period });
    if (params.run_id) qs.set('run_id', params.run_id);
    if (params.variance_basis) qs.set('variance_basis', params.variance_basis);
    if (params.decomposition_mode) qs.set('decomposition_mode', params.decomposition_mode);
    if (params.inventory_method) qs.set('inventory_method', params.inventory_method);
    return req<any>(`/api/v1/command-centre?${qs.toString()}`);
  },

  ingestionDashboard: () => req<any>('/api/v1/ingestion/dashboard'),
  ingestionImport: (body: any) => req<any>('/api/v1/ingestion/import', { method: 'POST', body: JSON.stringify(body) }),
  resolveQuarantine: (qid: string) =>
    req<any>(`/api/v1/ingestion/quarantine/${encodeURIComponent(qid)}/resolve`, { method: 'POST' }),
  invalidFixtures: () => req<any>('/api/v1/ingestion/invalid-fixtures'),
  graphDiagnostics: (period: string) => req<any>(`/api/v1/graph/diagnostics?period=${encodeURIComponent(period)}`),

  masterMaterials: () => req<{ total_materials: number; materials: Array<{ ipc: string; material_description: string; material_type: string; base_uom: string; plants: string[] }> }>('/api/v1/master/materials'),
  masterIntercompany: (material_id?: string) =>
    req<any>(`/api/v1/master/intercompany${material_id ? `?material_id=${encodeURIComponent(material_id)}` : ''}`),
  proposeRule: (body: any) => req<any>('/api/v1/master/rules', { method: 'POST', body: JSON.stringify(body) }),
  reviewRule: (rule_id: string, decision: string, reason = '') =>
    req<any>(`/api/v1/master/rules/${encodeURIComponent(rule_id)}/review`, {
      method: 'POST',
      body: JSON.stringify({ decision, reason }),
    }),
  resolvePrecedence: (body: any) => req<any>('/api/v1/master/resolve-precedence', { method: 'POST', body: JSON.stringify(body) }),
  isolateAffected: (body: any) => req<any>('/api/v1/master/isolate-affected', { method: 'POST', body: JSON.stringify(body) }),

  lineageTrace: (body: any) => req<any>('/api/v1/lineage/trace', { method: 'POST', body: JSON.stringify(body) }),
  bomExplode: (body: any) => req<any>('/api/v1/lineage/bom-explode', { method: 'POST', body: JSON.stringify(body) }),
  batchGenealogy: (batch_id: string) => req<any>(`/api/v1/lineage/batch/${encodeURIComponent(batch_id)}`),
  parallelReconciliation: (params: Record<string, string>) =>
    req<any>(`/api/v1/reconciliation/parallel?${new URLSearchParams(params).toString()}`),
  reconciliationWorkspace: (params: { period: string; country?: string; currency?: string }) => {
    const qs = new URLSearchParams({ period: params.period });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    return req<any>(`/api/v1/reconciliation/workspace?${qs.toString()}`);
  },
  reconciliationImportReference: (body: { csv_text: string; workbook_version?: string }) =>
    req<any>('/api/v1/reconciliation/import-reference', { method: 'POST', body: JSON.stringify(body) }),
  reconciliationValidate: (body: { period: string; country: string; comment?: string }) =>
    req<any>('/api/v1/reconciliation/validate', { method: 'POST', body: JSON.stringify(body) }),

  varianceSummary: (params: Record<string, string>) =>
    req<any>(`/api/v1/variance/summary?${new URLSearchParams(params).toString()}`),
  decomposeCostMarkup: (body: any) => req<any>('/api/v1/variance/decompose', { method: 'POST', body: JSON.stringify(body) }),
  splitPriceUsage: (body: any) => req<any>('/api/v1/variance/price-usage-split', { method: 'POST', body: JSON.stringify(body) }),
  submitPlantEvidence: (body: { period: string; plant_id: string; order_id: string; explanation: string }) =>
    req<any>('/api/v1/manufacturing/evidence', { method: 'POST', body: JSON.stringify(body) }),

  cogsSummary: (params: Record<string, string>) =>
    req<CogsSummary>(`/api/v1/cogs/summary?${new URLSearchParams(params).toString()}`),
  phaseTransition: (body: any) => req<any>('/api/v1/cogs/phase-transition', { method: 'POST', body: JSON.stringify(body) }),

  inventorySummary: (params: Record<string, string>) =>
    req<any>(`/api/v1/inventory/summary?${new URLSearchParams(params).toString()}`),
  allocateInventory: (body: any) => req<any>('/api/v1/inventory/allocate', { method: 'POST', body: JSON.stringify(body) }),
  gitCheck: (body: any) => req<any>('/api/v1/inventory/git-check', { method: 'POST', body: JSON.stringify(body) }),
  pnlSplit: (body: any) => req<any>('/api/v1/inventory/pnl-split', { method: 'POST', body: JSON.stringify(body) }),

  countryBridge: (period: string, run_id?: string, country?: string, allocation_mode?: string, currency?: string) => {
    const qs = new URLSearchParams({ period });
    if (run_id) qs.set('run_id', run_id);
    if (country && country !== 'ALL') qs.set('country', country);
    if (allocation_mode) qs.set('allocation_mode', allocation_mode);
    if (currency) qs.set('currency', currency);
    return req<any>(`/api/v1/country/bridge?${qs.toString()}`);
  },
  countryProducts: (period: string, fg_ipc?: string, currency = 'USD') => {
    const qs = new URLSearchParams({ period, currency });
    if (fg_ipc) qs.set('fg_ipc', fg_ipc);
    return req<any>(`/api/v1/country/products?${qs.toString()}`);
  },
  countryValidate: (body: { period: string; country: string; comment?: string }) =>
    req<any>('/api/v1/country/validate', { method: 'POST', body: JSON.stringify(body) }),
  bilateralCheck: (body: any) => req<any>('/api/v1/country/bilateral-check', { method: 'POST', body: JSON.stringify(body) }),

  listRuns: (period?: string) => req<any>(`/api/v1/close/runs${period ? `?period=${encodeURIComponent(period)}` : ''}`),
  executeCloseRun: (body: any) => req<any>('/api/v1/close/runs', { method: 'POST', body: JSON.stringify(body) }),
  approveCloseRun: (run_id: string) => req<any>(`/api/v1/close/runs/${encodeURIComponent(run_id)}/approve`, { method: 'POST' }),

  traceFlow: (params:Record<string,string>) => req<any>('/api/v1/desk/flow/trace?'+new URLSearchParams(params)),
  listExceptions: (period?: string) => req<any[]>(`/api/v1/exceptions${period ? `?period=${encodeURIComponent(period)}` : ''}`),
  exceptionsWorkspace: (params: { period: string; country?: string; currency?: string }) => {
    const qs = new URLSearchParams({ period: params.period });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    return req<any>(`/api/v1/exceptions/workspace?${qs.toString()}`);
  },
  exceptionsEvaluateTriggers: (params: { period: string; country?: string; currency?: string }) => {
    const qs = new URLSearchParams({ period: params.period });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    return req<any>(`/api/v1/exceptions/workspace/evaluate-triggers?${qs.toString()}`, { method: 'POST' });
  },
  exceptionsEscalate: (
    id: string,
    body: { responsible_team: string; request_type: string; message: string; period: string; country?: string; currency?: string },
  ) =>
    req<any>(`/api/v1/exceptions/workspace/${encodeURIComponent(id)}/escalate`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  exceptionsRespond: (
    id: string,
    body: { action_kind: string; note: string; new_owner_team?: string; period: string; country?: string; currency?: string },
  ) =>
    req<any>(`/api/v1/exceptions/workspace/${encodeURIComponent(id)}/respond`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  exceptionsVerify: (
    id: string,
    body: {
      mode: string;
      corrective_action: string;
      confirmed_root_cause?: string;
      disposition_reason?: string;
      period: string;
      country?: string;
      currency?: string;
    },
  ) =>
    req<any>(`/api/v1/exceptions/workspace/${encodeURIComponent(id)}/verify`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  exceptionsReopen: (
    id: string,
    body: { reason: string; period: string; country?: string; currency?: string },
  ) =>
    req<any>(`/api/v1/exceptions/workspace/${encodeURIComponent(id)}/reopen`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  createException: (body: any) => req<any>('/api/v1/exceptions', { method: 'POST', body: JSON.stringify(body) }),
  resolveException: (id: string, resolution_note: string) =>
    req<any>(`/api/v1/exceptions/${encodeURIComponent(id)}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ resolution_note }),
    }),

  explainMetric: (metric_id: string, period: string, run_id?: string, context?: Record<string, string>) => {
    const qs = new URLSearchParams({ ...context, period });
    if (run_id) qs.set('run_id', run_id);
    return req<any>(`/api/v1/explain/${encodeURIComponent(metric_id)}?${qs.toString()}`);
  },
  downloadExport: async (period: string, fmt: 'csv' | 'xlsx' | 'pdf' | 'xlsx_suite', run_id?: string, currency?: string) => {
    const qs = new URLSearchParams({ period, fmt });
    if (run_id) qs.set('run_id', run_id);
    if (currency) qs.set('currency', currency);
    const res = await fetch(`${API_BASE}/api/v1/reports/export?${qs.toString()}`, {
      headers: buildHeaders(),
    });
    if (!res.ok) throw new Error(`Export blocked (${res.status})`);
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const ext = fmt === 'xlsx_suite' ? 'xlsx' : fmt;
    a.download = `uc02_tp_pack_${period}.${ext}`;
    a.click();
    window.URL.revokeObjectURL(url);
  },
  reportsCatalog: (period:string,run_id?:string) => req<any>('/api/v1/reports/catalog?'+new URLSearchParams({period,...(run_id?{run_id}:{})})),
  reportsWorkspaceOverview: (params: { period: string; country?: string; currency?: string; submission_id?: string }) => {
    const qs = new URLSearchParams({ period: params.period });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    if (params.submission_id) qs.set('submission_id', params.submission_id);
    return req<any>(`/api/v1/reports-workspace/overview?${qs.toString()}`);
  },
  reportsSubmissionDetail: (submission_id: string) =>
    req<any>(`/api/v1/reports-workspace/submissions/${encodeURIComponent(submission_id)}`),
  reportsWorkspaceSubmit: (body: {
    period: string;
    country?: string;
    currency?: string;
    submission_note?: string;
    parent_submission_id?: string;
  }) => req<any>('/api/v1/reports-workspace/submit', { method: 'POST', body: JSON.stringify(body) }),
  reportsWorkspaceReview: (
    submission_id: string,
    body: {
      decision: 'START_REVIEW' | 'REQUEST_CHANGES' | 'APPROVE';
      feedback?: string;
      component_decisions?: { component_key: string; status: string; comment_text?: string }[];
    },
  ) =>
    req<any>(`/api/v1/reports-workspace/submissions/${encodeURIComponent(submission_id)}/review`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  reportsWorkspaceDownload: async (params: {
    period: string;
    country?: string;
    currency?: string;
    fmt: 'pdf' | 'xlsx_suite' | 'csv';
    submission_id?: string;
  }) => {
    const qs = new URLSearchParams({ period: params.period, fmt: params.fmt });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    if (params.submission_id) qs.set('submission_id', params.submission_id);
    const res = await fetch(`${API_BASE}/api/v1/reports-workspace/export?${qs.toString()}`, {
      headers: buildHeaders(),
    });
    if (!res.ok) {
      const txt = await res.text().catch(() => '');
      throw new Error(txt || `Export blocked (${res.status})`);
    }
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const ext = params.fmt === 'xlsx_suite' ? 'xlsx' : params.fmt;
    a.download = `iff_tp_package_${params.period}_${params.country || 'ALL'}.${ext}`;
    a.click();
    window.URL.revokeObjectURL(url);
  },
  forecastRun: (body: {
    period: string;
    fg_ipc?: string;
    destination_country?: string;
    tp_shock_pct?: number;
    demand_multiplier?: number;
    horizon_months?: number;
  }) => req<any>('/api/v1/planning/forecast/run', { method: 'POST', body: JSON.stringify(body) }),
  forecastBacktest: () => req<any>('/api/v1/planning/forecast/backtest'),
  forecastWorkspaceExposure: (params: {
    period: string;
    country?: string;
    currency?: string;
    horizon_months?: number;
    impact_type?: string;
    search?: string;
  }) => {
    const qs = new URLSearchParams({
      period: params.period,
      horizon_months: String(params.horizon_months ?? 3),
      impact_type: params.impact_type || 'ALL',
    });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    if (params.search?.trim()) qs.set('search', params.search.trim());
    return req<any>(`/api/v1/forecast-workspace/exposure?${qs.toString()}`);
  },
  forecastWorkspaceBaselines: (params: { period: string; country?: string; currency?: string }) => {
    const qs = new URLSearchParams({ period: params.period });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    return req<any>(`/api/v1/forecast-workspace/baselines?${qs.toString()}`);
  },
  forecastWorkspaceSimulate: (body: Record<string, any>) =>
    req<any>('/api/v1/forecast-workspace/simulate', { method: 'POST', body: JSON.stringify(body) }),
  forecastWorkspaceScenarios: (params: { period: string; country?: string; include_archived?: boolean }) => {
    const qs = new URLSearchParams({ period: params.period, include_archived: String(!!params.include_archived) });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    return req<any>(`/api/v1/forecast-workspace/scenarios?${qs.toString()}`);
  },
  forecastWorkspaceSaveScenario: (body: { name: string; simulation: any; parent_scenario_id?: string }) =>
    req<any>('/api/v1/forecast-workspace/scenarios', { method: 'POST', body: JSON.stringify(body) }),
  forecastWorkspaceActScenario: (id: string, body: { action: 'SHARE' | 'REFRESH' | 'ARCHIVE'; note?: string }) =>
    req<any>(`/api/v1/forecast-workspace/scenarios/${encodeURIComponent(id)}/act`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  optimizerSolve: (body: {
    period: string;
    demand_scale?: number;
    thailand_tax_override_pct?: number | null;
    enforce_qualification?: boolean;
  }) => req<any>('/api/v1/planning/optimizer/solve', { method: 'POST', body: JSON.stringify(body) }),
  optWorkspaceCurrentFlow: (params: {
    period: string;
    country?: string;
    currency?: string;
    product_id?: string;
    market?: string;
  }) => {
    const qs = new URLSearchParams({ period: params.period });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    if (params.currency) qs.set('currency', params.currency);
    if (params.product_id) qs.set('product_id', params.product_id);
    if (params.market) qs.set('market', params.market);
    return req<any>(`/api/v1/optimization-workspace/current-flow?${qs.toString()}`);
  },
  optWorkspaceSolve: (body: Record<string, any>) =>
    req<any>('/api/v1/optimization-workspace/solve', { method: 'POST', body: JSON.stringify(body) }),
  optWorkspaceRecommendations: (params: { period: string; country?: string; include_archived?: boolean }) => {
    const qs = new URLSearchParams({ period: params.period, include_archived: String(!!params.include_archived) });
    if (params.country && params.country !== 'ALL') qs.set('country', params.country);
    return req<any>(`/api/v1/optimization-workspace/recommendations?${qs.toString()}`);
  },
  optWorkspaceSaveRecommendation: (body: {
    title: string;
    justification: string;
    optimization_result: any;
    period: string;
    country?: string;
    currency?: string;
  }) => req<any>('/api/v1/optimization-workspace/recommendations', { method: 'POST', body: JSON.stringify(body) }),
  optWorkspaceActRecommendation: (
    id: string,
    body: {
      action: 'SUBMIT_FOR_REVIEW' | 'CONTROLLER_ACCEPT' | 'REQUEST_REVISION' | 'HANDOFF_OPERATIONAL' | 'ARCHIVE';
      note?: string;
    },
  ) =>
    req<any>(`/api/v1/optimization-workspace/recommendations/${encodeURIComponent(id)}/act`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  comprehensiveTriggers: (period: string, country?: string) => {
    const qs = new URLSearchParams({ period });
    if (country && country !== 'ALL') qs.set('country', country);
    return req<any>(`/api/v1/workflows/triggers/comprehensive?${qs.toString()}`);
  },

  auditEvents: () => req<any>('/api/v1/audit/events'),
  semanticGlossary: () => req<any[]>('/api/v1/semantic/glossary'),

  getPolicies: () => req<any[]>('/api/v1/config/policies'),
  updatePolicy: (policy_key: string, policy_value: string) =>
    req<any>('/api/v1/config/policies', { method: 'POST', body: JSON.stringify({ policy_key, policy_value }) }),

  state3Overview: () => req<any>('/api/v1/planning/state3/overview'),
  compareState3Routes: (routes: any[]) =>
    req<any>('/api/v1/planning/state3/compare-routes', { method: 'POST', body: JSON.stringify({ routes }) }),

  // System Admin IAM
  adminUsers: () => req<{ users: any[] }>('/api/v1/admin/users'),
  adminCreateUser: (body: any) => req<any>('/api/v1/admin/users', { method: 'POST', body: JSON.stringify(body) }),
  adminToggleUser: (uid: string) =>
    req<any>(`/api/v1/admin/users/${encodeURIComponent(uid)}/toggle-active`, { method: 'POST' }),
  adminUpdateRoles: (uid: string, role_ids: string[]) =>
    req<any>(`/api/v1/admin/users/${encodeURIComponent(uid)}/roles`, { method: 'PUT', body: JSON.stringify({ role_ids }) }),
  adminUpdateScope: (uid: string, body: any) =>
    req<any>(`/api/v1/admin/users/${encodeURIComponent(uid)}/scope`, { method: 'PUT', body: JSON.stringify(body) }),
  adminRoles: () => req<{ roles: any[]; permissions_catalog: any[] }>('/api/v1/admin/roles'),
  adminSecurityEvents: () => req<{ permission_changes: any[]; active_sessions: any[] }>('/api/v1/admin/security-events'),

  // Proactive Triggers, Cross-Role Collaboration & Role Domain Overviews
  workflowTriggers: (period: string, country?: string) => {
    const qs = new URLSearchParams({ period });
    if (country && country !== 'ALL') qs.set('country', country);
    return req<any>(`/api/v1/workflows/triggers?${qs.toString()}`);
  },
  workflowItems: (period?: string) =>
    req<{ items: any[]; total: number }>(`/api/v1/workflows/items${period ? `?period=${encodeURIComponent(period)}` : ''}`),
  workflowAct: (workflow_id: string, action: string, comment = '') =>
    req<any>(`/api/v1/workflows/items/${encodeURIComponent(workflow_id)}/act`, {
      method: 'POST',
      body: JSON.stringify({ action, comment }),
    }),
  workflowHandoff: (body: {
    workflow_type: string;
    title: string;
    target_role: string;
    period: string;
    country?: string;
    material_id?: string;
    summary: string;
    quantified_impact_usd?: string;
  }) => req<any>('/api/v1/workflows/handoff', { method: 'POST', body: JSON.stringify(body) }),
  taxOverview: (period: string, country?: string) => {
    const qs = new URLSearchParams({ period });
    if (country && country !== 'ALL') qs.set('country', country);
    return req<any>(`/api/v1/tax/overview?${qs.toString()}`);
  },
  supplyChainOverview: (period: string, country?: string) => {
    const qs = new URLSearchParams({ period });
    if (country && country !== 'ALL') qs.set('country', country);
    return req<any>(`/api/v1/supply-chain/overview?${qs.toString()}`);
  },
  cfoOverview: (period: string, country?: string, currency = 'USD') => {
    const qs = new URLSearchParams({ period, currency });
    if (country && country !== 'ALL') qs.set('country', country);
    return req<any>(`/api/v1/cfo/overview?${qs.toString()}`);
  },
  // SME Aligned Capabilities
  nlGovernedQuery: (body: { question: string; period: string; target_currency?: string; as_of_date?: string }) =>
    req<any>('/api/v1/context/nl-query', { method: 'POST', body: JSON.stringify(body) }),
  classifyTpMaterials: (period: string) =>
    req<any>(`/api/v1/master/classify-tp?period=${encodeURIComponent(period)}`),
  masterIcChanges: (period: string) =>
    req<any>(`/api/v1/master/ic-changes?period=${encodeURIComponent(period)}`),
  lineageCoverage: (period: string) =>
    req<any>(`/api/v1/lineage/coverage?period=${encodeURIComponent(period)}`),
  inventoryExceptions: (period: string) =>
    req<any>(`/api/v1/inventory/exceptions?period=${encodeURIComponent(period)}`),
  countryAnomalies: (anchor_period: string) =>
    req<any>(`/api/v1/country/anomalies?anchor_period=${encodeURIComponent(anchor_period)}`),
  parallelStreak: (anchor_period: string) =>
    req<any>(`/api/v1/reconciliation/parallel/streak?anchor_period=${encodeURIComponent(anchor_period)}`),
  flowThroughTiming: (period: string, ipc?: string) => {
    const qs = new URLSearchParams({ period });
    if (ipc) qs.set('ipc', ipc);
    return req<any>(`/api/v1/planning/flow-through-timing?${qs.toString()}`);
  },
  // Manufacturing Variance Intelligence Workspace
  mvSummary: (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && v !== 'ALL') qs.set(k, v); });
    if (params.period) qs.set('period', params.period);
    return req<any>(`/api/v1/manufacturing-variance/summary?${qs.toString()}`);
  },
  mvTrend: (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && v !== 'ALL') qs.set(k, v); });
    return req<any>(`/api/v1/manufacturing-variance/trend?${qs.toString()}`);
  },
  mvAnomalies: (period: string, country?: string) => {
    const qs = new URLSearchParams({ period });
    if (country && country !== 'ALL') qs.set('country', country);
    return req<any>(`/api/v1/manufacturing-variance/anomalies?${qs.toString()}`);
  },
  mvRunInvestigation: (body: {
    period: string;
    product_ipc?: string;
    material_ipc?: string;
    order_id?: string;
    country?: string;
    trigger_id?: string;
    decomposition_mode?: string;
    variance_basis?: string;
    currency?: string;
  }) => req<any>('/api/v1/manufacturing-variance/investigations/run', { method: 'POST', body: JSON.stringify(body) }),
  mvListInvestigations: (period: string) =>
    req<any>(`/api/v1/manufacturing-variance/investigations?period=${encodeURIComponent(period)}`),
  mvGetInvestigation: (investigationId: string) =>
    req<any>(`/api/v1/manufacturing-variance/investigations/${encodeURIComponent(investigationId)}`),
  mvReviewInvestigation: (investigationId: string, decision_type: string, comment: string) =>
    req<any>(`/api/v1/manufacturing-variance/investigations/${encodeURIComponent(investigationId)}/review`, {
      method: 'POST',
      body: JSON.stringify({ decision_type, comment }),
    }),
  mvDispatchTrigger: (body: { event_type: string; period: string; country?: string; auto_investigate?: boolean }) =>
    req<any>('/api/v1/manufacturing-variance/triggers/dispatch', { method: 'POST', body: JSON.stringify(body) }),
  mvExportCsv: async (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && v !== 'ALL') qs.set(k, v); });
    const token = getSessionToken();
    const res = await fetch(`${API_BASE}/api/v1/manufacturing-variance/export?${qs.toString()}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    return res.text();
  },
  // Standard COGS Normalization Workspace & Phase Transition Intelligence
  cogsWorkspaceOverview: (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/cogs-workspace/overview?${qs.toString()}`);
  },
  cogsRunNormalization: (body: { period: string; country: string; currency?: string }) =>
    req<any>('/api/v1/cogs-workspace/runs', { method: 'POST', body: JSON.stringify(body) }),
  cogsReviewRun: (runId: string, action: string, comment = '') =>
    req<any>(`/api/v1/cogs-workspace/runs/${encodeURIComponent(runId)}/review`, { method: 'POST', body: JSON.stringify({ action, comment }) }),
  cogsProductDetails: (ipc: string, params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/cogs-workspace/products/${encodeURIComponent(ipc)}/details?${qs.toString()}`);
  },
  cogsExceptionAct: (body: { period: string; product_ipc: string; action: string; title: string; detail: string }) =>
    req<any>('/api/v1/cogs-workspace/exceptions/act', { method: 'POST', body: JSON.stringify(body) }),
  cogsPhaseTransition: (period: string, country = 'ALL') =>
    req<any>(`/api/v1/cogs-workspace/phase-transition?period=${encodeURIComponent(period)}&country=${encodeURIComponent(country)}`),
  cogsTransitionWhatIf: (body: { period: string; country: string; consumption_multiplier: number; demand_multiplier: number; additional_tp_markup_pct: number; lead_time_delta_days: number }) =>
    req<any>('/api/v1/cogs-workspace/phase-transition/what-if', { method: 'POST', body: JSON.stringify(body) }),
  cogsComparePhases: (body: { period: string; country: string }) =>
    req<any>('/api/v1/cogs-workspace/phase-transition/compare-phases', { method: 'POST', body: JSON.stringify(body) }),
  cogsSubmitPhaseTransition: (body: { country: string; proposed_effective_period: string; reason: string; period: string }) =>
    req<any>('/api/v1/cogs-workspace/phase-transition/submit', { method: 'POST', body: JSON.stringify(body) }),
  cogsDecidePhaseTransition: (requestId: string, decision: string, comment = '') =>
    req<any>(`/api/v1/cogs-workspace/phase-transition/${encodeURIComponent(requestId)}/decide`, { method: 'POST', body: JSON.stringify({ decision, comment }) }),
  cogsExportCsv: async (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    const token = getSessionToken();
    const res = await fetch(`${API_BASE}/api/v1/cogs-workspace/export?${qs.toString()}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    return res.text();
  },
  // Inventory & GIT Normalization Workspace
  invWorkspaceOverview: (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/inventory-workspace/overview?${qs.toString()}`);
  },
  invRunNormalization: (body: { period: string; country: string; currency?: string }) =>
    req<any>('/api/v1/inventory-workspace/runs', { method: 'POST', body: JSON.stringify(body) }),
  invReviewRun: (runId: string, action: string, comment = '') =>
    req<any>(`/api/v1/inventory-workspace/runs/${encodeURIComponent(runId)}/review`, { method: 'POST', body: JSON.stringify({ action, comment }) }),
  invMaterialDetails: (ipc: string, params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/inventory-workspace/materials/${encodeURIComponent(ipc)}/details?${qs.toString()}`);
  },
  invGitDetails: (shipmentId: string, params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v) qs.set(k, v); });
    return req<any>(`/api/v1/inventory-workspace/git/${encodeURIComponent(shipmentId)}/details?${qs.toString()}`);
  },
  invExceptionAct: (body: { exception_id: string; period: string; item_key: string; category?: string; severity?: string; action: string; assigned_to?: string; comment?: string }) =>
    req<any>('/api/v1/inventory-workspace/exceptions/act', { method: 'POST', body: JSON.stringify(body) }),
  invOutlook: (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/inventory-workspace/outlook?${qs.toString()}`);
  },
  invOutlookWhatIf: (body: { period: string; country: string; currency?: string; consumption_multiplier: number; demand_multiplier: number; lead_time_delta_days: number; git_arrival_delay_days: number; future_tp_markup_pct: number }) =>
    req<any>('/api/v1/inventory-workspace/outlook/what-if', { method: 'POST', body: JSON.stringify(body) }),
  invDispatchTrigger: (body: { event_type: string; period: string; country?: string }) =>
    req<any>('/api/v1/inventory-workspace/triggers/dispatch', { method: 'POST', body: JSON.stringify(body) }),
  invExportCsv: async (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    const token = getSessionToken();
    const res = await fetch(`${API_BASE}/api/v1/inventory-workspace/export?${qs.toString()}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    return res.text();
  },
  // Lot-Level Inventory Movement, Allocation & Order Profitability
  invOverviewIntelligence: (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/inventory/overview-intelligence?${qs.toString()}`);
  },
  invMaterialLots: (materialId: string, params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/inventory/materials/${encodeURIComponent(materialId)}/lots?${qs.toString()}`);
  },
  invMaterialDestinations: (materialId: string, params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/inventory/materials/${encodeURIComponent(materialId)}/destinations?${qs.toString()}`);
  },
  invOrderLotAllocation: (orderId: string, params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v) qs.set(k, v); });
    return req<any>(`/api/v1/inventory/orders/${encodeURIComponent(orderId)}/lot-allocation?${qs.toString()}`);
  },
  invAllocationScenario: (body: { ipc: string; required_order_qty: number | string; lot_allocations: Array<{ lot_id: string; allocated_qty: number | string }>; unit_selling_price?: number | string; plant_id?: string; period: string; currency: string }) =>
    req<any>('/api/v1/inventory/allocation-scenarios', { method: 'POST', body: JSON.stringify(body) }),
  invProfitabilityForecast: (params: Record<string, string>) => {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => { if (v && (v !== 'ALL' || k === 'country')) qs.set(k, v); });
    return req<any>(`/api/v1/inventory/profitability-forecast?${qs.toString()}`);
  },
};
