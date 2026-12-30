import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  FlaskConical,
  Lock,
  Send,
  ShieldCheck,
  Sliders,
} from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Expand, Fields, input, panel, primary, secondary, type Context, type Row } from '../shared';

function fmtCurr(val: unknown, currency = 'USD'): string {
  if (val == null || val === '') return 'Unavailable';
  const num = Number(val);
  if (!Number.isFinite(num)) return String(val);
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      maximumFractionDigits: Math.abs(num) >= 10000 ? 0 : 2,
      minimumFractionDigits: Math.abs(num) >= 10000 ? 0 : 2,
    }).format(num);
  } catch {
    return `${currency} ${num.toFixed(2)}`;
  }
}

function FlowStages({
  stages,
  onSelect,
  accent = false,
}: {
  stages: Row[];
  onSelect?: (st: Row) => void;
  accent?: boolean;
}) {
  if (!stages || stages.length === 0) {
    return <p className="text-[13px] text-slate-500">No active stages matched for this market slice.</p>;
  }
  return (
    <div className="flex flex-wrap items-center gap-2">
      {stages.map((st, idx) => (
        <React.Fragment key={`${st.stage}-${st.plant_id}-${idx}`}>
          <button
            type="button"
            onClick={() => onSelect?.(st)}
            className={`text-left rounded-lg border px-3.5 py-2.5 transition-colors min-w-[155px] ${
              accent
                ? 'border-[#e7d6dc] bg-[#faf5f7] hover:bg-[#f3e6eb]'
                : 'border-stone-200 bg-white hover:bg-stone-50'
            }`}
          >
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 block">
              {st.stage}
            </span>
            <span className="text-[15px] font-bold text-slate-900 block mt-0.5">{st.country_name}</span>
            <span className="text-[12px] text-slate-600 block">
              {st.plant_id} · {Number(st.qty_kg || 0).toLocaleString()} kg
            </span>
          </button>
          {idx < stages.length - 1 && <ArrowRight className="h-4 w-4 text-slate-400 shrink-0" />}
        </React.Fragment>
      ))}
    </div>
  );
}

function RecStatusBadge({ status }: { status: string }) {
  const s = (status || '').toUpperCase();
  if (s === 'CONTROLLER_ACCEPTED' || s === 'HANDOFF_LOGGED') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
        <CheckCircle2 className="h-3 w-3" /> {s === 'HANDOFF_LOGGED' ? 'Operational handoff logged' : 'Controller accepted'}
      </span>
    );
  }
  if (s === 'REVISION_REQUIRED') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-[#711c3a] border border-[#e7d6dc]">
        Revision required
      </span>
    );
  }
  if (s === 'UNDER_REVIEW') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
        Under review
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700 border border-stone-200">
      Ready for review
    </span>
  );
}

