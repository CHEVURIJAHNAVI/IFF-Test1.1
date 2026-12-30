import React, { useEffect, useState } from 'react';
import { ArrowRight, CheckCircle2, Clock, GitCompare, Layers, Play, ShieldCheck, Sliders } from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { input, money, panel, primary, secondary, Status, type Context, type Row } from '../shared';

export function PhaseTransitionView({
  c,
  period,
  country,
  onPolicyActivated,
}: {
  c: Context;
  period: string;
  country: string;
  onPolicyActivated: () => void;
}) {
  const [intel, setIntel] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  // What-if parameters
  const [consMult, setConsMult] = useState('1.0');
  const [demandMult, setDemandMult] = useState('1.0');
  const [tpShock, setTpShock] = useState('0');
  const [leadDelta, setLeadDelta] = useState('0');
  const [whatIfRes, setWhatIfRes] = useState<Row | null>(null);

  // Parallel Phase 2 comparison
  const [parallelRes, setParallelRes] = useState<Row | null>(null);
  const [parBusy, setParBusy] = useState(false);

  // Transition submission & approval workflow
  const [effPeriod, setEffPeriod] = useState('2026-03');
  const [trReason, setTrReason] = useState('');
  const [wfMsg, setWfMsg] = useState<string | null>(null);
  const [wfBusy, setWfBusy] = useState(false);

  async function loadIntel() {
    setLoading(true);
    setErr(null);
    try {
      const res = await v1Api.cogsPhaseTransition(period, country);
      setIntel(res);
      if (res.summary?.expected_window) setEffPeriod(res.summary.expected_window);
    } catch (e: any) {
      setErr(e?.message || 'Unable to load phase transition intelligence');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadIntel();
    setWhatIfRes(null);
    setParallelRes(null);
  }, [period, country]);

  async function runWhatIf() {
    setErr(null);
    try {
      const res = await v1Api.cogsTransitionWhatIf({
        period,
        country,
        consumption_multiplier: Number(consMult) || 1.0,
        demand_multiplier: Number(demandMult) || 1.0,
        additional_tp_markup_pct: Number(tpShock) || 0,
        lead_time_delta_days: Number(leadDelta) || 0,
      });
      setWhatIfRes(res);
    } catch (e: any) {
      setErr(e?.message || 'What-if simulation failed');
    }
  }

  async function runParallelPreview() {
    setParBusy(true);
    setErr(null);
    try {
      const res = await v1Api.cogsComparePhases({ period, country });
      setParallelRes(res);
    } catch (e: any) {
      setErr(e?.message || 'Parallel Phase 2 preview failed');
    } finally {
      setParBusy(false);
    }
  }

  async function submitTransition() {
    if (country === 'ALL') {
      setWfMsg('Select a specific country (TH or PH) in the filter bar before submitting a phase transition.');
      return;
    }
    setWfBusy(true);
    setWfMsg(null);
    try {
      const out = await v1Api.cogsSubmitPhaseTransition({
        country,
        proposed_effective_period: effPeriod,
        reason: trReason || 'Purchase stabilization and inventory turnover evidence verified.',
        period,
      });
      setWfMsg(`Submitted transition request ${out.request_id} (${out.status}) for Tax / Finance Approver sign-off.`);
      await loadIntel();
    } catch (e: any) {
      setWfMsg(`Submission failed: ${e?.message}`);
    } finally {
      setWfBusy(false);
    }
  }

  async function decideTransition(reqId: string, decision: string) {
    setWfBusy(true);
    setWfMsg(null);
    try {
      const out = await v1Api.cogsDecidePhaseTransition(reqId, decision, 'Approved after Phase 1 vs Phase 2 parallel review');
      setWfMsg(`Transition request ${out.request_id} ${out.status}. New phase (${out.new_phase}) effective ${out.effective_period}.`);
      await loadIntel();
      onPolicyActivated();
    } catch (e: any) {
      setWfMsg(`Decision blocked: ${e?.message}`);
    } finally {
      setWfBusy(false);
    }
  }

  if (loading && !intel) return <section className={panel}><p className="text-muted text-xs">Evaluating purchase stabilization, FIFO turnover, and predictive transition forecast…</p></section>;
  if (err && !intel) return <section className={panel}><p className="text-wine text-xs font-medium">{err}</p></section>;
  if (!intel) return null;

  const sm = intel.summary || {};
  const ps = intel.purchase_stabilization || {};
  const indicators: Row[] = intel.turnover_indicators || [];
  const delaying: Row[] = intel.delaying_materials || [];
  const fc = intel.forecast || {};
  const fcSeries: Row[] = fc.series || [];
  const pendingReq = intel.latest_transition_request;
  const canApprove = c.actor.permissions.includes('financial.normalization.approve');

  return (
    <div className="space-y-4">
      {/* 1. Primary Recommendation & Timeline */}
      <section className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="space-y-1 max-w-3xl">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded bg-rosewash px-2 py-0.5 font-medium text-wine">{sm.current_approved_phase}</span>
              <span className="text-muted">{sm.data_freshness}</span>
            </div>
            <h2 className="text-lg font-medium text-ink">
              {sm.recommended_action} · Estimated Phase 2 Window: <span className="text-wine">{sm.estimated_window}</span>
            </h2>
            <ul className="list-disc pl-5 text-xs text-muted space-y-1 pt-1">
              {(sm.reasons || []).map((r: string, i: number) => <li key={i}>{r}</li>)}
            </ul>
            <p className="text-[11px] text-muted pt-1">{sm.uncertainty_note}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={parBusy} onClick={runParallelPreview} className={secondary + ' text-xs'}>
              <GitCompare size={13} className="mr-1.5 inline" />
              {parBusy ? 'Comparing…' : 'Preview Phase 2 Normalization'}
            </button>
          </div>
        </div>

        {/* Visual Phase Transition Timeline */}
        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 pt-3 border-t border-line text-xs">
          {(intel.timeline || []).map((t: Row, i: number) => (
            <div key={i} className={`rounded border p-2.5 ${t.status === 'CURRENT' ? 'border-wine bg-rosewash/30' : t.status === 'APPROVED' ? 'border-emerald-300 bg-emerald-50/50' : 'border-line bg-subtle/40'}`}>
              <div className="text-[10px] uppercase tracking-wider text-muted">{t.status}</div>
              <div className="font-medium text-ink mt-0.5">{t.stage}</div>
              <div className="tabular-nums text-wine font-medium mt-0.5">{t.date}</div>
            </div>
          ))}
        </div>
      </section>

      {/* 2. Purchase Stabilization + 5 Separate Turnover Indicators */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className={panel}>
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-ink">Purchase Stabilization Assessment (D04 & D12)</h3>
            <Status ok={!!ps.purchase_stabilized}>{ps.purchase_stabilized ? 'Stabilized' : 'Stabilizing'}</Status>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <div className="rounded border border-line p-2.5"><div className="text-muted">Since TP Rev</div><div className="text-base font-medium tabular-nums">{ps.months_since_last_tp_revision} mo</div></div>
            <div className="rounded border border-line p-2.5"><div className="text-muted">Price CV</div><div className="text-base font-medium tabular-nums">{ps.price_variability_cv}</div></div>
            <div className="rounded border border-line p-2.5"><div className="text-muted">Und Cost CV</div><div className="text-base font-medium tabular-nums">{ps.underlying_cost_variability_cv}</div></div>
            <div className="rounded border border-line p-2.5"><div className="text-muted">Revised Share</div><div className="text-base font-medium tabular-nums">{ps.revised_pricing_rx_share_pct}%</div></div>
          </div>
          <p className="text-xs text-muted">{ps.assessment_note}</p>
          {(ps.monthly_purchase_trend || []).length > 0 && (
            <div className="flex items-end gap-2 h-24 pt-2 border-b border-line overflow-x-auto">
              {ps.monthly_purchase_trend.map((pt: Row) => {
                const maxP = Math.max(1, ...ps.monthly_purchase_trend.map((x: Row) => x.avg_unit_price));
                const h = Math.max(10, Math.round((pt.avg_unit_price / maxP) * 68));
                return (
                  <div key={pt.period} className="flex-1 min-w-[42px] flex flex-col items-center gap-0.5 text-[10px]">
                    <span className="tabular-nums text-muted">${pt.avg_unit_price.toFixed(0)}</span>
                    <div className="w-6 rounded-t bg-slate-500" style={{ height: `${h}px` }} />
                    <span className="tabular-nums text-muted">{pt.period.slice(2)}</span>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <section className={panel}>
          <h3 className="text-sm font-medium text-ink">Inventory & Cost Turnover Indicators (Uncombined)</h3>
          <div className="space-y-2.5 text-xs">
            {indicators.map((ind) => (
              <div key={ind.indicator_id} className="space-y-1">
                <div className="flex justify-between gap-2">
                  <span className="font-medium text-ink">{ind.title}</span>
                  <span className="tabular-nums font-medium">{ind.value_pct != null ? `${ind.value_pct}%` : 'Unavailable'}</span>
                </div>
                <div className="h-2 w-full rounded bg-subtle overflow-hidden">
                  <div className="h-full bg-wine" style={{ width: `${ind.value_pct ?? 0}%` }} />
                </div>
                <div className="text-[11px] text-muted">
                  Earlier-priced remaining: {ind.old_remaining} / {ind.total_base} {ind.unit} · {ind.source}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>

      {/* 3. Predictive Phase Transition Forecasting + What-If Simulator */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-medium text-ink">Predictive Old-Stock Depletion Forecast</h3>
              <p className="text-xs text-muted">Model: {fc.model_selected} (WAPE {fc.leaderboard?.[0]?.wape_pct ?? '—'}%) vs {fc.threshold_pct}% threshold</p>
            </div>
            <span className="text-xs font-medium text-wine">{sm.estimated_window}</span>
          </div>
          {fc.insufficient_data ? (
            <p className="text-xs text-amber-900">Insufficient historical consumption data for reliable depletion curve estimation.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs" style={{ minWidth: 0 }}>
                <thead className="bg-subtle text-left text-muted">
                  <tr>
                    <th className="p-2">Month</th>
                    <th className="p-2 text-right">Faster %</th>
                    <th className="p-2 text-right">Expected %</th>
                    <th className="p-2 text-right">Slower %</th>
                    <th className="p-2 text-right">Proj Cons kg</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {fcSeries.map((pt) => (
                    <tr key={pt.period} className={pt.expected_old_stock_pct <= fc.threshold_pct ? 'bg-emerald-50/40' : ''}>
                      <td className="p-2 font-medium tabular-nums">{pt.period}</td>
                      <td className="p-2 text-right tabular-nums text-emerald-700">{pt.faster_turnover_pct}%</td>
                      <td className="p-2 text-right tabular-nums font-medium text-wine">{pt.expected_old_stock_pct}%</td>
                      <td className="p-2 text-right tabular-nums text-muted">{pt.slower_turnover_pct}%</td>
                      <td className="p-2 text-right tabular-nums">{pt.projected_consumption_kg}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        <section className={panel}>
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-medium text-ink"><Sliders size={14} className="mr-1.5 inline" />What-If Scenario Analysis (Simulation Only)</h3>
            <button type="button" onClick={runWhatIf} className={secondary + ' text-xs'}>
              <Play size={12} className="mr-1 inline" /> Simulate
            </button>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs">
            <label>Consumption × <input type="number" step="0.1" min="0.4" max="2.5" className={input + ' w-full mt-1 text-xs'} value={consMult} onChange={(e) => setConsMult(e.target.value)} /></label>
            <label>Demand × <input type="number" step="0.1" min="0.4" max="2.5" className={input + ' w-full mt-1 text-xs'} value={demandMult} onChange={(e) => setDemandMult(e.target.value)} /></label>
            <label>Addl TP % <input type="number" step="5" min="0" max="50" className={input + ' w-full mt-1 text-xs'} value={tpShock} onChange={(e) => setTpShock(e.target.value)} /></label>
            <label>Lead days Δ <input type="number" step="5" min="-30" max="60" className={input + ' w-full mt-1 text-xs'} value={leadDelta} onChange={(e) => setLeadDelta(e.target.value)} /></label>
          </div>
          {whatIfRes ? (
            <div className="rounded border border-amber-200 bg-amber-50/60 p-3 text-xs space-y-2">
              <div className="flex justify-between font-medium">
                <span>Baseline Window: {whatIfRes.baseline_window}</span>
                <span className="text-wine">Scenario Window: {whatIfRes.scenario_window}</span>
              </div>
              <p className="text-[11px] text-muted">{whatIfRes.assumptions.governance_note}</p>
            </div>
          ) : (
            <p className="text-xs text-muted">Adjust consumption, finished-product demand, markup shock, or supplier lead time to test transition sensitivity without modifying official records.</p>
          )}
        </section>
      </div>

      {/* 4. Delaying Materials Table */}
      <section className={panel}>
        <h3 className="text-sm font-medium text-ink">Materials Influencing Phase 2 Transition Readiness</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-xs" style={{ minWidth: 0 }}>
            <thead className="bg-subtle text-left text-muted">
              <tr>
                <th className="p-2">Material</th>
                <th className="p-2">Plant</th>
                <th className="p-2 text-right">Old Stock Qty</th>
                <th className="p-2 text-right">Old %</th>
                <th className="p-2 text-right">Exposure $</th>
                <th className="p-2 text-right">Cons / mo</th>
                <th className="p-2 text-right">Est. Depletion</th>
                <th className="p-2">Downstream FGs</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {delaying.slice(0, 8).map((m) => (
                <tr key={`${m.material_ipc}-${m.plant_id}`} className="hover:bg-subtle/50">
                  <td className="p-2"><div className="font-medium text-ink">{m.material_ipc}</div><div className="text-[11px] text-muted">{m.material_name}</div></td>
                  <td className="p-2 text-muted">{m.plant_id}</td>
                  <td className="p-2 text-right tabular-nums">{m.remaining_old_qty_kg} kg</td>
                  <td className="p-2 text-right tabular-nums">{m.old_stock_pct}%</td>
                  <td className="p-2 text-right tabular-nums font-medium">{money(m.remaining_old_exposure_usd)}</td>
                  <td className="p-2 text-right tabular-nums">{m.monthly_consumption_rate_kg} kg</td>
                  <td className="p-2 text-right tabular-nums text-wine font-medium">{m.estimated_depletion_months != null ? `${m.estimated_depletion_months} mo` : 'N/A'}</td>
                  <td className="p-2 text-muted">{(m.affected_downstream_products || []).slice(0, 3).join(', ') || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 5. Parallel Phase 2 Comparison Bridge */}
      {parallelRes && (
        <section className="rounded-lg border border-wine/30 bg-rosewash/20 p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium text-wine">Parallel Methodology Preview: Phase 1 vs Phase 2 ({parallelRes.country} · {parallelRes.period})</h3>
            <span className="rounded border border-wine/30 bg-white px-2 py-0.5 text-[11px] font-medium text-wine">Preview Only — Does Not Activate Phase 2</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="rounded bg-white border border-line p-2.5"><div className="text-muted">Documented Phase 1 (ACC)</div><div className="text-base font-medium tabular-nums">{money(parallelRes.documented_phase1_amount)}</div></div>
            <div className="rounded bg-white border border-line p-2.5"><div className="text-muted">Preview Phase 2 (Consumption)</div><div className="text-base font-medium tabular-nums text-wine">{money(parallelRes.preview_phase2_amount)}</div></div>
            <div className="rounded bg-white border border-line p-2.5"><div className="text-muted">Absolute Difference</div><div className="text-base font-medium tabular-nums">{money(parallelRes.absolute_difference)}</div></div>
            <div className="rounded bg-white border border-line p-2.5"><div className="text-muted">Validation Status</div><div className="font-medium mt-1">{parallelRes.validation_status}</div></div>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {(parallelRes.explained_drivers || []).map((ed: Row, i: number) => (
              <div key={i} className="rounded bg-white border border-line p-2.5">
                <div className="font-medium text-ink">{ed.driver}</div>
                <div className="tabular-nums text-wine font-medium">{money(ed.amount)}</div>
                <div className="text-[11px] text-muted">{ed.detail}</div>
              </div>
            ))}
          </div>
          <p className="text-muted">{parallelRes.comparable_scope_note}</p>
        </section>
      )}

      {/* 6. Phase Transition Governance & Approval Submission */}
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-medium text-ink"><ShieldCheck size={15} className="mr-1.5 inline text-wine" />Phase Transition Approval Workflow (Dual Control & SoD)</h3>
            <p className="text-xs text-muted">Propose a future effective period for Phase 2 once stabilization & parallel reconciliation checks pass. Approved historical periods remain immutable.</p>
          </div>
        </div>
        {err && <p className="text-xs text-wine font-medium">{err}</p>}
        {wfMsg && <p className="text-xs font-medium text-emerald-800">{wfMsg}</p>}
        {sm.current_approved_phase !== 'PHASE_2' && (
          <div className="flex flex-wrap items-end gap-3 text-xs">
            <label>Proposed Effective Period <input type="text" className={input + ' block mt-1 w-32 text-xs'} value={effPeriod} onChange={(e) => setEffPeriod(e.target.value)} /></label>
            <label className="flex-1 min-w-[200px]">Justification <input type="text" placeholder="Evidence supporting transition..." className={input + ' block mt-1 w-full text-xs'} value={trReason} onChange={(e) => setTrReason(e.target.value)} /></label>
            <button type="button" disabled={wfBusy} onClick={submitTransition} className={primary + ' text-xs'}>
              Submit Phase Transition Recommendation
            </button>
          </div>
        )}
        {pendingReq && (
          <div className="rounded border border-line bg-subtle p-3 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div>
              <strong>{pendingReq.request_id}</strong> ({pendingReq.country}: {pendingReq.current_phase} → {pendingReq.recommended_phase} effective {pendingReq.proposed_effective_period}) · Status: <strong>{pendingReq.status}</strong>
            </div>
            {pendingReq.status === 'PENDING_APPROVAL' && canApprove && (
              <div className="flex gap-2">
                <button type="button" disabled={wfBusy} onClick={() => decideTransition(pendingReq.request_id, 'APPROVE')} className={primary + ' text-xs'}>Approve Phase 2</button>
                <button type="button" disabled={wfBusy} onClick={() => decideTransition(pendingReq.request_id, 'REJECT')} className={secondary + ' text-xs'}>Reject</button>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
