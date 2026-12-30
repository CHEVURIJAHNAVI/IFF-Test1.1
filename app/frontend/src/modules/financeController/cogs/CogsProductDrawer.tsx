import React, { useEffect, useState } from 'react';
import { ChevronRight, ChevronDown, AlertTriangle } from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Fields, money, panel, type Context, type Row } from '../shared';

export function CogsProductDrawer({
  ipc,
  period,
  country,
  currency,
  context,
  onClose,
}: {
  ipc: string;
  period: string;
  country: string;
  currency: string;
  context: Context;
  onClose: () => void;
}) {
  const [detail, setDetail] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [tab, setTab] = useState<'summary' | 'trace' | 'lifecycle' | 'evidence'>('summary');
  const [expandedNodes, setExpandedNodes] = useState<Record<string, boolean>>({});

  useEffect(() => {
    setLoading(true);
    setErr(null);
    v1Api
      .cogsProductDetails(ipc, { period, country, currency })
      .then((res) => setDetail(res))
      .catch((e) => setErr(e?.message || 'Unable to load product investigation'))
      .finally(() => setLoading(false));
  }, [ipc, period, country, currency]);

  const toggleNode = (id: string) => setExpandedNodes((prev) => ({ ...prev, [id]: !prev[id] }));

  return (
    <Drawer title={`Product Investigation · ${ipc} (${period})`} close={onClose}>
      {loading && <p className="text-muted text-xs">Loading ACC baseline, multi-level BOM trace, and lifecycle evidence…</p>}
      {err && <p className="text-wine text-xs font-medium">{err}</p>}
      {detail && (
        <div className="space-y-4">
          {/* Section A Summary Banner */}
          <section className="rounded-lg border border-line bg-subtle p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-medium text-ink">
                  {detail.A_summary.ipc} · {detail.A_summary.product_name}
                </div>
                <div className="text-xs text-muted">
                  Country {detail.A_summary.country} · Plant {detail.A_summary.plant_id} · {detail.A_summary.applicable_phase} · Classification:{' '}
                  <strong>{detail.A_summary.classification}</strong>
                </div>
              </div>
              <span className="rounded border border-line bg-white px-2.5 py-1 text-xs font-medium text-wine">
                {detail.A_summary.currency}
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-2 text-xs">
              <div className="rounded bg-white border border-line p-2">
                <div className="text-muted">Reported COGS</div>
                <div className="font-medium tabular-nums">{money(detail.A_summary.reported_cogs)}</div>
              </div>
              <div className="rounded bg-white border border-line p-2">
                <div className="text-muted">Documented Adj</div>
                <div className="font-medium tabular-nums">{money(detail.A_summary.documented_adjustment)}</div>
              </div>
              <div className="rounded bg-white border border-line p-2">
                <div className="text-muted">Proposed TP Adj</div>
                <div className="font-medium tabular-nums text-wine">{money(detail.A_summary.proposed_tp_adjustment)}</div>
              </div>
              <div className="rounded bg-white border border-line p-2">
                <div className="text-muted">Normalized COGS</div>
                <div className="font-medium tabular-nums">{money(detail.A_summary.normalized_cogs)}</div>
              </div>
            </div>
          </section>

          <div className="flex flex-wrap gap-1 border-b border-line text-xs">
            {[
              ['summary', 'ACC & Attribution (B, C)'],
              ['trace', `Multi-Level Trace (${detail.D_material_traceability.nodes?.length || 0})`],
              ['lifecycle', 'Financial Lifecycle (E)'],
              ['evidence', 'SAP Records (F)'],
            ].map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => setTab(id as any)}
                className={`px-3 py-2 border-b-2 ${tab === id ? 'border-wine text-wine font-medium' : 'border-transparent text-muted hover:text-ink'}`}
              >
                {label}
              </button>
            ))}
          </div>

          {tab === 'summary' && (
            <div className="space-y-4">
              <section className={panel}>
                <h3 className="text-sm font-medium text-ink">Section B · Phase 1 Calculation Evidence & Historical ACC Trend</h3>
                <Fields
                  values={{
                    'Reference period': detail.B_phase_evidence.reference_period,
                    'Reference ACC / unit': money(detail.B_phase_evidence.reference_acc),
                    'Current ACC / unit': money(detail.B_phase_evidence.current_acc),
                    'Eligible sales qty': `${detail.B_phase_evidence.eligible_sales_qty} ${detail.B_phase_evidence.uom}`,
                    'Applied formula': detail.B_phase_evidence.formula,
                    'Policy version': detail.B_phase_evidence.policy_version,
                  }}
                />
                {detail.B_phase_evidence.acc_history?.length > 0 && (
                  <div className="pt-2">
                    <div className="text-xs text-muted mb-2">12-Month ACC History vs Reference Baseline ({money(detail.B_phase_evidence.reference_acc)})</div>
                    <div className="flex items-end gap-1.5 h-28 border-b border-line pb-1 overflow-x-auto">
                      {(() => {
                        const pts: Row[] = detail.B_phase_evidence.acc_history;
                        const maxV = Math.max(1, ...pts.map((p) => Number(p.acc_unit || 0)));
                        const refV = Number(detail.B_phase_evidence.reference_acc || 0);
                        return pts.map((p) => {
                          const v = Number(p.acc_unit || 0);
                          const h = Math.max(6, Math.round((v / maxV) * 84));
                          const above = refV > 0 && v > refV;
                          return (
                            <div key={p.period} className="flex-1 min-w-[36px] flex flex-col items-center gap-1 text-[10px]">
                              <span className="tabular-nums text-muted">${v.toFixed(0)}</span>
                              <div className="w-5 rounded-t" style={{ height: `${h}px`, backgroundColor: above ? '#800020' : '#94A3B8' }} />
                              <span className="tabular-nums text-muted">{p.period.slice(2)}</span>
                            </div>
                          );
                        });
                      })()}
                    </div>
                  </div>
                )}
              </section>

              <section className={panel}>
                <h3 className="text-sm font-medium text-ink">Section C · TP vs Non-TP Cost Attribution Investigation</h3>
                <Fields
                  values={{
                    'TP Markup Variance': `${money(detail.C_tp_attribution.tp_markup_variance)} (${detail.C_tp_attribution.tp_share_pct}%)`,
                    'Underlying Supplier Cost Variance': money(detail.C_tp_attribution.underlying_cost_variance),
                    'Consumption / Yield Variance': money(detail.C_tp_attribution.consumption_variance),
                    'Work-Centre Conversion': money(detail.C_tp_attribution.work_centre_variance),
                    'FX Translation': money(detail.C_tp_attribution.fx_variance),
                    'Unresolved Variance': money(detail.C_tp_attribution.unexplained_variance),
                  }}
                />
              </section>
            </div>
          )}

          {tab === 'trace' && (
            <section className={panel}>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-medium text-ink">Section D · Multi-Level Material Traceability</h3>
                <span className="rounded bg-subtle px-2 py-0.5 text-xs text-muted">
                  {detail.D_material_traceability.traceability_completeness}
                </span>
              </div>
              <p className="text-xs text-muted">{detail.D_material_traceability.non_double_counting_note}</p>
              <div className="divide-y divide-line border border-line rounded-md text-xs">
                {(detail.D_material_traceability.nodes || []).map((n: Row, idx: number) => {
                  const nKey = `${n.ipc}-${n.order_id || idx}`;
                  const isOpen = !!expandedNodes[nKey];
                  return (
                    <div key={nKey} className="p-2.5 space-y-1.5">
                      <button type="button" onClick={() => toggleNode(nKey)} className="flex w-full items-center justify-between gap-2 text-left">
                        <div className="flex items-center gap-2">
                          {isOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                          <span className="rounded bg-subtle px-1.5 py-0.5 text-[10px] font-medium">L{n.level}</span>
                          <span className="font-medium text-ink">{n.ipc} · {n.name}</span>
                          {n.is_tp_affected && <span className="rounded bg-rosewash px-1.5 py-0.5 text-[10px] text-wine font-medium">TP-Affected</span>}
                          {n.relationship_basis === 'PLANNED_BOM_ESTIMATE' && (
                            <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] text-amber-900">Planned BOM Estimate</span>
                          )}
                        </div>
                        <span className="tabular-nums font-medium text-wine">{money(n.embedded_tp_cost)}</span>
                      </button>
                      {isOpen && (
                        <div className="pl-7 pt-1 grid grid-cols-2 sm:grid-cols-3 gap-2 text-[11px] text-muted bg-subtle/40 p-2 rounded">
                          <div>Supplier: <strong className="text-ink">{n.supplier}</strong></div>
                          <div>Entity Lane: <strong className="text-ink">{n.sending_entity || '—'} → {n.receiving_entity || '—'}</strong></div>
                          <div>Markup: <strong className="text-ink">{n.previous_markup ?? '—'} → {n.current_markup ?? '—'}</strong></div>
                          <div>Price: <strong className="text-ink">{n.previous_price ? money(n.previous_price) : '—'} → {money(n.current_price)}</strong></div>
                          <div>Consumed: <strong className="text-ink">{n.consumed_qty} {n.uom}</strong></div>
                          <div>Order / Source: <strong className="text-ink">{n.order_id || n.source_ref}</strong></div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
              {context.actor.navigation.some((n) => n.page_id === 'impact') && (
                <button type="button" onClick={() => { context.navigate('impact'); onClose(); }} className="text-xs text-wine font-medium hover:underline">
                  Inspect full multi-level network in Product Flow Explorer →
                </button>
              )}
            </section>
          )}

          {tab === 'lifecycle' && (
            <section className={panel}>
              <h3 className="text-sm font-medium text-ink">Section E · Temporal Financial Lifecycle</h3>
              <div className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-950">
                <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                <span>{detail.E_financial_lifecycle.non_additive_warning}</span>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs pt-2">
                {[
                  ['1. Purchased Exposure', detail.E_financial_lifecycle.purchased_tp_exposure],
                  ['2. Consumed in Production', detail.E_financial_lifecycle.consumed_tp_exposure],
                  ['3. Remaining SOH Reserve', detail.E_financial_lifecycle.remaining_inventory_exposure],
                  ['4. Recognized Sold COGS', detail.E_financial_lifecycle.recognized_sold_impact],
                ].map(([lbl, val]) => (
                  <div key={String(lbl)} className="rounded border border-line bg-subtle/40 p-3">
                    <div className="text-muted">{lbl}</div>
                    <div className="text-base font-medium tabular-nums text-ink mt-1">{money(val)}</div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {tab === 'evidence' && (
            <div className="space-y-4 text-xs">
              <section className={panel}>
                <h3 className="text-sm font-medium text-ink">Section F · Sales Billings (D20) & Cost Estimates (CK13N / D05)</h3>
                <div className="overflow-x-auto max-h-48">
                  <table className="w-full" style={{ minWidth: 0 }}>
                    <thead className="bg-subtle text-left text-muted">
                      <tr><th className="p-1.5">Billing ID</th><th className="p-1.5">Date</th><th className="p-1.5 text-right">Qty</th><th className="p-1.5 text-right">Std COGS</th></tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {(detail.F_supporting_evidence.sales_billings_d20 || []).map((b: Row, i: number) => (
                        <tr key={i}><td className="p-1.5 font-medium">{b.billing_id}</td><td className="p-1.5 tabular-nums">{b.billing_date}</td><td className="p-1.5 text-right tabular-nums">{b.qty}</td><td className="p-1.5 text-right tabular-nums">{money(b.standard_cogs)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="overflow-x-auto max-h-48 pt-2">
                  <table className="w-full" style={{ minWidth: 0 }}>
                    <thead className="bg-subtle text-left text-muted">
                      <tr><th className="p-1.5">Order</th><th className="p-1.5">Plant</th><th className="p-1.5 text-right">TP Markup</th><th className="p-1.5 text-right">Cost Var</th></tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {(detail.F_supporting_evidence.orders_d03 || []).map((o: Row, i: number) => (
                        <tr key={i}><td className="p-1.5 font-medium">{o.order_id}</td><td className="p-1.5">{o.plant_id}</td><td className="p-1.5 text-right tabular-nums text-wine">{money(o.tp_markup_variance)}</td><td className="p-1.5 text-right tabular-nums">{money(o.underlying_cost_variance)}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            </div>
          )}
        </div>
      )}
    </Drawer>
  );
}
