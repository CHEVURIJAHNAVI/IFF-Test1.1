import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Download,
  FlaskConical,
  Network,
  ShieldCheck,
  TrendingUp,
} from 'lucide-react';
import { HorizontalMetricBars } from '../../components/Infographics';
import { v1Api } from '../../services/v1Api';

function SaveVersion({period,kind,payload}:{period:string;kind:string;payload:any}){
 const [message,set]=useState(''),[saving,busy]=useState(false)
 return <form className="flex flex-wrap items-center gap-3 rounded-xl border bg-white p-4" onSubmit={async e=>{
  e.preventDefault()
  const subject=String(new FormData(e.currentTarget).get('label')).trim()
  if(!subject)return
  busy(true)
  try{const r=await v1Api.deskAct({kind,subject,period,payload});set('Saved version '+r.id)}
  catch(e:any){set(e.message)}finally{busy(false)}
 }}>
 <input aria-label="Scenario name" className="rounded border p-2" name="label" required maxLength={120} placeholder="Name this simulation"/>
 <button className="act" disabled={saving}>{saving?'Saving…':'Save simulation'}</button><span role="status">{message}</span>
 </form>
}

/** Forecast & Scenarios Workspace (Statistical Model Backtest + TP Shock & Inventory Timing Simulation) */
export function ForecastAndScenariosScreen({ period, mode }: { period: string; mode?: number }) {
  const [forecast, setForecast] = useState<any>(null);
  const [timingCurve, setTimingCurve] = useState<any>(null);
  const [state3, setState3] = useState<any>(null);
  const [tpShockPct, setTpShockPct] = useState<number>(0);
  const [demandMult, setDemandMult] = useState<number>(1.0);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api
      .forecastRun({ period, tp_shock_pct: tpShockPct, demand_multiplier: demandMult, horizon_months: 3 })
      .then(setForecast)
      .catch((e) => setErr(e.message));
    v1Api.flowThroughTiming(period).then(setTimingCurve).catch(() => {});
    v1Api.state3Overview().then(setState3).catch(() => {});
  }, [period, tpShockPct, demandMult]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger-dark">{err}</div>;

  const horizon: any[] = forecast?.forecast_horizon || [];
  const leaderboard: any[] = forecast?.backtest_summary?.leaderboard || [];
  const baseReserve = Number(forecast?.scenario_parameters?.starting_soh_tp_reserve_usd || 0);

  return (
    <div className="space-y-5">
      {mode===1&&forecast&&<SaveVersion period={period} kind="SCENARIO" payload={{tp_shock_pct:tpShockPct,demand_multiplier:demandMult,horizon_months:3}}/>}
      <div className="flex items-start gap-2.5 rounded-lg border border-amber-border bg-amber-bg px-4 py-3 text-xs text-amber-dark">
        <AlertCircle className="mt-0.5 size-4 shrink-0" />
        <span>
          <strong>Segregated Forecasting Engine (UC7):</strong> Backtested strictly leak-free on historical{' '}
          <code>X_forecast_actual_comparison</code> &amp; <code>D27_demand_plan</code>. Selected model:{' '}
          <strong>{forecast?.model_selected || 'Loading...'}</strong>. Does not alter approved close balances.
        </span>
      </div>

      <div className="rounded-xl border border-line bg-white p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4 border-b border-line pb-4">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-navy">
              <TrendingUp className="size-4 text-teal" /> Predictive Demand &amp; P&amp;L Realization Forecast
            </h2>
            <p className="mt-0.5 text-xs text-muted">
              Starting SOH TP Reserve: ${baseReserve.toLocaleString()} · Empirical Sold TP/kg: $
              {forecast?.scenario_parameters?.empirical_tp_per_sold_kg ?? '0.00'}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <label className="flex items-center gap-1.5 font-medium text-ink">
              TP Shock %
              <select
                disabled={mode===0} value={tpShockPct}
                onChange={(e) => setTpShockPct(Number(e.target.value))}
                className="rounded border border-line bg-white px-2 py-1 font-mono"
              >
                <option value={0}>0% (Base)</option>
                <option value={10}>+10% TP Hike</option>
                <option value={20}>+20% TP Hike</option>
                <option value={-10}>-10% TP Cut</option>
              </select>
            </label>
            <label className="flex items-center gap-1.5 font-medium text-ink">
              Demand Volume
              <select
                disabled={mode===0} value={demandMult}
                onChange={(e) => setDemandMult(Number(e.target.value))}
                className="rounded border border-line bg-white px-2 py-1 font-mono"
              >
                <option value={0.85}>-15% Contraction</option>
                <option value={1.0}>1.0x Baseline</option>
                <option value={1.15}>+15% Peak</option>
                <option value={1.3}>+30% Surge</option>
              </select>
            </label>
          </div>
        </div>

        <HorizontalMetricBars
          items={horizon.map((h, idx) => ({
            label: `${h.period} Projected COGS TP Impact (95% CI demand ${h.ci95_low_kg}–${h.ci95_high_kg} kg)`,
            value: Number(h.projected_cogs_tp_impact_usd || 0),
            display: `$${Number(h.projected_cogs_tp_impact_usd || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} (SOH release $${Number(h.projected_soh_release_usd || 0).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })})`,
            color: idx === 0 ? '#711C3A' : idx === 1 ? '#8D4961' : '#787475',
          }))}
        />

        {leaderboard.length > 0 && (
          <div className="pt-2">
            <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">
              Rolling Leak-Free Backtest Model Leaderboard ({forecast?.backtest_summary?.windows} windows)
            </h3>
            <table className="w-full text-left text-xs">
              <thead className="bg-subtle text-muted">
                <tr>
                  <th className="px-3 py-1.5">Model</th>
                  <th className="px-3 py-1.5 text-right">WAPE %</th>
                  <th className="px-3 py-1.5 text-right">MAE (kg)</th>
                  <th className="px-3 py-1.5 text-right">RMSE (kg)</th>
                  <th className="px-3 py-1.5 text-right">Bias (kg)</th>
                  <th className="px-3 py-1.5 text-right">±95% PI</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line tabular-nums">
                {leaderboard.map((m) => (
                  <tr key={m.model_name} className={m.model_name === forecast?.model_selected ? 'bg-teal-bg/30 font-semibold' : ''}>
                    <td className="px-3 py-1.5 font-mono text-navy">{m.model_name}</td>
                    <td className="px-3 py-1.5 text-right">{m.wape_pct}%</td>
                    <td className="px-3 py-1.5 text-right">{m.mae}</td>
                    <td className="px-3 py-1.5 text-right">{m.rmse}</td>
                    <td className="px-3 py-1.5 text-right">{m.mean_bias}</td>
                    <td className="px-3 py-1.5 text-right">±{m.pi95_halfwidth}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {timingCurve?.timing_curve && (
        <div className="rounded-xl border border-line bg-white p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-navy">
                Markup Flow-Through Timing Curve (UC7/2 — When Markup Enters COGS)
              </h3>
              <p className="text-xs text-muted">
                Estimated DIO: <strong>{timingCurve.estimated_dio_days} days</strong> · 50% Realized by:{' '}
                <strong>{timingCurve.median_cogs_realization_period || '-'}</strong> · 80% Realized by:{' '}
                <strong>{timingCurve.p80_cogs_realization_period || '-'}</strong> · Confidence:{' '}
                <strong>{Math.round(Number(timingCurve.confidence_score || 0) * 100)}%</strong>
              </p>
            </div>
            <span className="rounded-full border border-teal-border bg-teal-bg/40 px-2.5 py-0.5 text-[11px] font-semibold text-navy">
              {timingCurve.model}
            </span>
          </div>
          <HorizontalMetricBars
            items={timingCurve.timing_curve.map((pt: any) => ({
              label: `${pt.period} (M+${pt.lag_month}) · Cumulative ${pt.cumulative_cogs_realized_pct}%`,
              value: Number(pt.estimated_cogs_realized_usd || 0),
              display: `$${Number(pt.estimated_cogs_realized_usd || 0).toLocaleString()} (${pt.marginal_flow_through_pct}% step)`,
              color: pt.cumulative_cogs_realized_pct >= 50 ? '#0F766E' : '#711C3A',
            }))}
          />
        </div>
      )}

      {state3?.demand_plan && (
        <div className="rounded-xl border border-line bg-white p-5">
          <h3 className="text-sm font-semibold text-navy">Demand Plan Baseline (D27_demand_plan · Top Rows)</h3>
          <div className="mt-3 max-h-64 overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-subtle text-muted">
                <tr>
                  <th className="px-3 py-2">Period</th>
                  <th className="px-3 py-2">Destination</th>
                  <th className="px-3 py-2">Finished IPC</th>
                  <th className="px-3 py-2 text-right">Planned Demand Qty</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line tabular-nums">
                {state3.demand_plan.slice(0, 15).map((d: any, idx: number) => (
                  <tr key={idx} className="hover:bg-subtle">
                    <td className="px-3 py-2 font-mono">{d.period}</td>
                    <td className="px-3 py-2 font-medium text-navy">{d.destination_country}</td>
                    <td className="px-3 py-2 font-mono">{d.fg_ipc}</td>
                    <td className="px-3 py-2 text-right font-semibold">{d.forecast_qty || d.demand_qty || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/** Flow Optimization Workspace (Constrained After-Tax LP/MILP Optimization over E15/D26/D27/D28) */
export function FlowOptimizationScreen({ period = '2025-12', mode }: { period?: string; mode?: number }) {
  const [demandScale, setDemandScale] = useState<number>(1.0);
  const [thTaxPct, setThTaxPct] = useState<number | null>(null);
  const [enforceQual, setEnforceQual] = useState<boolean>(true);
  const [res, setRes] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  const runSolve = () => {
    setErr(null);
    v1Api
      .optimizerSolve({
        period,
        demand_scale: demandScale,
        ...(thTaxPct !== null ? { thailand_tax_override_pct: thTaxPct } : {}),
        enforce_qualification: enforceQual,
      })
      .then(setRes)
      .catch((e) => setErr(e.message));
  };

  useEffect(runSolve, [period, demandScale, thTaxPct, enforceQual]);

  const allRoutes: any[] = [...(res?.feasible_routes || []), ...(res?.excluded_infeasible_routes || [])];

  return (
    <div className="space-y-5">
      {mode===1&&res&&<SaveVersion period={period} kind="ROUTE" payload={{demand_scale:demandScale,thailand_tax_override_pct:thTaxPct,enforce_qualification:enforceQual}}/>}
      {mode===0&&res&&<div className="sheet"><h2>Current allocation</h2>{Object.entries(res.baseline_financials||{}).map(([k,v])=><p key={k}>{k.replace(/_/g,' ')} · {String(v)}</p>)}</div>}
      {res&&(!res.feasible_routes?.length||Number(res.after_tax_profit_uplift_usd)<=0)&&<p className="warn">No feasible improvement demonstrated. Keep the current flow and review constraints.</p>}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-amber-border bg-amber-bg px-4 py-3 text-xs text-amber-dark">
        <div className="flex items-start gap-2">
          <FlaskConical className="mt-0.5 size-4 shrink-0" />
          <span>
            <strong>Constrained Global Flow Optimizer (UC8):</strong> Maximizes global after-tax profit across live{' '}
            <code>E15_route_lane</code>, <code>D26_tax_tariff_assumption</code>, <code>D27_demand_plan</code>, and{' '}
            <code>D28_supply_constraint</code>.
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-1 font-medium">
            Demand Scale
            <select
              disabled={mode===0} value={demandScale}
              onChange={(e) => setDemandScale(Number(e.target.value))}
              className="rounded border border-amber-border bg-white px-2 py-1 text-ink"
            >
              <option value={0.8}>0.8x</option>
              <option value={1.0}>1.0x Base</option>
              <option value={1.25}>1.25x</option>
            </select>
          </label>
          <label className="flex items-center gap-1 font-medium">
            TH CIT %
            <select
              disabled={mode===0} value={thTaxPct === null ? 'D26' : String(thTaxPct)}
              onChange={(e) => setThTaxPct(e.target.value === 'D26' ? null : Number(e.target.value))}
              className="rounded border border-amber-border bg-white px-2 py-1 text-ink"
            >
              <option value="D26">D26 Baseline (20%)</option>
              <option value="15">15% Scenario</option>
              <option value="17">17% Scenario</option>
              <option value="22">22% Scenario</option>
              <option value="25">25% Scenario</option>
            </select>
          </label>
          <label className="flex items-center gap-1 font-medium">
            <input type="checkbox" disabled={mode===0} checked={enforceQual} onChange={(e) => setEnforceQual(e.target.checked)} />
            Strict Qual/Tax Gate
          </label>
          <button
            type="button"
            onClick={runSolve}
            className="shrink-0 rounded-md bg-teal px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-dark"
          >
            Solve Optimal Mix
          </button>
        </div>
      </div>

      {err && <div className="rounded-md border border-danger-border bg-danger-bg p-3 text-xs text-danger-dark">{err}</div>}

      {res && (
        <div className="rounded-xl border border-line bg-white p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-navy">
                Solver Status: {res.solver_status} · Demand Target: {Number(res.demand_target_kg).toLocaleString()} kg
              </h2>
              <p className="text-xs text-muted">
                Baseline After-Tax Profit: <strong>${Number(res.baseline_financials?.after_tax_profit_usd || 0).toLocaleString()}</strong> → Optimal:{' '}
                <strong className="text-teal">${Number(res.optimal_financials?.after_tax_profit_usd || 0).toLocaleString()}</strong> (Net Uplift:{' '}
                <strong className="text-ok">+${Number(res.after_tax_profit_uplift_usd || 0).toLocaleString()}</strong>)
              </p>
            </div>
            {res.binding_constraints?.length > 0 && (
              <div className="rounded-lg border border-amber-border bg-amber-bg/50 px-3 py-1.5 text-[11px] text-amber-dark">
                Binding: {res.binding_constraints[0]}
              </div>
            )}
          </div>

          <div className="grid gap-3 md:grid-cols-3">
            {allRoutes.map((rt: any) => (
              <div
                key={rt.lane_id}
                className={`rounded-xl border p-4 ${
                  rt.feasible
                    ? rt.allocated_optimal_kg > 0
                      ? 'border-teal bg-teal-bg/40'
                      : 'border-line bg-white'
                    : 'border-danger-border bg-danger-bg/40'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${rt.feasible ? 'bg-ok-bg text-ok' : 'bg-danger-bg text-danger-dark'}`}>
                    {rt.feasible ? rt.tier : 'Blocked Lane'}
                  </span>
                  <span className="font-mono text-xs text-muted">CIT {rt.destination_cit_pct}% · {rt.mode}</span>
                </div>
                <h3 className="mt-2 text-sm font-semibold text-navy">{rt.lane_id}: {rt.from_plant} → {rt.to_plant}</h3>
                <div className="mt-2 text-xl font-bold text-navy tabular-nums">
                  {Number(rt.allocated_optimal_kg).toLocaleString()} kg{' '}
                  <span className="text-xs font-normal text-muted">/ {Number(rt.capacity_kg).toLocaleString()} cap</span>
                </div>
                <div className="text-[11px] text-muted">
                  After-Tax Margin: <strong>${rt.after_tax_margin_per_kg}/kg</strong> (Freight ${rt.freight_per_kg} · Duty ${rt.duty_per_kg})
                </div>
                <div className="mt-2 border-t border-line pt-2 text-[11px] text-muted">
                  {rt.exclusion_reason ? <span className="font-semibold text-danger-dark">{rt.exclusion_reason}</span> : `Lead ${rt.lead_days}d · Service ${(rt.service_fraction * 100).toFixed(1)}%`}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/** Role 8 Auditor Read-Only Evidence, Formula Verification & Approval Separation View */
export function AuditEvidenceScreen({
  period,
  onExplain,
}: {
  period: string;
  onExplain: (metricId: string) => void;
}) {
  const [runs, setRuns] = useState<any[]>([]);
  const [events, setEvents] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([v1Api.listRuns(period), v1Api.auditEvents()])
      .then(([r, a]) => {
        setRuns(r.runs || []);
        setEvents(a.events || []);
      })
      .catch((e) => setErr(e.message));
  }, [period]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger-dark">{err}</div>;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-teal-border bg-teal-bg/40 p-4">
        <div className="flex items-center gap-2.5 text-xs text-navy">
          <ShieldCheck className="size-4 text-teal" />
          <span>
            <strong>Independent Audit Workspace (Read-Only):</strong> Verify formulas, SoD non-self-approval, immutable close seals, and export evidence packs.
          </span>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => v1Api.downloadExport(period, 'csv')}
            className="inline-flex items-center gap-1.5 rounded-md bg-navy px-3 py-1.5 text-xs font-semibold text-white hover:bg-navy-hover"
          >
            <Download className="size-3.5" /> Audit CSV
          </button>
          <button
            type="button"
            onClick={() => v1Api.downloadExport(period, 'xlsx')}
            className="inline-flex items-center gap-1.5 rounded-md bg-teal px-3 py-1.5 text-xs font-semibold text-white hover:bg-teal-dark"
          >
            <Download className="size-3.5" /> Audit Excel Pack
          </button>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { id: 'manufacturing_variance', label: 'GL 4010000 & Variance Formula' },
          { id: 'cogs_normalization', label: 'Phase 1/2 COGS & R12 Formula' },
          { id: 'inventory_attribution', label: 'SOH Layers & GIT Formula' },
          { id: 'country_bridge', label: 'Country Net-to-Zero Bridge Formula' },
        ].map((f) => (
          <button
            key={f.id}
            type="button"
            onClick={() => onExplain(f.id)}
            className="rounded-xl border border-line bg-white p-4 text-left transition-colors hover:border-teal"
          >
            <div className="text-xs font-semibold text-navy">{f.label}</div>
            <div className="mt-1 text-[11px] font-medium text-teal">Inspect operands &amp; D24 clauses →</div>
          </button>
        ))}
      </div>

      <div className="rounded-xl border border-line bg-white p-5">
        <h3 className="text-sm font-semibold text-navy">Close Run Approval &amp; Segregation-of-Duties History ({period})</h3>
        <div className="mt-3 max-h-64 overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-subtle text-muted">
              <tr>
                <th className="px-3 py-2">Run ID</th>
                <th className="px-3 py-2">Mode</th>
                <th className="px-3 py-2">Prepared By</th>
                <th className="px-3 py-2">Approved By</th>
                <th className="px-3 py-2">SoD Status</th>
                <th className="px-3 py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {runs.map((r) => {
                const sodValid = !r.approved_by || r.approved_by !== r.submitted_by;
                return (
                  <tr key={r.run_id} className="hover:bg-subtle">
                    <td className="px-3 py-2 font-mono font-semibold text-navy">{r.run_id}</td>
                    <td className="px-3 py-2">{r.run_mode}</td>
                    <td className="px-3 py-2">{r.submitted_by}</td>
                    <td className="px-3 py-2">{r.approved_by || 'Pending'}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-flex items-center gap-1 font-semibold ${sodValid ? 'text-ok' : 'text-danger-dark'}`}>
                        <CheckCircle2 className="size-3.5" /> {sodValid ? 'Verified Distinct' : 'Violation'}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-semibold">{r.is_immutable ? 'IMMUTABLE LOCKED' : r.status}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      <div className="rounded-xl border border-line bg-white p-5">
        <h3 className="text-sm font-semibold text-navy">Correlation-Tracked Platform Audit Events</h3>
        <div className="mt-3 max-h-60 overflow-auto">
          <table className="w-full text-left text-xs">
            <thead className="sticky top-0 bg-subtle text-muted">
              <tr>
                <th className="px-3 py-2">Timestamp</th>
                <th className="px-3 py-2">Actor</th>
                <th className="px-3 py-2">Role</th>
                <th className="px-3 py-2">Action</th>
                <th className="px-3 py-2">Resource</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {events.slice(0, 30).map((e) => (
                <tr key={e.event_id} className="hover:bg-subtle">
                  <td className="px-3 py-2 font-mono text-[11px]">{String(e.created_at).slice(0, 19)}</td>
                  <td className="px-3 py-2 font-medium text-navy">{e.actor_id}</td>
                  <td className="px-3 py-2 text-muted">{e.actor_role}</td>
                  <td className="px-3 py-2 font-mono text-teal-dark">{e.action}</td>
                  <td className="px-3 py-2 font-mono">{e.resource_type}:{e.resource_id}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

/** Role 7 Data Administrator — Pipeline & NetworkX Graph Diagnostics */
export function GraphDiagnosticsScreen({ period }: { period: string }) {
  const [diag, setDiag] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.graphDiagnostics(period).then(setDiag).catch((e) => setErr(e.message));
  }, [period]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger-dark">{err}</div>;
  if (!diag) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Inspecting NetworkX MultiDiGraph topology...</div>;

  const relEntries = Object.entries(diag.relationship_counts || {}) as Array<[string, number]>;

  return (
    <div className="space-y-5">
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-xl border border-line bg-white p-4">
          <div className="text-xs text-muted">Material-Plant Nodes</div>
          <div className="mt-1 text-2xl font-bold text-navy tabular-nums">{diag.node_count}</div>
          <div className="text-[11px] text-muted">Composite Material + Plant identity</div>
        </div>
        <div className="rounded-xl border border-line bg-white p-4">
          <div className="text-xs text-muted">Directed Relationship Edges</div>
          <div className="mt-1 text-2xl font-bold text-teal tabular-nums">{diag.edge_count}</div>
          <div className="text-[11px] text-muted">MultiDiGraph multi-edge preservation</div>
        </div>
        <div className="rounded-xl border border-line bg-white p-4">
          <div className="text-xs text-muted">Graph Structure</div>
          <div className="mt-1 flex items-center gap-2 text-lg font-bold text-ok">
            <Network className="size-5" /> MultiDiGraph
          </div>
          <div className="text-[11px] text-muted">Period cutoff: {diag.period}</div>
        </div>
      </div>

      <div className="rounded-xl border border-line bg-white p-5">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <Activity className="size-4 text-teal" /> Edge Distribution by Lineage Evidence Type
        </h3>
        <HorizontalMetricBars
          items={relEntries.map(([k, v]) => ({
            label: k,
            value: Number(v),
            display: `${v} edges`,
            color: k.includes('TRANSFERRED') ? '#711C3A' : k.includes('PLANNED') ? '#787475' : '#8D4961',
          }))}
        />
      </div>
    </div>
  );
}
