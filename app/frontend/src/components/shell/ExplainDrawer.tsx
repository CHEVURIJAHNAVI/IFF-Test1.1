import React, { useEffect, useState } from 'react';
import { BookOpen, Calculator, FileCheck2, X } from 'lucide-react';
import { v1Api } from '../../services/v1Api';

function evidenceText(value: unknown): string {
  if (Array.isArray(value)) return value.map(evidenceText).join(', ');
  if (value && typeof value === 'object') return Object.entries(value)
    .map(([key, v]) => key.replace(/_/g, ' ') + ' ' + evidenceText(v)).join(' · ');
  return value == null ? '—' : String(value);
}

export function ExplainDrawer({
  metricId,
  period,
  runId,
  context,
  onClose,
}: {
  metricId: string | null;
  period: string;
  runId?: string;
  context?: Record<string, string>;
  onClose: () => void;
}) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!metricId) return;
    let active = true;
    setLoading(true);
    setErr(null);
    setData(null);
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose(); };
    document.addEventListener('keydown', escape);
    v1Api.explainMetric(metricId, period, runId, context)
      .then(result => { if (active) setData(result); })
      .catch(e => { if (active) setErr(e.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; document.removeEventListener('keydown', escape); };
  }, [metricId, period, runId, context]);

  if (!metricId) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Show calculation and evidence">
      <div className="fixed inset-0 bg-[#23131b]/35" onClick={onClose} />
      <div className="relative z-10 flex h-dvh w-[min(100%,560px)] flex-col border-l border-line bg-white shadow-sm">
        <div className="flex items-start justify-between gap-3 border-b border-line px-6 py-4">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-[0.06em] text-ink">
              <Calculator className="size-3.5" />
              <span>Calculation & evidence</span>
            </div>
            <h2 className="mt-1 text-lg font-medium text-ink">{data?.title || metricId}</h2>
            <p className="text-xs font-medium text-muted">
              Period {period}{data && <> · Policy {data.policy_version} · {data.run_status}</>}
              {context && <> · {context.country || 'Authorized locations'} · Current calculations</>}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close evidence drawer"
            className="inline-flex size-9 items-center justify-center rounded-md text-muted hover:bg-rosewash hover:text-ink"
          >
            <X className="size-5" />
          </button>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-6">
          {loading && <div className="text-sm text-muted">Loading deterministic formula and supporting records...</div>}
          {err && <div className="rounded-md border border-danger-border bg-danger-bg p-3 text-sm text-danger">{err}</div>}
          {data && !loading && (
            <>
              <div className="rounded-lg border border-roseedge bg-rosewash p-4">
                <div className="text-xs font-medium uppercase tracking-wide text-ink">Formula</div>
                <div className="mt-1.5 font-mono text-xs leading-relaxed text-ink">{data.formula}</div>
              </div>

              <div>
                <h3 className="mb-2 flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-muted">
                  <FileCheck2 className="size-4 text-ink" /> Computed Operands
                </h3>
                <p className="mb-2 text-xs text-muted">Period summary · Supporting rows are a sample.</p>
                <dl className="divide-y divide-line text-sm">
                  {Object.entries(data.operands).flatMap(([name, value]) =>
                    (value && typeof value === 'object' ? Object.entries(value) : [[name, value]]).map(([k,v]) =>
                      <div key={name + k} className="flex flex-wrap justify-between gap-2 py-2">
                        <dt className="capitalize">{String(k).replace(/_/g,' ')}</dt>
                        <dd className="tabular-nums">{v == null ? 'Unavailable' : evidenceText(v)}</dd>
                      </div>))}
                </dl>
              </div>

              <div>
                <h3 className="mb-2 flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-muted">
                  <BookOpen className="size-4 text-ink" /> Policy clauses
                </h3>
                <div className="space-y-2">
                  {(data.policy_clauses || []).map((c: any, idx: number) => (
                    <div key={idx} className="rounded-md border border-line bg-white p-3 text-xs">
                      <div className="font-medium text-ink">
                        {c.policy_id} · {c.clause_id} ({c.doc_version})
                      </div>
                      <div className="mt-1 text-muted">{c.rule_text || c.clause_text || evidenceText(c)}</div>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted">
                  Sample Supporting Source Rows ({(data.supporting_rows || []).length})
                </h3>
                <div className="max-h-60 overflow-auto rounded-lg border border-line">
                  <table className="w-full text-left text-xs">
                    <thead className="sticky top-0 bg-subtle text-muted">
                      <tr>
                        {data.supporting_rows?.[0] &&
                          Object.keys(data.supporting_rows[0])
                            .map((k) => (
                              <th key={k} className="border-b border-line px-3 py-2 font-medium">
                                {k}
                              </th>
                            ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {(data.supporting_rows || []).map((r: any, i: number) => (
                        <tr key={i} className="hover:bg-subtle">
                          {Object.keys(data.supporting_rows[0])
                            .map((k) => (
                              <td key={k} className="px-3 py-1.5 font-mono text-[11px] text-ink">
                                {evidenceText(r[k])}
                              </td>
                            ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
