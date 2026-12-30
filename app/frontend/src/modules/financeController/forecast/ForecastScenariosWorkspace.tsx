import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  Archive,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  Copy,
  GitCompare,
  Layers,
  Plus,
  RefreshCw,
  Send,
  Sliders,
  Sparkles,
  TrendingUp,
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

function ForecastChart({ series, currency }: { series: Row[]; currency: string }) {
  if (!series || series.length === 0) return null;
  const w = 680;
  const h = 190;
  const padL = 56;
  const padR = 20;
  const padT = 18;
  const padB = 28;
  const maxVal = Math.max(
    1,
    ...series.map((s) => Math.max(Number(s.high_usd || 0), Number(s.expected_usd || 0)))
  );
  const yMax = maxVal * 1.15;
  const stepX = series.length > 1 ? (w - padL - padR) / (series.length - 1) : 100;

  const px = (i: number) => padL + i * stepX;
  const py = (v: number) => h - padB - (Math.max(0, v) / yMax) * (h - padT - padB);

  const histPts = series.filter((s) => !s.is_forecast);
  const fcPts = series.filter((s) => s.is_forecast);
  const splitIdx = histPts.length > 0 ? histPts.length - 1 : 0;

  const histPath = histPts.map((s, i) => `${i === 0 ? 'M' : 'L'} ${px(i).toFixed(1)} ${py(Number(s.expected_usd)).toFixed(1)}`).join(' ');
  const fcStartIdx = histPts.length > 0 ? splitIdx : 0;
  const fcJoin = histPts.length > 0 ? [histPts[histPts.length - 1], ...fcPts] : fcPts;
  const fcPath = fcJoin
    .map((s, j) => `${j === 0 ? 'M' : 'L'} ${px(fcStartIdx + j).toFixed(1)} ${py(Number(s.expected_usd)).toFixed(1)}`)
    .join(' ');

  // Uncertainty polygon over forecast segment
  const topPoly = fcJoin.map((s, j) => `${px(fcStartIdx + j).toFixed(1)},${py(Number(s.high_usd)).toFixed(1)}`);
  const botPoly = [...fcJoin]
    .reverse()
    .map((s, j) => `${px(fcStartIdx + (fcJoin.length - 1 - j)).toFixed(1)},${py(Number(s.low_usd)).toFixed(1)}`);
  const areaPoints = [...topPoly, ...botPoly].join(' ');

  const ticks = [0, 0.5, 1].map((f) => yMax * f);

  return (
    <div className="w-full overflow-x-auto">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full min-w-[460px] h-auto" role="img" aria-label="Expected monthly transfer pricing impact chart">
        {ticks.map((t, idx) => (
          <g key={idx}>
            <line x1={padL} y1={py(t)} x2={w - padR} y2={py(t)} stroke="#e7e5e4" strokeDasharray="3 3" />
            <text x={padL - 8} y={py(t) + 4} textAnchor="end" fontSize="10" fill="#64748b">
              {fmtCurr(t, currency).replace(/\.00$/, '')}
            </text>
          </g>
        ))}

        {fcJoin.length > 1 && <polygon points={areaPoints} fill="#711c3a" fillOpacity="0.12" />}
        {histPath && <path d={histPath} fill="none" stroke="#334155" strokeWidth="2.4" />}
        {fcPath && <path d={fcPath} fill="none" stroke="#711c3a" strokeWidth="2.6" strokeDasharray="5 4" />}

        {series.map((s, i) => (
          <g key={s.period}>
            <circle
              cx={px(i)}
              cy={py(Number(s.expected_usd))}
              r={s.is_forecast ? 4 : 3.5}
              fill={s.is_forecast ? '#711c3a' : '#334155'}
              stroke="#ffffff"
              strokeWidth="1.5"
            />
            <text x={px(i)} y={h - 8} textAnchor="middle" fontSize="10.5" fill="#475569">
              {s.label}
            </text>
          </g>
        ))}
      </svg>
      <div className="mt-1 flex flex-wrap items-center gap-4 text-[11px] text-slate-500">
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-4 bg-slate-700" /> Historical actual
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-4 border-b-2 border-dashed border-[#711c3a]" /> Forecast (shaded empirical uncertainty)
        </span>
      </div>
    </div>
  );
}

export function ForecastScenariosWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent >= 0 && c.intent <= 2 ? c.intent : 0; // 0: Exposure Forecast, 1: Scenario Simulator, 2: Saved Scenarios
  const country = c.country || 'ALL';
  const currency = c.currency || 'USD';

  // Tab 1 state
  const [horizon, setHorizon] = useState<number>(3);
  const [impactType, setImpactType] = useState<string>('ALL');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [appliedSearch, setAppliedSearch] = useState<string>('');
  const [exposureData, setExposureData] = useState<Row | null>(null);
  const [timingMode, setTimingMode] = useState<'EXPECTED' | 'FAST' | 'SLOW'>('EXPECTED');
  const [showAiForecast, setShowAiForecast] = useState(false);

  // Tab 2 state
  const [baselines, setBaselines] = useState<Row | null>(null);
  const [scenType, setScenType] = useState<string>('MARKUP_CHANGE');
  const [matId, setMatId] = useState<string>('');
  const [prodId, setProdId] = useState<string>('');
  const [routeId, setRouteId] = useState<string>('');
  const [scenHorizon, setScenHorizon] = useState<number>(3);
  const [proposedMarkup, setProposedMarkup] = useState<number>(50);
  const [costDeltaPct, setCostDeltaPct] = useState<number>(15);
  const [demandDeltaPct, setDemandDeltaPct] = useState<number>(20);
  const [consumptionDeltaPct, setConsumptionDeltaPct] = useState<number>(25);
  const [productionDeltaPct, setProductionDeltaPct] = useState<number>(15);
  const [delayMonths, setDelayMonths] = useState<number>(1);
  const [fxShockPct, setFxShockPct] = useState<number>(10);
  const [simResult, setSimResult] = useState<Row | null>(null);
  const [saveOpen, setSaveOpen] = useState(false);
  const [saveName, setSaveName] = useState('');

  // Tab 3 state
  const [savedList, setSavedList] = useState<Row[]>([]);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [selectedScenario, setSelectedScenario] = useState<Row | null>(null);
  const [shareNote, setShareNote] = useState('');

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const loadExposure = async () => {
    setLoading(true);
    setErr(null);
    try {
      const data = await v1Api.forecastWorkspaceExposure({
        period: c.period,
        country,
        currency,
        horizon_months: horizon,
        impact_type: impactType,
        search: appliedSearch,
      });
      setExposureData(data);
    } catch (e: any) {
      setErr(e?.message || 'Failed to load exposure forecast.');
    } finally {
      setLoading(false);
    }
  };

  const loadSimulatorBaselines = async () => {
    try {
      const data = await v1Api.forecastWorkspaceBaselines({ period: c.period, country, currency });
      setBaselines(data);
      if (data.materials?.length && !matId) {
        setMatId(data.materials[0].material_id);
        setProposedMarkup(Math.round(Number(data.materials[0].current_markup_pct || 20) + 30));
      }
      if (data.products?.length && !prodId) setProdId(data.products[0].product_id);
      if (data.routes?.length && !routeId) setRouteId(data.routes[0].route_id);
    } catch {
      // handled cleanly by form defaults
    }
  };

  const loadSaved = async () => {
    try {
      const data = await v1Api.forecastWorkspaceScenarios({ period: c.period, country });
      setSavedList(data.scenarios || []);
    } catch (e: any) {
      setErr(e?.message || 'Failed to load saved scenarios.');
    }
  };

  useEffect(() => {
    if (activeTab === 0) loadExposure();
    if (activeTab === 1) loadSimulatorBaselines();
    if (activeTab === 2) loadSaved();
  }, [activeTab, c.period, country, currency, horizon, impactType, appliedSearch]);

  const activeMat = useMemo(
    () => (baselines?.materials || []).find((m: Row) => m.material_id === matId) || baselines?.materials?.[0] || null,
    [baselines, matId]
  );

  const handleRunSimulation = async () => {
    setBusy(true);
    setErr(null);
    setBanner(null);
    try {
      const res = await v1Api.forecastWorkspaceSimulate({
        scenario_type: scenType,
        period: c.period,
        country,
        currency,
        material_id: matId || undefined,
        product_id: prodId || undefined,
        route_id: routeId || undefined,
        horizon_months: scenHorizon,
        proposed_markup_pct: scenType === 'MARKUP_CHANGE' ? proposedMarkup : undefined,
        cost_delta_pct: scenType === 'RM_COST_CHANGE' ? costDeltaPct : 0,
        demand_delta_pct: scenType === 'DEMAND_CHANGE' ? demandDeltaPct : 0,
        consumption_delta_pct: scenType === 'CONSUMPTION_CHANGE' ? consumptionDeltaPct : 0,
        production_delta_pct: scenType === 'PRODUCTION_CHANGE' ? productionDeltaPct : 0,
        delay_months: scenType === 'SHIPMENT_DELAY' ? delayMonths : 0,
        fx_shock_pct: scenType === 'CURRENCY_CHANGE' ? fxShockPct : 0,
      });
      setSimResult(res);
    } catch (e: any) {
      setErr(e?.message || 'Simulation failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleSaveScenario = async () => {
    if (!simResult || !saveName.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      const out = await v1Api.forecastWorkspaceSaveScenario({ name: saveName.trim(), simulation: simResult });
      setSavedList(out.scenarios || []);
      setSaveOpen(false);
      setSaveName('');
      setBanner('Scenario saved to your isolated planning repository.');
      c.navigate('forecast', 2);
    } catch (e: any) {
      setErr(e?.message || 'Could not save scenario.');
    } finally {
      setBusy(false);
    }
  };

  const handleScenarioAction = async (scenarioId: string, action: 'SHARE' | 'REFRESH' | 'ARCHIVE') => {
    setBusy(true);
    setErr(null);
    try {
      const out = await v1Api.forecastWorkspaceActScenario(scenarioId, { action, note: shareNote });
      setSavedList(out.scenarios || []);
      setSelectedScenario(null);
      setShareNote('');
      setBanner(
        action === 'SHARE'
          ? 'Recommendation shared with Finance Controller (policies and ledgers remain unchanged).'
          : action === 'REFRESH'
          ? 'Created refreshed scenario version using current baseline without overwriting original.'
          : 'Scenario archived.'
      );
    } catch (e: any) {
      setErr(e?.message || 'Scenario action failed.');
    } finally {
      setBusy(false);
    }
  };

  const duplicateIntoSimulator = (scn: Row) => {
    const a = scn.assumptions || {};
    setScenType(scn.scenario_type || 'MARKUP_CHANGE');
    if (a.material_id) setMatId(a.material_id);
    if (a.product_id) setProdId(a.product_id);
    if (a.route_id) setRouteId(a.route_id);
    if (a.horizon_months) setScenHorizon(Number(a.horizon_months));
    if (a.proposed_markup_pct != null) setProposedMarkup(Number(a.proposed_markup_pct));
    if (a.cost_delta_pct != null) setCostDeltaPct(Number(a.cost_delta_pct));
    if (a.demand_delta_pct != null) setDemandDeltaPct(Number(a.demand_delta_pct));
    if (a.consumption_delta_pct != null) setConsumptionDeltaPct(Number(a.consumption_delta_pct));
    if (a.production_delta_pct != null) setProductionDeltaPct(Number(a.production_delta_pct));
    if (a.delay_months != null) setDelayMonths(Number(a.delay_months));
    if (a.fx_shock_pct != null) setFxShockPct(Number(a.fx_shock_pct));
    setSelectedScenario(null);
    setSimResult(null);
    c.navigate('forecast', 1);
  };

  const toggleCompare = (id: string) => {
    setCompareIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id].slice(-3)));
  };

  const comparedScenarios = savedList.filter((s) => compareIds.includes(s.scenario_id));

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
      {/* TAB 1: EXPOSURE FORECAST                                              */}
      {/* ==================================================================== */}
      {activeTab === 0 && (
        <div className="space-y-4">
          {/* Compact Local Controls */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <div className="inline-flex rounded-md border border-stone-200 bg-white p-0.5 text-[13px]">
                {[3, 6, 12].map((h) => (
                  <button
                    key={h}
                    type="button"
                    onClick={() => setHorizon(h)}
                    className={`rounded px-3 py-1 font-medium ${
                      horizon === h ? 'bg-[#711c3a] text-white' : 'text-slate-700 hover:bg-stone-50'
                    }`}
                  >
                    Next {h} months
                  </button>
                ))}
              </div>
              <select
                aria-label="Impact type"
                className={input + ' text-[13px] py-1.5'}
                value={impactType}
                onChange={(e) => setImpactType(e.target.value)}
              >
                <option value="ALL">All TP exposure</option>
                <option value="COGS">Standard COGS realization</option>
                <option value="INVENTORY">Inventory SOH release</option>
                <option value="VARIANCE">Manufacturing variance</option>
              </select>
            </div>
            <form
              className="flex items-center gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                setAppliedSearch(searchTerm);
              }}
            >
              <input
                type="search"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Filter material or product"
                className={input + ' text-[13px] py-1.5 w-52'}
              />
              {appliedSearch && (
                <button
                  type="button"
                  className="text-xs font-medium text-[#711c3a] hover:underline"
                  onClick={() => {
                    setSearchTerm('');
                    setAppliedSearch('');
                  }}
                >
                  Clear
                </button>
              )}
            </form>
          </div>

          {loading && !exposureData ? (
            <section className={panel}>
              <p className="text-[14px] text-slate-600">Running leak-free exposure forecast and timing curve…</p>
            </section>
          ) : exposureData ? (
            <>
              {/* Priority 1 & 2 Hero + 3 KPIs */}
              <section className={panel}>
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="space-y-1 max-w-2xl">
                    <span className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                      Next {horizon} months · {country === 'ALL' ? 'All authorized entities' : country} · {currency}
                    </span>
                    <h2 className="text-[26px] font-bold tracking-tight text-slate-900">
                      {exposureData.headline?.title}
                    </h2>
                    <p className="text-[14px] text-slate-600">{exposureData.headline?.subtitle}</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 rounded-md border border-[#e7d6dc] bg-[#faf5f7] px-3 py-1.5 text-[13px] font-medium text-[#711c3a] hover:bg-[#f3e6eb]"
                      onClick={() => setShowAiForecast((v) => !v)}
                    >
                      <Sparkles className="h-3.5 w-3.5" /> Forecast brief
                    </button>
                    <button type="button" className={primary} onClick={() => c.navigate('forecast', 1)}>
                      Simulate alternative →
                    </button>
                  </div>
                </div>

                {showAiForecast && (
                  <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-3.5 text-[13px] text-slate-700 space-y-1">
                    <p className="font-semibold text-[#711c3a]">Exposure Forecast Explanation</p>
                    <p>{exposureData.ai_guidance?.what_detected}</p>
                    <p>{exposureData.ai_guidance?.why_matters}</p>
                    <p className="text-[12px] text-slate-500">{exposureData.data_sufficiency?.synthetic_disclosure}</p>
                  </div>
                )}

                {!exposureData.data_sufficiency?.sufficient ? (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-[13px] text-amber-950">
                    <strong>Forecast unavailable for selected filter:</strong> {exposureData.data_sufficiency?.message}
                  </div>
                ) : (
                  <>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-3 border-t border-stone-100">
                      <div>
                        <span className="text-[12px] text-slate-500 block">Expected {horizon}-month P&amp;L impact</span>
                        <span className="text-[24px] font-bold tabular-nums text-slate-900">
                          {fmtCurr(exposureData.headline?.expected_horizon_pnl_impact, currency)}
                        </span>
                      </div>
                      <div>
                        <span className="text-[12px] text-slate-500 block">Peak impact period</span>
                        <span className="text-[24px] font-bold text-[#711c3a]">
                          {exposureData.headline?.peak_impact_period}
                        </span>
                      </div>
                      <div>
                        <span className="text-[12px] text-slate-500 block">Remaining exposure after horizon</span>
                        <span className="text-[24px] font-bold tabular-nums text-slate-900">
                          {fmtCurr(exposureData.headline?.remaining_exposure_after, currency)}
                        </span>
                      </div>
                    </div>

                    {/* Primary Chart */}
                    <div className="pt-3 border-t border-stone-100">
                      <h3 className="text-[16px] font-semibold text-slate-900 mb-2">Expected monthly TP impact</h3>
                      <ForecastChart series={exposureData.series || []} currency={currency} />
                    </div>
                  </>
                )}
              </section>

              {/* Forecast Impact Lifecycle Timing + Main Drivers */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <section className={panel}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="text-[18px] font-semibold text-slate-900">Exposure realization timing</h3>
                      <p className="text-[12px] text-slate-500">
                        Starting existing exposure: <strong>{fmtCurr(exposureData.realization_lifecycle?.starting_exposure, currency)}</strong>
                        {exposureData.realization_lifecycle?.estimated_dio_days
                          ? ` · Est. DIO ${exposureData.realization_lifecycle.estimated_dio_days} days`
                          : ''}
                      </p>
                    </div>
                    <div className="inline-flex rounded-md border border-stone-200 bg-stone-50 p-0.5 text-[12px]">
                      {(['FAST', 'EXPECTED', 'SLOW'] as const).map((m) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => setTimingMode(m)}
                          className={`rounded px-2.5 py-1 font-medium ${
                            timingMode === m ? 'bg-white text-[#711c3a] shadow-sm' : 'text-slate-600'
                          }`}
                        >
                          {m.charAt(0) + m.slice(1).toLowerCase()}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="divide-y divide-stone-100">
                    {(exposureData.realization_lifecycle?.patterns?.[timingMode] || []).slice(0, 6).map((pt: Row) => (
                      <div key={pt.period} className="py-2 flex items-center justify-between text-[13px]">
                        <span className="font-medium text-slate-800">
                          Month {pt.month_num} ({pt.label})
                        </span>
                        <span className="tabular-nums font-semibold text-slate-900">
                          {fmtCurr(pt.amount, currency)} <span className="text-[11px] font-normal text-slate-500">({pt.share_pct}%)</span>
                        </span>
                      </div>
                    ))}
                  </div>
                </section>

                <section className={panel}>
                  <h3 className="text-[18px] font-semibold text-slate-900">Main exposure drivers</h3>
                  <div className="divide-y divide-stone-100">
                    {(exposureData.drivers || []).map((drv: Row) => (
                      <div key={drv.id} className="py-2.5 flex items-center justify-between gap-3">
                        <div className="min-w-0">
                          <p className="text-[14px] font-semibold text-slate-900">{drv.name}</p>
                          <p className="text-[12px] text-slate-500">
                            {drv.kind} · {drv.reason}
                          </p>
                        </div>
                        <div className="text-right shrink-0">
                          <span className="text-[14px] font-bold tabular-nums text-slate-900 block">
                            {fmtCurr(drv.exposure_amount, currency)}
                          </span>
                          <button
                            type="button"
                            className="text-[12px] font-semibold text-[#711c3a] hover:underline"
                            onClick={() => c.navigate(drv.target_page, drv.target_tab ?? 0)}
                          >
                            Inspect →
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                </section>
              </div>

              {/* Progressive Disclosure: Model Validation & Assumptions */}
              <Expand title="Model validation, backtesting & assumptions">
                <Fields
                  values={{
                    'Selected model': exposureData.model_evidence?.model_selected || 'Unavailable',
                    'Backtest windows': `${exposureData.model_evidence?.backtest_windows ?? 0} expanding leak-free windows`,
                    'Synthetic disclosure': exposureData.data_sufficiency?.synthetic_disclosure,
                    Assumptions: (exposureData.model_evidence?.assumptions || []).join(' '),
                  }}
                />
                {(exposureData.model_evidence?.leaderboard || []).length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full text-left text-[12px]">
                      <thead className="bg-stone-50 text-slate-600">
                        <tr>
                          <th className="px-3 py-1.5">Model</th>
                          <th className="px-3 py-1.5 text-right">WAPE %</th>
                          <th className="px-3 py-1.5 text-right">MAE</th>
                          <th className="px-3 py-1.5 text-right">RMSE</th>
                          <th className="px-3 py-1.5 text-right">Bias</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-stone-100 tabular-nums">
                        {exposureData.model_evidence.leaderboard.map((m: Row) => (
                          <tr key={m.model_name}>
                            <td className="px-3 py-1.5 font-mono">{m.model_name}</td>
                            <td className="px-3 py-1.5 text-right">{m.wape_pct}%</td>
                            <td className="px-3 py-1.5 text-right">{m.mae}</td>
                            <td className="px-3 py-1.5 text-right">{m.rmse}</td>
                            <td className="px-3 py-1.5 text-right">{m.mean_bias}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Expand>
            </>
          ) : null}
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 2: SCENARIO SIMULATOR                                             */}
      {/* ==================================================================== */}
      {activeTab === 1 && (
        <div className="space-y-4">
          <section className={panel}>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-[22px] font-bold tracking-tight text-slate-900">What do you want to explore?</h2>
                <p className="mt-1 text-[13px] text-slate-600">
                  Scenario assumption only — official pricing policies, purchase orders, and financial ledgers remain unchanged.
                </p>
              </div>
              <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                Isolated sandbox
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
              <label className="block text-[13px]">
                <span className="font-medium text-slate-700">Scenario type</span>
                <select
                  className={input + ' w-full mt-1'}
                  value={scenType}
                  onChange={(e) => {
                    setScenType(e.target.value);
                    setSimResult(null);
                  }}
                >
                  {(baselines?.scenario_types || []).map((st: Row) => (
                    <option key={st.code} value={st.code}>
                      {st.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="block text-[13px]">
                <span className="font-medium text-slate-700">Evaluation horizon</span>
                <select
                  className={input + ' w-full mt-1'}
                  value={scenHorizon}
                  onChange={(e) => setScenHorizon(Number(e.target.value))}
                >
                  <option value={3}>Next 3 months</option>
                  <option value={6}>Next 6 months</option>
                  <option value={12}>Next 12 months</option>
                </select>
              </label>
            </div>

            {/* Progressive disclosure: only show controls relevant to selected scenario_type */}
            {['MARKUP_CHANGE', 'RM_COST_CHANGE', 'CONSUMPTION_CHANGE', 'SHIPMENT_DELAY', 'SOURCING_CHANGE'].includes(scenType) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-stone-100">
                <label className="block text-[13px]">
                  <span className="font-medium text-slate-700">Select material</span>
                  <select
                    className={input + ' w-full mt-1'}
                    value={matId}
                    onChange={(e) => {
                      const nextId = e.target.value;
                      setMatId(nextId);
                      const found = (baselines?.materials || []).find((m: Row) => m.material_id === nextId);
                      if (found) setProposedMarkup(Math.round(Number(found.current_markup_pct || 20) + 30));
                    }}
                  >
                    {(baselines?.materials || []).map((m: Row) => (
                      <option key={m.material_id} value={m.material_id}>
                        {m.name} ({m.seller_entity} → {m.buyer_entity})
                      </option>
                    ))}
                  </select>
                </label>

                {scenType === 'MARKUP_CHANGE' && (
                  <label className="block text-[13px]">
                    <span className="font-medium text-slate-700">Proposed markup (%): {proposedMarkup}%</span>
                    <input
                      type="range"
                      min={0}
                      max={100}
                      step={5}
                      value={proposedMarkup}
                      onChange={(e) => setProposedMarkup(Number(e.target.value))}
                      className="w-full mt-2 accent-[#711c3a]"
                    />
                  </label>
                )}

                {scenType === 'RM_COST_CHANGE' && (
                  <label className="block text-[13px]">
                    <span className="font-medium text-slate-700">Supplier cost change (%): {costDeltaPct > 0 ? `+${costDeltaPct}` : costDeltaPct}%</span>
                    <input
                      type="range"
                      min={-30}
                      max={50}
                      step={5}
                      value={costDeltaPct}
                      onChange={(e) => setCostDeltaPct(Number(e.target.value))}
                      className="w-full mt-2 accent-[#711c3a]"
                    />
                  </label>
                )}

                {scenType === 'CONSUMPTION_CHANGE' && (
                  <label className="block text-[13px]">
                    <span className="font-medium text-slate-700">Consumption speed change (%): {consumptionDeltaPct > 0 ? `+${consumptionDeltaPct}` : consumptionDeltaPct}%</span>
                    <input
                      type="range"
                      min={-40}
                      max={60}
                      step={5}
                      value={consumptionDeltaPct}
                      onChange={(e) => setConsumptionDeltaPct(Number(e.target.value))}
                      className="w-full mt-2 accent-[#711c3a]"
                    />
                  </label>
                )}

                {scenType === 'SHIPMENT_DELAY' && (
                  <label className="block text-[13px]">
                    <span className="font-medium text-slate-700">Delay duration</span>
                    <select className={input + ' w-full mt-1'} value={delayMonths} onChange={(e) => setDelayMonths(Number(e.target.value))}>
                      <option value={1}>1 month delay</option>
                      <option value={2}>2 months delay</option>
                      <option value={3}>3 months delay</option>
                    </select>
                  </label>
                )}

                {scenType === 'SOURCING_CHANGE' && (
                  <label className="block text-[13px]">
                    <span className="font-medium text-slate-700">Alternative supplier route</span>
                    <select className={input + ' w-full mt-1'} value={routeId} onChange={(e) => setRouteId(e.target.value)}>
                      {(baselines?.routes || []).map((r: Row) => (
                        <option key={r.route_id} value={r.route_id}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
            )}

            {['DEMAND_CHANGE', 'PRODUCTION_CHANGE'].includes(scenType) && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-stone-100">
                <label className="block text-[13px]">
                  <span className="font-medium text-slate-700">Select finished product</span>
                  <select className={input + ' w-full mt-1'} value={prodId} onChange={(e) => setProdId(e.target.value)}>
                    {(baselines?.products || []).map((p: Row) => (
                      <option key={p.product_id} value={p.product_id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="block text-[13px]">
                  <span className="font-medium text-slate-700">
                    {scenType === 'DEMAND_CHANGE' ? 'Demand change' : 'Production volume change'} (%):{' '}
                    {scenType === 'DEMAND_CHANGE' ? `${demandDeltaPct > 0 ? `+${demandDeltaPct}` : demandDeltaPct}%` : `${productionDeltaPct > 0 ? `+${productionDeltaPct}` : productionDeltaPct}%`}
                  </span>
                  <input
                    type="range"
                    min={-40}
                    max={60}
                    step={5}
                    value={scenType === 'DEMAND_CHANGE' ? demandDeltaPct : productionDeltaPct}
                    onChange={(e) =>
                      scenType === 'DEMAND_CHANGE'
                        ? setDemandDeltaPct(Number(e.target.value))
                        : setProductionDeltaPct(Number(e.target.value))
                    }
                    className="w-full mt-2 accent-[#711c3a]"
                  />
                </label>
              </div>
            )}

            {scenType === 'CURRENCY_CHANGE' && (
              <div className="pt-2 border-t border-stone-100 max-w-md">
                <label className="block text-[13px]">
                  <span className="font-medium text-slate-700">Exchange rate movement (%): {fxShockPct > 0 ? `+${fxShockPct}` : fxShockPct}%</span>
                  <input
                    type="range"
                    min={-25}
                    max={25}
                    step={5}
                    value={fxShockPct}
                    onChange={(e) => setFxShockPct(Number(e.target.value))}
                    className="w-full mt-2 accent-[#711c3a]"
                  />
                </label>
              </div>
            )}

            {/* Existing baseline context */}
            {activeMat && ['MARKUP_CHANGE', 'RM_COST_CHANGE'].includes(scenType) && (
              <div className="grid grid-cols-3 gap-4 rounded-lg border border-stone-200 bg-stone-50 p-3 text-[13px]">
                <div>
                  <span className="text-slate-500 block text-[11px]">Underlying material cost</span>
                  <strong className="tabular-nums text-slate-900">{fmtCurr(activeMat.underlying_cost_per_kg, currency)}/kg</strong>
                </div>
                <div>
                  <span className="text-slate-500 block text-[11px]">Current markup</span>
                  <strong className="tabular-nums text-slate-900">{activeMat.current_markup_pct}%</strong>
                </div>
                <div>
                  <span className="text-slate-500 block text-[11px]">Current transfer price</span>
                  <strong className="tabular-nums text-slate-900">{fmtCurr(activeMat.current_transfer_price, currency)}/kg</strong>
                </div>
              </div>
            )}

            <div className="flex flex-wrap gap-2 pt-2">
              <button type="button" className={primary} disabled={busy} onClick={handleRunSimulation}>
                <Sliders className="h-4 w-4 inline mr-1" /> {busy ? 'Simulating…' : 'Run simulation →'}
              </button>
            </div>
          </section>

          {/* Simulation Results: Baseline vs Scenario */}
          {simResult && (
            <section className={panel}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <span className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                    Scenario comparison · {simResult.scenario_label}
                  </span>
                  <h3 className="mt-1 text-[22px] font-bold tracking-tight text-slate-900">
                    {simResult.assumption_label}
                  </h3>
                  <p className="text-[13px] text-slate-600">
                    {simResult.target?.material_name || simResult.target?.product_name} · {simResult.target?.seller_entity} → {simResult.target?.buyer_entity}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button type="button" className={primary} onClick={() => setSaveOpen(true)}>
                    Save scenario
                  </button>
                  {simResult.next_recommendations?.recommend_optimization && (
                    <button type="button" className={secondary} onClick={() => c.navigate('optimization', 0)}>
                      Open Flow Optimization →
                    </button>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-3 border-t border-stone-100">
                <div className="rounded-lg border border-stone-200 p-4">
                  <span className="text-[12px] text-slate-500 block">Baseline</span>
                  <span className="text-[24px] font-bold tabular-nums text-slate-900">
                    {simResult.baseline_summary?.unit_value} {simResult.baseline_summary?.unit_label}
                  </span>
                </div>
                <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-4">
                  <span className="text-[12px] text-[#711c3a] block">Scenario</span>
                  <span className="text-[24px] font-bold tabular-nums text-[#711c3a]">
                    {simResult.scenario_summary?.unit_value} {simResult.scenario_summary?.unit_label}
                  </span>
                </div>
              </div>

              {/* Expected consequences */}
              <div className="space-y-2">
                <h4 className="text-[15px] font-semibold text-slate-900">Expected consequences</h4>
                <div className="divide-y divide-stone-100 border-y border-stone-100">
                  {(simResult.consequences || []).map((con: Row) => (
                    <div key={con.title} className="py-2.5 flex flex-wrap items-center justify-between gap-2 text-[13px]">
                      <div>
                        <p className="font-semibold text-slate-900">{con.title}</p>
                        <p className="text-[12px] text-slate-500">
                          {con.scope} · {con.note}
                        </p>
                      </div>
                      <span className="font-bold tabular-nums text-slate-900">{con.value}</span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Entity & Downstream Financial Propagation */}
              <Expand title="Country profit redistribution & downstream effects">
                <Fields
                  values={{
                    'Procurement spend delta': fmtCurr(simResult.scenario_summary?.procurement_delta, currency),
                    'Manufacturing variance impact': fmtCurr(simResult.scenario_summary?.variance_delta, currency),
                    'Expected COGS delta': fmtCurr(simResult.scenario_summary?.cogs_delta, currency),
                    'Remaining SOH exposure delta': fmtCurr(simResult.scenario_summary?.inventory_delta, currency),
                    'Supplying entity profit shift': fmtCurr(simResult.scenario_summary?.seller_profit_delta, currency),
                    'Receiving entity profit shift': fmtCurr(simResult.scenario_summary?.buyer_profit_delta, currency),
                    'Group pre-tax delta': fmtCurr(simResult.scenario_summary?.group_pretax_delta, currency),
                    'Estimated after-tax effect': fmtCurr(simResult.scenario_summary?.after_tax_delta, currency),
                    'Affected finished products': (simResult.target?.affected_products || []).join(', ') || 'Portfolio-wide',
                  }}
                />
              </Expand>

              {saveOpen && (
                <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3 text-[13px]">
                  <p className="font-semibold text-slate-900">Save scenario snapshot</p>
                  <input
                    type="text"
                    className={input + ' w-full'}
                    value={saveName}
                    onChange={(e) => setSaveName(e.target.value)}
                    placeholder="e.g., Orange Oil markup revision (20% to 50%)"
                  />
                  <div className="flex gap-2">
                    <button type="button" className={primary} disabled={busy || !saveName.trim()} onClick={handleSaveScenario}>
                      Confirm save
                    </button>
                    <button type="button" className={secondary} onClick={() => setSaveOpen(false)}>
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 3: SAVED SCENARIOS                                                */}
      {/* ==================================================================== */}
      {activeTab === 2 && (
        <div className="space-y-4">
          <section className={panel}>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-[20px] font-semibold text-slate-900">Saved Scenarios</h2>
                <p className="text-[13px] text-slate-600">
                  Saved simulations preserve their original baseline. Controller recommendations do not authorize policy or ledger changes.
                </p>
              </div>
              <button type="button" className={primary} onClick={() => c.navigate('forecast', 1)}>
                <Plus className="h-4 w-4 inline mr-1" /> New scenario
              </button>
            </div>

            {savedList.length === 0 ? (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-5 text-[14px] text-slate-700">
                No saved scenarios for {c.period} yet. Run a simulation in <strong>Scenario Simulator</strong> and save it here to compare alternatives.
              </div>
            ) : (
              <div className="divide-y divide-stone-100">
                {savedList.map((scn) => (
                  <div key={scn.scenario_id} className="py-3.5 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-start gap-3 min-w-0">
                      <input
                        type="checkbox"
                        aria-label={`Compare ${scn.name}`}
                        checked={compareIds.includes(scn.scenario_id)}
                        onChange={() => toggleCompare(scn.scenario_id)}
                        className="mt-1 h-4 w-4 accent-[#711c3a]"
                      />
                      <div className="min-w-0 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <p className="text-[15px] font-semibold text-slate-900">{scn.name}</p>
                          <span className="rounded-full bg-stone-100 px-2 py-0.5 text-[11px] font-semibold text-slate-700">
                            {scn.status === 'SHARED' ? 'Shared with Controller' : 'Saved'}
                          </span>
                          {scn.is_stale_baseline && (
                            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-800 border border-amber-200">
                              Baseline changed
                            </span>
                          )}
                        </div>
                        <p className="text-[12px] text-slate-500">
                          {scn.assumption_label} · {scn.material_name || scn.product_name || scn.country} · COGS delta:{' '}
                          <strong className="text-slate-700">{fmtCurr(scn.scenario_summary?.cogs_delta, scn.currency)}</strong>
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="text-[13px] font-semibold text-[#711c3a] hover:underline shrink-0"
                      onClick={() => setSelectedScenario(scn)}
                    >
                      View scenario →
                    </button>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Side-by-side Scenario Comparison */}
          {comparedScenarios.length >= 2 && (
            <section className={panel}>
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-[18px] font-semibold text-slate-900 flex items-center gap-2">
                  <GitCompare className="h-4 w-4 text-[#711c3a]" /> Side-by-side scenario comparison
                </h3>
                <button type="button" className="text-xs font-medium text-[#711c3a] hover:underline" onClick={() => setCompareIds([])}>
                  Clear selection
                </button>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left text-[13px]">
                  <thead className="bg-stone-50 text-slate-600">
                    <tr>
                      <th className="px-3 py-2">Metric</th>
                      {comparedScenarios.map((cs) => (
                        <th key={cs.scenario_id} className="px-3 py-2">{cs.name}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100 tabular-nums">
                    <tr>
                      <td className="px-3 py-2 text-slate-600">Assumption</td>
                      {comparedScenarios.map((cs) => (
                        <td key={cs.scenario_id} className="px-3 py-2 font-medium">{cs.assumption_label}</td>
                      ))}
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-slate-600">Procurement delta</td>
                      {comparedScenarios.map((cs) => (
                        <td key={cs.scenario_id} className="px-3 py-2">{fmtCurr(cs.scenario_summary?.procurement_delta, cs.currency)}</td>
                      ))}
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-slate-600">Expected COGS impact</td>
                      {comparedScenarios.map((cs) => (
                        <td key={cs.scenario_id} className="px-3 py-2 font-semibold text-[#711c3a]">{fmtCurr(cs.scenario_summary?.cogs_delta, cs.currency)}</td>
                      ))}
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-slate-600">Remaining SOH delta</td>
                      {comparedScenarios.map((cs) => (
                        <td key={cs.scenario_id} className="px-3 py-2">{fmtCurr(cs.scenario_summary?.inventory_delta, cs.currency)}</td>
                      ))}
                    </tr>
                    <tr>
                      <td className="px-3 py-2 text-slate-600">Group pre-tax impact</td>
                      {comparedScenarios.map((cs) => (
                        <td key={cs.scenario_id} className="px-3 py-2">{fmtCurr(cs.scenario_summary?.group_pretax_delta, cs.currency)}</td>
                      ))}
                    </tr>
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </div>
      )}

      {/* ==================================================================== */}
      {/* SAVED SCENARIO DETAIL & GOVERNANCE DRAWER                             */}
      {/* ==================================================================== */}
      {selectedScenario && (
        <Drawer title={selectedScenario.name} close={() => setSelectedScenario(null)}>
          <div className="space-y-4">
            {selectedScenario.is_stale_baseline && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-[13px] text-amber-950">
                Underlying source data changed since this scenario was created. Original baseline remains preserved; click <strong>Refresh with new baseline</strong> to generate a new version.
              </div>
            )}

            <Fields
              values={{
                'Scenario type': selectedScenario.scenario_label,
                Assumption: selectedScenario.assumption_label,
                'Baseline unit': `${selectedScenario.baseline_summary?.unit_value} ${selectedScenario.baseline_summary?.unit_label}`,
                'Scenario unit': `${selectedScenario.scenario_summary?.unit_value} ${selectedScenario.scenario_summary?.unit_label}`,
                'Procurement delta': fmtCurr(selectedScenario.scenario_summary?.procurement_delta, selectedScenario.currency),
                'COGS impact': fmtCurr(selectedScenario.scenario_summary?.cogs_delta, selectedScenario.currency),
                'Remaining SOH delta': fmtCurr(selectedScenario.scenario_summary?.inventory_delta, selectedScenario.currency),
                'Group pre-tax delta': fmtCurr(selectedScenario.scenario_summary?.group_pretax_delta, selectedScenario.currency),
                'Controller status': selectedScenario.shared_with_controller
                  ? `Shared (${selectedScenario.controller_note || 'Pending review'})`
                  : 'Not shared',
              }}
            />

            <div className="rounded-lg border border-stone-200 bg-stone-50 p-3.5 space-y-2 text-[13px]">
              <p className="font-semibold text-slate-900">Share finding with Finance Controller</p>
              <p className="text-[12px] text-slate-600">
                Controller review of a scenario does not authorize a new markup policy, supplier change, or ledger posting.
              </p>
              <input
                type="text"
                className={input + ' w-full'}
                value={shareNote}
                onChange={(e) => setShareNote(e.target.value)}
                placeholder="Recommendation note for Finance Controller"
              />
              <div className="flex flex-wrap gap-2 pt-1">
                <button
                  type="button"
                  className={primary}
                  disabled={busy}
                  onClick={() => handleScenarioAction(selectedScenario.scenario_id, 'SHARE')}
                >
                  <Send className="h-3.5 w-3.5 inline mr-1" /> Share with Controller
                </button>
                <button
                  type="button"
                  className={secondary}
                  disabled={busy}
                  onClick={() => duplicateIntoSimulator(selectedScenario)}
                >
                  <Copy className="h-3.5 w-3.5 inline mr-1" /> Duplicate &amp; modify
                </button>
                <button
                  type="button"
                  className={secondary}
                  disabled={busy}
                  onClick={() => handleScenarioAction(selectedScenario.scenario_id, 'REFRESH')}
                >
                  <RefreshCw className="h-3.5 w-3.5 inline mr-1" /> Refresh baseline
                </button>
                <button
                  type="button"
                  className={secondary}
                  disabled={busy}
                  onClick={() => handleScenarioAction(selectedScenario.scenario_id, 'ARCHIVE')}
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
