import React, { useEffect, useState } from 'react';
import { BookOpen, Download, FileSpreadsheet, FlaskConical, Settings } from 'lucide-react';
import { AssistantPanel } from '../../components/shell/AssistantPanel';
import { v1Api } from '../../services/v1Api';

export function ReportsAndAuditScreen({
  period,
  runId,
  tabIndex,
}: {
  period: string;
  runId?: string;
  tabIndex: number;
}) {
  const [glossary, setGlossary] = useState<any[]>([]);

  useEffect(() => {
    v1Api.semanticGlossary().then(setGlossary).catch(() => {});
  }, []);

  return (
    <div className="space-y-5">
      {tabIndex === 0 && (
        <div className="rounded-lg border border-line bg-white p-6 space-y-4">
          <div>
            <h3 className="text-base font-semibold text-navy">Watermarked Audit & Finance Packs ({period})</h3>
            <p className="text-xs text-muted">
              Exports automatically stamp <strong>DRAFT - UNAPPROVED SIMULATION</strong> unless generated from an Approved Immutable Run.
            </p>
          </div>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={() => v1Api.downloadExport(period, 'csv', runId)}
              className="inline-flex items-center gap-2 rounded-md bg-navy px-4 py-2.5 text-sm font-semibold text-white hover:bg-navy-hover"
            >
              <Download className="size-4" /> Download CSV Pack
            </button>
            <button
              type="button"
              onClick={() => v1Api.downloadExport(period, 'xlsx', runId)}
              className="inline-flex items-center gap-2 rounded-md bg-teal px-4 py-2.5 text-sm font-semibold text-white hover:bg-teal-dark"
            >
              <FileSpreadsheet className="size-4" /> Download Multi-Sheet Excel (.xlsx)
            </button>
            <button
              type="button"
              onClick={() => v1Api.downloadExport(period, 'xlsx_suite', runId)}
              className="inline-flex items-center gap-2 rounded-md border border-navy px-4 py-2.5 text-sm font-semibold text-navy hover:bg-subtle"
            >
              <FileSpreadsheet className="size-4" /> 7-Report Audit Workbook (.xlsx)
            </button>
            <button
              type="button"
              onClick={() => v1Api.downloadExport(period, 'pdf', runId)}
              className="inline-flex items-center gap-2 rounded-md bg-[#711C3A] px-4 py-2.5 text-sm font-semibold text-white hover:opacity-90"
            >
              <Download className="size-4" /> Executive Watermarked PDF (.pdf)
            </button>
          </div>
        </div>
      )}

      {tabIndex === 1 && (
        <div className="rounded-lg border border-line bg-white p-5">
          <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
            <BookOpen className="size-4 text-teal" /> Governed Semantic Policy Glossary (D24_policy_clause)
          </h3>
          <div className="max-h-96 overflow-auto space-y-2">
            {glossary.map((g, idx) => (
              <div key={idx} className="rounded border border-line bg-subtle p-3 text-xs">
                <div className="font-semibold text-navy">{g.policy_id || g.term_id} · {g.clause_id || g.term_name}</div>
                <div className="mt-1 text-muted">{g.rule_text || g.clause_text || g.definition || JSON.stringify(g)}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {tabIndex === 2 && <AssistantPanel period={period} runId={runId} />}
    </div>
  );
}

export function ConfigurationAndState3Screen({ tabIndex }: { tabIndex: number }) {
  const [policies, setPolicies] = useState<any[]>([]);
  const [state3, setState3] = useState<any>(null);
  const [routeComp, setRouteComp] = useState<any>(null);
  const [thresholdVal, setThresholdVal] = useState('0.15');
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => {
    v1Api.getPolicies().then(setPolicies).catch((e) => setMsg(e.message));
    v1Api.state3Overview().then(setState3).catch(() => {});
  };
  useEffect(load, []);

  const saveThreshold = async () => {
    setMsg(null);
    try {
      await v1Api.updatePolicy('r13_old_stock_threshold', thresholdVal);
      setMsg('Updated R13 old-stock threshold policy.');
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const runRouteSim = async () => {
    setMsg(null);
    try {
      const out = await v1Api.compareState3Routes([
        { route_name: 'Route A (Thailand)', revenue: '100000', mfg_cost: '68000', logistics_duties: '7000', tax_rate_pct: '17', qualified: true, tax_compliant: true },
        { route_name: 'Route B (Alternate)', revenue: '100000', mfg_cost: '66000', logistics_duties: '11000', tax_rate_pct: '22', qualified: true, tax_compliant: true },
        { route_name: 'Route C (Unqualified)', revenue: '100000', mfg_cost: '55000', logistics_duties: '4000', tax_rate_pct: '15', qualified: false, tax_compliant: true },
      ]);
      setRouteComp(out);
    } catch (e: any) {
      setMsg(e.message || 'Role lacks permission for State 3 simulation');
    }
  };

  return (
    <div className="space-y-5">
      {msg && <div className="rounded-md border border-amber-border bg-amber-bg px-4 py-2 text-sm text-amber-dark">{msg}</div>}

      {tabIndex === 0 && (
        <div className="rounded-lg border border-line bg-white p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-navy">
              <Settings className="size-4 text-teal" /> Configurable State 2 Policy & Convention Thresholds
            </h3>
            <span className="text-xs text-muted">Requires Administrator role to edit</span>
          </div>
          <div className="flex gap-2">
            <input value={thresholdVal} onChange={(e) => setThresholdVal(e.target.value)} className="rounded border border-line px-3 py-1.5 text-sm" />
            <button type="button" onClick={saveThreshold} className="rounded-md bg-navy px-4 py-1.5 text-xs font-semibold text-white">
              Update R13 Threshold
            </button>
          </div>
          <table className="w-full text-left text-xs">
            <thead className="bg-subtle text-muted">
              <tr>
                <th className="px-3 py-2">Policy Key</th>
                <th className="px-3 py-2">Value</th>
                <th className="px-3 py-2">Description</th>
                <th className="px-3 py-2">Version</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {policies.map((p) => (
                <tr key={p.policy_key}>
                  <td className="px-3 py-2 font-mono font-semibold text-navy">{p.policy_key}</td>
                  <td className="px-3 py-2 font-mono text-teal-dark">{p.policy_value}</td>
                  <td className="px-3 py-2 text-muted">{p.description}</td>
                  <td className="px-3 py-2">{p.policy_version}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tabIndex === 1 && (
        <div className="space-y-4">
          <div className="rounded-lg border border-amber-border bg-amber-bg/50 px-4 py-3 text-xs font-medium text-amber-dark">
            SEGREGATED STATE 3 PLANNING ENVIRONMENT — What-if simulations never modify State 2 statutory or management actuals.
          </div>
          <div className="rounded-lg border border-line bg-white p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-navy">
                <FlaskConical className="size-4 text-teal" /> After-Tax Route Optimization & Feasibility Simulator (G10 / G15)
              </h3>
              <button type="button" onClick={runRouteSim} className="rounded-md bg-teal px-4 py-2 text-sm font-semibold text-white">
                Compare Multi-Country Routes
              </button>
            </div>
            {routeComp && (
              <div className="space-y-3">
                <div className="text-sm font-semibold text-navy">
                  Best Feasible Route: <span className="text-teal-dark">{routeComp.recommended_feasible_route}</span> · Top-2 Spread: ${routeComp.top_two_after_tax_spread}
                </div>
                <table className="w-full text-left text-xs">
                  <thead className="bg-subtle text-muted">
                    <tr>
                      <th className="px-3 py-2">Route</th>
                      <th className="px-3 py-2 text-right">Revenue</th>
                      <th className="px-3 py-2 text-right">Mfg Cost</th>
                      <th className="px-3 py-2 text-right">Logistics/Duties</th>
                      <th className="px-3 py-2 text-right">Tax %</th>
                      <th className="px-3 py-2 text-right">After-Tax Profit</th>
                      <th className="px-3 py-2">Feasibility</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line tabular-nums">
                    {routeComp.routes.map((r: any) => (
                      <tr key={r.scenario_id}>
                        <td className="px-3 py-2 font-semibold text-navy">{r.route_name}</td>
                        <td className="px-3 py-2 text-right font-mono">${r.revenue}</td>
                        <td className="px-3 py-2 text-right font-mono">${r.mfg_cost}</td>
                        <td className="px-3 py-2 text-right font-mono">${r.logistics_duties}</td>
                        <td className="px-3 py-2 text-right">{r.tax_rate_pct}%</td>
                        <td className="px-3 py-2 text-right font-mono font-bold text-teal-dark">${r.after_tax_profit}</td>
                        <td className={`px-3 py-2 font-semibold ${r.feasible ? 'text-teal-dark' : 'text-danger'}`}>
                          {r.feasible ? 'FEASIBLE' : `INFEASIBLE (${r.constraint_notes})`}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {state3 && (
              <div className="text-xs text-muted">
                Loaded {state3.route_lanes.length} E15 lanes · {state3.demand_forecast_bands.length} D27 forecast bands · {state3.supply_constraints.length} D28 constraints.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
