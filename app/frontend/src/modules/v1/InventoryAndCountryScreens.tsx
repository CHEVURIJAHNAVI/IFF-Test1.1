import React, { useEffect, useState } from 'react';
import { Calculator } from 'lucide-react';
import {
  CountryProfitGroupedBarChart,
  DonutDistributionCard,
  HorizontalMetricBars,
} from '../../components/Infographics';
import { v1Api } from '../../services/v1Api';
import { formatCurrencyExact } from '../../utils/formatters';

export function InventoryIntelligenceScreen({
  period,
  inventoryMethod,
  setInventoryMethod,
  onExplain,
  tabIndex,
}: {
  period: string;
  inventoryMethod: string;
  setInventoryMethod: (m: string) => void;
  onExplain: (m: string) => void;
  tabIndex: number;
}) {
  const [data, setData] = useState<any>(null);
  const [layerRes, setLayerRes] = useState<any>(null);
  const [gitRes, setGitRes] = useState<any>(null);

  useEffect(() => {
    v1Api.inventorySummary({ period, method: inventoryMethod }).then(setData);
  }, [period, inventoryMethod]);

  const runGoldenLayer = async (method: string) => {
    const res = await v1Api.allocateInventory({
      layers: [
        { layer_id: 'L-JAN', date: '2025-01-10', qty: '50', unit_price: '120', revision_id: 'JAN' },
        { layer_id: 'L-APR', date: '2025-04-10', qty: '100', unit_price: '150', revision_id: 'APR' },
        { layer_id: 'L-JUL', date: '2025-07-10', qty: '50', unit_price: '170', revision_id: 'JUL' },
      ],
      consumed_qty: '80',
      baseline_unit_price: '120',
      method,
    });
    setLayerRes(res);
  };

  const runGitAndPnl = async () => {
    const git = await v1Api.gitCheck({ shipped_qty: '50', received_qty: '20', unit_tp_premium: '30' });
    const pnl = await v1Api.pnlSplit({ received_qty: '100', sold_qty: '60', unit_tp_premium: '30' });
    setGitRes({ git_g07: git, pnl_vs_stock_g08: pnl });
  };

  if (!data) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">Loading C6 Inventory Intelligence...</div>;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-line bg-white p-4">
        <div className="flex items-center gap-3">
          <label className="text-xs font-semibold text-muted">Valuation Method:</label>
          <select value={inventoryMethod} onChange={(e) => setInventoryMethod(e.target.value)} className="min-h-10 rounded border border-line px-3 text-sm">
            <option value="FIFO">FIFO (Oldest First)</option>
            <option value="WEIGHTED_AVG">Weighted Average</option>
            <option value="LIFO">LIFO (Newest First)</option>
          </select>
        </div>
        <button
          type="button"
          onClick={() => onExplain('inventory_attribution')}
          className="inline-flex items-center gap-1.5 rounded-md border border-teal-border bg-teal-bg px-3 py-2 text-xs font-semibold text-teal-dark"
        >
          <Calculator className="size-4" /> Show calculation & evidence
        </button>
      </div>

      {tabIndex === 0 && (
        <>
          <div className="grid gap-4 sm:grid-cols-4">
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">Stock on Hand (SOH Value)</div>
              <div className="mt-1 text-2xl font-bold text-navy tabular-nums">${data.soh_total_value}</div>
              <div className="text-xs text-muted">{data.soh_total_qty} kg on hand</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">SOH TP Premium Reserve</div>
              <div className="mt-1 text-2xl font-bold text-amber-dark tabular-nums">${data.soh_tp_premium_reserve}</div>
              <div className="text-xs text-muted">Unrealized until sold</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">Goods in Transit (GIT Unreceived)</div>
              <div className="mt-1 text-2xl font-bold text-teal-dark tabular-nums">${data.git_total_value}</div>
              <div className="text-xs text-muted">{data.git_total_qty} kg in transit</div>
            </div>
            <div className="rounded-lg border border-line bg-white p-4">
              <div className="text-xs text-muted">Aging (0-30 / 31-90 / 91+)</div>
              <div className="mt-1 text-xs font-mono font-semibold text-navy">
                ${data.aging_buckets['0_30']} / ${data.aging_buckets['31_90']} / ${data.aging_buckets['91_plus']}
              </div>
              <div className="text-xs text-muted">Valuation USD</div>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <DonutDistributionCard
              title="SOH Inventory Aging Distribution"
              subtitle="Batch stock value by age bucket (USD)"
              centerValue={`$${Math.round(Number(data.soh_total_value) / 1000)}k`}
              centerLabel="SOH Value"
              slices={[
                { label: '0–30 days', value: Number(data.aging_buckets['0_30']) || 0, displayValue: `$${data.aging_buckets['0_30']}`, color: '#711c3a' },
                { label: '31–90 days', value: Number(data.aging_buckets['31_90']) || 0, displayValue: `$${data.aging_buckets['31_90']}`, color: '#c28538' },
                { label: '91+ days', value: Number(data.aging_buckets['91_plus']) || 0, displayValue: `$${data.aging_buckets['91_plus']}`, color: '#8d4961' },
              ]}
            />
            <div className="rounded-xl border border-line bg-white p-5">
              <h3 className="mb-1 text-[15px] font-semibold text-ink">SOH vs TP Premium Reserve vs GIT</h3>
              <p className="mb-4 text-xs text-muted">Non-double-counting separation of warehouse stock vs unrealized TP vs transit</p>
              <HorizontalMetricBars
                items={[
                  { label: 'Total Stock on Hand Value', value: Number(data.soh_total_value) || 0, display: `$${data.soh_total_value}`, color: '#711c3a' },
                  { label: 'SOH Unrealized TP Premium Reserve', value: Number(data.soh_tp_premium_reserve) || 0, display: `$${data.soh_tp_premium_reserve}`, color: '#c28538' },
                  { label: 'Unreceived Goods in Transit (GIT)', value: Number(data.git_total_value) || 0, display: `$${data.git_total_value}`, color: '#8d4961' },
                ]}
              />
            </div>
          </div>

          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="mb-3 text-sm font-semibold text-navy">Batch-Level SOH & TP Reserve Layers</h3>
            <div className="max-h-72 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-subtle text-muted">
                  <tr>
                    <th className="px-3 py-2">Batch</th>
                    <th className="px-3 py-2">IPC</th>
                    <th className="px-3 py-2">Plant / Entity</th>
                    <th className="px-3 py-2 text-right">Qty</th>
                    <th className="px-3 py-2 text-right">Value (USD)</th>
                    <th className="px-3 py-2 text-right">TP Premium Reserve</th>
                    <th className="px-3 py-2 text-right">Age (d)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line tabular-nums">
                  {data.soh_layers.slice(0, 60).map((s: any, idx: number) => (
                    <tr key={idx}>
                      <td className="px-3 py-2 font-mono font-semibold text-navy">{s.batch_id}</td>
                      <td className="px-3 py-2">{s.ipc}</td>
                      <td className="px-3 py-2">{s.plant_id} ({s.entity_id})</td>
                      <td className="px-3 py-2 text-right">{s.qty} {s.uom}</td>
                      <td className="px-3 py-2 text-right font-mono">${s.value_local}</td>
                      <td className="px-3 py-2 text-right font-mono text-amber-dark">${s.tp_premium_amount}</td>
                      <td className="px-3 py-2 text-right">{s.age_days}</td>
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
            <h3 className="text-sm font-semibold text-navy">Golden G06 Mixed-Layer Allocation (200kg → 80kg Consumed)</h3>
            <p className="text-xs text-muted">Jan 50kg@$120, Apr 100kg@$150, Jul 50kg@$170</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" onClick={() => runGoldenLayer('FIFO')} className="rounded bg-navy px-3 py-1.5 text-xs font-semibold text-white">FIFO ($900)</button>
              <button type="button" onClick={() => runGoldenLayer('WEIGHTED_AVG')} className="rounded bg-teal px-3 py-1.5 text-xs font-semibold text-white">Weighted Avg ($2,200)</button>
              <button type="button" onClick={() => runGoldenLayer('LIFO')} className="rounded border border-line px-3 py-1.5 text-xs font-semibold">LIFO ($3,400)</button>
            </div>
            {layerRes && <pre className="max-h-72 overflow-auto rounded border border-line bg-subtle p-3 font-mono text-xs">{JSON.stringify(layerRes, null, 2)}</pre>}
          </div>

          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">Golden G07 GIT Deduction & G08 P&L vs Closing Split</h3>
            <button type="button" onClick={runGitAndPnl} className="rounded bg-navy px-4 py-2 text-xs font-semibold text-white">
              Verify Non-Double-Counting Rules
            </button>
            {gitRes && <pre className="max-h-72 overflow-auto rounded border border-line bg-subtle p-3 font-mono text-xs">{JSON.stringify(gitRes, null, 2)}</pre>}
          </div>
        </div>
      )}
    </div>
  );
}

export function CountryProfitabilityScreen({
  period,
  country,
  currency = 'USD',
  onExplain,
  tabIndex,
}: {
  period: string;
  country?: string;
  currency?: string;
  onExplain: (m: string) => void;
  tabIndex: number;
}) {
  const [data, setData] = useState<any>(null);
  const [bilateral, setBilateral] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setErr(null);
    v1Api.countryBridge(period, undefined, country, undefined, currency).then(setData).catch((e) => setErr(e.message));
  }, [period, country, currency]);

  const runG05 = async () => {
    setBilateral(
      await v1Api.bilateralCheck({
        supplying_entity: 'IFF-NL',
        receiving_entity: 'IFF-ID',
        supplying_reported_profit: '50',
        receiving_reported_profit: '20',
        tp_shift_amount: '30',
      })
    );
  };

  if (err) return <div className="rounded-lg border border-danger-border bg-danger-bg p-4 text-sm text-danger-dark">{err}</div>;
  if (!data) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">Loading C7 Country Profitability Bridge...</div>;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-line bg-white p-4">
        <div className="text-sm font-semibold text-navy">
          Group Net-to-Zero Invariance:{' '}
          <span className={data.group_totals.net_to_zero_verified ? 'text-teal-dark' : 'text-danger'}>
            {data.group_totals.net_to_zero_verified ? 'VERIFIED ($0.00 Net Adjustment)' : 'MISMATCH'}
          </span>
        </div>
        <button
          type="button"
          onClick={() => onExplain('country_bridge')}
          className="inline-flex items-center gap-1.5 rounded-md border border-teal-border bg-teal-bg px-3 py-2 text-xs font-semibold text-teal-dark"
        >
          <Calculator className="size-4" /> Show calculation & evidence
        </button>
      </div>

      {tabIndex === 0 && (() => {
        const displayCurr = data.currency || currency || 'USD';
        return (
          <>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <div className="min-w-0 rounded-lg border border-line bg-white p-4">
                <div className="text-xs text-muted">Reported Group EBIT ({displayCurr})</div>
                <div className="mt-1 truncate text-xl font-bold text-navy tabular-nums xl:text-2xl">{formatCurrencyExact(data.group_totals.total_reported_profit, displayCurr)}</div>
              </div>
              <div className="min-w-0 rounded-lg border border-line bg-white p-4">
                <div className="text-xs text-muted">Normalized Group EBIT ({displayCurr})</div>
                <div className="mt-1 truncate text-xl font-bold text-teal-dark tabular-nums xl:text-2xl">{formatCurrencyExact(data.group_totals.total_normalized_profit, displayCurr)}</div>
              </div>
              <div className="rounded-lg border border-line bg-white p-4">
                <div className="text-xs text-muted">External Duties (Non-Eliminable)</div>
                <div className="mt-1 text-2xl font-bold text-amber-dark tabular-nums">{formatCurrencyExact(data.group_totals.total_external_duties_non_eliminable, displayCurr)}</div>
              </div>
              <div className="rounded-lg border border-line bg-white p-4">
                <div className="text-xs text-muted">Group Consolidation Bridge GP</div>
                <div className="mt-1 text-xl font-bold text-navy tabular-nums">{formatCurrencyExact(data.group_consolidation.bridge_gp, displayCurr)}</div>
                <div className="text-xs text-muted">Reconcil. Diff: ${data.group_consolidation.reconciliation_difference}</div>
              </div>
            </div>

            <div className="rounded-xl border border-line bg-white p-5">
              <h3 className="mb-1 text-[15px] font-semibold text-ink">Reported vs Normalized Profit by Country ({displayCurr})</h3>
              <p className="mb-4 text-xs text-muted">Visualizing bilateral transfer pricing profit shifts around 0 baseline</p>
              <CountryProfitGroupedBarChart
                currency={displayCurr}
                rows={data.country_rows.map((r: any) => ({
                  country: r.country,
                  reported: Number(r.reported_profit) || 0,
                  normalized: Number(r.normalized_profit) || 0,
                }))}
              />
            </div>

            <div className="rounded-lg border border-line bg-white p-4">
              <h3 className="mb-3 text-sm font-semibold text-navy">Entity & Country Legal vs Normalized Bridge ({period} · {displayCurr})</h3>
              <table className="w-full text-left text-sm">
                <thead className="border-b border-line bg-subtle text-xs uppercase text-muted">
                  <tr>
                    <th className="px-3 py-2">Entity</th>
                    <th className="px-3 py-2">Country</th>
                    <th className="px-3 py-2">Bearing Policy (D25)</th>
                    <th className="px-3 py-2 text-right">Reported EBIT</th>
                    <th className="px-3 py-2 text-right">TP Adjustment</th>
                    <th className="px-3 py-2 text-right">External Duties</th>
                    <th className="px-3 py-2 text-right">Normalized EBIT</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line tabular-nums">
                  {data.country_rows.map((r: any) => (
                    <tr key={r.entity_id}>
                      <td className="px-3 py-2 font-semibold text-navy">{r.entity_id}</td>
                      <td className="px-3 py-2">{r.country}</td>
                      <td className="px-3 py-2 text-xs text-muted">{r.margin_policy}</td>
                      <td className="px-3 py-2 text-right font-mono">{formatCurrencyExact(r.reported_profit, displayCurr)}</td>
                      <td className="px-3 py-2 text-right font-mono">{formatCurrencyExact(r.tp_adjustment, displayCurr)}</td>
                      <td className="px-3 py-2 text-right font-mono">{formatCurrencyExact(r.external_duties_non_eliminable, displayCurr)}</td>
                      <td className="px-3 py-2 text-right font-mono font-bold text-navy">{formatCurrencyExact(r.normalized_profit, displayCurr)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        );
      })()}

      {tabIndex === 1 && (
        <div className="rounded-lg border border-line bg-white p-5 space-y-4">
          <h3 className="text-sm font-semibold text-navy">Golden G05 Bilateral Normalization Proof (NL $50 + ID $20 = Group $70)</h3>
          <button type="button" onClick={runG05} className="rounded-md bg-navy px-4 py-2 text-sm font-semibold text-white">
            Verify +$30 Shift Invariance
          </button>
          {bilateral && <pre className="rounded border border-line bg-subtle p-4 font-mono text-xs">{JSON.stringify(bilateral, null, 2)}</pre>}
        </div>
      )}
    </div>
  );
}
