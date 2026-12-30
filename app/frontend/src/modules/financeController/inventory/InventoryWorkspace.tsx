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
  Package,
  Play,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Truck,
} from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Expand, Fields, money, panel, primary, secondary, Status, type Context, type Row } from '../shared';
import { GitShipmentDrawer } from './GitShipmentDrawer';
import { InventoryOutlookView } from './InventoryOutlookView';
import { MaterialInvestigationDrawer } from './MaterialInvestigationDrawer';
import { OrderInvestigationDrawer } from './OrderInvestigationDrawer';

const STORAGE_KEY = 'iff_inv_workspace_state_v1';

function loadSavedState(): { selectedIpc?: string; selectedShipId?: string; selectedRunId?: string } {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveState(patch: { selectedIpc?: string; selectedShipId?: string; selectedRunId?: string }) {
  try {
    const prev = loadSavedState();
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...prev, ...patch }));
  } catch {
    // ignore storage errors
  }
}

function compactMoney(val: string | number | undefined | null): string {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return '—';
  const sign = n < 0 ? '−' : '';
  const abs = Math.abs(n);
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1)}K`;
  return `${sign}$${abs.toFixed(0)}`;
}

function StatusPill({ status }: { status: string }) {
  const s = (status || 'CALCULATED').toUpperCase();
  if (['APPROVED', 'VALIDATED', 'READY', 'CALCULATED', 'ELIGIBLE'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
        <CheckCircle2 className="h-3 w-3" />{' '}
        {s === 'APPROVED' ? 'Approved' : s === 'VALIDATED' ? 'Validated' : s === 'ELIGIBLE' ? 'Eligible' : 'Calculated'}
      </span>
    );
  }
  if (['BLOCKED', 'EXCLUDED', 'REJECTED', 'RETURNED'].includes(s)) {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800 border border-rose-200">
        <ShieldAlert className="h-3 w-3" /> {s === 'EXCLUDED' ? 'Excluded' : 'Blocked'}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
      <Clock className="h-3 w-3" />{' '}
      {s === 'SUBMITTED' ? 'Submitted' : s === 'DRAFT' || s === 'PRELIMINARY' ? 'Preliminary' : 'Review required'}
    </span>
  );
}

export function InventoryWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent >= 0 && c.intent <= 3 ? c.intent : 0; // 0: SOH, 1: GIT, 2: Cost Layers, 3: History

  const [overview, setOverview] = useState<Row | null>(null);
  const [movIntel, setMovIntel] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const saved = useMemo(() => loadSavedState(), []);
  const [selectedIpc, setSelectedIpc] = useState<string>(c.material || saved.selectedIpc || '');
  const [selectedShipId, setSelectedShipId] = useState<string>(saved.selectedShipId || '');
  const [selectedRunId, setSelectedRunId] = useState<string>(saved.selectedRunId || '');
  const [compareRunId, setCompareRunId] = useState<string>('');

  const [searchQ, setSearchQ] = useState('');
  const [showZeroExposure, setShowZeroExposure] = useState(false);
  const [showExactDetails, setShowExactDetails] = useState(false);
  const [showGitEvidence, setShowGitEvidence] = useState(false);

  // Tab 3: Cost Layers & Consumption state
  const [lotCatalog, setLotCatalog] = useState<Row | null>(null);
  const [destData, setDestData] = useState<Row | null>(null);
  const [evalMethod, setEvalMethod] = useState<'FIFO' | 'PERIODIC_WEIGHTED_AVG' | 'MOVING_WEIGHTED_AVG'>('FIFO');
  const [destMode, setDestMode] = useState<'ACTUAL' | 'CONFIRMED' | 'EXPECTED'>('ACTUAL');
  const [showOutlookSim, setShowOutlookSim] = useState(false);

  // Drawers
  const [matDrawer, setMatDrawer] = useState<{ ipc: string; plantId?: string } | null>(null);
  const [gitDrawer, setGitDrawer] = useState<string | null>(null);
  const [orderDrawer, setOrderDrawer] = useState<string | null>(null);

  const country = c.country || 'ALL';
  const currency = c.currency || 'USD';

  async function loadWorkspace() {
    setLoading(true);
    setError(null);
    try {
      const [res, intel] = await Promise.all([
        v1Api.invWorkspaceOverview({ period: c.period, country, currency }),
        v1Api.invOverviewIntelligence({ period: c.period, country, currency }).catch(() => null),
      ]);
      setOverview(res);
      setMovIntel(intel);
      const hist: Row[] = res?.run_history || [];
      if (!selectedRunId && hist.length > 0) {
        setSelectedRunId(hist[0].run_id);
        saveState({ selectedRunId: hist[0].run_id });
      }
    } catch (e: any) {
      setError(e?.message || 'Unable to load Inventory & GIT workspace');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadWorkspace();
  }, [c.period, country, currency]);

  useEffect(() => {
    if (c.material) {
      setSelectedIpc(c.material);
      saveState({ selectedIpc: c.material });
    }
  }, [c.material]);

  const sohMaterials: Row[] = useMemo(() => overview?.soh_materials || [], [overview]);
  const gitShipments: Row[] = useMemo(() => overview?.git_shipments || [], [overview]);

  // Open SOH exceptions from backend (never mark every calculated material as requiring attention)
  const openSohExceptions: Row[] = useMemo(() => {
    return (overview?.exceptions || []).filter(
      (e: Row) =>
        ['OPEN', 'ASSIGNED'].includes(String(e.status || '').toUpperCase()) &&
        e.category !== 'GIT_OWNERSHIP_CUTOFF'
    );
  }, [overview?.exceptions]);

  const exceptionKeys = useMemo(() => {
    const s = new Set<string>();
    for (const e of openSohExceptions) {
      if (e.ipc) s.add(String(e.ipc));
      if (e.item_key) s.add(String(e.item_key).split('@')[0]);
    }
    return s;
  }, [openSohExceptions]);

  const missingDataMaterials: Row[] = useMemo(
    () =>
      sohMaterials.filter(
        (m) =>
          m.fifo_tp_reserve == null ||
          String(m.status || '').toUpperCase() === 'MISSING_DATA' ||
          openSohExceptions.some(
            (e) =>
              (e.ipc === m.ipc || String(e.item_key || '').startsWith(`${m.ipc}@`)) &&
              String(e.title || '').includes('MISSING')
          )
      ),
    [sohMaterials, openSohExceptions]
  );

  const investigationMaterials: Row[] = useMemo(
    () =>
      sohMaterials
        .filter((m) => exceptionKeys.has(String(m.ipc)) || missingDataMaterials.some((x) => x.ipc === m.ipc))
        .sort((a, b) => Math.abs(Number(b.fifo_tp_reserve || 0)) - Math.abs(Number(a.fifo_tp_reserve || 0))),
    [sohMaterials, exceptionKeys, missingDataMaterials]
  );

  const historicalTpMaterials: Row[] = useMemo(
    () =>
      sohMaterials.filter(
        (m) =>
          (m.markup_versions && m.markup_versions.length > 0) ||
          Number(m.fifo_tp_reserve || 0) !== 0 ||
          Number(m.documented_tp_adjustment || 0) !== 0
      ),
    [sohMaterials]
  );

  const remainingExposureMaterials: Row[] = useMemo(
    () =>
      sohMaterials
        .filter((m) => m.fifo_tp_reserve != null && Math.abs(Number(m.fifo_tp_reserve)) > 0)
        .sort((a, b) => Math.abs(Number(b.fifo_tp_reserve || 0)) - Math.abs(Number(a.fifo_tp_reserve || 0))),
    [sohMaterials]
  );

  const verifiedZeroMaterials: Row[] = useMemo(
    () =>
      sohMaterials.filter(
        (m) =>
          m.fifo_tp_reserve != null &&
          Math.abs(Number(m.fifo_tp_reserve)) === 0 &&
          !missingDataMaterials.some((x) => x.ipc === m.ipc)
      ),
    [sohMaterials, missingDataMaterials]
  );

  useEffect(() => {
    if (sohMaterials.length > 0) {
      const exists = sohMaterials.some((m) => m.ipc === selectedIpc);
      if (!selectedIpc || !exists) {
        const first = (remainingExposureMaterials[0] || sohMaterials[0]).ipc;
        setSelectedIpc(first);
        saveState({ selectedIpc: first });
      }
    }
  }, [sohMaterials, remainingExposureMaterials, selectedIpc]);

  useEffect(() => {
    if (gitShipments.length > 0) {
      const exists = gitShipments.some((s) => s.shipment_id === selectedShipId);
      if (!selectedShipId || !exists) {
        const first = gitShipments[0].shipment_id;
        setSelectedShipId(first);
        saveState({ selectedShipId: first });
      }
    }
  }, [gitShipments, selectedShipId]);

  // Load Tab 3 lot catalog & destination breakdown for selectedIpc
  useEffect(() => {
    if (activeTab !== 2 || !selectedIpc) return;
    Promise.all([
      v1Api.invMaterialLots(selectedIpc, { period: c.period, country, currency }).catch(() => null),
      v1Api.invMaterialDestinations(selectedIpc, { period: c.period, country, currency }).catch(() => null),
    ]).then(([lots, dest]) => {
      setLotCatalog(lots);
      setDestData(dest);
    });
  }, [activeTab, selectedIpc, c.period, country, currency]);

  async function handleRunNormalization() {
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      const res = await v1Api.invRunNormalization({ period: c.period, country, currency });
      setBanner(`Inventory normalization ${res.run_id} completed (${res.status}).`);
      await loadWorkspace();
    } catch (e: any) {
      setError(e?.message || 'Inventory normalization run failed');
    } finally {
      setBusy(false);
    }
  }

  async function handleReviewRun(action: string) {
    const run = overview?.latest_run;
    if (!run?.run_id) return;
    setBusy(true);
    try {
      const out = await v1Api.invReviewRun(run.run_id, action, `Inventory workflow ${action}`);
      setBanner(`Run ${out.run_id} updated to ${out.status}.`);
      await loadWorkspace();
    } catch (e: any) {
      setError(e?.message || 'Run governance action failed');
    } finally {
      setBusy(false);
    }
  }

  async function handleRefreshMfr13() {
    setBusy(true);
    setError(null);
    setBanner(null);
    try {
      await v1Api.invDispatchTrigger({ event_type: 'MFR13_SNAPSHOT_ARRIVED', period: c.period, country });
      setBanner('MFR13 snapshot checked and eligible GIT exposure recalculated without SOH duplication.');
      await loadWorkspace();
    } catch (e: any) {
      setError(e?.message || 'MFR13 refresh failed');
    } finally {
      setBusy(false);
    }
  }

  async function handleExportCsv() {
    try {
      const csv = await v1Api.invExportCsv({ period: c.period, country, currency });
      const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `inventory_git_normalization_${c.period}_${country}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setError(e?.message || 'Export failed');
    }
  }

  if (loading && !overview) {
    return (
      <section className={panel}>
        <p className="text-[14px] text-slate-600">Loading Inventory &amp; GIT workspace…</p>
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
          <button className={secondary} onClick={loadWorkspace}>
            <RefreshCw className="h-4 w-4 inline mr-1" /> Retry
          </button>
        </div>
      </section>
    );
  }

  if (!overview) return null;

  const summary = overview.summary || {};
  const policy = overview.policy || {};
  const mfr13 = overview.mfr13_status || {};
  const latestRun = overview.latest_run;
  const runHistory: Row[] = overview.run_history || [];
  const recon = overview.reconciliation || {};
  const canApprove = c.actor.permissions.includes('financial.normalization.approve');

  // ============================================================================
  // TAB 1: STOCK ON HAND
  // ============================================================================
  if (activeTab === 0) {
    // Composition calculated strictly from eligible remaining TP-affected inventory layers
    const compPool = remainingExposureMaterials.length > 0 ? remainingExposureMaterials : sohMaterials;
    const oldQty = compPool.reduce((acc, m) => acc + Number(m.old_qty || 0), 0);
    const newQty = compPool.reduce((acc, m) => acc + Number(m.new_qty || 0), 0);
    const compTotal = oldQty + newQty;
    const oldPct = compTotal > 0 ? Math.round((oldQty / compTotal) * 100) : 0;
    const revPct = compTotal > 0 ? 100 - oldPct : 0;

    const isStale = Boolean(latestRun?.stale_flag || overview.readiness?.stale_flag);
    const isCalculated = Boolean(latestRun);
    const isReconciled = recon.within_tolerance !== false;
    const approvalStatus = latestRun?.status || 'NOT_SUBMITTED';

    const filteredExposure = searchQ.trim()
      ? remainingExposureMaterials.filter((m) =>
          `${m.ipc} ${m.material_name || ''}`.toLowerCase().includes(searchQ.toLowerCase())
        )
      : remainingExposureMaterials;

    function openCostLayersForMaterial(ipc: string) {
      setSelectedIpc(ipc);
      saveState({ selectedIpc: ipc });
      c.navigate('inventory', 2);
    }

    return (
      <div className="space-y-4">
        {/* Priority 1: Status Distinction, Freshness & Dynamic Next Action */}
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                {country === 'ALL' ? 'All Authorized Entities' : country} · {c.period}
              </p>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                Stock on Hand
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                {sohMaterials.length === 0
                  ? 'No inventory materials found for this scope.'
                  : isStale
                  ? 'Underlying source data changed since the last run — recalculate before validating.'
                  : investigationMaterials.length > 0
                  ? `${investigationMaterials.length} material${investigationMaterials.length === 1 ? '' : 's'} flagged with open exceptions; ${remainingExposureMaterials.length} hold remaining TP exposure.`
                  : 'Stock on Hand checks complete with zero open exceptions. Proceed to Goods in Transit validation.'}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {!isCalculated || isStale ? (
                <>
                  <button className={primary} disabled={busy} onClick={handleRunNormalization}>
                    <Play className="h-4 w-4 inline mr-1" />
                    {busy ? 'Calculating…' : isStale ? 'Recalculate SOH' : 'Run Normalization'}
                  </button>
                  <button className={secondary} onClick={() => c.navigate('inventory', 1)}>
                    Goods in Transit
                  </button>
                </>
              ) : investigationMaterials.length > 0 ? (
                <>
                  <button
                    className={primary}
                    onClick={() => openCostLayersForMaterial(investigationMaterials[0].ipc)}
                  >
                    Investigate {investigationMaterials[0].ipc} <ArrowRight className="h-4 w-4 inline ml-1" />
                  </button>
                  <button className={secondary} disabled={busy} onClick={handleRunNormalization}>
                    <RefreshCw className="h-4 w-4 inline mr-1" />
                    {busy ? 'Refreshing…' : 'Refresh Normalization'}
                  </button>
                </>
              ) : (
                <>
                  <button className={primary} onClick={() => c.navigate('inventory', 1)}>
                    Validate Goods in Transit <ArrowRight className="h-4 w-4 inline ml-1" />
                  </button>
                  <button className={secondary} disabled={busy} onClick={handleRunNormalization}>
                    <RefreshCw className="h-4 w-4 inline mr-1" />
                    {busy ? 'Refreshing…' : 'Refresh Normalization'}
                  </button>
                </>
              )}
            </div>
          </div>

          {/* 4-Part Status Strip: Calculation, Freshness, Validation, Approval */}
          <div className="mt-3 flex flex-wrap gap-2 text-[12px]">
            <span className="rounded-md border border-stone-200 bg-stone-50 px-2.5 py-1 text-slate-700">
              Calculation: <strong>{isCalculated ? 'Completed' : 'Live preview'}</strong>
            </span>
            <span
              className={`rounded-md border px-2.5 py-1 ${
                isStale
                  ? 'border-amber-300 bg-amber-50 text-amber-900'
                  : mfr13.available
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                  : 'border-stone-200 bg-stone-50 text-slate-700'
              }`}
            >
              Freshness:{' '}
              <strong>
                {isStale ? 'Stale — recalculation required' : mfr13.available ? 'Source data current' : 'MFR13 pending'}
              </strong>
            </span>
            <span
              className={`rounded-md border px-2.5 py-1 ${
                isReconciled
                  ? 'border-emerald-200 bg-emerald-50 text-emerald-900'
                  : 'border-rose-200 bg-rose-50 text-rose-900'
              }`}
            >
              Validation: <strong>{isReconciled ? 'Reconciled' : 'Difference detected'}</strong>
            </span>
            <span className="rounded-md border border-stone-200 bg-stone-50 px-2.5 py-1 text-slate-700">
              Approval:{' '}
              <strong>
                {approvalStatus === 'APPROVED'
                  ? 'Approved'
                  : approvalStatus === 'SUBMITTED'
                  ? 'Submitted'
                  : 'Pending review'}
              </strong>
            </span>
          </div>

          {banner && (
            <div className="mt-3 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-[13px] text-emerald-900">
              {banner}
            </div>
          )}

          {/* Priority 2 & 3: Compact Exposure, 4 Distinct Material Counts, & Layer Composition */}
          <div className="mt-4 grid grid-cols-1 lg:grid-cols-[0.9fr_1.7fr_1.1fr] gap-4 pt-3 border-t border-stone-100 items-start">
            <div>
              <span className="text-[12px] text-slate-500 block">Remaining TP exposure</span>
              <span className="text-[26px] font-bold tabular-nums text-slate-900">
                {compactMoney(summary.soh_tp_reserve || 0)}
              </span>
              <span className="text-[12px] text-slate-500 block">
                Unrealized SOH reserve · {policy.approved_method || 'FIFO'}
              </span>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[12px]">
              <div className="rounded-lg border border-stone-200 p-2.5">
                <span className="text-slate-500 block">Analyzed</span>
                <span className="text-[18px] font-bold tabular-nums text-slate-900">{sohMaterials.length}</span>
              </div>
              <div className="rounded-lg border border-stone-200 p-2.5">
                <span className="text-slate-500 block">TP-affected</span>
                <span className="text-[18px] font-bold tabular-nums text-slate-900">{historicalTpMaterials.length}</span>
              </div>
              <div className="rounded-lg border border-stone-200 p-2.5">
                <span className="text-slate-500 block">With exposure</span>
                <span className="text-[18px] font-bold tabular-nums text-[#711c3a]">{remainingExposureMaterials.length}</span>
              </div>
              <div className="rounded-lg border border-stone-200 p-2.5">
                <span className="text-slate-500 block">Investigations</span>
                <span className="text-[18px] font-bold tabular-nums text-slate-900">{investigationMaterials.length}</span>
              </div>
            </div>

            <div>
              <span className="text-[12px] text-slate-500 block">Eligible layer composition</span>
              <div className="mt-2 h-3 w-full rounded-full bg-stone-200 overflow-hidden flex">
                <div className="h-full bg-amber-600" style={{ width: `${oldPct}%` }} />
                <div className="h-full bg-[#711c3a]" style={{ width: `${revPct}%` }} />
              </div>
              <p className="text-[12px] text-slate-600 mt-1">
                Old markup · <span className="font-semibold">{oldPct}%</span> ({oldQty.toFixed(0)} kg) · Revised ·{' '}
                <span className="font-semibold">{revPct}%</span> ({newQty.toFixed(0)} kg)
              </p>
            </div>
          </div>

          {/* Progressive Disclosure: Exact Calculation Amounts */}
          <div className="mt-3 pt-2 border-t border-stone-100">
            <button
              className="flex items-center gap-1.5 text-[13px] font-semibold text-[#711c3a]"
              onClick={() => setShowExactDetails((v) => !v)}
            >
              {showExactDetails ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
              Calculation details &amp; exact amounts
            </button>
            {showExactDetails && (
              <div className="mt-2 rounded-lg border border-stone-200 bg-stone-50 p-3">
                <Fields
                  values={{
                    'Exact FIFO TP reserve': money(summary.soh_tp_reserve || 0),
                    'Analytical Moving Avg reserve': money(summary.mwa_analytical_reserve || 0),
                    'Analytical Weighted Avg reserve': money(summary.wavg_analytical_reserve || 0),
                    'Old-markup layer value': money(summary.old_pricing_value || 0),
                    'Revised-markup layer value': money(summary.new_pricing_value || 0),
                    'Policy version': policy.policy_version || '—',
                  }}
                />
              </div>
            )}
          </div>
        </section>

        {/* Priority 4: Investigation Status (Empty State OR Open Investigations) */}
        {investigationMaterials.length === 0 ? (
          <section className="rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5 text-[13px] text-emerald-950">
              <CheckCircle2 className="h-4 w-4 text-emerald-700 shrink-0" />
              <span>
                <strong>Zero open investigations.</strong> All {sohMaterials.length} analyzed materials passed exception
                checks under {policy.approved_method || 'FIFO'}.
              </span>
            </div>
            <button className={secondary} onClick={() => c.navigate('inventory', 1)}>
              Proceed to Goods in Transit →
            </button>
          </section>
        ) : (
          <section className={panel}>
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-[18px] font-semibold text-slate-900">Materials requiring investigation</h3>
              <span className="text-[12px] text-amber-800 font-semibold">{investigationMaterials.length} open</span>
            </div>
            <div className="divide-y divide-stone-100">
              {investigationMaterials.map((m) => {
                const ex = openSohExceptions.find(
                  (e) => e.ipc === m.ipc || String(e.item_key || '').startsWith(`${m.ipc}@`)
                );
                return (
                  <div key={`${m.ipc}-${m.plant_id || ''}`} className="py-2.5 flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[14px] font-semibold text-slate-900">
                        {m.material_name || m.ipc}{' '}
                        <span className="text-[12px] font-normal text-slate-500">({m.ipc})</span>
                      </p>
                      <p className="text-[12px] text-slate-600 truncate">
                        {ex?.title || (missingDataMaterials.some((x) => x.ipc === m.ipc) ? 'Missing calculation data' : 'Review required')}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-[14px] font-semibold tabular-nums text-slate-900">
                        {compactMoney(m.fifo_tp_reserve || 0)}
                      </span>
                      <button className={secondary} onClick={() => openCostLayersForMaterial(m.ipc)}>
                        Cost layers →
                      </button>
                      <button
                        className={secondary}
                        onClick={() => setMatDrawer({ ipc: m.ipc, plantId: m.plant_id })}
                      >
                        Evidence
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}

        {/* Priority 5: Material Exposure (Sorted by highest |remaining TP impact| first) */}
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <div>
              <h3 className="text-[18px] font-semibold text-slate-900">Material Exposure</h3>
              <p className="text-[12px] text-slate-500">
                {remainingExposureMaterials.length} materials with remaining TP impact, sorted highest first. Select any
                material to open Cost Layers &amp; Consumption.
              </p>
            </div>
            <input
              type="search"
              value={searchQ}
              onChange={(e) => setSearchQ(e.target.value)}
              placeholder="Filter material or IPC…"
              className="w-64 rounded-lg border border-stone-300 px-3 py-1.5 text-[13px]"
            />
          </div>

          {filteredExposure.length === 0 ? (
            <p className="text-[13px] text-slate-600 py-2">
              No materials with non-zero remaining TP exposure match this filter.
            </p>
          ) : (
            <div className="divide-y divide-stone-100 max-h-[420px] overflow-y-auto">
              {filteredExposure.map((m) => (
                <div
                  key={`${m.ipc}-${m.plant_id || ''}`}
                  className="py-2.5 flex flex-wrap items-center justify-between gap-3 hover:bg-stone-50 px-2 rounded-lg transition-colors"
                >
                  <button
                    className="text-left min-w-0 flex-1"
                    onClick={() => openCostLayersForMaterial(m.ipc)}
                  >
                    <p className="text-[14px] font-semibold text-slate-900 truncate">
                      {m.material_name || m.ipc}{' '}
                      <span className="text-[12px] font-normal text-slate-500">· {m.ipc}</span>
                    </p>
                    <p className="text-[12px] text-slate-500">
                      {m.total_qty} {m.uom || 'kg'} · {m.batch_count || 1} lot{(m.batch_count || 1) === 1 ? '' : 's'}
                      {Number(m.old_qty || 0) > 0 ? ` · ${m.old_qty} ${m.uom || 'kg'} old markup` : ''}
                    </p>
                  </button>
                  <div className="flex items-center gap-3 shrink-0">
                    <span className="text-[15px] font-bold tabular-nums text-[#711c3a]">
                      {compactMoney(m.fifo_tp_reserve)}
                    </span>
                    <button
                      className={secondary}
                      onClick={() => openCostLayersForMaterial(m.ipc)}
                    >
                      Cost layers →
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Progressive Disclosure: Verified Zero Exposure vs Missing Data */}
          {(verifiedZeroMaterials.length > 0 || missingDataMaterials.length > 0) && (
            <div className="mt-3 pt-3 border-t border-stone-100">
              <button
                className="flex items-center gap-1.5 text-[13px] font-semibold text-slate-700 hover:text-[#711c3a]"
                onClick={() => setShowZeroExposure((v) => !v)}
              >
                {showZeroExposure ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                Verified zero exposure ({verifiedZeroMaterials.length}) &amp; missing data ({missingDataMaterials.length})
              </button>
              {showZeroExposure && (
                <div className="mt-2 space-y-2 max-h-[260px] overflow-y-auto">
                  {missingDataMaterials.map((m) => (
                    <div
                      key={`miss-${m.ipc}-${m.plant_id || ''}`}
                      className="flex items-center justify-between rounded border border-rose-200 bg-rose-50 px-3 py-2 text-[12px]"
                    >
                      <span>
                        <strong>{m.material_name || m.ipc}</strong> ({m.ipc}) — Missing calculation data
                      </span>
                      <button className={secondary} onClick={() => c.navigate('exceptions', 0)}>
                        Resolve exception
                      </button>
                    </div>
                  ))}
                  {verifiedZeroMaterials.map((m) => (
                    <div
                      key={`zero-${m.ipc}-${m.plant_id || ''}`}
                      className="flex items-center justify-between rounded border border-stone-200 bg-stone-50 px-3 py-2 text-[12px]"
                    >
                      <span>
                        <strong>{m.material_name || m.ipc}</strong> ({m.ipc}) · {m.total_qty} {m.uom || 'kg'} — Verified zero TP exposure
                      </span>
                      <button className="text-[#711c3a] font-semibold hover:underline" onClick={() => openCostLayersForMaterial(m.ipc)}>
                        Cost layers
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        {matDrawer && (
          <MaterialInvestigationDrawer
            ipc={matDrawer.ipc}
            plantId={matDrawer.plantId}
            period={c.period}
            country={country}
            currency={currency}
            context={c}
            onClose={() => setMatDrawer(null)}
          />
        )}
      </div>
    );
  }

  // ============================================================================
  // TAB 2: GOODS IN TRANSIT
  // ============================================================================
  if (activeTab === 1) {
    const selShip = gitShipments.find((s) => s.shipment_id === selectedShipId) || gitShipments[0] || null;

    return (
      <div className="space-y-4">
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                {country === 'ALL' ? 'All Authorized Entities' : country} · {c.period}
              </p>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                Goods in Transit
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                {mfr13.available
                  ? `MFR13 snapshot verified (${mfr13.snapshot_count} records). SOH and GIT quantities are isolated against duplication.`
                  : 'MFR13 data is currently unavailable — GIT exposure is marked preliminary rather than assumed zero.'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button className={primary} disabled={busy} onClick={handleRefreshMfr13}>
                <RefreshCw className="h-4 w-4 inline mr-1.5" />
                {busy ? 'Refreshing MFR13…' : 'Check & Refresh MFR13'}
              </button>
              <Status ok={!!mfr13.available}>
                {mfr13.available ? 'MFR13 available' : 'Preliminary · No MFR13'}
              </Status>
            </div>
          </div>

          {banner && (
            <div className="mt-3 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-[13px] text-emerald-900">
              {banner}
            </div>
          )}

          <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-4 pt-3 border-t border-stone-100">
            <div>
              <span className="text-[12px] text-slate-500 block">Exposure in eligible shipments</span>
              <span className="text-[26px] font-bold tabular-nums text-slate-900">
                {money(summary.git_tp_reserve || 0)}
              </span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Affected shipments</span>
              <span className="text-[26px] font-bold tabular-nums text-slate-900">
                {gitShipments.length}
              </span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Recognition rule</span>
              <span className="text-[14px] font-semibold text-slate-800 mt-1 block">
                Incoterm ownership &amp; non-duplication
              </span>
            </div>
          </div>
        </section>

        {gitShipments.length === 0 ? (
          <section className={panel}>
            <p className="text-[14px] text-slate-600">
              No intercompany shipments in transit recorded for this reporting scope.
            </p>
          </section>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[360px_1fr] gap-4 items-start">
            <section className={panel}>
              <h3 className="text-[18px] font-semibold text-slate-900 mb-2">Shipments requiring review</h3>
              <div className="divide-y divide-stone-100 max-h-[500px] overflow-y-auto">
                {gitShipments.map((s) => {
                  const isSel = selShip?.shipment_id === s.shipment_id;
                  return (
                    <button
                      key={s.shipment_id}
                      onClick={() => {
                        setSelectedShipId(s.shipment_id);
                        saveState({ selectedShipId: s.shipment_id });
                      }}
                      className={`w-full text-left py-2.5 px-2.5 rounded-lg transition-colors ${
                        isSel ? 'bg-[#faf2f5] border-l-4 border-[#711c3a]' : 'hover:bg-stone-50'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-[13px] font-semibold text-slate-900 line-clamp-1">
                          {s.material_name || s.ipc}
                        </span>
                        <span className="text-[13px] font-semibold tabular-nums text-slate-900 shrink-0">
                          {money(s.tp_premium_amount || 0)}
                        </span>
                      </div>
                      <div className="mt-1 flex items-center justify-between gap-2">
                        <span className="text-[12px] text-slate-500 truncate">
                          {s.shipment_id} · {s.from_plant} → {s.to_plant}
                        </span>
                        <StatusPill
                          status={
                            s.recognition_status === 'EXCLUDED_RECEIVED_BEFORE_CUTOFF'
                              ? 'EXCLUDED'
                              : s.recognition_status === 'REQUIRES_INVESTIGATION'
                              ? 'REVIEW_REQUIRED'
                              : 'ELIGIBLE'
                          }
                        />
                      </div>
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Right: Shipment Lifecycle Visualization */}
            <section className={panel}>
              {selShip && (
                <div className="space-y-4">
                  <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-100 pb-3">
                    <div>
                      <p className="text-[12px] text-slate-500">
                        Shipment {selShip.shipment_id} · {selShip.ipc}
                      </p>
                      <h3 className="text-[22px] font-bold text-slate-900 mt-0.5">
                        {selShip.material_name || selShip.ipc}
                      </h3>
                    </div>
                    <StatusPill
                      status={
                        selShip.recognition_status === 'EXCLUDED_RECEIVED_BEFORE_CUTOFF'
                          ? 'EXCLUDED'
                          : selShip.recognition_status === 'REQUIRES_INVESTIGATION'
                          ? 'REVIEW_REQUIRED'
                          : 'ELIGIBLE'
                      }
                    />
                  </div>

                  {/* Visual Lifecycle Card */}
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 items-center rounded-xl border border-stone-200 bg-stone-50 p-4">
                    <div>
                      <span className="text-[11px] uppercase tracking-wider text-slate-500 block">Dispatched</span>
                      <span className="text-[16px] font-bold text-slate-900">{selShip.from_plant || 'Origin'}</span>
                      <span className="text-[13px] text-slate-600 block">
                        {Number(selShip.shipped_qty ?? 0).toFixed(1)} {selShip.uom || 'kg'}
                      </span>
                    </div>
                    <div className="flex flex-col items-center text-center">
                      <Truck className="h-5 w-5 text-[#711c3a] mb-1" />
                      <span className="text-[12px] font-semibold text-[#711c3a]">In transit</span>
                      <span className="text-[12px] text-slate-500">
                        Remaining {Number(selShip.unreceived_git_qty ?? 0).toFixed(1)} {selShip.uom || 'kg'}
                      </span>
                    </div>
                    <div className="sm:text-right">
                      <span className="text-[11px] uppercase tracking-wider text-slate-500 block">Awaiting receipt</span>
                      <span className="text-[16px] font-bold text-slate-900">{selShip.to_plant || 'Destination'}</span>
                      <span className="text-[13px] text-slate-600 block">
                        TP Exposure {money(selShip.tp_premium_amount || 0)}
                      </span>
                    </div>
                  </div>

                  <p className="text-[13px] text-slate-600">
                    Eligibility and accounting recognition depend on shipment ownership ({selShip.incoterm || 'Incoterm verified'}) and MFR13 receipt reconciliation.
                  </p>

                  <div className="flex flex-wrap gap-2">
                    <button className={primary} onClick={() => setGitDrawer(selShip.shipment_id)}>
                      Inspect full shipment &amp; MFR13 evidence
                    </button>
                    <button className={secondary} onClick={() => setShowGitEvidence((v) => !v)}>
                      {showGitEvidence ? 'Hide details' : 'View PO & batch details'}
                    </button>
                  </div>

                  {showGitEvidence && (
                    <Fields
                      values={{
                        'PO / Billing': `${selShip.po_id || '—'} / ${selShip.billing_id || '—'}`,
                        'Ownership entity': selShip.ownership_entity || '—',
                        'Original unit price':
                          selShip.reconstructed_prev_unit_price != null
                            ? money(selShip.reconstructed_prev_unit_price)
                            : '—',
                        'Markup transition':
                          selShip.previous_markup != null && selShip.current_markup != null
                            ? `${(Number(selShip.previous_markup) * 100).toFixed(1)}% → ${(Number(selShip.current_markup) * 100).toFixed(1)}%`
                            : '—',
                        'Recognition status': selShip.recognition_status || 'CONFIRMED_OWNED_GIT',
                      }}
                    />
                  )}
                </div>
              )}
            </section>
          </div>
        )}

        {gitDrawer && (
          <GitShipmentDrawer
            shipmentId={gitDrawer}
            period={c.period}
            currency={currency}
            onClose={() => setGitDrawer(null)}
          />
        )}
      </div>
    );
  }

  // ============================================================================
  // TAB 3: COST LAYERS & CONSUMPTION
  // ============================================================================
  if (activeTab === 2) {
    const lots: Row[] = lotCatalog?.lots || [];
    const totalRecv = lots.reduce((a, l) => a + Number(l.received_qty || l.original_qty || 0), 0);
    const totalRem = lots.reduce((a, l) => a + Number(l.remaining_qty || 0), 0);
    const totalCons = Math.max(0, totalRecv - totalRem);

    // Compute analytical comparison across valuation methods
    const totalConsCostFifo = lots.reduce(
      (a, l) => a + Math.max(0, Number(l.received_qty || l.original_qty || 0) - Number(l.remaining_qty || 0)) * Number(l.unit_price || l.unit_cost || 0),
      0
    );
    const avgUnitCost = totalRecv > 0 ? lots.reduce((a, l) => a + Number(l.received_qty || l.original_qty || 0) * Number(l.unit_price || l.unit_cost || 0), 0) / totalRecv : 0;
    const displayConsCost = evalMethod === 'FIFO' ? totalConsCostFifo : totalCons * avgUnitCost;

    const consumedTp = lots.reduce((a, l) => {
      const used = Math.max(0, Number(l.received_qty || l.original_qty || 0) - Number(l.remaining_qty || 0));
      return a + used * Number(l.tp_uplift_per_kg || 0);
    }, 0);
    const selMat = sohMaterials.find((m) => m.ipc === selectedIpc);
    const lotRemainingTp = lots.reduce((a, l) => a + Number(l.remaining_qty || 0) * Number(l.tp_uplift_per_kg || 0), 0);
    const remainingTp =
      evalMethod === 'PERIODIC_WEIGHTED_AVG' && selMat?.wavg_analytical_reserve != null
        ? Number(selMat.wavg_analytical_reserve)
        : evalMethod === 'MOVING_WEIGHTED_AVG' && selMat?.mwa_analytical_reserve != null
        ? Number(selMat.mwa_analytical_reserve)
        : lotRemainingTp || Number(selMat?.fifo_tp_reserve || 0);
    const destinations: Row[] = destData?.destinations || destData?.rows || [];

    return (
      <div className="space-y-4">
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                Cost Layers &amp; Consumption · {selectedIpc || 'Select material'}
              </p>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                {sohMaterials.find((m) => m.ipc === selectedIpc)?.material_name || selectedIpc || 'Inventory Cost Analysis'}
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                {lots.some((l) => l.batch_id)
                  ? 'Actual physical batch movement evidence available.'
                  : 'Analytical cost-layer allocation estimate (official adjustments follow approved policy).'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2 text-[13px]">
              <select
                aria-label="Select material"
                value={selectedIpc}
                onChange={(e) => {
                  setSelectedIpc(e.target.value);
                  saveState({ selectedIpc: e.target.value });
                }}
                className="rounded-lg border border-stone-300 bg-white px-3 py-1.5"
              >
                {sohMaterials.map((m) => (
                  <option key={m.ipc} value={m.ipc}>
                    {m.ipc} · {m.material_name}
                  </option>
                ))}
              </select>
              <select
                aria-label="Evaluate valuation method"
                value={evalMethod}
                onChange={(e) => setEvalMethod(e.target.value as any)}
                className="rounded-lg border border-stone-300 bg-white px-3 py-1.5"
              >
                <option value="FIFO">FIFO (Approved Policy)</option>
                <option value="PERIODIC_WEIGHTED_AVG">Periodic Weighted Avg (Analytical)</option>
                <option value="MOVING_WEIGHTED_AVG">Moving Weighted Avg (Analytical)</option>
              </select>
            </div>
          </div>

          {evalMethod !== 'FIFO' && (
            <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-900">
              Analytical simulation only ({evalMethod.replace(/_/g, ' ')}). Official adjustments remain under approved{' '}
              <strong>{policy.approved_method || 'FIFO'}</strong> unless authorized.
            </div>
          )}

          {/* Received / Consumed / Remaining + Financial Totals */}
          <div className="mt-4 grid grid-cols-2 sm:grid-cols-6 gap-3 pt-3 border-t border-stone-100">
            <div>
              <span className="text-[12px] text-slate-500 block">Received</span>
              <span className="text-[22px] font-bold tabular-nums text-slate-900">{totalRecv.toFixed(1)} kg</span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Consumed</span>
              <span className="text-[22px] font-bold tabular-nums text-slate-900">{totalCons.toFixed(1)} kg</span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Remaining</span>
              <span className="text-[22px] font-bold tabular-nums text-slate-900">{totalRem.toFixed(1)} kg</span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Consumed cost</span>
              <span className="text-[22px] font-bold tabular-nums text-slate-900">{money(displayConsCost)}</span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Consumed TP impact</span>
              <span className="text-[22px] font-bold tabular-nums text-[#711c3a]">{money(consumedTp)}</span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Remaining TP exposure</span>
              <span className="text-[22px] font-bold tabular-nums text-slate-900">{money(remainingTp)}</span>
            </div>
          </div>
          <p className="mt-2 text-[12px] text-slate-500">
            TP conservation check: Consumed ({money(consumedTp)}) + Remaining ({money(remainingTp)}) ={' '}
            <strong>{money(consumedTp + remainingTp)}</strong> total incremental TP.
          </p>
        </section>

        {/* Inventory Layers + Where did the inventory go? */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-start">
          <section className={panel}>
            <h3 className="text-[18px] font-semibold text-slate-900 mb-3">Inventory lots &amp; contributions</h3>
            {lots.length === 0 ? (
              <p className="text-[13px] text-slate-600">No supplier lot layers recorded for {selectedIpc}.</p>
            ) : (
              <div className="space-y-2.5">
                {lots.slice(0, 8).map((l, idx) => {
                  const recv = Number(l.received_qty || l.original_qty || 0);
                  const rem = Number(l.remaining_qty || 0);
                  const used = Math.max(0, recv - rem);
                  const share = totalCons > 0 ? Math.round((used / totalCons) * 100) : 0;
                  return (
                    <div key={l.lot_id || l.batch_id || idx} className="rounded-lg border border-stone-200 p-3 text-[13px]">
                      <div className="flex justify-between font-semibold text-slate-900">
                        <span>
                          {l.batch_id || l.lot_id || `Lot ${idx + 1}`} — {money(l.unit_price || l.unit_cost || 0)}/kg
                        </span>
                        <span className="text-[#711c3a] tabular-nums">{share}% of consumed</span>
                      </div>
                      <p className="text-[12px] text-slate-600 mt-1">
                        {recv.toFixed(1)} kg received · {used.toFixed(1)} kg used · {rem.toFixed(1)} kg remaining · Supplier{' '}
                        {l.supplier || l.seller_entity || '—'}
                      </p>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          <section className={panel}>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-[18px] font-semibold text-slate-900">Where did the inventory go?</h3>
              <div className="flex gap-1 text-[12px] shrink-0">
                {(['ACTUAL', 'CONFIRMED', 'EXPECTED'] as const).map((m) => (
                  <button
                    key={m}
                    onClick={() => setDestMode(m)}
                    className={`whitespace-nowrap px-2.5 py-1 rounded ${destMode === m ? 'bg-[#711c3a] text-white' : 'bg-stone-100 text-slate-700'}`}
                  >
                    {m[0] + m.slice(1).toLowerCase()}
                  </button>
                ))}
              </div>
            </div>
            {destinations.length === 0 ? (
              <p className="text-[13px] text-slate-600">
                Use Product Flow Explorer or Order Profitability to inspect downstream consumption orders.
              </p>
            ) : (
              <div className="divide-y divide-stone-100">
                {destinations.slice(0, 6).map((d, idx) => (
                  <div key={idx} className="py-2.5 flex items-center justify-between gap-2 text-[13px]">
                    <div>
                      <p className="font-semibold text-slate-900">{d.destination_label || d.destination_type || d.order_id}</p>
                      <p className="text-[12px] text-slate-500">
                        {d.qty ?? d.allocated_qty ?? 0} kg · TP impact {money(d.tp_exposure || d.allocated_tp_exposure || 0)}
                      </p>
                    </div>
                    {d.order_id && (
                      <button className={secondary} onClick={() => setOrderDrawer(d.order_id)}>
                        Inspect order
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}
            <div className="flex flex-wrap gap-2 mt-3 pt-2 border-t border-stone-100">
              <button className={secondary} onClick={() => c.navigate('variance', 1)}>
                Manufacturing Variance
              </button>
              <button className={secondary} onClick={() => c.navigate('cogs', 0)}>
                Standard COGS
              </button>
            </div>
          </section>
        </div>

        {/* Progressive Disclosure: Exposure Outlook & What-If Simulator */}
        <section className={panel}>
          <button
            className="flex items-center gap-1.5 text-[14px] font-semibold text-[#711c3a]"
            onClick={() => setShowOutlookSim((v) => !v)}
          >
            {showOutlookSim ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
            Future realization outlook &amp; what-if depletion simulator
          </button>
          {showOutlookSim && (
            <div className="mt-4">
              <InventoryOutlookView
                period={c.period}
                country={country}
                currency={currency}
                initialMaterialIpc={selectedIpc}
                onInspectMaterial={(ipc, plantId) => setMatDrawer({ ipc, plantId })}
                onInspectOrder={(orderId) => setOrderDrawer(orderId)}
              />
            </div>
          )}
        </section>

        {matDrawer && (
          <MaterialInvestigationDrawer
            ipc={matDrawer.ipc}
            plantId={matDrawer.plantId}
            period={c.period}
            country={country}
            currency={currency}
            context={c}
            onClose={() => setMatDrawer(null)}
          />
        )}
        {orderDrawer && (
          <OrderInvestigationDrawer
            orderId={orderDrawer}
            period={c.period}
            currency={currency}
            onClose={() => setOrderDrawer(null)}
          />
        )}
      </div>
    );
  }

  // ============================================================================
  // TAB 4: NORMALIZATION HISTORY
  // ============================================================================
  const selRun = runHistory.find((r) => r.run_id === selectedRunId) || runHistory[0] || null;
  const cmpRun = runHistory.find((r) => r.run_id === compareRunId) || null;

  return (
    <div className="space-y-4">
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
              {country === 'ALL' ? 'All Authorized Entities' : country} · {c.period}
            </p>
            <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
              Normalization History
            </h2>
            <p className="mt-1 text-[14px] text-slate-600">
              Recent inventory &amp; GIT normalization versions, MFR13 refresh events, and audit approvals.
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {(latestRun?.status === 'CALCULATED' || latestRun?.status === 'PRELIMINARY') && (
              <button className={secondary} disabled={busy} onClick={() => handleReviewRun('SUBMIT')}>
                <FileCheck className="h-4 w-4 inline mr-1" /> Submit for approval
              </button>
            )}
            {latestRun?.status === 'SUBMITTED' && canApprove && (
              <button className={primary} disabled={busy} onClick={() => handleReviewRun('APPROVE')}>
                Approve run
              </button>
            )}
            <button className={secondary} onClick={handleExportCsv}>
              <Download className="h-4 w-4 inline mr-1" /> Download evidence CSV
            </button>
          </div>
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-[360px_1fr] gap-4 items-start">
        <section className={panel}>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-[18px] font-semibold text-slate-900">Recent calculations</h3>
            <span className="text-[12px] text-slate-500">{runHistory.length} versions</span>
          </div>
          {runHistory.length === 0 ? (
            <p className="text-[13px] text-slate-600">
              No saved inventory runs yet. Run Normalization from Stock on Hand to record an audit version.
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
                        v{runHistory.length - idx} · {r.period} ({r.approved_method})
                      </span>
                      <StatusPill status={r.status} />
                    </div>
                    <p className="text-[12px] text-slate-500 mt-1 truncate">
                      SOH {money(r.soh_tp_reserve || 0)} · GIT {money(r.git_tp_reserve || 0)}
                    </p>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        <section className={panel}>
          {!selRun ? (
            <p className="text-[14px] text-slate-600">Select a history item to inspect full calculation evidence.</p>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-100 pb-3">
                <div>
                  <p className="text-[12px] text-slate-500">
                    {selRun.run_id} · Policy {selRun.policy_version}
                  </p>
                  <h3 className="text-[20px] font-bold text-slate-900 mt-0.5">
                    {selRun.period} — {selRun.approved_method} ({selRun.country})
                  </h3>
                </div>
                <StatusPill status={selRun.status} />
              </div>

              <Fields
                values={{
                  'SOH TP reserve': money(selRun.soh_tp_reserve || 0),
                  'GIT TP reserve': money(selRun.git_tp_reserve || 0),
                  'COGS released TP': money(selRun.cogs_released_tp || 0),
                  'Valuation method': selRun.approved_method,
                  'Created by': selRun.created_by || 'Finance Analyst',
                  'Approved by': selRun.approved_by || 'Pending approval',
                  Immutability:
                    selRun.status === 'APPROVED'
                      ? 'Immutable approved record'
                      : selRun.stale_flag
                      ? 'Stale — MFR13 / source data refreshed'
                      : 'Draft / active calculation',
                }}
              />

              {runHistory.length > 1 && (
                <div className="rounded-lg border border-stone-200 p-3 bg-stone-50">
                  <label className="text-[12px] font-semibold text-slate-700 block mb-1">
                    Compare two versions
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
                          {r.period} ({r.status}) — SOH {money(r.soh_tp_reserve || 0)}
                        </option>
                      ))}
                  </select>
                  {cmpRun && (
                    <p className="mt-2 text-[13px] text-slate-700">
                      SOH TP delta:{' '}
                      <strong>
                        {money(Number(selRun.soh_tp_reserve || 0) - Number(cmpRun.soh_tp_reserve || 0))}
                      </strong>{' '}
                      · GIT TP delta:{' '}
                      <strong>
                        {money(Number(selRun.git_tp_reserve || 0) - Number(cmpRun.git_tp_reserve || 0))}
                      </strong>
                    </p>
                  )}
                </div>
              )}

              <div className="flex flex-wrap gap-2 pt-2">
                <button className={primary} onClick={() => c.navigate('inventory', 0)}>
                  Resume in Stock on Hand
                </button>
                <button className={secondary} onClick={() => c.navigate('exceptions', 0)}>
                  Open related exceptions
                </button>
                <button className={secondary} onClick={() => c.navigate('reconciliation', 0)}>
                  Financial Reconciliation
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
