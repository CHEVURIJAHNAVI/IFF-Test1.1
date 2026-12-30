import React, { useEffect, useState } from 'react';
import { ChevronDown, ExternalLink, Layers } from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Fields, money, type Context, type Row } from '../shared';

export function MaterialInvestigationDrawer({
  ipc,
  plantId,
  period,
  country,
  currency,
  context,
  onClose,
}: {
  ipc: string;
  plantId?: string;
  period: string;
  country: string;
  currency: string;
  context: Context;
  onClose: () => void;
}) {
  const [data, setData] = useState<Row | null>(null);
  const [lotCatalog, setLotCatalog] = useState<Row | null>(null);
  const [lotsOpen, setLotsOpen] = useState(false);
  const [showLotTech, setShowLotTech] = useState(false);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [openSec, setOpenSec] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setLoading(true);
    setErr(null);
    const params: Record<string, string> = { period, country, currency };
    if (plantId) params.plant_id = plantId;
    Promise.all([
      v1Api.invMaterialDetails(ipc, params),
      v1Api.invMaterialLots(ipc, { period, country, currency }).catch(() => null),
    ])
      .then(([res, lotsRes]) => {
        setData(res);
        setLotCatalog(lotsRes);
      })
      .catch((e) => setErr(e?.message || 'Unable to load material investigation details'))
      .finally(() => setLoading(false));
  }, [ipc, plantId, period, country, currency]);

  const toggle = (key: string) => setOpenSec((prev) => ({ ...prev, [key]: !prev[key] }));

  return (
    <Drawer title={`Material Investigation · ${ipc} (${period})`} close={onClose}>
      {loading && <p className="text-xs text-muted">Loading batch cost layers, pricing rules, and multi-level traceability…</p>}
      {err && <p className="text-xs font-medium text-wine">{err}</p>}
      {data && (
        <div className="space-y-4 text-xs">
          {/* Header Summary */}
          <section className="rounded-lg border border-line bg-subtle p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-semibold text-ink">
                  {data.ipc} · {data.material_name}
                </div>
                <div className="text-muted">
                  Type: <strong>{data.material_type}</strong> · Plant: <strong>{data.plant_id}</strong> · Entity:{' '}
                  <strong>{data.entity_id}</strong>
                </div>
              </div>
              <span className="rounded border border-line bg-white px-2.5 py-1 font-medium text-wine">
                {data.mixed_layer_summary?.is_mixed ? 'Mixed Old & New TP Layers' : 'Single Pricing Tier'}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1">
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Closing Stock Qty</div>
                <div className="font-semibold tabular-nums">{data.mixed_layer_summary?.total_qty} KG</div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Total Inventory Value</div>
                <div className="font-semibold tabular-nums">{money(data.mixed_layer_summary?.total_value)}</div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">Approved FIFO TP Reserve</div>
                <div className="font-semibold tabular-nums text-wine">
                  {money(data.costing_method_comparison?.[0]?.tp_reserve)}
                </div>
              </div>
              <div className="rounded border border-line bg-white p-2">
                <div className="text-muted">MWA Simulation Delta</div>
                <div className="font-semibold tabular-nums">{money(data.sections?.['6_accounting_tieout']?.mwa_analytical_diff)}</div>
              </div>
            </div>
          </section>

          {/* Mixed Old / New Pricing Stacked Horizontal Bar */}
          <section className="rounded-lg border border-line bg-white p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-medium text-ink flex items-center gap-1.5">
                <Layers size={15} className="text-wine" /> Mixed Old vs. Revised TP Layer Composition
              </h3>
              <span className="text-muted">Quantity & Valuation Split</span>
            </div>
            <div className="flex h-6 w-full overflow-hidden rounded border border-line">
              {Number(data.mixed_layer_summary?.old_pct || 0) > 0 && (
                <div
                  style={{ width: `${data.mixed_layer_summary.old_pct}%`, background: 'var(--fc-light, #cbd5e1)' }}
                  title={`Earlier/Base: ${data.mixed_layer_summary.old_qty} kg (${data.mixed_layer_summary.old_pct}%)`}
                  className="flex items-center justify-center text-[11px] font-medium text-ink"
                >
                  {data.mixed_layer_summary.old_pct >= 12 ? `${data.mixed_layer_summary.old_pct}% Base/Old` : ''}
                </div>
              )}
              {Number(data.mixed_layer_summary?.new_pct || 0) > 0 && (
                <div
                  style={{ width: `${data.mixed_layer_summary.new_pct}%`, background: 'var(--color-wine, #711C3A)' }}
                  title={`Revised TP: ${data.mixed_layer_summary.new_qty} kg (${data.mixed_layer_summary.new_pct}%)`}
                  className="flex items-center justify-center text-[11px] font-medium text-white"
                >
                  {data.mixed_layer_summary.new_pct >= 12 ? `${data.mixed_layer_summary.new_pct}% Revised TP` : ''}
                </div>
              )}
            </div>
            <div className="grid grid-cols-2 gap-2 text-xs text-muted">
              <div>
                Earlier / Base Layers: <strong className="text-ink tabular-nums">{data.mixed_layer_summary?.old_qty} KG</strong> ({money(data.mixed_layer_summary?.old_value)})
              </div>
              <div className="text-right">
                Revised TP Layers: <strong className="text-wine tabular-nums">{data.mixed_layer_summary?.new_qty} KG</strong> ({money(data.mixed_layer_summary?.new_value)})
              </div>
            </div>
          </section>

          {/* Inventory Lot Composition (Part D Section 10 & 11) */}
          {lotCatalog && (lotCatalog.lots || []).length > 0 && (
            <section className="rounded-lg border border-line bg-white p-4 space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-medium text-ink">Inventory Lot Composition</h3>
                  <p className="text-muted">
                    {lotCatalog.material_summaries?.[0]?.lot_count || lotCatalog.lots.length} active lots ·{' '}
                    {lotCatalog.material_summaries?.[0]?.supplying_entity_count || 1} supplying entity(ies) ·{' '}
                    Cost range {money(lotCatalog.material_summaries?.[0]?.min_unit_cost)} – {money(lotCatalog.material_summaries?.[0]?.max_unit_cost)}/kg ·
                    Policy Basis: <strong>{lotCatalog.approved_accounting_basis}</strong>
                  </p>
                </div>
                <button type="button" onClick={() => setLotsOpen(!lotsOpen)} className="text-wine font-medium hover:underline">
                  {lotsOpen ? 'Hide Lot Table' : `Expand Lot Table (${lotCatalog.lots.length})`}
                </button>
              </div>
              {lotsOpen && (
                <div className="space-y-2">
                  <div className="flex justify-end">
                    <label className="inline-flex items-center gap-1.5 text-[11px] text-muted cursor-pointer">
                      <input type="checkbox" checked={showLotTech} onChange={(e) => setShowLotTech(e.target.checked)} />
                      Show PO, FX, Reserved & TP vs Non-TP Breakdown
                    </label>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full text-left border-collapse">
                      <thead>
                        <tr className="border-b border-line text-muted">
                          <th className="py-1.5 pr-2">Lot</th>
                          <th className="py-1.5 pr-2">Supplier</th>
                          <th className="py-1.5 pr-2">Purchase Date</th>
                          <th className="py-1.5 pr-2 text-right">Remaining Qty</th>
                          <th className="py-1.5 pr-2 text-right">Cost/Unit</th>
                          <th className="py-1.5 pr-2 text-right">TP Exposure</th>
                          {showLotTech && <th className="py-1.5 pr-2">PO / Markup</th>}
                          {showLotTech && <th className="py-1.5 pr-2 text-right">Reserved / Avail</th>}
                          {showLotTech && <th className="py-1.5 pr-2 text-right">TP vs Non-TP Δ</th>}
                          {showLotTech && <th className="py-1.5">Evidence</th>}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line">
                        {lotCatalog.lots.map((l: Row) => (
                          <tr key={`${l.lot_id}-${l.plant_id}`}>
                            <td className="py-1.5 pr-2 font-mono">{l.lot_id}</td>
                            <td className="py-1.5 pr-2">{l.supplier}</td>
                            <td className="py-1.5 pr-2">{l.purchase_date || l.receipt_date || '—'}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums">{l.remaining_qty} {l.uom}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums">{money(l.unit_cost)}</td>
                            <td className="py-1.5 pr-2 text-right tabular-nums font-medium text-wine">{money(l.remaining_tp_exposure)}</td>
                            {showLotTech && <td className="py-1.5 pr-2">{l.po_id || '—'} · {l.markup_version_id} ({l.historical_tp_markup_pct}%)</td>}
                            {showLotTech && <td className="py-1.5 pr-2 text-right tabular-nums">{l.reserved_qty} / {l.available_qty}</td>}
                            {showLotTech && <td className="py-1.5 pr-2 text-right tabular-nums">{money(l.tp_cost_delta)} / {money(l.non_tp_cost_delta)}</td>}
                            {showLotTech && <td className="py-1.5">{l.evidence_status}</td>}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </section>
          )}

          {/* Approved Costing Method vs Analytical Simulation */}
          <section className="rounded-lg border border-line bg-white p-4 space-y-2">
            <h3 className="text-sm font-medium text-ink">Costing Methodology Comparison</h3>
            <p className="text-muted">Official financial reserve uses the Finance-approved policy (FIFO). Alternative methods are strictly analytical simulations.</p>
            <div className="divide-y divide-line border border-line rounded">
              {(data.costing_method_comparison || []).map((m: Row) => (
                <div key={m.method} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                  <div>
                    <span className="font-medium text-ink">{m.label}</span>
                    <span className={`ml-2 rounded px-1.5 py-0.5 text-[10px] font-medium ${m.is_official ? 'bg-wine text-white' : 'bg-subtle text-muted'}`}>
                      {m.is_official ? 'APPROVED CLOSE POLICY' : 'SIMULATION / ANALYTICAL ONLY'}
                    </span>
                  </div>
                  <span className="font-semibold tabular-nums text-ink">{money(m.tp_reserve)}</span>
                </div>
              ))}
            </div>
          </section>

          {/* Historical Price Reconstruction & Active D12 Precedence Rule */}
          {data.historical_price_reconstruction && (
            <section className="rounded-lg border border-line bg-white p-4 space-y-2">
              <h3 className="text-sm font-medium text-ink">Deterministic Historical Price Reconstruction</h3>
              <div className="rounded border border-line bg-subtle p-2.5 font-mono text-[11px] text-ink">
                {data.historical_price_reconstruction.formula}
              </div>
              <div className="flex flex-wrap items-center justify-between gap-2 text-muted pt-1">
                <span>
                  Active D12 Rule: <strong className="text-ink">{data.pricing_rule_precedence?.active_rule?.markup_version_id || 'N/A'}</strong> ({data.pricing_rule_precedence?.active_rule?.seller_entity} → {data.pricing_rule_precedence?.active_rule?.buyer_entity})
                </span>
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    context.navigate('policies');
                  }}
                  className="inline-flex items-center gap-1 text-wine font-medium hover:underline"
                >
                  Open Transfer Pricing Policies <ExternalLink size={12} />
                </button>
              </div>
            </section>
          )}

          {/* 7 Collapsible Deeper Evidence Sections (Collapsed by default) */}
          <div className="space-y-2">
            {[
              { id: 's1', title: `1. Batch Cost-Layer Schedule (${(data.sections?.['1_batch_layers'] || []).length} batches)` },
              { id: 's2', title: `2. Effective-Dated D12 Markup Rules (${(data.sections?.['2_pricing_rules'] || []).length})` },
              { id: 's3', title: `3. Receipt & FX Reconstruction Trail (${(data.sections?.['3_receipt_fx_reconstruction'] || []).length})` },
              { id: 's4', title: '4. Multi-Level BOM & Genealogy Trace (No Double-Counting)' },
              { id: 's5', title: `5. Chronological D22 Movement Ledger (${(data.sections?.['5_movement_ledger'] || []).length})` },
              { id: 's6', title: '6. Accounting & Reserve Tie-Out' },
              { id: 's7', title: '7. AI Narrative & Governance Audit' },
            ].map((sec) => {
              const isOpen = !!openSec[sec.id];
              return (
                <section key={sec.id} className="rounded-lg border border-line bg-white">
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    onClick={() => toggle(sec.id)}
                    className="flex w-full items-center justify-between gap-2 px-4 py-2.5 text-left font-medium text-ink hover:bg-subtle"
                  >
                    <span>{sec.title}</span>
                    <ChevronDown size={15} className={isOpen ? 'rotate-180 transition-transform' : 'transition-transform'} />
                  </button>
                  {isOpen && (
                    <div className="border-t border-line p-3 space-y-2 overflow-x-auto">
                      {sec.id === 's1' && (
                        <table className="w-full text-left border-collapse">
                          <thead>
                            <tr className="border-b border-line text-muted">
                              <th className="py-1.5 pr-2">Batch</th>
                              <th className="py-1.5 pr-2">Date</th>
                              <th className="py-1.5 pr-2">Markup</th>
                              <th className="py-1.5 pr-2 text-right">Qty</th>
                              <th className="py-1.5 pr-2 text-right">Unit Price</th>
                              <th className="py-1.5 pr-2 text-right">Stock Value</th>
                              <th className="py-1.5 text-right">TP Reserve</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {(data.sections['1_batch_layers'] || []).map((b: Row) => (
                              <tr key={b.batch_id}>
                                <td className="py-1.5 pr-2 font-mono">{b.batch_id}</td>
                                <td className="py-1.5 pr-2">{b.receipt_date || '—'}</td>
                                <td className="py-1.5 pr-2">{b.markup_version_id}</td>
                                <td className="py-1.5 pr-2 text-right tabular-nums">{b.qty}</td>
                                <td className="py-1.5 pr-2 text-right tabular-nums">{money(b.unit_price)}</td>
                                <td className="py-1.5 pr-2 text-right tabular-nums">{money(b.stock_value)}</td>
                                <td className="py-1.5 text-right tabular-nums font-medium text-wine">{money(b.tp_reserve)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                      {sec.id === 's2' && (
                        <table className="w-full text-left border-collapse">
                          <thead>
                            <tr className="border-b border-line text-muted">
                              <th className="py-1.5 pr-2">Version</th>
                              <th className="py-1.5 pr-2">Route</th>
                              <th className="py-1.5 pr-2">Prev → Curr</th>
                              <th className="py-1.5">Effective Window</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {(data.sections['2_pricing_rules'] || []).map((r: Row) => (
                              <tr key={r.markup_version_id}>
                                <td className="py-1.5 pr-2 font-mono">{r.markup_version_id}</td>
                                <td className="py-1.5 pr-2">{r.seller_entity} → {r.buyer_entity}</td>
                                <td className="py-1.5 pr-2">{(Number(r.previous_markup) * 100).toFixed(0)}% → {(Number(r.current_markup) * 100).toFixed(0)}%</td>
                                <td className="py-1.5">{r.valid_from} .. {r.valid_to}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                      {sec.id === 's3' && (
                        <table className="w-full text-left border-collapse">
                          <thead>
                            <tr className="border-b border-line text-muted">
                              <th className="py-1.5 pr-2">Receipt</th>
                              <th className="py-1.5 pr-2">Date</th>
                              <th className="py-1.5 pr-2">PO / Incoterm</th>
                              <th className="py-1.5 pr-2 text-right">Unit Price</th>
                              <th className="py-1.5 text-right">Base Cost</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {(data.sections['3_receipt_fx_reconstruction'] || []).map((p: Row, i: number) => (
                              <tr key={`${p.receipt_id}-${i}`}>
                                <td className="py-1.5 pr-2 font-mono">{p.receipt_id || '—'}</td>
                                <td className="py-1.5 pr-2">{p.receipt_date}</td>
                                <td className="py-1.5 pr-2">{p.po_id} · {p.incoterm || '—'}</td>
                                <td className="py-1.5 pr-2 text-right tabular-nums">{p.unit_price} {p.currency}</td>
                                <td className="py-1.5 text-right tabular-nums">{p.underlying_cost_per_kg ?? '—'}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                      {sec.id === 's4' && (
                        <div className="space-y-2">
                          <p className="text-muted">{data.multi_level_traceability?.no_double_counting_note}</p>
                          {(data.sections['4_bom_and_genealogy']?.rm_genealogy || []).length > 0 && (
                            <div>
                              <div className="font-medium mb-1">Batch RM Origin Genealogy:</div>
                              <ul className="list-disc pl-4 space-y-0.5">
                                {data.sections['4_bom_and_genealogy'].rm_genealogy.map((g: Row, idx: number) => (
                                  <li key={idx}>
                                    {g.root_rm_ipc} from {g.origin_plant} (qty ratio {g.root_qty_per_kg}/kg)
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                          {(data.multi_level_traceability?.flow_paths || []).length > 0 && (
                            <div>
                              <div className="font-medium mb-1">Connected End-to-End Flows:</div>
                              <ul className="list-disc pl-4 space-y-0.5">
                                {data.multi_level_traceability.flow_paths.slice(0, 8).map((f: Row, idx: number) => (
                                  <li key={idx}>
                                    {f.root_rm_ipc} → {f.intermediate_ipc || 'Direct'} → {f.fg_ipc} ({f.flow_type || 'ACTUAL'} · {f.origin_plant || ''} → {f.production_plant || ''})
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}
                        </div>
                      )}
                      {sec.id === 's5' && (
                        <table className="w-full text-left border-collapse">
                          <thead>
                            <tr className="border-b border-line text-muted">
                              <th className="py-1.5 pr-2">Date</th>
                              <th className="py-1.5 pr-2">Type</th>
                              <th className="py-1.5 pr-2">Batch</th>
                              <th className="py-1.5 pr-2 text-right">Qty</th>
                              <th className="py-1.5 text-right">Markup</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-line">
                            {(data.sections['5_movement_ledger'] || []).map((mv: Row) => (
                              <tr key={`${mv.movement_id}-${mv.batch_id}`}>
                                <td className="py-1.5 pr-2">{mv.posting_date}</td>
                                <td className="py-1.5 pr-2">{mv.movement_type}</td>
                                <td className="py-1.5 pr-2 font-mono">{mv.batch_id}</td>
                                <td className="py-1.5 pr-2 text-right tabular-nums">{mv.signed_qty}</td>
                                <td className="py-1.5 text-right">{mv.markup_version_id || 'BASE'}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      )}
                      {sec.id === 's6' && <Fields values={data.sections['6_accounting_tieout']} />}
                      {sec.id === 's7' && <p className="text-ink leading-relaxed">{data.sections['7_ai_explanation']}</p>}
                    </div>
                  )}
                </section>
              );
            })}
          </div>
        </div>
      )}
    </Drawer>
  );
}
