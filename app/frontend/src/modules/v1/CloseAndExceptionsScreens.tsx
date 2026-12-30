import React, { useEffect, useState } from 'react';
import { CheckCircle2, Lock, Play, PlusCircle, ShieldCheck } from 'lucide-react';
import { v1Api } from '../../services/v1Api';

export function CloseCockpitV1Screen({
  period,
  canApprove = false,
  canCalculate = false,
  varianceBasis,
  decompositionMode,
  inventoryMethod,
  onSelectRunId,
  tabIndex,
}: {
  period: string;
  canApprove?: boolean;
  canCalculate?: boolean;
  varianceBasis: string;
  decompositionMode: string;
  inventoryMethod: string;
  onSelectRunId: (id: string) => void;
  tabIndex: number;
}) {
  const [data, setData] = useState<any>(null);
  const [runMode, setRunMode] = useState<'PRELIMINARY' | 'FINAL'>('PRELIMINARY');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => {
    setData(null);
    v1Api.listRuns(period).then(setData).catch((e) => setMsg(e.message));
  };
  useEffect(load, [period]);

  const startRun = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await v1Api.executeCloseRun({
        period,
        run_mode: runMode,
        decomposition_mode: decompositionMode,
        variance_basis: varianceBasis,
        inventory_method: inventoryMethod,
        sync: true,
      });
      onSelectRunId(res.run_id);
      setMsg(`Executed 14-step Close Run ${res.run_id} (${res.job?.status}).`);
      load();
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  };

  const approveRun = async (runId: string) => {
    setMsg(null);
    try {
      const out = await v1Api.approveCloseRun(runId);
      setMsg(`Run ${out.run_id} APPROVED and locked IMMUTABLE by ${out.approved_by}.`);
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  if (!data) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">{msg || 'Loading close runs…'}</div>;

  return (
    <div className="space-y-5">
      {msg && <div className="rounded-md border border-teal-border bg-teal-bg px-4 py-2.5 text-sm text-teal-dark">{msg}</div>}

      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-line bg-white p-4">
        {canCalculate && <div className="flex items-center gap-3">
          <select value={runMode} onChange={(e) => setRunMode(e.target.value as any)} className="min-h-10 rounded border border-line px-3 text-sm">
            <option value="PRELIMINARY">Preliminary Close Run (MFR13 Draft)</option>
            <option value="FINAL">Final Close Run (Gated by Critical Checks)</option>
          </select>
          <button
            type="button"
            onClick={startRun}
            disabled={busy}
            className="inline-flex min-h-10 items-center gap-2 rounded-md bg-navy px-4 text-sm font-semibold text-white hover:bg-navy-hover disabled:opacity-50"
          >
            <Play className="size-4" /> {busy ? 'Running 14 Steps...' : runMode === "FINAL" ? "Run checks & submit for review" : "Calculate draft"}
          </button>
        </div>}
        <div className="text-xs text-muted">Self-approval blocked · Approved runs are immutable</div>
      </div>

      {tabIndex === 0 && (
        <div className="space-y-4">
          <div className="rounded-lg border border-line bg-white p-5">
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-ink">Close workflow</h3>
                <p className="text-xs text-muted">Orchestrated 14-step State 2 validation, tracing, normalization & immutable seal</p>
              </div>
              <span className="inline-flex items-center gap-1.5 rounded-full border border-roseedge bg-rosewash px-3 py-1 text-xs font-semibold text-wine">
                <span className="size-1.5 rounded-full bg-wine" />
                {data.runs.some((r: any) => r.is_immutable) ? 'Approved run locked' : 'Review required'}
              </span>
            </div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
              {[
                { step: '01', label: 'Data ingestion', done: true },
                { step: '02', label: 'Master approval', done: true },
                { step: '03', label: 'GL tie-out', done: true },
                { step: '04', label: 'Product tracing', done: data.runs.length > 0 },
                { step: '05', label: 'COGS norm.', done: data.runs.length > 0 },
                { step: '06', label: 'Inventory SOH', done: data.runs.length > 0 },
                { step: '07', label: 'Country EBIT', done: data.runs.length > 0 },
                { step: '08', label: 'Final approval', done: data.runs.some((r: any) => r.is_immutable) },
              ].map((st) => (
                <div key={st.step} className="flex flex-col items-center text-center">
                  <div
                    className={`flex size-8 items-center justify-center rounded-full border text-xs font-semibold ${
                      st.done
                        ? 'border-wine bg-wine text-white'
                        : 'border-roseedge bg-rosewash text-wine'
                    }`}
                  >
                    {st.done ? <CheckCircle2 className="size-4" /> : st.step}
                  </div>
                  <div className="mt-1.5 text-[11px] font-medium text-ink">{st.label}</div>
                </div>
              ))}
            </div>
          </div>

        <div className="rounded-lg border border-line bg-white p-4">
          <h3 className="mb-3 text-sm font-semibold text-navy">Executed State 2 Runs ({data.runs.length})</h3>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-line bg-subtle text-muted">
                <tr>
                  <th className="px-3 py-2">Run ID</th>
                  <th className="px-3 py-2">Mode</th>
                  <th className="px-3 py-2">Conventions</th>
                  <th className="px-3 py-2">Submitted By</th>
                  <th className="px-3 py-2">Status</th>
                  <th className="px-3 py-2">Approved By</th>
                  <th className="px-3 py-2">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {data.runs.map((r: any) => (
                  <tr key={r.run_id} className="hover:bg-subtle">
                    <td className="px-3 py-2 font-mono font-semibold text-navy">
                      <button type="button" onClick={() => onSelectRunId(r.run_id)} className="hover:underline">
                        {r.run_id}
                      </button>
                    </td>
                    <td className="px-3 py-2">{r.run_mode}</td>
                    <td className="px-3 py-2 font-mono text-[11px]">{r.variance_basis} / {r.decomposition_mode} / {r.inventory_method}</td>
                    <td className="px-3 py-2">{r.submitted_by}</td>
                    <td className="px-3 py-2">
                      <span className={`inline-flex items-center gap-1 font-semibold ${r.is_immutable ? 'text-teal-dark' : 'text-amber-dark'}`}>
                        {r.is_immutable ? <Lock className="size-3" /> : null}
                        {r.status}
                      </span>
                    </td>
                    <td className="px-3 py-2">{r.approved_by || '—'}</td>
                    <td className="px-3 py-2">
                      {canApprove && !r.is_immutable && r.status === "COMPLETED" && r.run_mode === "FINAL" && r.manifest?.mfr13_gate === "FINAL_READY" ? (
                        <button
                          type="button"
                          onClick={() => window.confirm("Approve and permanently lock " + r.run_id + "?") && approveRun(r.run_id)}
                          className="rounded bg-teal px-2.5 py-1 text-white hover:bg-teal-dark"
                        >
                          Approve & Lock
                        </button>
                      ) : (
                        <span className="text-muted">{r.is_immutable ? 'Immutable' : '—'}</span>
                      )}
                    </td>
                  </tr>
                ))}
                {!data.runs.length && (
                  <tr>
                    <td colSpan={7} className="px-3 py-6 text-center text-muted">
                      No custom runs executed yet for {period}. Click "Execute 14-Step Close Run" above.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
        </div>
      )}

      {tabIndex === 1 && (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="mb-2 text-sm font-semibold text-navy">Working Day Close Calendar (D30)</h3>
            <div className="max-h-72 overflow-auto space-y-2 text-xs">
              {(data.close_calendar || []).map((c: any, idx: number) => (
                <div key={idx} className="flex items-center justify-between rounded border border-line bg-subtle px-3 py-2">
                  <div>
                    <div className="font-semibold text-navy">{c.entity_id} · {c.milestone}</div>
                    <div className="text-muted">{c.working_day_label} · Due {c.due_at}</div>
                  </div>
                  <span className="font-semibold text-teal-dark">{c.status}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="mb-2 text-sm font-semibold text-navy">Canonical Run Manifests (E03)</h3>
            <div className="max-h-72 overflow-auto space-y-2 text-xs">
              {(data.canonical_e03_manifests || []).map((m: any) => (
                <div key={m.run_id} className="rounded border border-line bg-subtle px-3 py-2">
                  <div className="font-mono font-semibold text-navy">{m.run_id} · {m.status}</div>
                  <div className="text-muted">Policy: {m.policy_version} · Snapshot: {m.input_snapshot_id}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function ExceptionsAndApprovalsScreen({ period, tabIndex, canAssign = false, canResolve = false }: { period: string; tabIndex: number; canAssign?: boolean; canResolve?: boolean }) {
  const [exceptions, setExceptions] = useState<any[]>([]);
  const [audit, setAudit] = useState<any>(null);
  const [title, setTitle] = useState('Investigate GL 4010000 timing variance');
  const [detail, setDetail] = useState('Check process order vs GR posting window.');
  const [msg, setMsg] = useState<string | null>(null);

  const load = () => {
    v1Api.listExceptions(period).then(setExceptions).catch((e) => setMsg(e.message));
    v1Api.auditEvents().then(setAudit).catch(() => {});
  };
  useEffect(load, [period]);

  const addExc = async () => {
    setMsg(null);
    try {
      await v1Api.createException({
        period,
        category: 'GL_RECONCILIATION',
        severity: 'HIGH',
        title,
        detail,
        owner_role: 'Finance Approver',
      });
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const resolveExc = async (id: string) => {
    setMsg(null);
    try {
      const note = window.prompt('Enter the resolution and supporting evidence')?.trim();
      if (!note) return;
      await v1Api.resolveException(id, note);
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  return (
    <div className="space-y-5">
      {msg && <div className="rounded-md border border-amber-border bg-amber-bg px-4 py-2.5 text-sm text-amber-dark">{msg}</div>}

      {tabIndex === 0 && (
        <div className="grid gap-4 lg:grid-cols-3">
          {canAssign && <div className="rounded-lg border border-line bg-white p-4 space-y-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-navy">
              <PlusCircle className="size-4 text-teal" /> Log Exception for Review
            </h3>
            <input value={title} onChange={(e) => setTitle(e.target.value)} className="w-full rounded border border-line px-3 py-2 text-xs" />
            <textarea rows={3} value={detail} onChange={(e) => setDetail(e.target.value)} className="w-full rounded border border-line p-2 text-xs" />
            <button type="button" onClick={addExc} className="w-full rounded-md bg-navy py-2 text-xs font-semibold text-white">
              Create Exception
            </button>
          </div>}

          <div className="lg:col-span-2 rounded-lg border border-line bg-white p-4 space-y-3">
            <h3 className="flex items-center gap-2 text-sm font-semibold text-navy">
              <ShieldCheck className="size-4 text-teal" /> Exception Queue ({exceptions.length})
            </h3>
            <div className="max-h-96 overflow-auto space-y-2">
              {exceptions.map((e) => (
                <div key={e.exception_id} className="flex items-start justify-between gap-3 rounded border border-line bg-subtle p-3 text-xs">
                  <div>
                    <div className="font-semibold text-navy">{e.title} ({e.severity})</div>
                    <div className="text-muted">{e.detail}</div>
                    <div className="mt-1 font-mono text-[11px] text-muted">
                      {e.exception_id} · Owner: {e.owner_role} · Status: {e.status}
                    </div>
                  </div>
                  {canResolve && e.status === 'OPEN' && String(e.exception_id).startsWith('EXC-') && (
                    <button
                      type="button"
                      onClick={() => resolveExc(e.exception_id)}
                      className="shrink-0 rounded bg-teal px-2.5 py-1 text-white hover:bg-teal-dark"
                    >
                      Resolve
                    </button>
                  )}
                  {e.status === 'RESOLVED' && <CheckCircle2 className="size-5 shrink-0 text-teal" />}
                </div>
              ))}
              {!exceptions.length && <div className="text-xs text-muted">No open exceptions for {period}.</div>}
            </div>
          </div>
        </div>
      )}

      {tabIndex === 1 && audit && (
        <div className="rounded-lg border border-line bg-white p-4">
          <h3 className="mb-3 text-sm font-semibold text-navy">Application & Canonical Audit Trail (Correlation ID Tracked)</h3>
          <div className="max-h-96 overflow-auto">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-subtle text-muted">
                <tr>
                  <th className="px-3 py-2">Event ID</th>
                  <th className="px-3 py-2">Correlation ID</th>
                  <th className="px-3 py-2">Actor (Role)</th>
                  <th className="px-3 py-2">Action</th>
                  <th className="px-3 py-2">Resource</th>
                  <th className="px-3 py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {(audit.application_audit_events || []).map((a: any) => (
                  <tr key={a.event_id}>
                    <td className="px-3 py-2 font-mono">{a.event_id}</td>
                    <td className="px-3 py-2 font-mono text-teal-dark">{a.correlation_id}</td>
                    <td className="px-3 py-2">{a.actor_id} ({a.actor_role})</td>
                    <td className="px-3 py-2 font-semibold">{a.action}</td>
                    <td className="px-3 py-2 font-mono">{a.resource_type}:{a.resource_id}</td>
                    <td className="px-3 py-2">{a.created_at}</td>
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
