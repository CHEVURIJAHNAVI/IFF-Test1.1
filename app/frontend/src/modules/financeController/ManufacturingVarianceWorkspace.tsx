import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  FileText,
  GitBranch,
  History,
  Layers,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { v1Api } from '../../services/v1Api';
import { Expand, Fields, money, panel, primary, secondary, Status, type Context, type Row } from './shared';

const STORAGE_KEY = 'iff_mv_workspace_state_v1';

const BASIS_LABELS: Record<string, string> = {
  actual_qty: 'Actual quantity (Authorized)',
  planned_qty: 'Planned quantity',
  symmetric: 'Symmetric midpoint',
};

const MODE_LABELS: Record<string, string> = {
  cost_first: 'Cost First (Official)',
  markup_first: 'Markup First (Simulation)',
  symmetric: 'Symmetric Midpoint (Simulation)',
};

function fmtSigned(val: string | number | undefined | null): string {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return '—';
  const sign = n > 0 ? '+' : n < 0 ? '−' : '';
  const abs = Math.abs(n);
  return `${sign}${money(abs).replace(/^-/, '')}`;
}

function loadSavedState(): { selectedOrderId?: string; selectedVersionId?: string } {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveState(patch: { selectedOrderId?: string; selectedVersionId?: string }) {
  try {
    const prev = loadSavedState();
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...prev, ...patch }));
  } catch {
    // ignore storage errors
  }
}

function StatusPill({ status }: { status: string }) {
  const s = (status || 'PENDING').toUpperCase();
  if (s === 'VALIDATED' || s === 'APPROVED' || s === 'READY') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
        <CheckCircle2 className="h-3 w-3" /> Validated
      </span>
    );
  }
  if (s === 'BLOCKED' || s === 'RETURNED' || s === 'REJECTED') {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800 border border-rose-200">
        <ShieldAlert className="h-3 w-3" /> {s === 'RETURNED' ? 'Returned' : 'Blocked'}
      </span>
    );
  }
  if (s === 'PROVISIONAL' || s === 'DRAFT') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
        <Clock className="h-3 w-3" /> {s === 'DRAFT' ? 'Draft' : 'Provisional'}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700 border border-stone-200">
      Review required
    </span>
  );
}

