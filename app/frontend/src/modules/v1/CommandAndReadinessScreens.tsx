import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  Check,
  Database,
  FileWarning,
  ShieldAlert,
  Upload,
} from 'lucide-react';
import {
  CountryProfitGroupedBarChart,
  DonutDistributionCard,
  ProductNetworkOverviewCard,
} from '../../components/Infographics';
import { v1Api } from '../../services/v1Api';

export function CommandCentreScreen({
  period,
  runId,
  varianceBasis,
  decompositionMode,
  inventoryMethod,
  onExplain,
  onNavigate,
}: {
  period: string;
  runId?: string;
  varianceBasis: string;
  decompositionMode: string;
  inventoryMethod: string;
  onExplain: (metricId: string) => void;
  onNavigate: (mod: any, tab?: number) => void;
}) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    setErr(null);
    v1Api
      .commandCentre({
        period,
        run_id: runId,
        variance_basis: varianceBasis,
        decomposition_mode: decompositionMode,
        inventory_method: inventoryMethod,
      })
      .then(setData)
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [period, runId, varianceBasis, decompositionMode, inventoryMethod]);

  if (loading) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">Computing State 2 Decimal command summary...</div>;
  if (err) return <div className="rounded-lg border border-danger-border bg-danger-bg p-4 text-sm text-danger">{err}</div>;
  if (!data) return null;

  const kpiCards = [
    { key: 'manufacturing_variance', label: 'Manufacturing Variance', kpi: data.kpis.total_variance, mod: 'variance', verified: false },
    { key: 'cogs_normalization', label: 'COGS Normalization', kpi: data.kpis.cogs_normalization, mod: 'cogs', verified: false },
    { key: 'inventory_attribution', label: 'SOH TP Reserve', kpi: data.kpis.soh_tp_reserve, mod: 'inventory', verified: false },
    { key: 'country_bridge', label: 'Group Net TP Elimination', kpi: data.kpis.net_tp_elimination, mod: 'country', verified: data.net_to_zero_verified },
  ];

  const matDist = data.material_distribution || {
    total_unique_materials: 0,
    raw_materials: 0,
    intermediate_products: 0,
    finished_products: 0,
  };
  const netOverview = data.network_overview || { countries: [], links: [] };
  const profitRows = (data.country_summary || []).map((r: any) => ({
    country: r.country,
    reported: Number(r.reported_profit) || 0,
    normalized: Number(r.normalized_profit) || 0,
  }));

  return (
    <div className="space-y-5">
      {/* Unified Readiness / Reconciliation / Review Queue Banner */}
      <div className="grid divide-y divide-line rounded-xl border border-line bg-subtle md:grid-cols-3 md:divide-x md:divide-y-0">
        <div className="flex items-center justify-between gap-3 px-5 py-3.5">
          <div>
            <div className="text-sm font-semibold text-ink">Data readiness</div>
            <div className="mt-0.5 text-xs text-muted">
              {data.readiness.total_tables} tables · {data.readiness.total_canonical_rows.toLocaleString()} rows
            </div>
          </div>
          <span
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold ${
              data.readiness.critical_blocking
                ? 'border border-danger-border bg-danger-bg text-danger'
                : 'border border-roseedge bg-rosewash text-wine'
            }`}
          >
            {data.readiness.critical_blocking ? <ShieldAlert className="size-3.5" /> : <Check className="size-3.5" />}
            {data.readiness.critical_blocking ? 'Blocked' : 'Ready'}
          </span>
        </div>

        <div className="flex items-center justify-between gap-3 px-5 py-3.5">
          <div className="text-sm font-semibold text-ink">GL 4010000</div>
          <span
            className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold ${
              data.gl_reconciled
                ? 'border border-roseedge bg-rosewash text-wine'
                : 'border border-danger-border bg-danger-bg text-danger'
            }`}
          >
            <Check className="size-3.5" />
            {data.gl_reconciled ? 'Reconciled' : 'Variance Diff'}
          </span>
        </div>

        <button
          type="button"
          onClick={() => onNavigate('exceptions', 0)}
          className="flex items-center justify-between gap-3 px-5 py-3.5 text-left transition-colors hover:bg-rosewash/50"
        >
          <div>
            <div className="text-sm font-semibold text-ink">Review queue</div>
            <div className="mt-0.5 text-xs text-muted">{data.open_exceptions_count} open items</div>
          </div>
          <span className="text-xs font-semibold text-wine">Inspect →</span>
        </button>
      </div>

      {/* 4 Executive Decimal KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpiCards.map((c) => (
          <div key={c.key} className="rounded-xl border border-line bg-white p-4">
            <div className="text-xs font-medium text-muted">{c.label}</div>
            <div className="mt-2 flex items-center justify-between gap-2">
              <div className="text-[24px] font-bold leading-8 tracking-[-0.03em] text-ink tabular-nums">
                ${Number(c.kpi.amount).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
              </div>
              {c.verified && (
                <span className="inline-flex shrink-0 items-center gap-1 rounded-full border border-roseedge bg-rosewash px-2.5 py-0.5 text-[11px] font-semibold text-wine">
                  <Check className="size-3" /> Verified
                </span>
              )}
            </div>
            <div className="mt-2.5 flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => onExplain(c.key)}
                className="inline-flex items-center gap-1 text-xs font-semibold text-wine hover:underline"
              >
                <span>View calculation</span>
                <ArrowRight className="size-3" />
              </button>
              <button
                type="button"
                onClick={() => onNavigate(c.mod, 0)}
                className="text-xs font-medium text-muted hover:text-wine"
              >
                Explore
              </button>
            </div>
          </div>
        ))}
      </div>

      {/* Visual Infographics Row (Product Network Overview + Material Distribution Donut) */}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ProductNetworkOverviewCard
            countries={netOverview.countries}
            links={netOverview.links}
            onExplore={() => onNavigate('flow', 0)}
          />
        </div>
        <DonutDistributionCard
          title="Material distribution"
          subtitle="By material classification (D15)"
          centerValue={matDist.total_unique_materials}
          centerLabel="Materials"
          slices={[
            { label: 'Raw materials', value: matDist.raw_materials, color: '#c28538' },
            { label: 'Intermediate products', value: matDist.intermediate_products, color: '#8d4961' },
            { label: 'Finished products', value: matDist.finished_products, color: '#711c3a' },
          ]}
        />
      </div>

      {/* Country Legal vs Normalized Profit Bridge + Grouped Horizontal Bar Chart */}
      <div className="rounded-xl border border-line bg-white p-5">
        <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-ink">Country legal vs normalized profit</h2>
            <p className="mt-0.5 text-xs text-muted">Reported EBIT and TP adjustments · USD · {period}</p>
          </div>
          <button
            type="button"
            onClick={() => onExplain('country_bridge')}
            className="rounded-md border border-roseedge bg-white px-3.5 py-1.5 text-xs font-semibold text-wine hover:bg-rosewash"
          >
            Show calculation & evidence
          </button>
        </div>

        <div className="grid items-center gap-5 lg:grid-cols-4">
          <div className="lg:col-span-3">
            <CountryProfitGroupedBarChart rows={profitRows} />
          </div>
          <div className="rounded-xl border border-line bg-subtle p-4">
            <div className="text-xs font-semibold text-ink">Net TP adjustment</div>
            <div className="mt-2 flex items-center justify-between gap-2">
              <span className="text-2xl font-bold text-ink tabular-nums">
                ${data.group_totals?.net_tp_adjustment || data.kpis.net_tp_elimination.amount}
              </span>
              <span className="inline-flex items-center gap-1 rounded-full border border-roseedge bg-rosewash px-2.5 py-0.5 text-xs font-semibold text-wine">
                <Check className="size-3" /> {data.net_to_zero_verified ? 'Verified' : 'Check'}
              </span>
            </div>
            <p className="mt-2 text-xs text-muted">External duties tracked separately (non-eliminable)</p>
          </div>
        </div>

        <div className="mt-5 overflow-x-auto border-t border-line pt-4">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-line bg-subtle text-xs font-semibold text-muted">
              <tr>
                <th className="px-3 py-2">Country</th>
                <th className="px-3 py-2">Entity</th>
                <th className="px-3 py-2 text-right">Reported profit</th>
                <th className="px-3 py-2 text-right">TP adjustment</th>
                <th className="px-3 py-2 text-right text-[#b45309]">External duties</th>
                <th className="px-3 py-2 text-right">Normalized profit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line tabular-nums">
              {(data.country_summary || []).map((r: any) => (
                <tr key={r.entity_id} className="hover:bg-subtle/60">
                  <td className="px-3 py-2.5 font-semibold text-ink">{r.country}</td>
                  <td className="px-3 py-2.5 text-xs text-muted">{r.entity_id}</td>
                  <td className="px-3 py-2.5 text-right font-mono">${Number(r.reported_profit).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                  <td className="px-3 py-2.5 text-right font-mono">
                    {Number(r.tp_adjustment) > 0 ? '+' : ''}${Number(r.tp_adjustment).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-[#b45309]">${Number(r.external_duties_non_eliminable).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                  <td className="px-3 py-2.5 text-right font-mono font-semibold text-ink">${Number(r.normalized_profit).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function DataReadinessScreen({ tabIndex }: { tabIndex: number }) {
  const [dq, setDq] = useState<any>(null);
  const [invalidRes, setInvalidRes] = useState<any>(null);
  const [csvText, setCsvText] = useState('billing_id,line_no,ipc,qty\nIMP-UI-01,1,DEMO-RM-001,100');
  const [dsName, setDsName] = useState('D13_intercompany_bill_line');
  const [isLate, setIsLate] = useState(false);
  const [importResult, setImportResult] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => {
    v1Api.ingestionDashboard().then(setDq).catch((e) => setMsg(e.message));
  };
  useEffect(load, []);

  const runImport = async () => {
    setMsg(null);
    try {
      const res = await v1Api.ingestionImport({
        dataset_name: dsName,
        csv_content: csvText,
        import_mode: 'incremental',
        is_late_arriving: isLate,
      });
      setImportResult(res);
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const runInvalidSuite = async () => {
    const res = await v1Api.invalidFixtures();
    setInvalidRes(res);
  };

  const resolveQ = async (qid: string) => {
    try {
      await v1Api.resolveQuarantine(qid);
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  if (!dq) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">Loading C1 Data Readiness telemetry...</div>;

  return (
    <div className="space-y-5">
      {msg && <div className="rounded-md border border-amber-border bg-amber-bg px-4 py-2.5 text-sm text-amber-dark">{msg}</div>}

      <div className="grid gap-4 sm:grid-cols-4">
        <div className="rounded-lg border border-line bg-white p-4">
          <div className="text-xs text-muted">Canonical Tables</div>
          <div className="mt-1 text-2xl font-bold text-navy">{dq.total_tables}</div>
          <div className="text-xs text-teal">{dq.total_canonical_rows.toLocaleString()} total rows</div>
        </div>
        <div className="rounded-lg border border-line bg-white p-4">
          <div className="text-xs text-muted">Validation Checks (v2)</div>
          <div className="mt-1 text-2xl font-bold text-teal">{dq.validation_passed} PASS</div>
          <div className="text-xs text-muted">{dq.validation_failed} failed</div>
        </div>
        <div className="rounded-lg border border-line bg-white p-4">
          <div className="text-xs text-muted">Unresolved Critical Errors</div>
          <div className={`mt-1 text-2xl font-bold ${dq.unresolved_critical_count > 0 ? 'text-danger' : 'text-navy'}`}>
            {dq.unresolved_critical_count}
          </div>
          <div className="text-xs text-muted">{dq.critical_blocking ? 'Close run FINAL blocked' : 'No critical blockers'}</div>
        </div>
        <div className="rounded-lg border border-line bg-white p-4">
          <div className="text-xs text-muted">Source Adapters</div>
          <div className="mt-1 text-2xl font-bold text-navy">{dq.adapters.length}</div>
          <div className="text-xs text-muted">CSV, Excel active · SFTP/SAP configurable</div>
        </div>
      </div>

      {tabIndex === 0 && (
        <div className="space-y-4">
          {(dq.quarantine_rows || []).length > 0 && (
            <div className="rounded-lg border border-amber-border bg-white p-4">
              <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-amber-dark">
                <FileWarning className="size-4" /> Quarantine Queue ({dq.quarantine_rows.length})
              </h3>
              <div className="max-h-56 overflow-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-subtle text-muted">
                    <tr>
                      <th className="px-3 py-2">Quarantine ID</th>
                      <th className="px-3 py-2">Dataset</th>
                      <th className="px-3 py-2">Code</th>
                      <th className="px-3 py-2">Severity</th>
                      <th className="px-3 py-2">Detail</th>
                      <th className="px-3 py-2">Owner</th>
                      <th className="px-3 py-2">Action</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {dq.quarantine_rows.map((q: any) => (
                      <tr key={q.quarantine_id}>
                        <td className="px-3 py-2 font-mono">{q.quarantine_id}</td>
                        <td className="px-3 py-2">{q.dataset_name}</td>
                        <td className="px-3 py-2 font-semibold">{q.error_code}</td>
                        <td className="px-3 py-2">{q.severity}</td>
                        <td className="px-3 py-2">{q.detail}</td>
                        <td className="px-3 py-2">{q.owner_role}</td>
                        <td className="px-3 py-2">
                          {q.resolved ? (
                            <span className="text-teal font-semibold">Resolved</span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => resolveQ(q.quarantine_id)}
                              className="rounded border border-teal px-2 py-0.5 text-teal hover:bg-teal hover:text-white"
                            >
                              Mark Resolved
                            </button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
              <Database className="size-4 text-teal" /> 55 Canonical Dataset Completeness & Checksums
            </h3>
            <div className="max-h-[420px] overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-subtle text-muted">
                  <tr>
                    <th className="px-3 py-2">ID</th>
                    <th className="px-3 py-2">Dataset</th>
                    <th className="px-3 py-2">Category</th>
                    <th className="px-3 py-2 text-right">Received</th>
                    <th className="px-3 py-2 text-right">Valid</th>
                    <th className="px-3 py-2 text-right">Rejected</th>
                    <th className="px-3 py-2">Severity</th>
                    <th className="px-3 py-2">Owner</th>
                    <th className="px-3 py-2">Checksum (SHA-256)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line tabular-nums">
                  {dq.datasets.map((d: any) => (
                    <tr key={d.dataset_name} className="hover:bg-subtle">
                      <td className="px-3 py-2 font-mono font-semibold text-navy">{d.table_id}</td>
                      <td className="px-3 py-2 font-medium">{d.dataset_name}</td>
                      <td className="px-3 py-2 text-muted">{d.category}</td>
                      <td className="px-3 py-2 text-right">{d.records_received.toLocaleString()}</td>
                      <td className="px-3 py-2 text-right text-teal-dark">{d.records_valid.toLocaleString()}</td>
                      <td className="px-3 py-2 text-right">{d.records_rejected}</td>
                      <td className="px-3 py-2">{d.severity}</td>
                      <td className="px-3 py-2">{d.responsible_owner}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-muted">{(d.checksum_sha256 || '').slice(0, 14)}...</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tabIndex === 1 && (
        <div className="rounded-lg border border-line bg-white p-5 space-y-4">
          <h3 className="flex items-center gap-2 text-sm font-semibold text-navy">
            <Upload className="size-4 text-teal" /> Idempotent Checksum Ingestion & Late-Arriving Snapshot Test
          </h3>
          <div className="grid gap-4 md:grid-cols-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-muted">Target Dataset</label>
              <select
                value={dsName}
                onChange={(e) => setDsName(e.target.value)}
                className="min-h-10 w-full rounded-md border border-line px-3 text-sm"
              >
                <option value="D13_intercompany_bill_line">D13_intercompany_bill_line</option>
                <option value="D08_stock_on_hand">D08_stock_on_hand</option>
                <option value="D06_bom_edge">D06_bom_edge</option>
                <option value="D18_fx_rate">D18_fx_rate</option>
              </select>
            </div>
            <div className="flex items-end gap-2">
              <label className="flex items-center gap-2 text-sm text-navy">
                <input type="checkbox" checked={isLate} onChange={(e) => setIsLate(e.target.checked)} />
                Late-arriving snapshot (preserves historical approved runs)
              </label>
            </div>
          </div>
          <textarea
            rows={4}
            value={csvText}
            onChange={(e) => setCsvText(e.target.value)}
            className="w-full rounded-md border border-line p-3 font-mono text-xs"
          />
          <button
            type="button"
            onClick={runImport}
            className="rounded-md bg-navy px-4 py-2 text-sm font-semibold text-white hover:bg-navy-hover"
          >
            Ingest Snapshot (Re-click to verify checksum idempotency)
          </button>
          {importResult && (
            <pre className="rounded-md border border-line bg-subtle p-3 font-mono text-xs text-navy">
              {JSON.stringify(importResult, null, 2)}
            </pre>
          )}
        </div>
      )}

      {tabIndex === 2 && (
        <div className="rounded-lg border border-line bg-white p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="flex items-center gap-2 text-sm font-semibold text-navy">
                <AlertTriangle className="size-4 text-amber" /> Invalid Fixture Evaluation Suite (I01–I12)
              </h3>
              <p className="text-xs text-muted">Evaluates all 12 invalid cases non-destructively against C1/C2/C3 guards.</p>
            </div>
            <button
              type="button"
              onClick={runInvalidSuite}
              className="rounded-md bg-teal px-4 py-2 text-sm font-semibold text-white hover:bg-teal-dark"
            >
              Run I01–I12 Guard Suite
            </button>
          </div>
          {invalidRes && (
            <div className="space-y-3">
              <div className="text-sm font-semibold text-teal-dark">
                Detected {invalidRes.detected} / {invalidRes.total} Invalid Cases
              </div>
              <div className="grid gap-2 md:grid-cols-2">
                {invalidRes.cases.map((c: any) => (
                  <div key={c.case_id} className="rounded-md border border-line bg-subtle p-3 text-xs">
                    <div className="flex items-center justify-between font-semibold text-navy">
                      <span>{c.case_id} · {c.rule}</span>
                      <span className={c.detected ? 'text-teal-dark' : 'text-danger'}>{c.detected ? 'DETECTED' : 'MISSED'}</span>
                    </div>
                    <div className="mt-1 text-muted">{c.errors?.[0]?.detail}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
