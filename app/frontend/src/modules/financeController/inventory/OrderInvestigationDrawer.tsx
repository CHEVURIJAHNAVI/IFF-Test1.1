import React, { useEffect, useState } from 'react';
import { AlertTriangle, ChevronDown, GitBranch, PackageCheck, SlidersHorizontal } from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, money, primary, secondary, type Row } from '../shared';

export function OrderInvestigationDrawer({
  orderId,
  period,
  currency,
  onClose,
}: {
  orderId: string;
  period: string;
  currency: string;
  onClose: () => void;
}) {
  const [data, setData] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [genealogyOpen, setGenealogyOpen] = useState(false);
  const [simOpen, setSimOpen] = useState(false);
  const [eligibleLots, setEligibleLots] = useState<Row[]>([]);
  const [simQtys, setSimQtys] = useState<Record<string, string>>({});
  const [simReqQty, setSimReqQty] = useState('400');
  const [simPrice, setSimPrice] = useState('200');
  const [simOut, setSimOut] = useState<Row | null>(null);
  const [simLoading, setSimLoading] = useState(false);

  useEffect(() => {
    setLoading(true);
    setErr(null);
    setSimOut(null);
    v1Api
      .invOrderLotAllocation(orderId, { period, currency })
      .then((res) => {
        setData(res);
        const qtyVal = res.summary?.sales_qty || res.summary?.allocated_input_qty || res.summary?.required_order_qty || '100';
        setSimReqQty(String(qtyVal));
        const sp = res.summary?.unit_selling_price || '200';
        setSimPrice(String(sp));
        const ipcToFetch = res.lots?.[0]?.component_ipc || res.output_ipc;
        if (ipcToFetch) {
          v1Api
            .invMaterialLots(ipcToFetch, { period, country: 'ALL', currency })
            .then((lres) => {
              const ls = lres.lots || [];
              setEligibleLots(ls.slice(0, 6));
              const init: Record<string, string> = {};
              ls.slice(0, 2).forEach((l: Row, idx: number) => {
                init[l.lot_id] = idx === 0 ? String(Math.min(Number(l.available_qty || 0), 25)) : '0';
              });
              setSimQtys(init);
            })
            .catch(() => {});
        }
      })
      .catch((e) => setErr(e?.message || 'Unable to load order lot allocation'))
      .finally(() => setLoading(false));
  }, [orderId, period, currency]);

  async function runLotSimulation() {
    if (!eligibleLots.length) return;
    setSimLoading(true);
    try {
      const targetIpc = eligibleLots[0].ipc;
      const allocs = Object.entries(simQtys)
        .filter(([, v]) => Number(v) > 0)
        .map(([lot_id, allocated_qty]) => ({ lot_id, allocated_qty }));
      const res = await v1Api.invAllocationScenario({
        ipc: targetIpc,
        required_order_qty: simReqQty,
        lot_allocations: allocs,
        unit_selling_price: simPrice,
        period,
        currency,
      });
      setSimOut(res);
    } catch (e: any) {
      setErr(e?.message || 'Lot simulation failed');
    } finally {
      setSimLoading(false);
    }
  }

  const prof = data?.profitability_comparison;
  const gen = data?.genealogy;

  return (
    <Drawer title={`Order Lot Allocation & Profitability · ${orderId}`} close={onClose}>
      {loading && <p className="text-xs text-muted">Loading contributing inventory lots, genealogy, and profitability comparison…</p>}
      {err && <p className="text-xs font-medium text-wine">{err}</p>}
      {data && (
        <div className="space-y-4 text-xs">
          {/* L1 Order Summary */}
          <section className="rounded-lg border border-line bg-subtle p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-semibold text-ink">
                  {data.order_id} · {data.output_ipc} ({data.output_name || data.output_ipc})
                </div>
                <div className="text-muted">
                  Type: <strong>{data.order_type}</strong>
                  {data.plant_id ? ` · Plant ${data.plant_id}` : ''}
                  {data.customer_id ? ` · Customer ${data.customer_id}` : ''}
                  {data.sending_entity ? ` · ${data.sending_entity} → ${data.receiving_entity}` : ''}
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <span className="rounded border border-line bg-white px-2 py-0.5 font-medium text-ink">
                  Evidence: {data.evidence_status}
                </span>
                {data.recognition_status && (
                  <span className={`rounded px-2 py-0.5 font-medium ${data.recognition_status === 'EXTERNAL_GROUP_RECOGNIZED' ? 'bg-white border border-line text-ok' : 'bg-amber-100 text-amber-900'}`}>
                    {data.recognition_status}
                  </span>
                )}
              </div>
            </div>

            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Order Qty</div>
                <div className="font-semibold tabular-nums">
                  {data.summary?.sales_qty || data.summary?.actual_output_qty || data.summary?.allocated_qty} KG
                </div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Contributing Lots</div>
                <div className="font-semibold tabular-nums">{(data.lots || []).length}</div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Lot-Attributed Cost</div>
                <div className="font-semibold tabular-nums text-wine">
                  {money(data.summary?.lot_attributed_cogs || data.summary?.total_production_cost || data.summary?.selling_entity_cogs || data.summary?.lot_attributed_total_cost)}
                </div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Incremental TP Attribution</div>
                <div className="font-semibold tabular-nums">
                  {money(data.summary?.incremental_tp_attribution || data.summary?.tp_cost_attribution || data.summary?.additional_ic_markup_introduced || data.summary?.total_allocated_tp_exposure || '0')}
                </div>
              </div>
            </div>
          </section>

          {/* Allocation Composition Bar */}
          {(data.lots || []).length > 0 && (
            <section className="rounded-lg border border-line bg-white p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-medium text-ink flex items-center gap-1.5">
                  <PackageCheck size={15} className="text-wine" /> Lot Contribution Breakdown
                </h3>
                <span className="text-muted">Share of Order Fulfilled (%)</span>
              </div>
              <div className="flex h-5 w-full overflow-hidden rounded border border-line">
                {(data.lots || []).map((l: Row, idx: number) => {
                  const pct = Math.max(0, Number(l.pct_of_order_fulfilled || 0));
                  const bgs = ['var(--color-wine, #711C3A)', '#a13f60', '#cbd5e1', '#64748b', '#94a3b8'];
                  return pct > 0 ? (
                    <div
                      key={`${l.lot_id}-${idx}`}
                      style={{ width: `${pct}%`, background: bgs[idx % bgs.length] }}
                      title={`${l.lot_id}: ${l.allocated_qty} KG (${pct}%)`}
                      className="flex items-center justify-center text-[10px] font-medium text-white px-1 truncate"
                    >
                      {pct >= 14 ? `${pct}%` : ''}
                    </div>
                  ) : null;
                })}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-line text-muted">
                      <th className="py-1.5 pr-2">Lot / Batch</th>
                      <th className="py-1.5 pr-2">Supplier</th>
                      <th className="py-1.5 pr-2 text-right">Allocated Qty</th>
                      <th className="py-1.5 pr-2 text-right">% Order Fulfilled</th>
                      <th className="py-1.5 pr-2 text-right">Cost/Unit</th>
                      <th className="py-1.5 pr-2 text-right">Allocated Cost</th>
                      <th className="py-1.5 text-right">Evidence</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {(data.lots || []).map((l: Row, idx: number) => (
                      <tr key={`${l.lot_id}-${idx}`}>
                        <td className="py-1.5 pr-2 font-mono">{l.lot_id}</td>
                        <td className="py-1.5 pr-2">{l.supplier || 'Internal'}</td>
                        <td className="py-1.5 pr-2 text-right tabular-nums">{l.allocated_qty} KG</td>
                        <td className="py-1.5 pr-2 text-right tabular-nums">{l.pct_of_order_fulfilled}%</td>
                        <td className="py-1.5 pr-2 text-right tabular-nums">{money(l.lot_unit_cost)}</td>
                        <td className="py-1.5 pr-2 text-right tabular-nums font-medium text-wine">{money(l.allocated_cost)}</td>
                        <td className="py-1.5 text-right">{l.evidence_status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-muted">
                Denominator disclosure: % Order Fulfilled = Allocated Qty from Lot ÷ Total Required/Order Quantity × 100.
              </p>
            </section>
          )}

          {/* Profitability Comparison & Group vs Local Recognition */}
          {prof && (
            <section className="rounded-lg border border-line bg-white p-4 space-y-2">
              <h3 className="text-sm font-medium text-ink">Reported Accounting vs. Analytical Lot Profitability</h3>
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr className="border-b border-line text-muted">
                    <th className="py-1.5 pr-2">Metric</th>
                    <th className="py-1.5 pr-2 text-right">Reported Accounting Basis</th>
                    <th className="py-1.5 pr-2 text-right">Lot-Attributed Analytical Basis</th>
                    {prof.normalized_cogs != null && <th className="py-1.5 text-right">Normalized (Excl. TP)</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  <tr>
                    <td className="py-1.5 pr-2 text-muted">Revenue</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{money(prof.revenue)}</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{money(prof.revenue)}</td>
                    {prof.normalized_cogs != null && <td className="py-1.5 text-right tabular-nums">{money(prof.revenue)}</td>}
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-2 text-muted">Product Cost / COGS</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{money(prof.reported_accounting_cogs)}</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums font-medium text-wine">{money(prof.analytical_lot_cost)}</td>
                    {prof.normalized_cogs != null && <td className="py-1.5 text-right tabular-nums">{money(prof.normalized_cogs)}</td>}
                  </tr>
                  <tr>
                    <td className="py-1.5 pr-2 font-medium text-ink">Gross Profit</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums font-medium">{money(prof.reported_gross_profit)}</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums font-semibold text-wine">{money(prof.analytical_gross_profit)}</td>
                    {prof.normalized_gross_profit != null && <td className="py-1.5 text-right tabular-nums font-medium">{money(prof.normalized_gross_profit)}</td>}
                  </tr>
                  {prof.reported_gross_margin_pct != null && (
                    <tr>
                      <td className="py-1.5 pr-2 text-muted">Gross Margin %</td>
                      <td className="py-1.5 pr-2 text-right tabular-nums">{prof.reported_gross_margin_pct}%</td>
                      <td className="py-1.5 pr-2 text-right tabular-nums">{prof.analytical_gross_margin_pct}%</td>
                      {prof.normalized_gross_margin_pct != null && <td className="py-1.5 text-right tabular-nums">{prof.normalized_gross_margin_pct}%</td>}
                    </tr>
                  )}
                </tbody>
              </table>
              {prof.explanation && <p className="text-muted pt-1">{prof.explanation}</p>}
              {prof.group_recognition_note && (
                <div className="rounded border border-line bg-subtle p-2.5 text-[11px] text-ink">
                  <strong>Local vs. Group Recognition:</strong> {prof.group_recognition_note}
                </div>
              )}
            </section>
          )}

          {/* Collapsible Multi-Level Product Cost Genealogy (Level 4 Evidence) */}
          {gen && (
            <section className="rounded-lg border border-line bg-white">
              <button
                type="button"
                aria-expanded={genealogyOpen}
                onClick={() => setGenealogyOpen(!genealogyOpen)}
                className="flex w-full items-center justify-between gap-2 px-4 py-2.5 text-left font-medium text-ink hover:bg-subtle"
              >
                <span className="flex items-center gap-1.5">
                  <GitBranch size={14} className="text-wine" /> Multi-Level Product Cost Genealogy ({gen.actual_node_count || 0} batch nodes)
                </span>
                <ChevronDown size={15} className={genealogyOpen ? 'rotate-180 transition-transform' : 'transition-transform'} />
              </button>
              {genealogyOpen && (
                <div className="border-t border-line p-3 space-y-2.5">
                  <p className="text-muted">{gen.conservation_note}</p>
                  {(gen.actual_nodes || []).length > 0 ? (
                    <div className="divide-y divide-line border border-line rounded">
                      {gen.actual_nodes.map((n: Row, idx: number) => (
                        <div key={`${n.batch_id}-${idx}`} className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5" style={{ paddingLeft: `${12 + n.depth * 14}px` }}>
                          <div>
                            <span className="font-mono font-medium text-ink">{n.batch_id}</span> · {n.ipc} ({n.material_type})
                            <div className="text-[11px] text-muted">
                              {n.supplier ? `Supplier: ${n.supplier}` : `Plant: ${n.plant_id || '—'}`}
                              {n.po_id ? ` · PO: ${n.po_id}` : ''} · Factor {(Number(n.contribution_factor) * 100).toFixed(1)}%
                            </div>
                          </div>
                          <div className="text-right tabular-nums">
                            <div>{money(n.unit_cost)}/kg</div>
                            <span className="rounded bg-subtle px-1.5 py-0.5 text-[10px] text-muted">{n.evidence_type}</span>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-muted">No linked physical batch genealogy available; planned BOM reference shown separately below.</p>
                  )}
                  {(gen.planned_bom_estimates || []).length > 0 && (
                    <div className="rounded border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-900">
                      <strong>Planned BOM Estimate (Distinct from Actual Physical Lots):</strong>{' '}
                      {gen.planned_bom_estimates.slice(0, 6).map((b: Row) => `${b.child_ipc} (${b.child_qty_per_unit}/u)`).join(', ')}
                    </div>
                  )}
                </div>
              )}
            </section>
          )}

          {/* Optional Collapsed What-If Lot Allocation Simulator */}
          {eligibleLots.length > 0 && (
            <section className="rounded-lg border border-line bg-white">
              <button
                type="button"
                aria-expanded={simOpen}
                onClick={() => setSimOpen(!simOpen)}
                className="flex w-full items-center justify-between gap-2 px-4 py-2.5 text-left font-medium text-ink hover:bg-subtle"
              >
                <span className="flex items-center gap-1.5">
                  <SlidersHorizontal size={14} className="text-wine" /> What-If Alternative Lot Allocation Simulator (Analytical Only)
                </span>
                <ChevronDown size={15} className={simOpen ? 'rotate-180 transition-transform' : 'transition-transform'} />
              </button>
              {simOpen && (
                <div className="border-t border-line p-3 space-y-3">
                  <div className="grid grid-cols-2 gap-2">
                    <label className="space-y-1">
                      <span className="text-muted">Target Order Qty (KG)</span>
                      <input type="number" className="w-full rounded border border-line px-2 py-1" value={simReqQty} onChange={(e) => setSimReqQty(e.target.value)} />
                    </label>
                    <label className="space-y-1">
                      <span className="text-muted">Selling Price ({currency}/KG)</span>
                      <input type="number" className="w-full rounded border border-line px-2 py-1" value={simPrice} onChange={(e) => setSimPrice(e.target.value)} />
                    </label>
                  </div>
                  <div className="divide-y divide-line border border-line rounded">
                    {eligibleLots.map((el: Row) => (
                      <div key={el.lot_id} className="flex items-center justify-between gap-2 px-2.5 py-1.5">
                        <div>
                          <span className="font-mono font-medium">{el.lot_id}</span> · {el.supplier} · Avail {el.available_qty} KG @ {money(el.unit_cost)}/kg
                        </div>
                        <input
                          type="number"
                          aria-label={`Allocate qty for ${el.lot_id}`}
                          className="w-24 rounded border border-line px-2 py-1 text-right tabular-nums"
                          value={simQtys[el.lot_id] ?? '0'}
                          onChange={(e) => setSimQtys((prev) => ({ ...prev, [el.lot_id]: e.target.value }))}
                        />
                      </div>
                    ))}
                  </div>
                  <div className="flex items-center gap-2">
                    <button type="button" className={primary} onClick={runLotSimulation} disabled={simLoading}>
                      {simLoading ? 'Simulating…' : 'Simulate Lot Mix'}
                    </button>
                    <button type="button" className={secondary} onClick={() => setSimOut(null)}>Reset</button>
                  </div>
                  {simOut && (
                    <div className={`rounded border p-2.5 space-y-1 ${simOut.feasible ? 'border-line bg-subtle' : 'border-wine/40 bg-rosewash'}`}>
                      {!simOut.feasible ? (
                        <div className="text-wine font-medium flex items-center gap-1.5">
                          <AlertTriangle size={14} /> Constraint Violation: {(simOut.constraint_violations || []).join('; ')}
                        </div>
                      ) : (
                        <>
                          <div className="font-medium text-ink">
                            Simulated Lot Cost: {money(simOut.simulation?.lot_attributed_material_cost)} · Analytical Gross Profit:{' '}
                            <span className="text-wine">{money(simOut.simulation?.profitability?.analytical_gross_profit)} ({simOut.simulation?.profitability?.analytical_gross_margin_pct}%)</span>
                          </div>
                          <div className="text-[11px] text-muted">{simOut.governance_note}</div>
                        </>
                      )}
                    </div>
                  )}
                </div>
              )}
            </section>
          )}
        </div>
      )}
    </Drawer>
  );
}