/** Signed waterfall / decomposition bar supporting both favorable (-) and unfavorable (+) variances */
function VarianceWaterfall({
  items,
  currency,
}: {
  items: { label: string; value: number; tone: 'tp' | 'ops' | 'unexplained' | 'total' }[];
  currency: string;
}) {
  const maxAbs = Math.max(1, ...items.map((i) => Math.abs(i.value)));
  return (
    <div className="space-y-2.5">
      {items.map((item) => {
        const pct = Math.min(100, Math.round((Math.abs(item.value) / maxAbs) * 100));
        const isFav = item.value < 0;
        const barColor =
          item.tone === 'tp'
            ? 'bg-[#711c3a]'
            : item.tone === 'unexplained'
            ? 'bg-amber-600'
            : item.tone === 'total'
            ? 'bg-slate-800'
            : isFav
            ? 'bg-emerald-600'
            : 'bg-slate-500';
        return (
          <div key={item.label} className="grid grid-cols-[minmax(160px,1.4fr)_2fr_auto] items-center gap-3 text-[13px]">
            <span className={item.tone === 'total' ? 'font-semibold text-slate-900' : 'text-slate-700'}>
              {item.label}
            </span>
            <div className="h-2.5 w-full rounded-full bg-stone-100 overflow-hidden">
              <div className={`h-full rounded-full transition-all ${barColor}`} style={{ width: `${pct}%` }} />
            </div>
            <span
              className={`tabular-nums text-right font-semibold ${
                item.tone === 'unexplained' && Math.abs(item.value) > 0
                  ? 'text-amber-700'
                  : isFav
                  ? 'text-emerald-700'
                  : 'text-slate-900'
              }`}
            >
              {fmtSigned(item.value)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

export function ManufacturingVarianceWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent === 1 || c.intent === 2 ? c.intent : 0; // 0: Overview, 1: Investigations, 2: Adjustment History

  const [data, setData] = useState<Row | null>(null);
  const [investigations, setInvestigations] = useState<Row[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const saved = useMemo(() => loadSavedState(), []);
  const [selectedOrderId, setSelectedOrderId] = useState<string>(
    (c.trace as any)?.order_id || (c.trace as any)?.order || saved.selectedOrderId || ''
  );
  const [selectedVersionId, setSelectedVersionId] = useState<string>(saved.selectedVersionId || '');
  const [compareVersionId, setCompareVersionId] = useState<string>('');
  const [queueSearch, setQueueSearch] = useState('');
  const [queueStatus, setQueueStatus] = useState<'ALL' | 'NEEDS_REVIEW' | 'VALIDATED'>('ALL');

  const [activeInvDetail, setActiveInvDetail] = useState<Row | null>(null);
  const [invBusy, setInvBusy] = useState(false);
  const [actionBanner, setActionBanner] = useState<string | null>(null);

  // Progressive disclosure toggles in Tab 2
  const [showCalcEvidence, setShowCalcEvidence] = useState(false);
  const [showBomEvidence, setShowBomEvidence] = useState(false);
  const [showGlEvidence, setShowGlEvidence] = useState(false);

  const currency = c.currency || 'USD';

  async function loadAll() {
    setLoading(true);
    setError(null);
    try {
      const q: Record<string, string> = {
        period: c.period,
        country: c.country || 'ALL',
        product_ipc: c.trace?.product || 'ALL',
        material_ipc: c.material || 'ALL',
        decomposition_mode: c.decompositionMode,
        variance_basis: c.varianceBasis,
        currency,
      };
      const [sumRes, invRes] = await Promise.all([
        v1Api.mvSummary(q),
        v1Api.mvListInvestigations(c.period),
      ]);
      setData(sumRes);
      const invList: Row[] = invRes?.investigations || sumRes?.investigations || [];
      setInvestigations(invList);

      // Preserve or auto-select most significant order
      const orders: Row[] = sumRes?.orders || [];
      if (!selectedOrderId && orders.length > 0) {
        const sorted = [...orders].sort(
          (a, b) => Math.abs(Number(b.total_variance || 0)) - Math.abs(Number(a.total_variance || 0))
        );
        const firstId = sorted[0]?.order_id || '';
        setSelectedOrderId(firstId);
        saveState({ selectedOrderId: firstId });
      }
      if (!selectedVersionId && invList.length > 0) {
        setSelectedVersionId(invList[0].investigation_id);
        saveState({ selectedVersionId: invList[0].investigation_id });
      }
    } catch (e: any) {
      setError(e?.message || 'Unable to load Manufacturing Variance workspace');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadAll();
  }, [c.period, c.country, c.material, c.trace?.product, c.decompositionMode, c.varianceBasis, currency]);

  useEffect(() => {
    const traceOrder = (c.trace as any)?.order_id || (c.trace as any)?.order;
    if (traceOrder) {
      setSelectedOrderId(traceOrder);
      saveState({ selectedOrderId: traceOrder });
    }
  }, [c.trace]);

  // Build prioritized investigation queue from orders + persisted investigations
  const queueItems = useMemo(() => {
    const orders: Row[] = data?.orders || [];
    const invByOrder = new Map<string, Row>();
    for (const inv of investigations) {
      if (inv.target_id && !invByOrder.has(inv.target_id)) {
        invByOrder.set(inv.target_id, inv);
      }
    }
    return orders
      .map((o): Row => {
        const inv = invByOrder.get(o.order_id);
        const unexp = Math.abs(Number(o.unexplained_variance || 0));
        const total = Math.abs(Number(o.total_variance || 0));
        const status = inv?.status || (unexp > 0.01 ? 'NEEDS_REVIEW' : 'PROVISIONAL');
        const reason =
          inv?.status === 'RETURNED'
            ? 'Controller feedback'
            : unexp > 0.01
            ? 'Unexplained variance'
            : Math.abs(Number(o.tp_related_variance || 0)) > 0
            ? 'TP markup attribution'
            : 'Operational variance';
        const priorityScore =
          (status === 'RETURNED' ? 100000 : 0) + (unexp > 0.01 ? 50000 : 0) + total;
        return {
          ...o,
          investigation_id: inv?.investigation_id,
          status,
          reason,
          priorityScore,
          inv,
        };
      })
      .sort((a, b) => b.priorityScore - a.priorityScore);
  }, [data?.orders, investigations]);

  const filteredQueue = useMemo(() => {
    return queueItems.filter((item) => {
      if (queueStatus === 'NEEDS_REVIEW' && item.status === 'VALIDATED') return false;
      if (queueStatus === 'VALIDATED' && item.status !== 'VALIDATED') return false;
      if (queueSearch.trim()) {
        const q = queueSearch.toLowerCase();
        const hay = `${item.order_id} ${item.product_name || ''} ${item.product_ipc || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [queueItems, queueStatus, queueSearch]);

  const selectedOrder = useMemo(
    () => queueItems.find((o) => o.order_id === selectedOrderId) || queueItems[0] || null,
    [queueItems, selectedOrderId]
  );

  const selectedOrderLines = useMemo(() => {
    if (!selectedOrder) return [];
    return (data?.lines || []).filter((l: Row) => l.order_id === selectedOrder.order_id);
  }, [data?.lines, selectedOrder]);

  async function handleValidateOrder(order: Row) {
    setInvBusy(true);
    setActionBanner(null);
    try {
      let invId = order.investigation_id;
      if (!invId) {
        const created = await v1Api.mvRunInvestigation({
          period: c.period,
          country: c.country !== 'ALL' ? c.country : undefined,
          order_id: order.order_id,
          product_ipc: order.product_ipc,
          decomposition_mode: c.decompositionMode,
          variance_basis: c.varianceBasis,
          currency,
        });
        invId = created?.investigation_id;
        setActiveInvDetail(created);
      }
      if (invId) {
        await v1Api.mvReviewInvestigation(invId, 'VALIDATED', 'Validated by Finance Analyst in Manufacturing Variance');
        setActionBanner(`Order ${order.order_id} validated and marked ready.`);
      }
      await loadAll();
    } catch (e: any) {
      setActionBanner(e?.message || 'Could not validate order');
    } finally {
      setInvBusy(false);
    }
  }

  async function handleLoadOrderEvidence(order: Row) {
    if (activeInvDetail?.target_id === order.order_id) return;
    setInvBusy(true);
    try {
      if (order.investigation_id) {
        const detail = await v1Api.mvGetInvestigation(order.investigation_id);
        setActiveInvDetail(detail);
      } else {
        const created = await v1Api.mvRunInvestigation({
          period: c.period,
          country: c.country !== 'ALL' ? c.country : undefined,
          order_id: order.order_id,
          product_ipc: order.product_ipc,
          decomposition_mode: c.decompositionMode,
          variance_basis: c.varianceBasis,
          currency,
        });
        setActiveInvDetail(created);
      }
    } catch {
      // fallback to inline order/line data
    } finally {
      setInvBusy(false);
    }
  }

  if (loading && !data) {
    return (
      <section className={panel}>
        <p className="text-[14px] text-slate-600">Loading Manufacturing Variance workspace…</p>
      </section>
    );
  }

  if (error) {
    return (
      <section className={panel}>
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-rose-800">
            <AlertTriangle className="h-5 w-5" />
            <span className="text-[14px] font-medium">{error}</span>
          </div>
          <button className={secondary} onClick={loadAll}>
            <RefreshCw className="h-4 w-4 inline mr-1" /> Retry
          </button>
        </div>
      </section>
    );
  }

  const summary = data?.summary || {};
  const breakdown = data?.breakdown || {};
  const recon = data?.reconciliation || {};
  const totalVar = Number(summary.total_variance || 0);
  const tpVar = Number(summary.tp_related_variance || 0);
  const nonTpPrice = Number(breakdown.non_tp_price_variance || 0);
  const usageVar = Number(breakdown.usage_variance || 0);
  const workCentreVar = Number(breakdown.work_centre_variance || 0);
  const otherOpsVar = Number(breakdown.other_variance || 0);
  const unexplainedVar = Number(summary.unexplained_variance || 0);
  const otherDriversTotal = nonTpPrice + usageVar + workCentreVar + otherOpsVar;

  const glReconciled = recon.gl_reconciled !== false;
  const needsAttentionCount = queueItems.filter((i) => i.status !== 'VALIDATED').length;
  const hasOrders = (summary.distinct_order_count || 0) > 0;

  // ============================================================================
  // TAB 1: VARIANCE OVERVIEW
  // ============================================================================
  if (activeTab === 0) {
    return (
      <div className="space-y-4">
        {/* Priority 1: Header & Significant Findings Requiring Attention */}
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                {c.country === 'ALL' ? 'All Authorized Entities' : c.country} · {c.period}
              </p>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                Manufacturing Variance
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                {!hasOrders
                  ? 'No affected manufacturing activity recorded for this scope.'
                  : needsAttentionCount > 0
                  ? `${needsAttentionCount} manufacturing investigation${needsAttentionCount === 1 ? '' : 's'} require attention before validating the adjustment.`
                  : 'All manufacturing variance investigations are validated for this period.'}
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {!glReconciled ? (
                <button className={primary} onClick={() => c.navigate('reconciliation', 1)}>
                  Open Financial Reconciliation <ArrowRight className="h-4 w-4 inline ml-1" />
                </button>
              ) : (
                <button className={primary} onClick={() => c.navigate('variance', 1)}>
                  {needsAttentionCount > 0 ? 'Open Investigations' : 'Review Investigations'}{' '}
                  <ArrowRight className="h-4 w-4 inline ml-1" />
                </button>
              )}
              <button className={secondary} onClick={() => c.navigate('variance', 2)}>
                <History className="h-4 w-4 inline mr-1" /> Adjustment History
              </button>
            </div>
          </div>

          {/* Contextual AI Brief (Priority 1) */}
          {hasOrders && (
            <div className="mt-4 rounded-xl border border-[#e7d6dc] bg-[#faf5f7] p-4">
              <div className="flex items-start gap-2.5">
                <Sparkles className="h-4 w-4 text-[#711c3a] mt-0.5 shrink-0" />
                <div className="text-[13px] text-slate-700 space-y-1">
                  <p className="font-semibold text-slate-900">
                    AI Variance Brief · {MODE_LABELS[c.decompositionMode] || c.decompositionMode}
                  </p>
                  <p>
                    Total manufacturing variance is{' '}
                    <span className="font-semibold text-slate-900">{fmtSigned(totalVar)}</span> across{' '}
                    {summary.distinct_order_count} production orders. Transfer pricing accounts for{' '}
                    <span className="font-semibold text-[#711c3a]">
                      {fmtSigned(tpVar)} ({summary.tp_share_pct ?? 0}%)
                    </span>
                    , operational &amp; non-TP drivers account for{' '}
                    <span className="font-semibold text-slate-900">{fmtSigned(otherDriversTotal)}</span>, and{' '}
                    <span className="font-semibold text-amber-800">{fmtSigned(unexplainedVar)}</span> remains
                    unexplained.
                  </p>
                </div>
              </div>
            </div>
          )}
        </section>

        {/* Priority 2: Manufacturing Variance Attribution (Signed Waterfall) */}
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h3 className="text-[18px] font-semibold text-slate-900">Why have manufacturing costs changed?</h3>
              <p className="text-[13px] text-slate-600">
                Signed variance decomposition ({BASIS_LABELS[c.varianceBasis] || c.varianceBasis}). Negative values are
                favorable; positive values are unfavorable.
              </p>
            </div>
            <div className="text-right">
              <span className="text-[12px] text-slate-500 block">Total manufacturing variance</span>
              <span className="text-[24px] font-bold tabular-nums text-slate-900">
                {fmtSigned(totalVar)}
              </span>
            </div>
          </div>

          <VarianceWaterfall
            currency={currency}
            items={[
              { label: 'TP-related price variance', value: tpVar, tone: 'tp' },
              { label: 'Non-TP material price variance', value: nonTpPrice, tone: 'ops' },
              { label: 'Material usage & yield variance', value: usageVar, tone: 'ops' },
              { label: 'Work-centre & operational variance', value: workCentreVar + otherOpsVar, tone: 'ops' },
              { label: 'Unexplained variance', value: unexplainedVar, tone: 'unexplained' },
              { label: 'Total manufacturing variance', value: totalVar, tone: 'total' },
            ]}
          />
        </section>

        {/* Priority 3 & 4: Priority Investigations + GL Validation Status */}
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <section className={panel}>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-[18px] font-semibold text-slate-900">Priority investigations</h3>
              <button
                className="text-[13px] font-semibold text-[#711c3a] hover:underline"
                onClick={() => c.navigate('variance', 1)}
              >
                View all ({queueItems.length})
              </button>
            </div>
            {queueItems.length === 0 ? (
              <p className="text-[13px] text-slate-600">No production orders require investigation.</p>
            ) : (
              <div className="divide-y divide-stone-100">
                {queueItems.slice(0, 4).map((item) => (
                  <div key={item.order_id} className="py-2.5 flex items-center justify-between gap-3">
                    <div className="min-w-0">
                      <p className="text-[14px] font-semibold text-slate-900 truncate">
                        {item.product_name || item.product_ipc || item.order_id}
                      </p>
                      <p className="text-[12px] text-slate-500">
                        {item.order_id} · {item.reason}
                      </p>
                    </div>
                    <div className="flex items-center gap-3 shrink-0">
                      <span className="text-[14px] font-semibold tabular-nums text-slate-900">
                        {fmtSigned(item.total_variance)}
                      </span>
                      <button
                        className={secondary}
                        onClick={() => {
                          setSelectedOrderId(item.order_id);
                          saveState({ selectedOrderId: item.order_id });
                          c.navigate('variance', 1);
                        }}
                      >
                        Investigate
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>

          <section className={panel}>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-[18px] font-semibold text-slate-900">Calculation &amp; GL validation</h3>
              <Status ok={glReconciled}>
                {glReconciled ? 'GL within tolerance' : 'GL outside tolerance'}
              </Status>
            </div>
            <Fields
              values={{
                'Affected orders': String(summary.distinct_order_count ?? 0),
                'Affected products / materials': `${summary.affected_product_count ?? 0} / ${summary.affected_material_count ?? 0}`,
                'GL reconciliation diff': fmtSigned(recon.gl_reconciliation_diff ?? 0),
                'Attribution convention': MODE_LABELS[c.decompositionMode] || c.decompositionMode,
              }}
            />
            <div className="mt-3 flex flex-wrap gap-2">
              <button className={secondary} onClick={() => c.navigate('reconciliation', 1)}>
                Check GL Reconciliation
              </button>
              <button className={secondary} onClick={() => c.navigate('impact', 0)}>
                Trace Product Flow
              </button>
            </div>
          </section>
        </div>

        {/* Priority 5: Detailed source evidence (Progressive Disclosure) */}
        <Expand title="Detailed source coverage & residual D01 references">
          <p className="text-[13px] text-slate-600 mb-2">
            Component lines evaluated: {summary.component_line_count ?? 0}. Residual D01 rows:{' '}
            {(data?.residual_d01_rows || []).length}.
          </p>
        </Expand>
      </div>
    );
  }

  // ============================================================================
  // TAB 2: INVESTIGATIONS (Master-Detail)
  // ============================================================================
  if (activeTab === 1) {
    const o = selectedOrder;
    const linePlanned = selectedOrderLines.reduce(
      (acc: number, l: Row) => acc + Number(l.planned_qty || 0) * Number(l.std_unit_cost || 0),
      0
    );
    const lineActual = selectedOrderLines.reduce(
      (acc: number, l: Row) => acc + Number(l.actual_qty || 0) * Number(l.actual_unit_cost || 0),
      0
    );
    const lineTp = selectedOrderLines.reduce((acc: number, l: Row) => acc + Number(l.tp_related_component || 0), 0);
    const lineNonTp = selectedOrderLines.reduce((acc: number, l: Row) => acc + Number(l.non_tp_price_variance || 0), 0);
    const lineUsage = selectedOrderLines.reduce((acc: number, l: Row) => acc + Number(l.usage_variance || 0), 0);

    const plannedCost = Number(o?.planned_cost || 0) || linePlanned;
    const actualCost = Number(o?.actual_cost || 0) || lineActual;
    const orderTotal = Number(o?.total_variance || 0);
    const orderTp = Number(o?.tp_related_variance || 0) || lineTp;
    const orderNonTpPrice = Number(o?.non_tp_price_variance || 0) || lineNonTp;
    const orderUsage = Number(o?.usage_variance || 0) || lineUsage;
    const orderWc = Number(o?.work_centre_variance || 0);
    const orderUnexp = Number(o?.unexplained_variance || 0);

    return (
      <div className="grid grid-cols-1 lg:grid-cols-[340px_1fr] gap-4 items-start">
        {/* Left Panel: Investigation Queue */}
        <section className={panel}>
          <div className="flex items-center justify-between mb-2">
            <h2 className="text-[18px] font-semibold text-slate-900">Investigation queue</h2>
            <span className="text-[12px] text-slate-500">{filteredQueue.length} orders</span>
          </div>
          <input
            type="search"
            value={queueSearch}
            onChange={(e) => setQueueSearch(e.target.value)}
            placeholder="Filter order, product…"
            className="w-full rounded-lg border border-stone-300 px-3 py-1.5 text-[13px] mb-2"
          />
          <div className="flex gap-1.5 mb-3">
            {(['ALL', 'NEEDS_REVIEW', 'VALIDATED'] as const).map((st) => (
              <button
                key={st}
                onClick={() => setQueueStatus(st)}
                className={`px-2.5 py-1 rounded-md text-[12px] font-medium ${
                  queueStatus === st
                    ? 'bg-[#711c3a] text-white'
                    : 'bg-stone-100 text-slate-700 hover:bg-stone-200'
                }`}
              >
                {st === 'ALL' ? 'All' : st === 'NEEDS_REVIEW' ? 'Needs review' : 'Validated'}
              </button>
            ))}
          </div>

          <div className="divide-y divide-stone-100 max-h-[620px] overflow-y-auto">
            {filteredQueue.length === 0 ? (
              <p className="py-4 text-[13px] text-slate-500">No matching investigations.</p>
            ) : (
              filteredQueue.map((item) => {
                const isSelected = o?.order_id === item.order_id;
                return (
                  <button
                    key={item.order_id}
                    onClick={() => {
                      setSelectedOrderId(item.order_id);
                      saveState({ selectedOrderId: item.order_id });
                      setActionBanner(null);
                    }}
                    className={`w-full text-left py-2.5 px-2.5 rounded-lg transition-colors ${
                      isSelected ? 'bg-[#faf2f5] border-l-4 border-[#711c3a]' : 'hover:bg-stone-50'
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-[13px] font-semibold text-slate-900 line-clamp-1">
                        {item.product_name || item.product_ipc || item.order_id}
                      </span>
                      <span className="text-[13px] font-semibold tabular-nums text-slate-900 shrink-0">
                        {fmtSigned(item.total_variance)}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between gap-2">
                      <span className="text-[12px] text-slate-500 truncate">
                        {item.order_id} · {item.reason}
                      </span>
                      <StatusPill status={item.status} />
                    </div>
                  </button>
                );
              })
            )}
          </div>
        </section>

        {/* Right Panel: Selected Production Order */}
        <section className={panel}>
          {!o ? (
            <p className="text-[14px] text-slate-600">Select a production order from the queue to inspect.</p>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-100 pb-3">
                <div>
                  <p className="text-[12px] text-slate-500">
                    Selected production order · {o.order_id} · {o.country || c.country}
                  </p>
                  <h2 className="text-[22px] font-bold text-slate-900 mt-0.5">
                    {o.product_name || o.product_ipc}
                  </h2>
                </div>
                <StatusPill status={o.status} />
              </div>

              {actionBanner && (
                <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-[13px] text-emerald-900">
                  {actionBanner}
                </div>
              )}

              {/* Cost Comparison & Attribution */}
              <div>
                <h3 className="text-[16px] font-semibold text-slate-900 mb-2">
                  What caused the manufacturing cost change?
                </h3>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 mb-4">
                  <div className="rounded-xl border border-stone-200 p-3">
                    <span className="text-[12px] text-slate-500 block">Planned material cost</span>
                    <span className="text-[22px] font-bold tabular-nums text-slate-900">
                      {money(plannedCost)}
                    </span>
                  </div>
                  <div className="rounded-xl border border-stone-200 p-3">
                    <span className="text-[12px] text-slate-500 block">Actual material cost</span>
                    <span className="text-[22px] font-bold tabular-nums text-slate-900">
                      {money(actualCost)}
                    </span>
                  </div>
                  <div className="rounded-xl border border-[#e7d6dc] bg-[#faf5f7] p-3">
                    <span className="text-[12px] text-[#711c3a] font-medium block">Total variance</span>
                    <span className="text-[22px] font-bold tabular-nums text-[#711c3a]">
                      {fmtSigned(orderTotal)}
                    </span>
                  </div>
                </div>

                <VarianceWaterfall
                  currency={currency}
                  items={[
                    { label: 'TP-related price variance', value: orderTp, tone: 'tp' },
                    { label: 'Non-TP material price variance', value: orderNonTpPrice, tone: 'ops' },
                    { label: 'Operational material usage variance', value: orderUsage, tone: 'ops' },
                    { label: 'Work-centre & operational variance', value: orderWc, tone: 'ops' },
                    { label: 'Unexplained variance', value: orderUnexp, tone: 'unexplained' },
                  ]}
                />
              </div>

              {/* Action-oriented workflow */}
              <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-stone-100">
                <button
                  className={primary}
                  disabled={invBusy || o.status === 'VALIDATED'}
                  onClick={() => handleValidateOrder(o)}
                >
                  {o.status === 'VALIDATED'
                    ? 'Validated'
                    : invBusy
                    ? 'Validating…'
                    : 'Validate & mark ready'}
                </button>
                <button
                  className={secondary}
                  onClick={() => c.navigate('impact', 0)}
                >
                  <GitBranch className="h-4 w-4 inline mr-1" /> Product Flow Explorer
                </button>
                <button className={secondary} onClick={() => c.navigate('policies', 2)}>
                  TP Master Data
                </button>
                {Math.abs(orderUnexp) > 0.01 && (
                  <button className={secondary} onClick={() => c.navigate('exceptions', 0)}>
                    Escalate Exception
                  </button>
                )}
              </div>

              {/* Progressive Disclosure Evidence */}
              <div className="space-y-2 pt-2">
                <button
                  className="flex items-center gap-1.5 text-[13px] font-semibold text-[#711c3a]"
                  onClick={() => {
                    setShowCalcEvidence((v) => !v);
                    handleLoadOrderEvidence(o);
                  }}
                >
                  {showCalcEvidence ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  View calculation evidence ({selectedOrderLines.length} component lines)
                </button>
                {showCalcEvidence && (
                  <div className="rounded-lg border border-stone-200 p-3 text-[13px] space-y-2 bg-stone-50">
                    <p className="text-slate-700">
                      Convention: <strong>{MODE_LABELS[c.decompositionMode] || c.decompositionMode}</strong> · Basis:{' '}
                      <strong>{BASIS_LABELS[c.varianceBasis] || c.varianceBasis}</strong>
                    </p>
                    {selectedOrderLines.map((ln: Row, idx: number) => (
                      <div key={idx} className="rounded border border-stone-200 bg-white p-2.5">
                        <div className="flex justify-between font-semibold text-slate-900">
                          <span>{ln.material_name || ln.component_ipc}</span>
                          <span className="tabular-nums">{fmtSigned(ln.total_variance)}</span>
                        </div>
                        <p className="text-[12px] text-slate-600 mt-1">
                          Qty: {ln.planned_qty} → {ln.actual_qty} · Unit Cost: {money(ln.std_unit_cost)} →{' '}
                          {money(ln.actual_unit_cost)} · TP: {fmtSigned(ln.tp_related_component)}
                        </p>
                      </div>
                    ))}
                  </div>
                )}

                <button
                  className="flex items-center gap-1.5 text-[13px] font-semibold text-[#711c3a]"
                  onClick={() => {
                    setShowBomEvidence((v) => !v);
                    handleLoadOrderEvidence(o);
                  }}
                >
                  {showBomEvidence ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  View BOM, batch lineage &amp; pricing policy
                </button>
                {showBomEvidence && (
                  <div className="rounded-lg border border-stone-200 p-3 text-[13px] bg-stone-50">
                    <Fields
                      values={{
                        'Product IPC': o.product_ipc || '—',
                        Plant: o.plant_id || '—',
                        'Entity': o.entity_id || '—',
                        'Traceability': activeInvDetail?.trace_graph ? 'Lineage graph resolved' : 'Standard BOM/batch link',
                      }}
                    />
                  </div>
                )}

                <button
                  className="flex items-center gap-1.5 text-[13px] font-semibold text-[#711c3a]"
                  onClick={() => setShowGlEvidence((v) => !v)}
                >
                  {showGlEvidence ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                  View GL &amp; SAP source references
                </button>
                {showGlEvidence && (
                  <div className="rounded-lg border border-stone-200 p-3 text-[13px] bg-stone-50">
                    <p className="text-slate-700">
                      GL Account 4010000 · Reconciliation status:{' '}
                      <strong>{glReconciled ? 'Within tolerance' : 'Outside tolerance'}</strong> (Diff:{' '}
                      {fmtSigned(recon.gl_reconciliation_diff ?? 0)})
                    </p>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      </div>
    );
  }

  // ============================================================================
  // TAB 3: ADJUSTMENT HISTORY
  // ============================================================================
  const selectedVersion =
    investigations.find((i) => i.investigation_id === selectedVersionId) || investigations[0] || null;
  const compareVersion =
    investigations.find((i) => i.investigation_id === compareVersionId) || null;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[340px_1fr] gap-4 items-start">
      {/* Left Panel: Version Timeline */}
      <section className={panel}>
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-[18px] font-semibold text-slate-900">Adjustment History</h2>
          <span className="text-[12px] text-slate-500">{investigations.length} versions</span>
        </div>
        {investigations.length === 0 ? (
          <p className="text-[13px] text-slate-600">
            No saved calculation versions for {c.period} yet. Validate an order in Investigations to create one.
          </p>
        ) : (
          <div className="divide-y divide-stone-100 max-h-[600px] overflow-y-auto">
            {investigations.map((inv, idx) => {
              const isSelected = selectedVersion?.investigation_id === inv.investigation_id;
              return (
                <button
                  key={inv.investigation_id}
                  onClick={() => {
                    setSelectedVersionId(inv.investigation_id);
                    saveState({ selectedVersionId: inv.investigation_id });
                  }}
                  className={`w-full text-left py-2.5 px-2.5 rounded-lg transition-colors ${
                    isSelected ? 'bg-[#faf2f5] border-l-4 border-[#711c3a]' : 'hover:bg-stone-50'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[13px] font-semibold text-slate-900">
                      Version {investigations.length - idx} · {inv.target_id}
                    </span>
                    <StatusPill status={inv.status} />
                  </div>
                  <p className="text-[12px] text-slate-500 mt-1 truncate">
                    {inv.updated_at?.slice(0, 16).replace('T', ' ') || c.period}
                  </p>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {/* Right Panel: Selected Version Details & Comparison */}
      <section className={panel}>
        {!selectedVersion ? (
          <p className="text-[14px] text-slate-600">Select a calculation version to inspect its audit trail.</p>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-100 pb-3">
              <div>
                <p className="text-[12px] text-slate-500">
                  {selectedVersion.investigation_id} · {selectedVersion.period}
                </p>
                <h2 className="text-[20px] font-bold text-slate-900 mt-0.5">
                  Order {selectedVersion.target_id}
                </h2>
              </div>
              <StatusPill status={selectedVersion.status} />
            </div>

            <Fields
              values={{
                Status: selectedVersion.status,
                'Confidence level': selectedVersion.confidence_level || 'HIGH',
                'Created by': selectedVersion.created_by || 'Finance Analyst',
                'Last updated': selectedVersion.updated_at?.slice(0, 19).replace('T', ' ') || '—',
                Immutability:
                  selectedVersion.status === 'VALIDATED'
                    ? 'Immutable approved record'
                    : 'Draft / editable',
              }}
            />

            {investigations.length > 1 && (
              <div className="rounded-lg border border-stone-200 p-3 bg-stone-50">
                <label className="text-[12px] font-semibold text-slate-700 block mb-1">
                  Compare with another version
                </label>
                <select
                  value={compareVersionId}
                  onChange={(e) => setCompareVersionId(e.target.value)}
                  className="w-full rounded border border-stone-300 bg-white px-2.5 py-1.5 text-[13px]"
                >
                  <option value="">Select version to compare…</option>
                  {investigations
                    .filter((i) => i.investigation_id !== selectedVersion.investigation_id)
                    .map((i) => (
                      <option key={i.investigation_id} value={i.investigation_id}>
                        {i.target_id} ({i.status}) — {i.updated_at?.slice(0, 16).replace('T', ' ')}
                      </option>
                    ))}
                </select>
                {compareVersion && (
                  <p className="mt-2 text-[13px] text-slate-700">
                    Comparing <strong>{selectedVersion.investigation_id}</strong> ({selectedVersion.status}) vs{' '}
                    <strong>{compareVersion.investigation_id}</strong> ({compareVersion.status}).
                  </p>
                )}
              </div>
            )}

            <div className="flex flex-wrap gap-2 pt-2">
              <button
                className={primary}
                onClick={() => {
                  setSelectedOrderId(selectedVersion.target_id);
                  saveState({ selectedOrderId: selectedVersion.target_id });
                  c.navigate('variance', 1);
                }}
              >
                <FileText className="h-4 w-4 inline mr-1" /> Resume in Investigations
              </button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
