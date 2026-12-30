import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Download,
  FileCheck,
  GitBranch,
  History,
  Layers,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { CogsProductDrawer } from './CogsProductDrawer';
import { PhaseTransitionView } from './PhaseTransitionView';
import { Expand, Fields, money, panel, primary, secondary, Status, type Context, type Row } from '../shared';

const STORAGE_KEY = 'iff_cogs_workspace_state_v1';

function loadSavedState(): { selectedIpc?: string; selectedRunId?: string } {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveState(patch: { selectedIpc?: string; selectedRunId?: string }) {
  try {
    const prev = loadSavedState();
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...prev, ...patch }));
  } catch {
    // ignore storage errors
  }
}

function fmtPhase(phase?: string): string {
  if (phase === 'PHASE_2') return 'Phase 2 · Material Consumption';
  if (phase === 'PHASE_1') return 'Phase 1 · Historical ACC';
  if (phase === 'MIXED_PHASE_1_AND_2') return 'Mixed (Phase 1 FG + Phase 2 Intermediates)';
  return phase || 'Pending policy';
}

function StatusPill({ status }: { status: string }) {
  const s = (status || 'PRELIMINARY').toUpperCase();
  if (['APPROVED', 'VALIDATED', 'READY', 'COMPLETED'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
        <CheckCircle2 className="h-3 w-3" /> {s === 'APPROVED' ? 'Approved' : s === 'VALIDATED' ? 'Validated' : 'Ready'}
      </span>
    );
  }
  if (['BLOCKED', 'INSUFFICIENT_DATA', 'REJECTED', 'RETURNED'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800 border border-rose-200">
        <ShieldAlert className="h-3 w-3" /> {s === 'INSUFFICIENT_DATA' ? 'Blocked' : s === 'RETURNED' ? 'Returned' : 'Blocked'}
      </span>
    );
  }
  if (['REQUIRES_INVESTIGATION', 'PROVISIONAL', 'DRAFT', 'PRELIMINARY', 'SUBMITTED'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
        <Clock className="h-3 w-3" />{' '}
        {s === 'REQUIRES_INVESTIGATION'
          ? 'Review required'
          : s === 'SUBMITTED'
          ? 'Submitted'
          : s === 'DRAFT'
          ? 'Draft'
          : 'Preliminary'}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700 border border-stone-200">
      {status}
    </span>
  );
}

export function StandardCogsWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent === 1 || c.intent === 2 ? c.intent : 0; // 0: Normalization, 1: Phase Transition, 2: History

  const [overview, setOverview] = useState<Row | null>(null);
  const [activeRun, setActiveRun] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusBanner, setStatusBanner] = useState<string | null>(null);

  const saved = useMemo(() => loadSavedState(), []);
  const [selectedIpc, setSelectedIpc] = useState<string>(
    (c.trace as any)?.product || saved.selectedIpc || ''
  );
  const [selectedDetail, setSelectedDetail] = useState<Row | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [drawerIpc, setDrawerIpc] = useState<string | null>(null);

  const [showAllProducts, setShowAllProducts] = useState(false);
  const [searchQ, setSearchQ] = useState('');
  const [showEvidence, setShowEvidence] = useState(false);
  const [showRecognition, setShowRecognition] = useState(false);

  const [selectedRunId, setSelectedRunId] = useState<string>(saved.selectedRunId || '');
  const [compareRunId, setCompareRunId] = useState<string>('');

  const country = c.country || 'ALL';
  const currency = c.currency || 'USD';

  async function loadOverview() {
    setLoading(true);
    setError(null);
    try {
      const res = await v1Api.cogsWorkspaceOverview({
        period: c.period,
        country,
        currency,
        product_ipc: (c.trace as any)?.product || 'ALL',
      });
      setOverview(res);
      setActiveRun(res.latest_run || null);
      const hist: Row[] = res.run_history || [];
      if (!selectedRunId && hist.length > 0) {
        setSelectedRunId(hist[0].run_id);
        saveState({ selectedRunId: hist[0].run_id });
      }
    } catch (e: any) {
      setError(e?.message || 'Unable to load Standard COGS Normalization workspace');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadOverview();
  }, [c.period, country, currency, (c.trace as any)?.product]);

  // Combined product list (prefer run products if run exists, else eligible_products)
  const allProducts: Row[] = useMemo(() => {
    const runProds: Row[] = activeRun?.products || [];
    const eligProds: Row[] = overview?.eligible_products || [];
    if (runProds.length > 0) return runProds;
    return eligProds;
  }, [activeRun?.products, overview?.eligible_products]);

  const attentionProducts: Row[] = useMemo(() => {
    return allProducts.filter((p) => {
      const cls = (p.classification || '').toUpperCase();
      const valStatus = (p.validation_status || '').toUpperCase();
      if (valStatus === 'VALIDATED') return false;
      return (
        cls === 'REQUIRES_INVESTIGATION' ||
        cls === 'INSUFFICIENT_DATA' ||
        cls === 'TP_AFFECTED' ||
        p.requires_review === true ||
        p.blocking === true
      );
    });
  }, [allProducts]);

  const displayedProducts: Row[] = useMemo(() => {
    const base = showAllProducts ? allProducts : attentionProducts.length > 0 ? attentionProducts : allProducts;
    if (!searchQ.trim()) return base;
    const q = searchQ.toLowerCase();
    return allProducts.filter((p) => `${p.ipc} ${p.product_name || ''}`.toLowerCase().includes(q));
  }, [allProducts, attentionProducts, showAllProducts, searchQ]);

  useEffect(() => {
    if (displayedProducts.length === 0) {
      if (selectedIpc) {
        setSelectedIpc('');
        setSelectedDetail(null);
      }
      return;
    }
    const stillExists = allProducts.some((p) => p.ipc === selectedIpc);
    if (!selectedIpc || !stillExists) {
      const first = displayedProducts[0].ipc;
      setSelectedIpc(first);
      setSelectedDetail(null);
      saveState({ selectedIpc: first });
    }
  }, [allProducts, displayedProducts, selectedIpc]);

  // Load detailed product evidence when selectedIpc changes on Tab 1
  useEffect(() => {
    if (activeTab !== 0 || !selectedIpc) return;
    if (!allProducts.some((p) => p.ipc === selectedIpc)) return;
    setDetailLoading(true);
    v1Api
      .cogsProductDetails(selectedIpc, { period: c.period, country, currency })
      .then((res) => setSelectedDetail(res))
      .catch(() => setSelectedDetail(null))
      .finally(() => setDetailLoading(false));
  }, [activeTab, selectedIpc, c.period, country, currency, allProducts]);

  async function handleRunNormalization() {
    setRunning(true);
    setError(null);
    setStatusBanner(null);
    try {
      const runOut = await v1Api.cogsRunNormalization({
        period: c.period,
        country,
        currency,
      });
      setActiveRun(runOut);
      setStatusBanner(`Calculation run ${runOut.run_id} completed (${runOut.status}).`);
      await loadOverview();
    } catch (e: any) {
      setError(e?.message || 'Normalization execution failed');
    } finally {
      setRunning(false);
    }
  }

  async function handleReviewRun(action: string) {
    if (!activeRun) return;
    try {
      const out = await v1Api.cogsReviewRun(activeRun.run_id, action, `Workspace action ${action}`);
      setStatusBanner(`Run ${out.run_id} updated to ${out.status}.`);
      await loadOverview();
    } catch (e: any) {
      setError(e?.message || 'Run review action failed');
    }
  }

  async function handleExport() {
    try {
      const csv = await v1Api.cogsExportCsv({ period: c.period, country, currency });
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `cogs_normalization_${c.period}_${country}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setError(e?.message || 'Export failed');
    }
  }

  if (loading && !overview) {
    return (
      <section className={panel}>
        <p className="text-[14px] text-slate-600">Loading Standard COGS Normalization workspace…</p>
      </section>
    );
  }

  if (error && !overview) {
    return (
      <section className={panel}>
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-rose-800">
            <AlertTriangle className="h-5 w-5" />
            <span className="text-[14px] font-medium">{error}</span>
          </div>
          <button className={secondary} onClick={loadOverview}>
            <RefreshCw className="h-4 w-4 inline mr-1" /> Retry
          </button>
        </div>
      </section>
    );
  }

  if (!overview) return null;

  const pol = overview.policy || {};
  const es = overview.eligibility_summary || {};
  const aiRec = overview.ai_recommendation || {};
  const canApprove = c.actor.permissions.includes('financial.normalization.approve');
  const primaryPhase = pol.primary_phase || pol.active_phase || 'PHASE_1';
  const eligibleCount = es.eligible_count ?? allProducts.length;
  const isApplicable = eligibleCount > 0 && pol.configured !== false;
  const recon = activeRun?.reconciliation || {};
  const reconOk = recon.within_tolerance !== false;

  // ============================================================================
  // TAB 2: PHASE TRANSITION
  // ============================================================================
  if (activeTab === 1) {
    return (
      <div className="space-y-4">
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                {country === 'ALL' ? 'All Authorized Entities' : country} · {c.period}
              </p>
              <h2 className="text-[26px] font-bold tracking-tight text-slate-900 mt-0.5">
                Phase Transition
              </h2>
              <p className="text-[14px] text-slate-600 mt-0.5">
                Evaluate purchase stabilization, old-markup inventory depletion, and recognition timing before recommending Phase 2.
              </p>
            </div>
            <button className={secondary} onClick={() => c.navigate('cogs', 0)}>
              Back to Normalization
            </button>
          </div>
        </section>

        <PhaseTransitionView
          c={c}
          period={c.period}
          country={country}
          onPolicyActivated={loadOverview}
        />
      </div>
    );
  }

  // ============================================================================
  // TAB 3: HISTORY
  // ============================================================================
  if (activeTab === 2) {
    const runHistory: Row[] = overview.run_history || [];
    const phaseDecisions: Row[] = overview.phase_decisions || [];
    const selRun = runHistory.find((r) => r.run_id === selectedRunId) || runHistory[0] || null;
    const cmpRun = runHistory.find((r) => r.run_id === compareRunId) || null;

    return (
      <div className="space-y-4">
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                {country === 'ALL' ? 'All Authorized Entities' : country} · Audit Trail
              </p>
              <h2 className="text-[26px] font-bold tracking-tight text-slate-900 mt-0.5">
                Normalization History
              </h2>
              <p className="text-[14px] text-slate-600 mt-0.5">
                Immutable historical normalization versions, reference ACC windows, and approved phase-transition decisions.
              </p>
            </div>
            <button className={secondary} onClick={() => c.navigate('cogs', 0)}>
              Return to Normalization
            </button>
          </div>
        </section>

        <div className="grid grid-cols-1 lg:grid-cols-[340px_1fr] gap-4 items-start">
          {/* Left Panel: Version Timeline */}
          <section className={panel}>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-[18px] font-semibold text-slate-900">Calculation versions</h3>
              <span className="text-[12px] text-slate-500">{runHistory.length} runs</span>
            </div>
            {runHistory.length === 0 ? (
              <p className="text-[13px] text-slate-600">
                No historical normalization runs recorded yet. Run Normalization on Tab 1 to create a version.
              </p>
            ) : (
              <div className="divide-y divide-stone-100 max-h-[540px] overflow-y-auto">
                {runHistory.map((r, idx) => {
                  const isSel = selRun?.run_id === r.run_id;
                  return (
                    <button
                      key={r.run_id}
                      onClick={() => {
                        setSelectedRunId(r.run_id);
                        saveState({ selectedRunId: r.run_id });
                      }}
                      className={`w-full text-left py-2.5 px-2.5 rounded-lg transition-colors ${
                        isSel ? 'bg-[#faf2f5] border-l-4 border-[#711c3a]' : 'hover:bg-stone-50'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[13px] font-semibold text-slate-900">
                          {r.period} · {r.active_phase === 'PHASE_2' ? 'Phase 2' : 'Phase 1'}
                        </span>
                        <StatusPill status={r.status} />
                      </div>
                      <p className="text-[12px] text-slate-500 mt-1 truncate">
                        v{runHistory.length - idx} · {r.country} · Adj {money(r.proposed_adjustment || 0)}
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          {/* Right Panel: Selected Version Details & Phase Decisions */}
          <div className="space-y-4">
            <section className={panel}>
              {!selRun ? (
                <p className="text-[14px] text-slate-600">Select a calculation version to inspect details.</p>
              ) : (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-100 pb-3">
                    <div>
                      <p className="text-[12px] text-slate-500">
                        {selRun.run_id} · Policy {selRun.policy_version}
                      </p>
                      <h3 className="text-[20px] font-bold text-slate-900 mt-0.5">
                        {selRun.period} — {fmtPhase(selRun.active_phase)}
                      </h3>
                    </div>
                    <StatusPill status={selRun.status} />
                  </div>

                  <Fields
                    values={{
                      'Proposed COGS adjustment': money(selRun.proposed_adjustment || 0),
                      'Reported COGS': money(selRun.reported_cogs || 0),
                      'Normalized COGS': money(selRun.normalized_cogs || 0),
                      'Entity / Country scope': selRun.country,
                      'Created by': selRun.created_by || 'Finance Analyst',
                      'Approved by': selRun.approved_by || 'Pending approval',
                      'Immutability':
                        selRun.status === 'APPROVED'
                          ? 'Immutable approved record (recalculation creates new draft)'
                          : selRun.stale_flag
                          ? 'Stale — source data updated'
                          : 'Draft / active calculation',
                    }}
                  />

                  {runHistory.length > 1 && (
                    <div className="rounded-lg border border-stone-200 p-3 bg-stone-50">
                      <label className="text-[12px] font-semibold text-slate-700 block mb-1">
                        Compare with another calculation version
                      </label>
                      <select
                        value={compareRunId}
                        onChange={(e) => setCompareRunId(e.target.value)}
                        className="w-full rounded border border-stone-300 bg-white px-2.5 py-1.5 text-[13px]"
                      >
                        <option value="">Select version to compare…</option>
                        {runHistory
                          .filter((r) => r.run_id !== selRun.run_id)
                          .map((r) => (
                            <option key={r.run_id} value={r.run_id}>
                              {r.period} · {r.active_phase} ({r.status}) — {money(r.proposed_adjustment || 0)}
                            </option>
                          ))}
                      </select>
                      {cmpRun && (
                        <p className="mt-2 text-[13px] text-slate-700">
                          Adjustment delta:{' '}
                          <strong>
                            {money(
                              Number(selRun.proposed_adjustment || 0) - Number(cmpRun.proposed_adjustment || 0)
                            )}
                          </strong>{' '}
                          ({selRun.run_id} vs {cmpRun.run_id}).
                        </p>
                      )}
                    </div>
                  )}

                  <div className="flex flex-wrap gap-2">
                    <button className={primary} onClick={() => c.navigate('cogs', 0)}>
                      Resume in Normalization
                    </button>
                  </div>
                </div>
              )}
            </section>

            <section className={panel}>
              <h3 className="text-[18px] font-semibold text-slate-900 mb-3">
                Phase-transition decision history
              </h3>
              {phaseDecisions.length === 0 ? (
                <p className="text-[13px] text-slate-600">
                  No phase-transition submission or approval records for this scope yet. Submit a recommendation from the Phase Transition tab when criteria are met.
                </p>
              ) : (
                <div className="divide-y divide-stone-100">
                  {phaseDecisions.map((pd) => (
                    <div key={pd.request_id} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-[13px]">
                      <div>
                        <p className="font-semibold text-slate-900">
                          {pd.country}: {pd.current_phase} → {pd.recommended_phase} (Effective {pd.proposed_effective_period})
                        </p>
                        <p className="text-[12px] text-slate-500">
                          {pd.reason} · Requested by {pd.requested_by}
                          {pd.review_comment ? ` · Reviewer: ${pd.review_comment}` : ''}
                        </p>
                      </div>
                      <StatusPill status={pd.status} />
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>
        </div>
      </div>
    );
  }

  // ============================================================================
  // TAB 1: NORMALIZATION (Priority Guide 1 -> 5)
  // ============================================================================
  const selectedProdSummary =
    allProducts.find((p) => p.ipc === selectedIpc) || displayedProducts[0] || null;
  const detSummary = selectedDetail?.A_summary || selectedProdSummary || {};
  const detPhaseB = selectedDetail?.B_phase_evidence || {};
  const detPhaseC = selectedDetail?.C_tp_attribution || {};
  const detTraceNodes: Row[] = selectedDetail?.D_material_traceability?.nodes || [];
  const detLifecycle = selectedDetail?.E_financial_lifecycle || {};
  const isPhase2 = (detSummary.applicable_phase || primaryPhase) === 'PHASE_2';
  const tpNode = detTraceNodes.find((n) => n.is_tp_affected) || detTraceNodes[0] || null;
  const totalConsumedKg = detTraceNodes.reduce((acc, n) => acc + Number(n.consumed_qty || 0), 0);

  return (
    <div className="space-y-4">
      {/* Priority 1 & 2: Applicability, Approved Methodology & Contextual AI Recommendation */}
      <section className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
              {country === 'ALL' ? 'All Authorized Entities' : country} · {c.period}
            </p>
            <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
              Standard COGS
            </h2>
            <p className="mt-1 text-[14px] text-slate-600">
              {!isApplicable
                ? pol.configured === false
                  ? 'No approved normalization policy is configured for this scope.'
                  : 'No eligible TP-affected finished goods sold in this reporting period (verified not applicable).'
                : `${fmtPhase(primaryPhase)} · ${eligibleCount} eligible product${eligibleCount === 1 ? '' : 's'} (${attentionProducts.length} require review).`}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              className={primary}
              disabled={running || !overview.can_run}
              onClick={handleRunNormalization}
            >
              <Play className="h-4 w-4 inline mr-1.5" />
              {running ? 'Calculating…' : aiRec.primary_action || 'Run Normalization'}
            </button>
            <button className={secondary} onClick={() => c.navigate('cogs', 1)}>
              View methodology recommendation <ArrowRight className="h-4 w-4 inline ml-1" />
            </button>
            <button className={secondary} onClick={handleExport}>
              <Download className="h-4 w-4 inline mr-1" /> Export CSV
            </button>
          </div>
        </div>

        {statusBanner && (
          <div className="mt-3 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-[13px] text-emerald-900">
            {statusBanner}
          </div>
        )}
        {error && (
          <div className="mt-3 rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-[13px] text-rose-900">
            {error}
          </div>
        )}

        {/* Priority 2: Current Approved Policy & AI Explanation */}
        <div className="mt-4 rounded-xl border border-[#e7d6dc] bg-[#faf5f7] p-4">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-2.5 max-w-3xl">
              <Sparkles className="h-4 w-4 text-[#711c3a] mt-0.5 shrink-0" />
              <div className="text-[13px] text-slate-700 space-y-1">
                <p className="font-semibold text-slate-900">
                  Current approved methodology: {fmtPhase(primaryPhase)} (Policy {pol.policy_version || '—'})
                </p>
                <p>{aiRec.headline || pol.reason}</p>
                <p className="text-[12px] text-slate-500">
                  Effective: {pol.effective_from || '—'} · TP Revision: {pol.tp_implementation_date || '—'}
                  {pol.reference_period_start ? ` · Approved ACC Baseline: ${pol.reference_period_start}..${pol.reference_period_end}` : ''}
                  {aiRec.estimated_phase2_window ? ` · Candidate Phase 2 Window: ${aiRec.estimated_phase2_window}` : ''}
                </p>
              </div>
            </div>
            {activeRun?.stale_flag && (
              <span className="rounded-full bg-amber-100 border border-amber-300 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
                Stale — recalculate
              </span>
            )}
          </div>
        </div>
      </section>

      {/* Priority 3: System-Calculated Adjustment Summary */}
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <span className="text-[12px] text-slate-500 block">Calculated COGS adjustment</span>
            <div className="flex items-center gap-3 mt-0.5">
              <span className="text-[26px] font-bold tabular-nums text-slate-900">
                {activeRun ? money(activeRun.proposed_adjustment || 0) : 'Not run yet'}
              </span>
              <StatusPill status={activeRun?.status || 'DRAFT'} />
            </div>
            <p className="text-[13px] text-slate-600 mt-1">
              Eligible finished products: <span className="font-semibold text-slate-900">{eligibleCount}</span>
              {' · '}
              {attentionProducts.length} require investigation
              {activeRun?.reported_cogs != null && ` · Reported COGS: ${money(activeRun.reported_cogs)}`}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {activeRun && activeRun.status === 'PRELIMINARY' && (
              <button className={secondary} onClick={() => handleReviewRun('SUBMIT')}>
                <FileCheck className="h-4 w-4 inline mr-1" /> Submit for approval
              </button>
            )}
            {activeRun && activeRun.status === 'SUBMITTED' && canApprove && (
              <button className={primary} onClick={() => handleReviewRun('APPROVE')}>
                Approve run
              </button>
            )}
            <button className={secondary} onClick={() => c.navigate('reconciliation', 2)}>
              Finance Excel Comparison
            </button>
            <Status ok={reconOk}>
              {reconOk ? 'Reconciliation OK' : 'Reconciliation diff'}
            </Status>
          </div>
        </div>
      </section>

      {/* Priority 4 & 5: Products Requiring Attention (Master) + Calculation Review (Detail) */}
      <div className="grid grid-cols-1 lg:grid-cols-[360px_1fr] gap-4 items-start">
        {/* Left: Actionable Product Queue */}
        <section className={panel}>
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-[18px] font-semibold text-slate-900">
              {showAllProducts ? 'All eligible products' : 'Products requiring attention'}
            </h3>
            <span className="text-[12px] text-slate-500">{displayedProducts.length}</span>
          </div>

          <input
            type="search"
            value={searchQ}
            onChange={(e) => setSearchQ(e.target.value)}
            placeholder="Search product or IPC…"
            className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-[13px] mb-2"
          />

          <div className="flex items-center justify-between mb-2 text-[12px]">
            <button
              className="font-semibold text-[#711c3a] hover:underline"
              onClick={() => setShowAllProducts((v) => !v)}
            >
              {showAllProducts
                ? `Show attention required only (${attentionProducts.length})`
                : `Show all eligible products (${allProducts.length})`}
            </button>
          </div>

          <div className="divide-y divide-stone-100 max-h-[560px] overflow-y-auto">
            {displayedProducts.length === 0 ? (
              <p className="py-4 text-[13px] text-slate-500">
                No products match the current filter.
              </p>
            ) : (
              displayedProducts.map((p) => {
                const isSel = selectedProdSummary?.ipc === p.ipc;
                const statusText = p.blocking
                  ? 'INSUFFICIENT_DATA'
                  : p.validation_status || p.classification || 'PRELIMINARY';
                return (
                  <button
                    key={`${p.ipc}-${p.plant_id || ''}`}
                    onClick={() => {
                      setSelectedIpc(p.ipc);
                      saveState({ selectedIpc: p.ipc });
                    }}
                    className={`w-full text-left py-2.5 px-2.5 rounded-lg transition-colors ${
                      isSel ? 'bg-[#faf2f5] border-l-4 border-[#711c3a]' : 'hover:bg-stone-50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-[13px] font-semibold text-slate-900 line-clamp-1">
                        {p.product_name || p.ipc}
                      </span>
                      <span className="text-[13px] font-semibold tabular-nums text-slate-900 shrink-0">
                        {p.proposed_tp_adjustment != null ? money(p.proposed_tp_adjustment) : '—'}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2">
                      <span className="text-[12px] text-slate-500 truncate">
                        {p.ipc} · {p.applicable_phase === 'PHASE_2' ? 'Phase 2' : 'Phase 1'}
                      </span>
                      <StatusPill status={statusText} />
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </section>

        {/* Right: Product-Level Review & Progressive Disclosure */}
        <section className={panel}>
          {!selectedProdSummary ? (
            <p className="text-[14px] text-slate-600">
              Select a finished product on the left to review its normalization calculation and evidence.
            </p>
          ) : detailLoading && !selectedDetail ? (
            <p className="text-[14px] text-slate-600">Loading product calculation evidence…</p>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-100 pb-3">
                <div>
                  <p className="text-[12px] text-slate-500">
                    {detSummary.ipc || selectedProdSummary.ipc} · {detSummary.country || country} ·{' '}
                    {isPhase2 ? 'Phase 2' : 'Phase 1'}
                  </p>
                  <h3 className="text-[22px] font-bold text-slate-900 mt-0.5">
                    {detSummary.product_name || selectedProdSummary.product_name}
                  </h3>
                </div>
                <StatusPill
                  status={
                    selectedProdSummary.blocking
                      ? 'INSUFFICIENT_DATA'
                      : detSummary.classification || selectedProdSummary.classification || 'PRELIMINARY'
                  }
                />
              </div>

              {/* How was the adjustment calculated? */}
              <div>
                <h4 className="text-[16px] font-semibold text-slate-900 mb-2">
                  How was the adjustment calculated?
                </h4>

                {!isPhase2 ? (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    <div className="rounded-xl border border-stone-200 p-3">
                      <span className="text-[12px] text-slate-500 block">Historical ACC reference</span>
                      <span className="text-[20px] font-bold tabular-nums text-slate-900">
                        {detPhaseB.reference_acc != null ? `${money(detPhaseB.reference_acc)}/kg` : 'Missing'}
                      </span>
                    </div>
                    <div className="rounded-xl border border-stone-200 p-3">
                      <span className="text-[12px] text-slate-500 block">Current ACC</span>
                      <span className="text-[20px] font-bold tabular-nums text-slate-900">
                        {detPhaseB.current_acc != null ? `${money(detPhaseB.current_acc)}/kg` : '—'}
                      </span>
                    </div>
                    <div className="rounded-xl border border-stone-200 p-3">
                      <span className="text-[12px] text-slate-500 block">Eligible sales quantity</span>
                      <span className="text-[20px] font-bold tabular-nums text-slate-900">
                        {detPhaseB.eligible_sales_qty ?? '—'} {detPhaseB.uom || 'kg'}
                      </span>
                    </div>
                    <div className="rounded-xl border border-[#e7d6dc] bg-[#faf5f7] p-3">
                      <span className="text-[12px] text-[#711c3a] font-medium block">Phase 1 adjustment</span>
                      <span className="text-[20px] font-bold tabular-nums text-[#711c3a]">
                        {money(detSummary.proposed_tp_adjustment ?? selectedProdSummary.proposed_tp_adjustment ?? 0)}
                      </span>
                    </div>
                  </div>
                ) : (
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                    <div className="rounded-xl border border-stone-200 p-3">
                      <span className="text-[12px] text-slate-500 block">Equivalent old price</span>
                      <span className="text-[20px] font-bold tabular-nums text-slate-900">
                        {tpNode?.previous_price != null ? `${money(tpNode.previous_price)}/kg` : '—'}
                      </span>
                    </div>
                    <div className="rounded-xl border border-stone-200 p-3">
                      <span className="text-[12px] text-slate-500 block">Revised price</span>
                      <span className="text-[20px] font-bold tabular-nums text-slate-900">
                        {tpNode?.current_price != null ? `${money(tpNode.current_price)}/kg` : '—'}
                      </span>
                    </div>
                    <div className="rounded-xl border border-stone-200 p-3">
                      <span className="text-[12px] text-slate-500 block">Applicable consumption</span>
                      <span className="text-[20px] font-bold tabular-nums text-slate-900">
                        {totalConsumedKg > 0 ? `${totalConsumedKg.toFixed(1)} kg` : `${detPhaseB.eligible_sales_qty ?? '—'} kg`}
                      </span>
                    </div>
                    <div className="rounded-xl border border-[#e7d6dc] bg-[#faf5f7] p-3">
                      <span className="text-[12px] text-[#711c3a] font-medium block">Phase 2 impact</span>
                      <span className="text-[20px] font-bold tabular-nums text-[#711c3a]">
                        {money(detSummary.proposed_tp_adjustment ?? selectedProdSummary.proposed_tp_adjustment ?? 0)}
                      </span>
                    </div>
                  </div>
                )}

                {(!isPhase2 && detPhaseB.formula) ? (
                  <p className="mt-2 text-[13px] text-slate-600">
                    Formula: <span className="font-mono text-[12px] text-slate-800">{detPhaseB.formula}</span>
                  </p>
                ) : isPhase2 && tpNode ? (
                  <p className="mt-2 text-[13px] text-slate-600">
                    Consumption-based trace: <span className="font-medium text-slate-800">{tpNode.name || tpNode.ipc}</span> ({detTraceNodes.length} batch lineage node{detTraceNodes.length === 1 ? '' : 's'})
                  </p>
                ) : null}
              </div>

              {/* Financial Recognition Safeguard (Non-Double-Counting) */}
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 text-[13px] text-amber-950">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">Financial recognition &amp; non-double-counting</span>
                  <button
                    className="text-[12px] font-semibold text-[#711c3a] hover:underline"
                    onClick={() => setShowRecognition((v) => !v)}
                  >
                    {showRecognition ? 'Hide recognition breakdown' : 'Preview recognition evidence'}
                  </button>
                </div>
                <p className="text-[12px] text-amber-900 mt-1">
                  Consumption-based manufacturing impact is separated from unsold inventory and recognized sold COGS.
                </p>
                {showRecognition && (
                  <div className="mt-2 pt-2 border-t border-amber-200">
                    <Fields
                      values={{
                        'Purchased TP exposure': money(detLifecycle.purchased_tp_exposure || 0),
                        'Embedded in manufacturing': money(detLifecycle.consumed_tp_exposure || 0),
                        'Remaining in unsold inventory': money(detLifecycle.remaining_inventory_exposure || 0),
                        'Recognized in sold COGS': money(detLifecycle.recognized_sold_impact ?? detSummary.proposed_tp_adjustment ?? 0),
                      }}
                    />
                  </div>
                )}
              </div>

              {/* Progressive Disclosure: Reference & Supporting Evidence */}
              <div className="space-y-2">
                <button
                  className="flex items-center gap-1.5 text-[13px] font-semibold text-[#711c3a]"
                  onClick={() => setShowEvidence((v) => !v)}
                >
                  {showEvidence ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  View reference and supporting evidence
                </button>
                {showEvidence && (
                  <div className="rounded-lg border border-stone-200 bg-stone-50 p-3 text-[13px] space-y-2">
                    <Fields
                      values={{
                        'Reference period': detPhaseB.reference_period || `${pol.reference_period_start || '—'}..${pol.reference_period_end || '—'}`,
                        'Policy version': detPhaseB.policy_version || pol.policy_version || '—',
                        'TP attribution share': detPhaseC.tp_share_pct != null ? `${detPhaseC.tp_share_pct}%` : '—',
                        'Non-TP price variance': detPhaseC.non_tp_price_variance != null ? money(detPhaseC.non_tp_price_variance) : '—',
                      }}
                    />
                    <button
                      className={secondary}
                      onClick={() => setDrawerIpc(detSummary.ipc || selectedProdSummary.ipc)}
                    >
                      Open full 6-section SAP &amp; BOM trace drawer
                    </button>
                  </div>
                )}
              </div>

              {/* Actionable Next Steps (Non-linear navigation) */}
              <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-100">
                <button className={secondary} onClick={() => setDrawerIpc(detSummary.ipc || selectedProdSummary.ipc)}>
                  Inspect Full Evidence
                </button>
                <button className={secondary} onClick={() => c.navigate('impact', 1)}>
                  <GitBranch className="h-4 w-4 inline mr-1" /> BOM Explorer
                </button>
                <button className={secondary} onClick={() => c.navigate('inventory', 0)}>
                  <Layers className="h-4 w-4 inline mr-1" /> Inventory &amp; GIT
                </button>
                <button className={secondary} onClick={() => c.navigate('variance', 1)}>
                  Manufacturing Variance
                </button>
                <button className={secondary} onClick={() => c.navigate('exceptions', 0)}>
                  Raise Exception
                </button>
              </div>
            </div>
          )}
        </section>
      </div>

      {drawerIpc && (
        <CogsProductDrawer
          ipc={drawerIpc}
          period={c.period}
          country={country}
          currency={currency}
          context={c}
          onClose={() => setDrawerIpc(null)}
        />
      )}
    </div>
  );
}
