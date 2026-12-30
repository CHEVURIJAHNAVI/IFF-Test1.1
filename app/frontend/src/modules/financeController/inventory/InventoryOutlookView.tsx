import React, { useEffect, useState } from 'react';
import { AlertTriangle, ArrowRight, ChevronDown, Route, SlidersHorizontal, TrendingUp } from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { money, panel, primary, secondary, type Row } from '../shared';

export function InventoryOutlookView({
  period,
  country,
  currency,
  initialMaterialIpc,
  onInspectMaterial,
  onInspectOrder,
}: {
  period: string;
  country: string;
  currency: string;
  initialMaterialIpc?: string;
  onInspectMaterial: (ipc: string, plantId?: string) => void;
  onInspectOrder: (orderId: string) => void;
}) {
  const [outlook, setOutlook] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  // Movement & Destination + Lot Profitability Outlook state
  const [selectedMat, setSelectedMat] = useState(initialMaterialIpc || '');
  const [destData, setDestData] = useState<Row | null>(null);
  const [destMode, setDestMode] = useState<'EXPECTED' | 'ACTUAL' | 'CONFIRMED'>('EXPECTED');
  const [expandedDest, setExpandedDest] = useState<string | null>('INTERNAL_MANUFACTURING');
  const [profForecast, setProfForecast] = useState<Row | null>(null);

  // What-if simulator state (collapsed by default)
  const [simOpen, setSimOpen] = useState(false);
  const [consMult, setConsMult] = useState(1.0);
  const [demMult, setDemMult] = useState(1.0);
  const [leadDelta, setLeadDelta] = useState(0);
  const [gitDelay, setGitDelay] = useState(0);
  const [futureTpPct, setFutureTpPct] = useState(0);
  const [simResult, setSimResult] = useState<Row | null>(null);
  const [simLoading, setSimLoading] = useState(false);

  useEffect(() => {
    setLoading(true);
    setErr(null);
    setSimResult(null);
    Promise.all([
      v1Api.invOutlook({ period, country, currency }),
      v1Api.invProfitabilityForecast({ period, country, currency }).catch(() => null),
    ])
      .then(([res, pf]) => {
        setOutlook(res);
        setProfForecast(pf);
        const defaultMat = initialMaterialIpc || res.slow_turnover_contributors?.[0]?.ipc || 'DEMO-RM-025';
        setSelectedMat((prev) => prev || defaultMat);
      })
      .catch((e) => setErr(e?.message || 'Unable to load inventory exposure outlook'))
      .finally(() => setLoading(false));
  }, [period, country, currency]);

  useEffect(() => {
    if (initialMaterialIpc) setSelectedMat(initialMaterialIpc);
  }, [initialMaterialIpc]);

  useEffect(() => {
    if (!selectedMat) return;
    v1Api
      .invMaterialDestinations(selectedMat, { period, country, currency })
      .then((res) => setDestData(res))
      .catch(() => setDestData(null));
  }, [selectedMat, period, country, currency]);

  async function runSimulation() {
    setSimLoading(true);
    try {
      const res = await v1Api.invOutlookWhatIf({
        period,
        country,
        currency,
        consumption_multiplier: consMult,
        demand_multiplier: demMult,
        lead_time_delta_days: leadDelta,
        git_arrival_delay_days: gitDelay,
        future_tp_markup_pct: futureTpPct,
      });
      setSimResult(res);
    } catch (e: any) {
      setErr(e?.message || 'What-If simulation failed');
    } finally {
      setSimLoading(false);
    }
  }

  if (loading) return <section className={panel}><p className="text-xs text-muted">Loading inventory lifecycle and turnover exposure forecast…</p></section>;
  if (err) return <section className={panel}><p className="text-xs font-medium text-wine">{err}</p></section>;
  if (!outlook) return null;

  const fc = outlook.forecast_series || [];
  const maxVal = Math.max(
    1,
    ...fc.map((p: Row) => Math.max(Number(p.total_future_exposure_expected || 0), Number(p.existing_exposure_slower || 0)))
  );

  const matOptions: Array<{ ipc: string; label: string }> = Array.from(
    new Map<string, { ipc: string; label: string }>(
      (outlook.slow_turnover_contributors || []).map((c: Row) => [c.ipc, { ipc: c.ipc, label: `${c.ipc} · ${c.material_name}` }])
    ).values()
  );
  const activeDestBlock =
    destMode === 'ACTUAL'
      ? destData?.actual_movements
      : destMode === 'CONFIRMED'
      ? destData?.confirmed_allocations
      : destData?.expected_movements;
  const activeBuckets: Row[] = activeDestBlock?.buckets || [];
  const destColors = ['var(--color-wine, #711C3A)', '#a13f60', '#0f766e', '#64748b', '#cbd5e1'];

  return (
    <div className="space-y-4">
      {/* 0A. Inventory Movement & Destination Intelligence (Parts C & D) */}
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-medium text-ink flex items-center gap-1.5">
              <Route size={16} className="text-wine" /> Inventory Movement & Destination Intelligence
            </h2>
            <p className="text-xs text-muted">
              Track where current inventory is committed or expected to flow next, calculated using lot-specific cost & TP layers.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Select inventory material"
              value={selectedMat}
              onChange={(e) => setSelectedMat(e.target.value)}
              className="rounded-md border border-line bg-white px-2.5 py-1 text-xs text-ink"
            >
              {matOptions.map((m) => (
                <option key={m.ipc} value={m.ipc}>{m.label}</option>
              ))}
            </select>
            {selectedMat && (
              <button
                type="button"
                onClick={() => onInspectMaterial(selectedMat)}
                className="text-wine font-medium hover:underline"
              >
                Inspect Lots →
              </button>
            )}
          </div>
        </div>

        {destData && (
          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2">
              <div className="rounded border border-line bg-subtle p-2">
                <div className="text-muted">Available Stock</div>
                <div className="font-semibold tabular-nums">{destData.current_stock_summary?.available_qty} KG</div>
              </div>
              <div className="rounded border border-line bg-subtle p-2">
                <div className="text-muted">Inventory Value</div>
                <div className="font-semibold tabular-nums">{money(destData.current_stock_summary?.reported_inventory_value)}</div>
              </div>
              <div className="rounded border border-line bg-subtle p-2">
                <div className="text-muted">Incremental TP Exposure</div>
                <div className="font-semibold tabular-nums text-wine">{money(destData.current_stock_summary?.incremental_tp_exposure)}</div>
              </div>
              <div className="rounded border border-line bg-subtle p-2">
                <div className="text-muted">Confirmed Allocated</div>
                <div className="font-semibold tabular-nums">{destData.current_stock_summary?.confirmed_allocated_qty} KG</div>
              </div>
              <div className="rounded border border-line bg-subtle p-2">
                <div className="text-muted">Unallocated</div>
                <div className="font-semibold tabular-nums">{destData.current_stock_summary?.unallocated_qty} KG</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap gap-1">
                {[
                  ['EXPECTED', 'Expected Destinations (D27 / FIFO)'],
                  ['ACTUAL', `Actual ${period} Movements`],
                  ['CONFIRMED', 'Confirmed Order Reservations'],
                ].map(([id, lbl]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setDestMode(id as any)}
                    className={`rounded px-2.5 py-1 text-xs font-medium ${destMode === id ? 'bg-wine text-white' : 'border border-line bg-white text-ink hover:bg-subtle'}`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
              {activeDestBlock?.cohort_note && <span className="text-[11px] text-muted">{activeDestBlock.cohort_note}</span>}
            </div>

            {/* Segmented Horizontal Flow Bar */}
            <div className="flex h-6 w-full overflow-hidden rounded border border-line">
              {activeBuckets.map((b: Row, idx: number) =>
                Number(b.share_pct || 0) > 0 ? (
                  <div
                    key={b.destination_type}
                    style={{ width: `${b.share_pct}%`, background: destColors[idx % destColors.length] }}
                    title={`${b.label}: ${b.qty} KG (${b.share_pct}%)`}
                    className="flex items-center justify-center text-[10px] font-medium text-white px-1 truncate"
                  >
                    {b.share_pct >= 12 ? `${b.share_pct}%` : ''}
                  </div>
                ) : null
              )}
            </div>

            {/* Destination Buckets & Expandable Order Links */}
            <div className="divide-y divide-line border border-line rounded">
              {activeBuckets.map((b: Row) => {
                const isOpen = expandedDest === b.destination_type;
                const orders: Row[] = b.orders || [];
                return (
                  <div key={b.destination_type}>
                    <button
                      type="button"
                      onClick={() => setExpandedDest(isOpen ? null : b.destination_type)}
                      className="flex w-full flex-wrap items-center justify-between gap-2 px-3 py-2 text-left hover:bg-subtle"
                    >
                      <div>
                        <span className="font-medium text-ink">{b.label}</span>
                        <span className="ml-2 text-muted">({b.share_pct}%)</span>
                      </div>
                      <div className="flex items-center gap-4 tabular-nums">
                        <span>{b.qty} KG</span>
                        {b.allocated_tp_exposure != null && <span className="text-wine font-medium">{money(b.allocated_tp_exposure)} TP</span>}
                        <span className="text-wine text-[11px]">{orders.length ? `${orders.length} order(s) ▾` : b.unallocated_reason ? 'Note ▾' : '—'}</span>
                      </div>
                    </button>
                    {isOpen && (orders.length > 0 || b.unallocated_reason) && (
                      <div className="border-t border-line bg-subtle p-2.5 space-y-1.5">
                        {b.unallocated_reason && <p className="text-muted">{b.unallocated_reason}</p>}
                        {orders.length > 0 && (
                          <div className="divide-y divide-line bg-white border border-line rounded">
                            {orders.slice(0, 8).map((ord: Row) => (
                              <div key={ord.order_id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5">
                                <div>
                                  <span className="font-mono font-medium text-ink">{ord.order_id}</span>
                                  <span className="ml-2 text-muted">
                                    {ord.destination_product || ord.customer_id || ord.receiving_entity || ''} {ord.destination_country ? `(${ord.destination_country})` : ''}
                                  </span>
                                </div>
                                <div className="flex items-center gap-3 tabular-nums">
                                  <span>{ord.qty} KG</span>
                                  <span>{money(ord.allocated_cost || ord.revenue || ord.transfer_revenue)}</span>
                                  {ord.evidence_status !== 'ESTIMATED' ? (
                                    <button
                                      type="button"
                                      onClick={() => onInspectOrder(ord.order_id)}
                                      className="text-wine font-medium hover:underline whitespace-nowrap"
                                    >
                                      Inspect Order Lots →
                                    </button>
                                  ) : (
                                    <span className="rounded bg-subtle px-1.5 py-0.5 text-[10px] text-muted">ESTIMATED PLAN</span>
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* 0B. Product Profitability Forecast Outlook (Part I Section 33) */}
      {profForecast && !profForecast.insufficient_history && (profForecast.product_profitability_forecasts || []).length > 0 && (
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-medium text-ink flex items-center gap-1.5">
                <TrendingUp size={16} className="text-wine" /> Lot-Attributed Profitability Outlook ({profForecast.forecast_horizon})
              </h2>
              <p className="text-xs text-muted">{profForecast.note}</p>
            </div>
            <span className="rounded border border-line bg-subtle px-2 py-0.5 text-[11px] font-medium text-ink">
              Forecast Estimate
            </span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead>
                <tr className="border-b border-line text-muted">
                  <th className="py-1.5 pr-2">Finished Product</th>
                  <th className="py-1.5 pr-2 text-right">D27 Horizon Qty</th>
                  <th className="py-1.5 pr-2 text-right">Prior Margin %</th>
                  <th className="py-1.5 pr-2 text-right">Projected Lot Margin %</th>
                  <th className="py-1.5 pr-2 text-right">Spread</th>
                  <th className="py-1.5">Margin Driver</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {profForecast.product_profitability_forecasts.slice(0, 8).map((pf: Row) => (
                  <tr key={pf.fg_ipc} className="hover:bg-subtle">
                    <td className="py-1.5 pr-2 font-medium text-ink">{pf.fg_ipc} · {pf.material_name}</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{pf.expected_sales_qty} KG</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{pf.prior_period_margin_pct}%</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums font-medium text-wine">{pf.projected_lot_margin_pct}%</td>
                    <td className={`py-1.5 pr-2 text-right tabular-nums ${pf.margin_change_pts < 0 ? 'text-wine' : 'text-ok'}`}>
                      {pf.margin_change_pts > 0 ? `+${pf.margin_change_pts}` : pf.margin_change_pts} pts
                    </td>
                    <td className="py-1.5 text-muted">{pf.profitability_driver}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      {/* 1. Six-Stage Reconciled Product Lifecycle (Non-Additive) */}
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-medium text-ink">End-to-End Transfer Pricing Lifecycle</h2>
            <p className="text-xs text-muted">{outlook.non_additive_lifecycle_note}</p>
          </div>
          <span className="rounded border border-line bg-subtle px-2.5 py-1 text-xs font-medium text-ink">
            Non-Additive Checkpoints
          </span>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-2.5">
          {(outlook.lifecycle_stages || []).map((st: Row, idx: number) => (
            <div key={st.stage_id} className="relative rounded-lg border border-line bg-white p-3 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between text-[11px] text-muted">
                  <span>Stage {st.stage_no}</span>
                  <span>{st.metric_type === 'CLOSING_BALANCE' ? 'Stock' : 'Flow'}</span>
                </div>
                <div className="mt-1 font-medium text-xs text-ink">{st.label}</div>
              </div>
              <div className="mt-2 pt-2 border-t border-line">
                <div className="text-sm font-semibold tabular-nums text-wine">{money(st.tp_amount)}</div>
                <div className="text-[11px] text-muted tabular-nums">{st.qty} KG</div>
              </div>
              {idx < 5 && (
                <ArrowRight size={14} className="hidden lg:block absolute -right-3 top-1/2 -translate-y-1/2 text-muted bg-white rounded-full" />
              )}
            </div>
          ))}
        </div>
      </section>

      {/* 2. Exposure Runoff & Future Total Exposure Forecast */}
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-base font-medium text-ink">Unrealized TP Reserve Runoff & Future Exposure Outlook</h2>
            <p className="text-xs text-muted">
              {outlook.forecast_credibility?.message} · Aligned with COGS Phase 2 Est. Window:{' '}
              <strong>{outlook.shared_phase_transition_alignment?.estimated_phase2_window || 'Evaluating'}</strong>
            </p>
          </div>
          {outlook.forecast_credibility?.wape_pct != null && (
            <span className="rounded border border-line bg-subtle px-2.5 py-1 text-xs font-medium text-ok">
              Backtest WAPE: {outlook.forecast_credibility.wape_pct}% ({outlook.forecast_credibility.winning_backtest_model})
            </span>
          )}
        </div>

        {outlook.forecast_credibility?.insufficient_history ? (
          <div className="rounded-lg border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900 flex items-center gap-2">
            <AlertTriangle size={16} />
            <span>
              Forecast refused: fewer than 3 historical D22 periods available for reliable runoff modeling. Review actual aging positions below.
            </span>
          </div>
        ) : (
          <div className="space-y-3">
            {/* Simple visual trajectory bars comparing Expected Existing Runoff vs Total Future Exposure */}
            <div className="grid grid-cols-1 md:grid-cols-6 gap-2">
              {fc.map((pt: Row) => {
                const exPct = Math.round((Number(pt.existing_exposure_expected || 0) / maxVal) * 100);
                const totPct = Math.round((Number(pt.total_future_exposure_expected || 0) / maxVal) * 100);
                return (
                  <div key={pt.period} className="rounded border border-line bg-subtle p-2.5 text-xs space-y-1.5">
                    <div className="font-medium text-ink">{pt.period}</div>
                    <div className="space-y-1">
                      <div className="text-[10px] text-muted flex justify-between">
                        <span>Existing Runoff</span>
                        <span className="tabular-nums font-medium text-wine">{money(pt.existing_exposure_expected)}</span>
                      </div>
                      <div className="h-2 w-full rounded bg-white border border-line overflow-hidden">
                        <div className="h-full bg-wine" style={{ width: `${exPct}%` }} />
                      </div>
                      <div className="text-[10px] text-muted flex justify-between">
                        <span>Total Incl. New GIT/PO</span>
                        <span className="tabular-nums font-medium text-ink">{money(pt.total_future_exposure_expected)}</span>
                      </div>
                      <div className="h-2 w-full rounded bg-white border border-line overflow-hidden">
                        <div className="h-full bg-ink" style={{ width: `${totPct}%` }} />
                      </div>
                    </div>
                    <div className="text-[10px] text-muted pt-1 border-t border-line flex justify-between">
                      <span>Est. COGS Hit</span>
                      <span className="tabular-nums">{money(pt.projected_cogs_realization)}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </section>

      {/* 3. Prioritized Slow-Turnover / High-Exposure Contributors */}
      <section className={panel}>
        <div>
          <h2 className="text-base font-medium text-ink">Slow-Turnover & High-Exposure Contributors</h2>
          <p className="text-xs text-muted">
            Prioritizes stock pools extending unrealized TP into future P&L COGS recognition cycles.
          </p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs border-collapse">
            <thead>
              <tr className="border-b border-line text-muted">
                <th className="py-2 pr-3">Material</th>
                <th className="py-2 pr-3">Plant</th>
                <th className="py-2 pr-3 text-right">Closing Qty</th>
                <th className="py-2 pr-3 text-right">TP Reserve</th>
                <th className="py-2 pr-3 text-right">Max Age</th>
                <th className="py-2 pr-3 text-right">3M Rate / Mo</th>
                <th className="py-2 pr-3">Est. COGS Recognition</th>
                <th className="py-2 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {(outlook.slow_turnover_contributors || []).slice(0, 12).map((c: Row) => (
                <tr key={`${c.ipc}-${c.plant_id}`} className="hover:bg-subtle">
                  <td className="py-2 pr-3">
                    <div className="font-medium text-ink">{c.ipc} · {c.material_name}</div>
                    {c.downstream_fgs?.length > 0 && (
                      <div className="text-[11px] text-muted">Downstream: {c.downstream_fgs.join(', ')}</div>
                    )}
                  </td>
                  <td className="py-2 pr-2">{c.plant_id}</td>
                  <td className="py-2 pr-2 text-right tabular-nums whitespace-nowrap">{c.closing_qty} {c.uom}</td>
                  <td className="py-2 pr-2 text-right tabular-nums whitespace-nowrap font-medium text-wine">{money(c.tp_reserve)}</td>
                  <td className="py-2 pr-2 text-right tabular-nums whitespace-nowrap">{c.max_age_days} d</td>
                  <td className="py-2 pr-2 text-right tabular-nums whitespace-nowrap">{c.monthly_consumption_rate} {c.uom}</td>
                  <td className="py-2 pr-2 whitespace-nowrap">{c.estimated_recognition_period}</td>
                  <td className="py-2 text-right whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => onInspectMaterial(c.ipc, c.plant_id)}
                      className="whitespace-nowrap text-wine font-medium hover:underline"
                    >
                      Investigate →
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 4. Collapsed What-If Scenario Simulator */}
      <section className="rounded-lg border border-line bg-white">
        <button
          type="button"
          aria-expanded={simOpen}
          onClick={() => setSimOpen(!simOpen)}
          className="flex w-full items-center justify-between gap-4 p-4 text-left font-medium hover:bg-subtle"
        >
          <span className="flex items-center gap-2 text-sm text-ink">
            <SlidersHorizontal size={16} className="text-wine" /> Interactive What-If Scenario Simulator (Non-Mutating)
          </span>
          <ChevronDown size={16} className={simOpen ? 'rotate-180 transition-transform' : 'transition-transform'} />
        </button>
        {simOpen && (
          <div className="border-t border-line p-4 space-y-4 text-xs">
            <div className="grid grid-cols-1 sm:grid-cols-3 lg:grid-cols-5 gap-3">
              <label className="space-y-1">
                <span className="text-muted">Consumption Speed ({consMult.toFixed(2)}×)</span>
                <input type="range" min={0.5} max={1.8} step={0.05} value={consMult} onChange={(e) => setConsMult(Number(e.target.value))} className="w-full" />
              </label>
              <label className="space-y-1">
                <span className="text-muted">Demand Shift ({demMult.toFixed(2)}×)</span>
                <input type="range" min={0.6} max={1.6} step={0.05} value={demMult} onChange={(e) => setDemMult(Number(e.target.value))} className="w-full" />
              </label>
              <label className="space-y-1">
                <span className="text-muted">Lead Time Delta ({leadDelta} d)</span>
                <input type="range" min={-15} max={45} step={5} value={leadDelta} onChange={(e) => setLeadDelta(Number(e.target.value))} className="w-full" />
              </label>
              <label className="space-y-1">
                <span className="text-muted">GIT Arrival Delay ({gitDelay} d)</span>
                <input type="range" min={0} max={30} step={5} value={gitDelay} onChange={(e) => setGitDelay(Number(e.target.value))} className="w-full" />
              </label>
              <label className="space-y-1">
                <span className="text-muted">Future TP Shift ({futureTpPct}%)</span>
                <input type="range" min={-20} max={30} step={5} value={futureTpPct} onChange={(e) => setFutureTpPct(Number(e.target.value))} className="w-full" />
              </label>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <button type="button" className={primary} disabled={simLoading} onClick={runSimulation}>
                {simLoading ? 'Simulating…' : 'Simulate Scenario'}
              </button>
              <button
                type="button"
                className={secondary}
                onClick={() => {
                  setConsMult(1.0);
                  setDemMult(1.0);
                  setLeadDelta(0);
                  setGitDelay(0);
                  setFutureTpPct(0);
                  setSimResult(null);
                }}
              >
                Reset
              </button>
            </div>
            {simResult?.simulated && (
              <div className="rounded-lg border border-line bg-subtle p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 font-medium text-ink">
                  <span>
                    Effective Turnover Factor: {simResult.summary.effective_turnover_speed_factor}× · Month+3 Exposure Delta:{' '}
                    <span className="text-wine">{money(simResult.summary.month3_existing_exposure_delta)}</span>
                  </span>
                  <span className="text-muted">{simResult.summary.note}</span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-6 gap-2">
                  {(simResult.scenario_series || []).map((s: Row) => (
                    <div key={s.period} className="rounded border border-line bg-white p-2">
                      <div className="font-medium">{s.period}</div>
                      <div className="text-muted">Base: {money(s.baseline_existing_exposure)}</div>
                      <div className="text-wine font-semibold">Sim: {money(s.simulated_existing_exposure)}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
