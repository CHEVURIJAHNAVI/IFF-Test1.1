import React, { useEffect, useState } from 'react';
import { Calculator } from 'lucide-react';
import { HorizontalMetricBars } from '../../components/Infographics';
import { v1Api } from '../../services/v1Api';

export function VarianceScreen({
  period,
  varianceBasis,
  setVarianceBasis,
  decompositionMode,
  setDecompositionMode,
  onExplain,
  tabIndex,
}: {
  period: string;
  varianceBasis: string;
  setVarianceBasis: (b: string) => void;
  decompositionMode: string;
  setDecompositionMode: (m: string) => void;
  onExplain: (m: string) => void;
  tabIndex: number;
}) {
  const [data, setData] = useState<any>(null);
  const [splitCalc, setSplitCalc] = useState<any>(null);
  const [decompCalc, setDecompCalc] = useState<any>(null);

  useEffect(() => {
    v1Api
      .varianceSummary({ period, variance_basis: varianceBasis, decomposition_mode: decompositionMode })
      .then(setData);
  }, [period, varianceBasis, decompositionMode]);

  const testGoldenG04 = async (basis: string) => {
    const out = await v1Api.splitPriceUsage({
      planned_qty: '10',
      actual_qty: '12',
      std_unit_cost: '120',
      actual_unit_cost: '150',
      basis,
    });
    setSplitCalc(out);
  };

  const testGoldenG02 = async (mode: string) => {
    const out = await v1Api.decomposeCostMarkup({
      c0: '100',
      m0: '0.20',
      c1: '120',
      m1: '0.25',
      qty: '1',
      mode,
    });
    setDecompCalc(out);
  };

  if (!data) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">Loading C4 Manufacturing Variance...</div>;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4 rounded-lg border border-line bg-white p-4">
        <div className="flex flex-wrap gap-4">
          <div>
            <label className="mb-1 block text-xs text-muted">Price vs Usage Variance Basis</label>
            <select value={varianceBasis} onChange={(e) => setVarianceBasis(e.target.value)} className="min-h-10 rounded border border-line px-3 text-sm">
              <option value="actual_qty">Actual Qty Basis (R08)</option>
              <option value="planned_qty">Planned Qty Basis</option>
              <option value="symmetric">Symmetric Midpoint</option>
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs text-muted">Cost vs Markup Ordering</label>
            <select value={decompositionMode} onChange={(e) => setDecompositionMode(e.target.value)} className="min-h-10 rounded border border-line px-3 text-sm">
              <option value="cost_first">Cost-First Ordering</option>
              <option value="markup_first">Markup-First Ordering</option>
              <option value="symmetric">Symmetric Ordering</option>
            </select>
          </div>
        </div>
        <button
          type="button"
          onClick={() => onExplain('manufacturing_variance')}
          className="inline-flex items-center gap-1.5 rounded-md border border-teal-border bg-teal-bg px-3 py-2 text-xs font-semibold text-teal-dark"
        >
          <Calculator className="size-4" /> Show calculation & evidence
        </button>
      </div>

      {tabIndex === 0 && (
        <>
          <div className="grid gap-4 sm:grid-cols-4">
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">Total Computed Variance</div>
              <div className="mt-1 text-2xl font-bold text-navy tabular-nums">${data.computed_total_variance}</div>
              <div className="text-xs text-muted">{data.order_count} process orders</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">RM Price vs Usage</div>
              <div className="mt-1 text-lg font-bold text-amber-dark tabular-nums">
                ${data.categories.RM_PRICE} / ${data.categories.RM_USAGE}
              </div>
              <div className="text-xs text-muted">TP Related: ${data.categories.TP_RELATED}</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">Work Centre Activity</div>
              <div className="mt-1 text-2xl font-bold text-navy tabular-nums">${data.categories.WORK_CENTRE}</div>
              <div className="text-xs text-muted">Other: ${data.categories.OTHER}</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">GL 4010000 Tie-Out</div>
              <div className={`mt-1 text-lg font-bold ${data.gl_reconciled ? 'text-teal-dark' : 'text-danger'}`}>
                {data.gl_reconciled ? 'RECONCILED' : 'DIFF'}
              </div>
              <div className="text-xs text-muted">GL Total: ${data.gl_4010000_total} (Diff ${data.gl_reconciliation_diff})</div>
            </div>
          </div>

          <div className="rounded-xl border border-line bg-white p-5">
            <h3 className="mb-1 text-[15px] font-semibold text-ink">Manufacturing Variance Decomposition Profile</h3>
            <p className="mb-4 text-xs text-muted">Separating TP-attributed RM price shifts from factory usage & work-centre variance</p>
            <HorizontalMetricBars
              items={[
                { label: 'RM Price Variance (Total)', value: Number(data.categories.RM_PRICE) || 0, display: `$${data.categories.RM_PRICE}`, color: '#711c3a' },
                { label: 'TP-Related Price Attribution', value: Number(data.categories.TP_RELATED) || 0, display: `$${data.categories.TP_RELATED}`, color: '#c28538' },
                { label: 'RM Usage Variance', value: Number(data.categories.RM_USAGE) || 0, display: `$${data.categories.RM_USAGE}`, color: '#8d4961' },
                { label: 'Work Centre Activity', value: Number(data.categories.WORK_CENTRE) || 0, display: `$${data.categories.WORK_CENTRE}`, color: '#aa7689' },
              ]}
            />
          </div>

          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="mb-3 text-sm font-semibold text-navy">Process Order Variance Breakdown (D03)</h3>
            <div className="max-h-80 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-subtle text-muted">
                  <tr>
                    <th className="px-3 py-2">Order ID</th>
                    <th className="px-3 py-2">Plant</th>
                    <th className="px-3 py-2">Output → Comp</th>
                    <th className="px-3 py-2 text-right">Plan/Act Qty</th>
                    <th className="px-3 py-2 text-right">Price Var</th>
                    <th className="px-3 py-2 text-right">Usage Var</th>
                    <th className="px-3 py-2 text-right">TP Attribution</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line tabular-nums">
                  {data.order_lines.slice(0, 60).map((ln: any, idx: number) => (
                    <tr key={idx} className="hover:bg-subtle">
                      <td className="px-3 py-2 font-mono font-semibold text-navy">{ln.order_id}</td>
                      <td className="px-3 py-2">{ln.plant_id}</td>
                      <td className="px-3 py-2">{ln.output_ipc} ← {ln.component_ipc}</td>
                      <td className="px-3 py-2 text-right">{ln.planned_qty} / {ln.actual_qty}</td>
                      <td className="px-3 py-2 text-right font-mono">${ln.price_variance}</td>
                      <td className="px-3 py-2 text-right font-mono">${ln.usage_variance}</td>
                      <td className="px-3 py-2 text-right font-mono text-teal-dark">${ln.tp_related_component}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {tabIndex === 1 && (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">Golden G04 Calculator: Price vs Usage Split</h3>
            <p className="text-xs text-muted">10kg @ $120 planned vs 12kg @ $150 actual (+$600 total)</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => testGoldenG04('actual_qty')} className="rounded bg-navy px-3 py-1.5 text-xs font-semibold text-white">Actual Qty (360/240)</button>
              <button type="button" onClick={() => testGoldenG04('planned_qty')} className="rounded bg-teal px-3 py-1.5 text-xs font-semibold text-white">Planned Qty (300/300)</button>
              <button type="button" onClick={() => testGoldenG04('symmetric')} className="rounded border border-line px-3 py-1.5 text-xs font-semibold">Symmetric (330/270)</button>
            </div>
            {splitCalc && <pre className="rounded border border-line bg-subtle p-3 font-mono text-xs">{JSON.stringify(splitCalc, null, 2)}</pre>}
          </div>

          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">Golden G02 Calculator: Cost vs Markup Decomposition</h3>
            <p className="text-xs text-muted">$100 × 1.20 = $120 → $120 × 1.25 = $150 (+$30/kg)</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => testGoldenG02('cost_first')} className="rounded bg-navy px-3 py-1.5 text-xs font-semibold text-white">Cost-First (24/6)</button>
              <button type="button" onClick={() => testGoldenG02('markup_first')} className="rounded bg-teal px-3 py-1.5 text-xs font-semibold text-white">Markup-First (25/5)</button>
              <button type="button" onClick={() => testGoldenG02('symmetric')} className="rounded border border-line px-3 py-1.5 text-xs font-semibold">Symmetric (24.5/5.5)</button>
            </div>
            {decompCalc && <pre className="rounded border border-line bg-subtle p-3 font-mono text-xs">{JSON.stringify(decompCalc, null, 2)}</pre>}
          </div>
        </div>
      )}
    </div>
  );
}

export function CogsNormalizationScreen({
  period,
  onExplain,
  tabIndex,
}: {
  period: string;
  onExplain: (m: string) => void;
  tabIndex: number;
}) {
  const [phaseMode, setPhaseMode] = useState<'AUTO' | 'PHASE_1' | 'PHASE_2'>('AUTO');
  const [data, setData] = useState<any>(null);
  const [oldShare, setOldShare] = useState('0.12');
  const [transRes, setTransRes] = useState<any>(null);

  useEffect(() => {
    const params: Record<string, string> = { period };
    if (phaseMode !== 'AUTO') params.phase_override = phaseMode;
    v1Api.cogsSummary(params).then(setData);
  }, [period, phaseMode]);

  const checkTransition = async () => {
    setTransRes(await v1Api.phaseTransition({ old_stock_share: oldShare, turnover_days: '25', threshold_old_share: '0.15' }));
  };

  if (!data) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">Computing Two-Phase COGS Normalization...</div>;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-line bg-white p-4">
        <div className="flex items-center gap-3">
          <label className="text-xs font-semibold text-muted">Phase Mode:</label>
          <select value={phaseMode} onChange={(e) => setPhaseMode(e.target.value as any)} className="min-h-10 rounded border border-line px-3 text-sm">
            <option value="AUTO">Auto Phase Transition (R13)</option>
            <option value="PHASE_1">Force Phase 1 (ACC Proxy R10)</option>
            <option value="PHASE_2">Force Phase 2 (Consumption R11/R12)</option>
          </select>
        </div>
        <button
          type="button"
          onClick={() => onExplain('cogs_normalization')}
          className="inline-flex items-center gap-1.5 rounded-md border border-teal-border bg-teal-bg px-3 py-2 text-xs font-semibold text-teal-dark"
        >
          <Calculator className="size-4" /> Show calculation & evidence
        </button>
      </div>

      {tabIndex === 0 && (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="min-w-0 rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">Selected COGS Normalization</div>
              <div className="mt-1 truncate text-xl font-bold text-navy tabular-nums xl:text-2xl">${data.selected_cogs_normalization}</div>
              <div className="text-xs text-teal">Engine-computed (not copied from E04)</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">Phase 1 ACC vs Phase 2 Consumption</div>
              <div className="mt-1 text-sm font-bold text-navy tabular-nums">${data.phase1_acc_total} / ${data.phase2_consumption_total}</div>
              <div className="text-xs text-muted">Parallel comparison</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">R12 Old-Price Excluded Stock</div>
              <div className="mt-1 text-lg font-bold text-amber-dark tabular-nums">${data.r12_old_price_excluded_amount}</div>
              <div className="text-xs text-muted">{data.r12_old_price_qty_recovered} kg protected</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">E04 Oracle Reference</div>
              <div className="mt-1 text-lg font-bold text-navy tabular-nums">${data.oracle_e04_cogs_reference}</div>
              <div className="text-xs text-muted">Diff: ${data.oracle_reconciliation_diff}</div>
            </div>
          </div>

          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="mb-3 text-sm font-semibold text-navy">Material-Plant COGS Normalization Schedule</h3>
            <div className="max-h-72 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-subtle text-muted">
                  <tr>
                    <th className="px-3 py-2">Material</th>
                    <th className="px-3 py-2">Plant / Entity</th>
                    <th className="px-3 py-2">Applied Phase</th>
                    <th className="px-3 py-2">E07 Ref</th>
                    <th className="px-3 py-2 text-right">Qty</th>
                    <th className="px-3 py-2 text-right">Phase 1 ACC</th>
                    <th className="px-3 py-2 text-right">Phase 2 Cons</th>
                    <th className="px-3 py-2 text-right">Selected Amt</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line tabular-nums">
                  {data.lines.slice(0, 60).map((ln: any, idx: number) => (
                    <tr key={idx}>
                      <td className="px-3 py-2 font-mono font-semibold text-navy">{ln.ipc}</td>
                      <td className="px-3 py-2">{ln.plant_id} ({ln.entity_id})</td>
                      <td className="px-3 py-2 text-teal-dark font-semibold">{ln.phase_applied}</td>
                      <td className="px-3 py-2 text-muted">{ln.oracle_e07_phase}</td>
                      <td className="px-3 py-2 text-right">{ln.quantity} {ln.uom}</td>
                      <td className="px-3 py-2 text-right font-mono">${ln.phase1_acc_amount}</td>
                      <td className="px-3 py-2 text-right font-mono">${ln.phase2_consumption_amount}</td>
                      <td className="px-3 py-2 text-right font-mono font-bold text-navy">${ln.selected_amount}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {tabIndex === 1 && (
        <div className="grid gap-4 md:grid-cols-2">
          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">R13 Phase Transition Policy Advisor</h3>
            <div className="flex gap-2">
              <input value={oldShare} onChange={(e) => setOldShare(e.target.value)} className="min-h-10 rounded border border-line px-3 text-sm" />
              <button type="button" onClick={checkTransition} className="rounded-md bg-navy px-4 py-2 text-sm font-semibold text-white">
                Evaluate Threshold
              </button>
            </div>
            {transRes && <pre className="rounded border border-line bg-subtle p-3 font-mono text-xs">{JSON.stringify(transRes, null, 2)}</pre>}
          </div>

          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">R14 BOM Shadow Override Samples (Unmasked RM View)</h3>
            <pre className="max-h-72 overflow-auto rounded border border-line bg-subtle p-3 font-mono text-xs">
              {JSON.stringify(data.bom_shadow_samples, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