export function FlowOptimizationWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent >= 0 && c.intent <= 3 ? c.intent : 0; // 0: Current Flow, 1: Optimize, 2: Compare, 3: Recommendations
  const country = c.country || 'ALL';
  const currency = c.currency || 'USD';
  const canApprove = c.actor.permissions.includes('financial.normalization.approve');

  // Shared product & market context
  const [productId, setProductId] = useState<string>('');
  const [market, setMarket] = useState<string>('');

  // Tab 1 state
  const [currentFlow, setCurrentFlow] = useState<Row | null>(null);
  const [selectedNode, setSelectedNode] = useState<Row | null>(null);

  // Tab 2 & 3 optimization parameters & solver output
  const [demandScale, setDemandScale] = useState<number>(1.0);
  const [horizonMonths, setHorizonMonths] = useState<number>(3);
  const [freightDeltaPct, setFreightDeltaPct] = useState<number>(0);
  const [thTaxPct, setThTaxPct] = useState<string>('BASELINE');
  const [allowSplit, setAllowSplit] = useState<boolean>(true);
  const [optResult, setOptResult] = useState<Row | null>(null);

  // Progressive disclosure drawers & sensitivity on Tab 3
  const [showCalc, setShowCalc] = useState(false);
  const [showFeasibility, setShowFeasibility] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false);
  const [recTitle, setRecTitle] = useState('');
  const [recJustif, setRecJustif] = useState('');

  // Tab 4 state
  const [recs, setRecs] = useState<Row[]>([]);
  const [selectedRec, setSelectedRec] = useState<Row | null>(null);
  const [reviewNote, setReviewNote] = useState('');

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const loadCurrentFlow = async (pid?: string, mkt?: string) => {
    setLoading(true);
    setErr(null);
    try {
      const data = await v1Api.optWorkspaceCurrentFlow({
        period: c.period,
        country,
        currency,
        product_id: pid || productId || undefined,
        market: mkt || market || undefined,
      });
      setCurrentFlow(data);
      if (!productId && data.selected_product?.product_id) setProductId(data.selected_product.product_id);
      if (!market && data.selected_market) setMarket(data.selected_market);
    } catch (e: any) {
      setErr(e?.message || 'Failed to load current product flow.');
    } finally {
      setLoading(false);
    }
  };

  const loadRecommendations = async () => {
    try {
      const data = await v1Api.optWorkspaceRecommendations({ period: c.period, country });
      setRecs(data.recommendations || []);
    } catch (e: any) {
      setErr(e?.message || 'Failed to load recommendations.');
    }
  };

  useEffect(() => {
    if (activeTab === 0 || (activeTab === 1 && !currentFlow)) loadCurrentFlow();
    if (activeTab === 2 && !optResult) handleRunOptimization(false);
    if (activeTab === 3) loadRecommendations();
  }, [activeTab, c.period, country, currency]);

  const handleRunOptimization = async (navigateToCompare = true, overrides?: Record<string, any>) => {
    setBusy(true);
    setErr(null);
    setBanner(null);
    const nextDemand = overrides?.demand_scale ?? demandScale;
    const nextFreight = overrides?.freight_delta_pct ?? freightDeltaPct;
    const nextThTax = overrides?.th_tax !== undefined ? overrides.th_tax : thTaxPct;
    try {
      const out = await v1Api.optWorkspaceSolve({
        period: c.period,
        country,
        currency,
        product_id: productId || undefined,
        market: market || undefined,
        demand_scale: nextDemand,
        horizon_months: horizonMonths,
        freight_delta_pct: nextFreight,
        thailand_tax_override_pct: nextThTax === 'BASELINE' ? null : Number(nextThTax),
        allow_split_sourcing: allowSplit,
      });
      setOptResult(out);
      if (navigateToCompare) c.navigate('optimization', 2);
    } catch (e: any) {
      setErr(e?.message || 'Optimization solver failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveRecommendation = async () => {
    if (!optResult || !recTitle.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      const out = await v1Api.optWorkspaceSaveRecommendation({
        title: recTitle.trim(),
        justification: recJustif.trim(),
        optimization_result: optResult,
        period: c.period,
        country,
        currency,
      });
      setRecs(out.recommendations || []);
      setSaveOpen(false);
      setRecTitle('');
      setRecJustif('');
      setBanner('Optimization recommendation saved separately from monthly close.');
      c.navigate('optimization', 3);
    } catch (e: any) {
      setErr(e?.message || 'Could not save recommendation.');
    } finally {
      setBusy(false);
    }
  };

  const handleRecAction = async (
    id: string,
    action: 'SUBMIT_FOR_REVIEW' | 'CONTROLLER_ACCEPT' | 'REQUEST_REVISION' | 'HANDOFF_OPERATIONAL' | 'ARCHIVE'
  ) => {
    setBusy(true);
    setErr(null);
    try {
      const out = await v1Api.optWorkspaceActRecommendation(id, { action, note: reviewNote });
      setRecs(out.recommendations || []);
      setSelectedRec(null);
      setReviewNote('');
      setBanner(
        action === 'CONTROLLER_ACCEPT'
          ? 'Finance Controller acceptance recorded.'
          : action === 'HANDOFF_OPERATIONAL'
          ? 'Operational & Tax qualification handoff package logged (no auto-execution in SAP).'
          : action === 'SUBMIT_FOR_REVIEW'
          ? 'Submitted to Finance Controller for review.'
          : action === 'REQUEST_REVISION'
          ? 'Revision requested from Finance Analyst.'
          : 'Recommendation archived.'
      );
    } catch (e: any) {
      setErr(e?.message || 'Action failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      {err && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-[13px] text-rose-900" role="alert">
          {err}
        </div>
      )}
      {banner && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-[13px] text-emerald-900 flex items-center justify-between gap-2">
          <span>{banner}</span>
          <button type="button" className="text-xs font-medium underline" onClick={() => setBanner(null)}>
            Dismiss
          </button>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 1: CURRENT FLOW                                                   */}
      {/* ==================================================================== */}
      {activeTab === 0 && (
        <div className="space-y-4">
          {loading && !currentFlow ? (
            <section className={panel}>
              <p className="text-[14px] text-slate-600">Loading current product genealogy and network economics…</p>
            </section>
          ) : currentFlow ? (
            <>
              <section className={panel}>
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="space-y-1">
                    <span className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                      Finished product · {c.period}
                    </span>
                    <h2 className="text-[26px] font-bold tracking-tight text-slate-900">
                      {currentFlow.selected_product?.name}
                    </h2>
                    <p className="text-[14px] text-slate-600">
                      Destination market: <strong>{currentFlow.market_name}</strong> · Demand:{' '}
                      <strong>{Number(currentFlow.demand_kg || 0).toLocaleString()} kg</strong>
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <select
                      aria-label="Finished product"
                      className={input + ' text-[13px] py-1.5'}
                      value={productId || currentFlow.selected_product?.product_id || ''}
                      onChange={(e) => {
                        setProductId(e.target.value);
                        loadCurrentFlow(e.target.value, market);
                      }}
                    >
                      {(currentFlow.available_products || []).map((p: Row) => (
                        <option key={p.product_id} value={p.product_id}>
                          {p.name}
                        </option>
                      ))}
                    </select>
                    <select
                      aria-label="Destination market"
                      className={input + ' text-[13px] py-1.5'}
                      value={market || currentFlow.selected_market || 'ALL'}
                      onChange={(e) => {
                        setMarket(e.target.value);
                        loadCurrentFlow(productId, e.target.value);
                      }}
                    >
                      <option value="ALL">All destination markets</option>
                      {(currentFlow.available_markets || []).map((m: string) => (
                        <option key={m} value={m}>
                          Market: {m}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {/* Current manufacturing journey */}
                <div className="pt-3 border-t border-stone-100 space-y-2">
                  <p className="text-[12px] font-semibold uppercase tracking-wider text-slate-500">
                    Current manufacturing journey (click a node to inspect plant, duties &amp; BOM)
                  </p>
                  <FlowStages stages={currentFlow.stages || []} onSelect={setSelectedNode} />
                </div>

                {/* Primary 3 KPIs */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-3 border-t border-stone-100">
                  <div>
                    <span className="text-[12px] text-slate-500 block">Revenue</span>
                    <span className="text-[24px] font-bold tabular-nums text-slate-900">
                      {fmtCurr(currentFlow.financial_summary?.revenue, currency)}
                    </span>
                  </div>
                  <div>
                    <span className="text-[12px] text-slate-500 block">Total external costs</span>
                    <span className="text-[24px] font-bold tabular-nums text-slate-900">
                      {fmtCurr(currentFlow.financial_summary?.total_external_costs, currency)}
                    </span>
                  </div>
                  <div>
                    <span className="text-[12px] text-slate-500 block">After-tax profit</span>
                    <span className="text-[24px] font-bold tabular-nums text-[#711c3a]">
                      {fmtCurr(currentFlow.financial_summary?.after_tax_profit, currency)}
                    </span>
                  </div>
                </div>
              </section>

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <section className={panel}>
                  <h3 className="text-[18px] font-semibold text-slate-900">Cost composition</h3>
                  <div className="divide-y divide-stone-100 text-[14px]">
                    <div className="py-2.5 flex justify-between">
                      <span className="text-slate-600">Materials &amp; manufacturing</span>
                      <strong className="tabular-nums text-slate-900">
                        {fmtCurr(currentFlow.financial_summary?.materials_and_manufacturing, currency)}
                      </strong>
                    </div>
                    <div className="py-2.5 flex justify-between">
                      <span className="text-slate-600">Logistics &amp; customs duties</span>
                      <strong className="tabular-nums text-slate-900">
                        {fmtCurr(currentFlow.financial_summary?.logistics_and_duties, currency)}
                      </strong>
                    </div>
                    <div className="py-2.5 flex justify-between">
                      <span className="text-slate-600">Pre-tax profit</span>
                      <strong className="tabular-nums text-slate-900">
                        {fmtCurr(currentFlow.financial_summary?.pre_tax_profit, currency)}
                      </strong>
                    </div>
                  </div>
                  <p className="text-[11px] text-slate-500">{currentFlow.tax_disclosure}</p>
                </section>

                <section className={panel + ' flex flex-col justify-between'}>
                  <div className="space-y-1.5">
                    <h3 className="text-[18px] font-semibold text-slate-900">
                      Evaluate alternative manufacturing routes
                    </h3>
                    <p className="text-[14px] text-slate-600">{currentFlow.opportunity_hint?.headline}</p>
                  </div>
                  <div className="flex flex-wrap gap-2 pt-3">
                    <button type="button" className={primary} onClick={() => c.navigate('optimization', 1)}>
                      Find better routes →
                    </button>
                    <button type="button" className={secondary} onClick={() => c.navigate('impact', 0)}>
                      Product Flow Explorer
                    </button>
                  </div>
                </section>
              </div>
            </>
          ) : null}
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 2: OPTIMIZE                                                       */}
      {/* ==================================================================== */}
      {activeTab === 1 && (
        <div className="space-y-4">
          <section className={panel}>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <span className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                  Constrained HiGHS MILP Optimization · Analytical scenario only
                </span>
                <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">Optimize Product Flow</h2>
                <p className="mt-1 text-[14px] text-slate-600">
                  Selected product: <strong>{currentFlow?.selected_product?.name || productId || 'Finished Flavor'}</strong> ·{' '}
                  {market || 'All markets'} · {Math.round(demandScale * 100)}% demand scale
                </p>
              </div>
              <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] px-3.5 py-2 text-right">
                <span className="text-[11px] uppercase tracking-wider text-slate-500 block">Optimization objective</span>
                <strong className="text-[14px] text-[#711c3a]">Maximize global after-tax profit</strong>
              </div>
            </div>

            {/* Mandatory constraints (locked — cannot be disabled by Analyst) */}
            <div className="pt-3 border-t border-stone-100 space-y-2">
              <h3 className="text-[16px] font-semibold text-slate-900 flex items-center gap-2">
                <Lock className="h-4 w-4 text-[#711c3a]" /> Required business constraints (enforced automatically)
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5 text-[13px]">
                {[
                  ['Fulfill destination-market demand', 'No cross-country pooling or demand drop'],
                  ['Respect plant & lane capacity', 'Enforced against D28 supply constraints'],
                  ['Use qualified suppliers and plants', 'R30/R31 product & customer qualification locked'],
                  ['Maintain tax and trade compliance', 'D26 approved CIT, tariffs & MOQ enforced'],
                  ['Meet delivery requirements', 'E15 lead times & lead-country routing respected'],
                ].map(([lbl, sub]) => (
                  <div key={lbl} className="rounded-lg border border-stone-200 bg-stone-50 p-3">
                    <p className="font-semibold text-slate-900 flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 text-emerald-700 shrink-0" /> {lbl}
                    </p>
                    <p className="text-[12px] text-slate-500 mt-0.5">{sub}</p>
                  </div>
                ))}
              </div>
            </div>

            {/* Optional analytical assumptions */}
            <Expand title="Advanced business assumptions">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-[13px]">
                <label className="block">
                  <span className="font-medium text-slate-700">Demand volume level</span>
                  <select className={input + ' w-full mt-1'} value={demandScale} onChange={(e) => setDemandScale(Number(e.target.value))}>
                    <option value={0.8}>0.8x (-20% Contraction)</option>
                    <option value={1.0}>1.0x (Approved Base Plan)</option>
                    <option value={1.25}>1.25x (+25% Growth)</option>
                    <option value={8.0}>8.0x (Capacity Stress / Infeasible Test)</option>
                  </select>
                </label>
                <label className="block">
                  <span className="font-medium text-slate-700">Planning horizon</span>
                  <select className={input + ' w-full mt-1'} value={horizonMonths} onChange={(e) => setHorizonMonths(Number(e.target.value))}>
                    <option value={3}>3 months</option>
                    <option value={6}>6 months</option>
                    <option value={12}>12 months</option>
                  </select>
                </label>
                <label className="block">
                  <span className="font-medium text-slate-700">Freight cost shock (%)</span>
                  <select className={input + ' w-full mt-1'} value={freightDeltaPct} onChange={(e) => setFreightDeltaPct(Number(e.target.value))}>
                    <option value={0}>0% (Current E15 freight)</option>
                    <option value={25}>+25% Freight surge</option>
                    <option value={100}>+100% Extreme freight shock</option>
                  </select>
                </label>
                <label className="block">
                  <span className="font-medium text-slate-700">Thailand CIT sensitivity</span>
                  <select className={input + ' w-full mt-1'} value={thTaxPct} onChange={(e) => setThTaxPct(e.target.value)}>
                    <option value="BASELINE">D26 Approved Rate (20%)</option>
                    <option value="15">15% Analytical sensitivity</option>
                    <option value="25">25% Analytical sensitivity</option>
                  </select>
                </label>
              </div>
              <label className="inline-flex items-center gap-2 text-[13px] text-slate-700 pt-2">
                <input type="checkbox" checked={allowSplit} onChange={(e) => setAllowSplit(e.target.checked)} className="h-4 w-4 accent-[#711c3a]" />
                Permit split sourcing and split manufacturing when capacity binds
              </label>
            </Expand>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
              <p className="text-[12px] text-slate-500">
                Optimization creates an analytical recommendation, not an operational ERP instruction.
              </p>
              <button type="button" className={primary} disabled={busy} onClick={() => handleRunOptimization(true)}>
                <FlaskConical className="h-4 w-4 inline mr-1" /> {busy ? 'Solving network…' : 'Run optimization →'}
              </button>
            </div>
          </section>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 3: COMPARE ALTERNATIVES                                           */}
      {/* ==================================================================== */}
      {activeTab === 2 && (
        <div className="space-y-4">
          {!optResult ? (
            <section className={panel}>
              <p className="text-[14px] text-slate-600">Solving optimal network mix…</p>
            </section>
          ) : (
            <>
              {/* Hero Outcome Card */}
              <section className={panel}>
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold border ${
                          optResult.solver_status?.code === 'INFEASIBLE'
                            ? 'bg-rose-50 text-[#711c3a] border-[#e7d6dc]'
                            : optResult.after_tax_uplift_raw > 1
                            ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                            : 'bg-stone-100 text-stone-700 border-stone-200'
                        }`}
                      >
                        {optResult.solver_status?.label}
                      </span>
                      <span className="text-[12px] text-slate-500">
                        {optResult.solver_engine} · {Number(optResult.demand_target_kg || 0).toLocaleString()} kg demand
                      </span>
                    </div>

                    {optResult.solver_status?.code === 'INFEASIBLE' ? (
                      <>
                        <h2 className="text-[26px] font-bold tracking-tight text-slate-900">
                          Infeasible under mandatory constraints
                        </h2>
                        <p className="text-[14px] text-slate-600">{optResult.solver_status?.meaning}</p>
                      </>
                    ) : (
                      <>
                        <h2 className="text-[28px] font-bold tracking-tight text-[#711c3a] tabular-nums">
                          {optResult.after_tax_uplift_raw >= 0 ? `+${fmtCurr(optResult.after_tax_uplift, currency)}` : fmtCurr(optResult.after_tax_uplift, currency)}
                        </h2>
                        <p className="text-[14px] text-slate-700 font-medium">
                          {optResult.after_tax_uplift_raw > 1
                            ? `${optResult.uplift_pct}% higher after-tax profit compared with the baseline`
                            : optResult.solver_status?.meaning}
                        </p>
                      </>
                    )}
                  </div>

                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      className={primary}
                      disabled={optResult.solver_status?.code === 'INFEASIBLE'}
                      onClick={() => {
                        setRecTitle(`Optimized flow for ${optResult.selected_product?.name}`);
                        setSaveOpen(true);
                      }}
                    >
                      Save recommendation
                    </button>
                    <button type="button" className={secondary} onClick={() => c.navigate('optimization', 1)}>
                      Modify assumptions
                    </button>
                  </div>
                </div>

                {/* Infeasibility explanation */}
                {optResult.solver_status?.code === 'INFEASIBLE' && (
                  <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-4 space-y-1.5 text-[13px] text-slate-800">
                    <p className="font-semibold text-[#711c3a] flex items-center gap-1.5">
                      <AlertTriangle className="h-4 w-4" /> Limiting constraints preventing feasibility
                    </p>
                    <ul className="list-disc pl-5 space-y-1">
                      {(optResult.limiting_conditions || []).map((lc: string, i: number) => (
                        <li key={i}>{lc}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Side-by-side Current Flow vs Recommended Alternative */}
                {optResult.solver_status?.code !== 'INFEASIBLE' && (
                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 pt-3 border-t border-stone-100">
                    <div className="rounded-lg border border-stone-200 p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-[12px] font-semibold uppercase tracking-wider text-slate-500">Current flow</span>
                        <span className="text-[18px] font-bold tabular-nums text-slate-900">
                          {fmtCurr(optResult.baseline_financials?.after_tax_profit, currency)}
                        </span>
                      </div>
                      <FlowStages stages={optResult.current_flow_stages || []} />
                    </div>

                    <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7]/50 p-4 space-y-3">
                      <div className="flex items-center justify-between">
                        <span className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">Recommended alternative</span>
                        <span className="text-[18px] font-bold tabular-nums text-[#711c3a]">
                          {fmtCurr(optResult.optimal_financials?.after_tax_profit, currency)}
                        </span>
                      </div>
                      <FlowStages stages={optResult.recommended_flow_stages || []} accent />
                    </div>
                  </div>
                )}
              </section>

              {/* Drivers & Actions */}
              {optResult.solver_status?.code !== 'INFEASIBLE' && (
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                  <section className={panel}>
                    <h3 className="text-[18px] font-semibold text-slate-900">Why this alternative performs better</h3>
                    <div className="divide-y divide-stone-100">
                      {(optResult.drivers || []).map((drv: Row) => (
                        <div key={drv.label} className="py-2.5 flex items-center justify-between gap-2 text-[13px]">
                          <div>
                            <p className="font-semibold text-slate-900">{drv.label}</p>
                            <p className="text-[12px] text-slate-500">{drv.detail}</p>
                          </div>
                          <strong className={`tabular-nums ${drv.positive ? 'text-emerald-800' : 'text-rose-700'}`}>
                            {Number(drv.impact) >= 0 ? `+${fmtCurr(drv.impact, currency)}` : fmtCurr(drv.impact, currency)}
                          </strong>
                        </div>
                      ))}
                    </div>
                    <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-100">
                      <button type="button" className={secondary} onClick={() => setShowCalc((v) => !v)}>
                        {showCalc ? 'Hide calculation' : 'View calculation'}
                      </button>
                      <button type="button" className={secondary} onClick={() => setShowFeasibility((v) => !v)}>
                        {showFeasibility ? 'Hide feasibility' : 'View feasibility'}
                      </button>
                    </div>
                  </section>

                  {/* Interactive Sensitivity Test */}
                  <section className={panel}>
                    <h3 className="text-[18px] font-semibold text-slate-900">Test the alternative route (Sensitivity)</h3>
                    <p className="text-[12px] text-slate-500">
                      Test whether higher freight or demand changes alter the after-tax advantage.
                    </p>
                    <div className="grid grid-cols-2 gap-3 text-[13px]">
                      <label className="block">
                        <span className="font-medium text-slate-700">Freight shock (%)</span>
                        <select
                          className={input + ' w-full mt-1'}
                          value={freightDeltaPct}
                          onChange={(e) => {
                            const val = Number(e.target.value);
                            setFreightDeltaPct(val);
                            handleRunOptimization(false, { freight_delta_pct: val });
                          }}
                        >
                          <option value={0}>0% (Baseline)</option>
                          <option value={25}>+25% Freight</option>
                          <option value={50}>+50% Freight</option>
                          <option value={100}>+100% Freight</option>
                        </select>
                      </label>
                      <label className="block">
                        <span className="font-medium text-slate-700">Demand scale</span>
                        <select
                          className={input + ' w-full mt-1'}
                          value={demandScale}
                          onChange={(e) => {
                            const val = Number(e.target.value);
                            setDemandScale(val);
                            handleRunOptimization(false, { demand_scale: val });
                          }}
                        >
                          <option value={0.8}>0.8x</option>
                          <option value={1.0}>1.0x Base</option>
                          <option value={1.25}>1.25x</option>
                        </select>
                      </label>
                    </div>
                    <div className="rounded-lg border border-stone-200 bg-stone-50 p-3 flex justify-between items-center text-[13px]">
                      <span>Net difference from current flow</span>
                      <strong className="text-[18px] tabular-nums text-[#711c3a]">
                        {optResult.after_tax_uplift_raw >= 0 ? `+${fmtCurr(optResult.after_tax_uplift, currency)}` : fmtCurr(optResult.after_tax_uplift, currency)}
                      </strong>
                    </div>
                  </section>
                </div>
              )}

              {/* Progressive Disclosure: View Calculation */}
              {showCalc && (
                <section className={panel}>
                  <h3 className="text-[18px] font-semibold text-slate-900">Financial comparison table</h3>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-[13px]">
                      <thead className="bg-stone-50 text-slate-600">
                        <tr>
                          <th className="px-3 py-2">Financial component</th>
                          <th className="px-3 py-2 text-right">Current route</th>
                          <th className="px-3 py-2 text-right">Alternative route</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-stone-100 tabular-nums">
                        {[
                          ['External revenue', 'revenue'],
                          ['Materials and manufacturing', 'materials_and_manufacturing'],
                          ['Logistics and duties', 'logistics_and_duties'],
                          ['Pre-tax profit', 'pre_tax_profit'],
                          ['Income tax expense', 'income_tax_expense'],
                          ['After-tax profit', 'after_tax_profit'],
                        ].map(([lbl, key]) => (
                          <tr key={key} className={key === 'after_tax_profit' ? 'font-bold bg-[#faf5f7]/60' : ''}>
                            <td className="px-3 py-2 text-slate-800">{lbl}</td>
                            <td className="px-3 py-2 text-right">{fmtCurr(optResult.baseline_financials?.[key], currency)}</td>
                            <td className="px-3 py-2 text-right text-[#711c3a]">{fmtCurr(optResult.optimal_financials?.[key], currency)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}

              {/* Progressive Disclosure: View Feasibility */}
              {showFeasibility && (
                <section className={panel}>
                  <h3 className="text-[18px] font-semibold text-slate-900">Feasibility checks &amp; lane allocations</h3>
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                    {(optResult.feasibility?.checks || []).map((chk: Row) => (
                      <div key={chk.key} className="rounded-lg border border-stone-200 p-3 text-[13px]">
                        <p className="font-semibold text-slate-900 flex items-center gap-1.5">
                          <CheckCircle2 className={`h-4 w-4 ${chk.passed ? 'text-emerald-700' : 'text-rose-700'}`} />
                          {chk.label}
                        </p>
                        <p className="text-[12px] text-slate-500 mt-1">{chk.detail}</p>
                      </div>
                    ))}
                  </div>
                  {(optResult.active_allocations || []).length > 0 && (
                    <div className="overflow-x-auto pt-2">
                      <table className="w-full text-left text-[12px]">
                        <thead className="bg-stone-50 text-slate-600">
                          <tr>
                            <th className="px-3 py-1.5">Lane</th>
                            <th className="px-3 py-1.5 text-right">Baseline (kg)</th>
                            <th className="px-3 py-1.5 text-right">Optimal (kg)</th>
                            <th className="px-3 py-1.5 text-right">Capacity (kg)</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-stone-100 tabular-nums">
                          {optResult.active_allocations.map((al: Row) => (
                            <tr key={al.lane_id}>
                              <td className="px-3 py-1.5 font-medium">{al.route}</td>
                              <td className="px-3 py-1.5 text-right">{Number(al.baseline_kg).toLocaleString()}</td>
                              <td className="px-3 py-1.5 text-right font-semibold text-[#711c3a]">{Number(al.optimal_kg).toLocaleString()}</td>
                              <td className="px-3 py-1.5 text-right">{Number(al.capacity_kg).toLocaleString()}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
              )}

              {saveOpen && (
                <section className={panel}>
                  <h3 className="text-[18px] font-semibold text-slate-900">Save optimization recommendation</h3>
                  <div className="space-y-3 text-[13px]">
                    <input
                      type="text"
                      className={input + ' w-full'}
                      value={recTitle}
                      onChange={(e) => setRecTitle(e.target.value)}
                      placeholder="Recommendation title"
                    />
                    <textarea
                      rows={2}
                      className={input + ' w-full'}
                      value={recJustif}
                      onChange={(e) => setRecJustif(e.target.value)}
                      placeholder="Business justification & operational considerations for Finance Controller"
                    />
                    <div className="flex gap-2">
                      <button type="button" className={primary} disabled={busy || !recTitle.trim()} onClick={handleSaveRecommendation}>
                        Confirm save
                      </button>
                      <button type="button" className={secondary} onClick={() => setSaveOpen(false)}>
                        Cancel
                      </button>
                    </div>
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 4: RECOMMENDATIONS                                                */}
      {/* ==================================================================== */}
      {activeTab === 3 && (
        <div className="space-y-4">
          <section className={panel}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-[20px] font-semibold text-slate-900">Recommendations</h2>
                <p className="text-[13px] text-slate-600">
                  Saved route optimization proposals for {c.period}. Separate from monthly normalization submission and requires operational/tax sign-off before execution.
                </p>
              </div>
              <button type="button" className={primary} onClick={() => c.navigate('optimization', 1)}>
                Run new optimization →
              </button>
            </div>

            {recs.length === 0 ? (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-5 text-[14px] text-slate-700">
                No optimization recommendations saved yet. Run an optimization and save a feasible alternative from <strong>Compare Alternatives</strong>.
              </div>
            ) : (
              <div className="divide-y divide-stone-100">
                {recs.map((rec) => (
                  <div key={rec.recommendation_id} className="py-3.5 flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className="text-[15px] font-semibold text-slate-900">{rec.title}</p>
                        <RecStatusBadge status={rec.status} />
                      </div>
                      <p className="text-[12px] text-slate-500">
                        {rec.product_name} · Uplift:{' '}
                        <strong className="text-[#711c3a]">+{fmtCurr(rec.after_tax_uplift, rec.currency)}</strong> ({rec.uplift_pct}%) ·{' '}
                        {rec.summary}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="text-[13px] font-semibold text-[#711c3a] hover:underline shrink-0"
                      onClick={() => setSelectedRec(rec)}
                    >
                      View recommendation →
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>
        </div>
      )}

      {/* ==================================================================== */}
      {/* NODE DETAIL DRAWER (TAB 1)                                            */}
      {/* ==================================================================== */}
      {selectedNode && (
        <Drawer title={`${selectedNode.stage} · ${selectedNode.country_name}`} close={() => setSelectedNode(null)}>
          <Fields
            values={{
              Entity: selectedNode.entity_id,
              Plant: selectedNode.plant_id,
              'Allocated volume': `${Number(selectedNode.qty_kg || 0).toLocaleString()} kg`,
              'Transport mode': selectedNode.mode || 'Standard',
              'Lead time': selectedNode.lead_days ? `${selectedNode.lead_days} days` : 'Market delivery',
              'Corporate tax rate': `${selectedNode.cit_rate_pct ?? selectedNode.cit_pct}%`,
              'BOM inputs': (selectedNode.bom_components || []).join(', ') || 'Direct lane input',
            }}
          />
        </Drawer>
      )}

      {/* ==================================================================== */}
      {/* RECOMMENDATION REVIEW & HANDOFF DRAWER (TAB 4)                        */}
      {/* ==================================================================== */}
      {selectedRec && (
        <Drawer title={selectedRec.title} close={() => setSelectedRec(null)}>
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <RecStatusBadge status={selectedRec.status} />
              <span className="text-[12px] text-slate-500">
                {selectedRec.product_name} · {selectedRec.period} · {selectedRec.currency}
              </span>
            </div>

            <Fields
              values={{
                'Baseline after-tax profit': fmtCurr(selectedRec.baseline_after_tax_profit, selectedRec.currency),
                'Recommended after-tax profit': fmtCurr(selectedRec.recommended_after_tax_profit, selectedRec.currency),
                'Estimated uplift': `+${fmtCurr(selectedRec.after_tax_uplift, selectedRec.currency)} (${selectedRec.uplift_pct}%)`,
                'Solver verification': selectedRec.solver_status,
                'Analyst justification': selectedRec.justification || 'None recorded',
                'Review / handoff note': selectedRec.review_note || 'Pending review',
                'Required owner sign-offs': (selectedRec.handoff_targets || []).join(', '),
              }}
            />

            <div className="rounded-lg border border-stone-200 bg-stone-50 p-3.5 space-y-2 text-[13px]">
              <p className="font-semibold text-slate-900">Governance &amp; Authorization Workflow</p>
              <input
                type="text"
                className={input + ' w-full'}
                value={reviewNote}
                onChange={(e) => setReviewNote(e.target.value)}
                placeholder="Review comment or operational handoff note"
              />
              <div className="flex flex-wrap gap-2 pt-1">
                {selectedRec.status === 'READY_FOR_REVIEW' && (
                  <button
                    type="button"
                    className={primary}
                    disabled={busy}
                    onClick={() => handleRecAction(selectedRec.recommendation_id, 'SUBMIT_FOR_REVIEW')}
                  >
                    <Send className="h-3.5 w-3.5 inline mr-1" /> Submit to Finance Controller
                  </button>
                )}
                {canApprove && selectedRec.submitted_by !== c.actor.user_id && ['READY_FOR_REVIEW', 'UNDER_REVIEW'].includes(selectedRec.status) && (
                  <>
                    <button
                      type="button"
                      className={primary}
                      disabled={busy}
                      onClick={() => handleRecAction(selectedRec.recommendation_id, 'CONTROLLER_ACCEPT')}
                    >
                      <ShieldCheck className="h-3.5 w-3.5 inline mr-1" /> Accept justification
                    </button>
                    <button
                      type="button"
                      className={secondary}
                      disabled={busy}
                      onClick={() => handleRecAction(selectedRec.recommendation_id, 'REQUEST_REVISION')}
                    >
                      Request revision
                    </button>
                  </>
                )}
                {selectedRec.status === 'CONTROLLER_ACCEPTED' && (
                  <button
                    type="button"
                    className={primary}
                    disabled={busy}
                    onClick={() => handleRecAction(selectedRec.recommendation_id, 'HANDOFF_OPERATIONAL')}
                  >
                    Log Supply Chain &amp; Tax handoff
                  </button>
                )}
                <button
                  type="button"
                  className={secondary}
                  disabled={busy}
                  onClick={() => handleRecAction(selectedRec.recommendation_id, 'ARCHIVE')}
                >
                  <Archive className="h-3.5 w-3.5 inline mr-1" /> Archive
                </button>
              </div>
            </div>
          </div>
        </Drawer>
      )}
    </div>
  );
}
