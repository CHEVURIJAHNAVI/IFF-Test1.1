import React, { useState } from 'react';
import { CheckCircle2, AlertTriangle, ArrowRight, FileCheck, ShieldAlert } from 'lucide-react';
import { v1Api } from '../../services/v1Api';
import { Drawer, Fields, money, primary, secondary, Status, type Context, type Row } from './shared';

const STATUS_STYLE: Record<string, string> = {
  COMPLETED: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  REVIEW_REQUIRED: 'bg-amber-50 text-amber-900 border-amber-300',
  PARTIAL: 'bg-amber-50 text-amber-900 border-amber-300',
  FAILED: 'bg-rose-50 text-rose-800 border-rose-300',
};

const NODE_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  TP_RULE: { bg: '#FDF2F4', border: '#800020', text: '#800020' },
  PURCHASE_ORDER: { bg: '#F8FAFC', border: '#94A3B8', text: '#1E293B' },
  INPUT_MATERIAL: { bg: '#FFFBEB', border: '#D97706', text: '#92400E' },
  PROCESS_ORDER: { bg: '#F1F5F9', border: '#64748B', text: '#0F172A' },
  OUTPUT_PRODUCT: { bg: '#ECFDF5', border: '#059669', text: '#065F46' },
  GL_ACCOUNT: { bg: '#EEF2FF', border: '#4F46E5', text: '#312E81' },
};

export function InvestigationDrawer({
  investigation: initialInv,
  context,
  onClose,
  onUpdated,
}: {
  investigation: Row;
  context: Context;
  onClose: () => void;
  onUpdated?: (inv: Row) => void;
}) {
  const [inv, setInv] = useState<Row>(initialInv);
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<'summary' | 'lineage' | 'orders' | 'pricing' | 'checks'>('summary');

  const sec = inv.sections || {};
  const A = sec.A_summary || {};
  const B = sec.B_lineage_flow || {};
  const C = sec.C_process_order_evidence || {};
  const D = sec.D_tp_vs_non_tp_decomposition || {};
  const E = sec.E_purchase_and_markup_evidence || {};
  const F = sec.F_reconciliation_checks || [];
  const G = sec.G_confidence_and_gaps || {};

  async function handleReview(decisionType: string) {
    setBusy(true);
    setFeedback(null);
    try {
      const out = await v1Api.mvReviewInvestigation(
        inv.investigation_id,
        decisionType,
        comment || `${decisionType} recorded from Finance Controller workspace`
      );
      const next = { ...inv, status: out.status };
      setInv(next);
      onUpdated?.(next);
      setFeedback(`Decision recorded (${out.decision_id}) · Status: ${out.status}`);
    } catch (e: any) {
      setFeedback(`Review error: ${e?.message || 'Failed'}`);
    } finally {
      setBusy(false);
    }
  }

  function handleEscalateException() {
    if (!context.raise) return;
    context.raise({
      category: 'MANUFACTURING_VARIANCE',
      title: `Variance investigation · ${inv.target_id} (${inv.period})`,
      detail: `${A.headline || ''} · Total ${money(D.total_variance)} · TP Markup ${money(D.tp_markup_variance)} · Unexplained ${money(D.unexplained_variance)} · Investigation ${inv.investigation_id}`,
    });
    onClose();
  }

  const graphNodes: Row[] = B.graph?.nodes || [];
  const graphEdges: Row[] = B.graph?.edges || [];
  const stages = ['TP_RULE', 'PURCHASE_ORDER', 'INPUT_MATERIAL', 'PROCESS_ORDER', 'OUTPUT_PRODUCT', 'GL_ACCOUNT'];

  return (
    <Drawer title={`Investigation · ${inv.target_id} (${inv.period})`} close={onClose}>
      {/* Section A Header Card */}
      <section className="rounded-lg border border-line bg-subtle p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`rounded border px-2 py-0.5 text-xs font-medium ${STATUS_STYLE[inv.status] || STATUS_STYLE.PARTIAL}`}>
              {inv.status}
            </span>
            <span className="rounded border border-line bg-white px-2 py-0.5 text-xs text-muted">
              Confidence: <strong>{inv.confidence_level}</strong>
            </span>
            {inv.stale_flag && (
              <span className="rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-xs text-amber-900">
                Stale vs newer data — rerun recommended
              </span>
            )}
          </div>
          <span className="text-xs text-muted tabular-nums">{inv.investigation_id}</span>
        </div>
        <p className="text-sm font-medium text-ink leading-relaxed">{A.headline}</p>
        <div className="flex flex-wrap gap-1.5 pt-1">
          {(inv.agent_trace || []).map((ag: Row, i: number) => (
            <span key={i} className="inline-flex items-center gap-1 rounded bg-white px-2 py-1 text-[11px] border border-line text-muted" title={ag.step}>
              <CheckCircle2 size={12} className="text-emerald-700" />
              {ag.agent}
            </span>
          ))}
        </div>
      </section>

      {/* Navigation Tabs inside Investigation Drawer */}
      <div className="flex flex-wrap gap-1 border-b border-line text-xs">
        {[
          ['summary', 'Attribution & Agents (A, D)'],
          ['lineage', `Product & SAP Graph (${graphNodes.length})`],
          ['orders', `Process Orders (${C.total_orders ?? 0})`],
          ['pricing', `PO & TP Rules (${(E.purchase_orders || []).length})`],
          ['checks', `Checks & Gaps (${F.length})`],
        ].map(([id, label]) => (
          <button
            key={id}
            type="button"
            onClick={() => setActiveTab(id as any)}
            className={`px-3 py-2 border-b-2 transition-colors ${
              activeTab === id ? 'border-wine text-wine font-medium' : 'border-transparent text-muted hover:text-ink'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Tab Contents */}
      {activeTab === 'summary' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="text-sm font-medium text-ink mb-3">Section D · Governed Multi-Factor Variance Bridge ({A.scope?.currency || 'USD'})</h3>
            <Fields
              values={{
                'TP Markup Variance (IC Pricing Policy)': money(D.tp_markup_variance),
                'Underlying Supplier Cost Variance (Non-TP)': money(D.underlying_cost_variance),
                'Material Consumption / Yield Variance (Non-TP)': money(D.consumption_variance),
                'Work-Centre Conversion Variance (Non-TP)': money(D.work_centre_variance),
                'FX Translation Effect': money(D.fx_variance),
                'Other / Pre-existing Std Gap': money(D.other_variance),
                'Unexplained / Unattributed Residual': money(D.unexplained_variance),
                'Total Reconciled Manufacturing Variance': money(D.total_variance),
              }}
            />
            <p className="mt-3 text-xs text-muted">
              Convention: <strong>{A.governance?.active_decomposition_mode}</strong>
              {A.governance?.is_simulation_mode && ' · Simulation mode (non-official close view)'}
            </p>
          </div>
          <div className="rounded-lg border border-line bg-white p-4 space-y-2">
            <h3 className="text-sm font-medium text-ink">Specialist Agent Execution Log</h3>
            <div className="divide-y divide-line text-xs">
              {(inv.agent_trace || []).map((t: Row, i: number) => (
                <div key={i} className="flex items-start justify-between gap-3 py-2">
                  <div>
                    <div className="font-medium text-ink">{t.agent}</div>
                    <div className="text-muted">{t.step}</div>
                  </div>
                  <span className="rounded bg-subtle px-2 py-0.5 text-[11px] font-medium">{t.status}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {activeTab === 'lineage' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-line bg-white p-4">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-sm font-medium text-ink">Section B · Automated Cross-SAP Lineage Graph</h3>
              <span className="text-xs text-muted">
                {B.graph?.node_count || 0} nodes · {B.graph?.edge_count || 0} relationships · {B.graph?.manufacturing_stages || 0} mfg stages
              </span>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-2">
              {stages.map((st) => {
                const stNodes = graphNodes.filter((n) => n.node_type === st).slice(0, 4);
                const palette = NODE_COLORS[st] || NODE_COLORS.PROCESS_ORDER;
                return (
                  <div key={st} className="rounded border p-2 space-y-1.5" style={{ background: palette.bg, borderColor: palette.border }}>
                    <div className="text-[10px] font-semibold uppercase tracking-wider" style={{ color: palette.text }}>
                      {st.replace('_', ' ')}
                    </div>
                    {stNodes.length ? (
                      stNodes.map((n) => (
                        <div key={n.id} className="rounded bg-white/90 px-1.5 py-1 text-[11px] border border-line truncate" title={n.label}>
                          {n.label}
                        </div>
                      ))
                    ) : (
                      <div className="text-[11px] text-muted">—</div>
                    )}
                  </div>
                );
              })}
            </div>
            <div className="mt-3 max-h-48 overflow-auto rounded border border-line">
              <table className="w-full text-xs">
                <thead className="bg-subtle text-left text-muted">
                  <tr>
                    <th className="px-2 py-1.5">Relationship</th>
                    <th className="px-2 py-1.5">Source</th>
                    <th className="px-2 py-1.5">Target</th>
                    <th className="px-2 py-1.5">Date</th>
                    <th className="px-2 py-1.5">SAP Table</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {graphEdges.slice(0, 20).map((e, i) => (
                    <tr key={i}>
                      <td className="px-2 py-1 font-medium">{e.relationship}</td>
                      <td className="px-2 py-1 text-muted">{e.source}</td>
                      <td className="px-2 py-1 text-muted">{e.target}</td>
                      <td className="px-2 py-1 tabular-nums">{e.effective_date}</td>
                      <td className="px-2 py-1 text-muted">{e.source_table}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {B.ck13n_cost_estimate?.level_1_components?.length > 0 && (
            <div className="rounded-lg border border-line bg-white p-4">
              <h3 className="text-sm font-medium text-ink mb-2">
                CK13N Standard Cost Estimate · {B.ck13n_cost_estimate.parent_ipc} (${B.ck13n_cost_estimate.standard_cost_total_per_unit}/unit)
              </h3>
              <div className="overflow-auto">
                <table className="w-full text-xs">
                  <thead className="bg-subtle text-left text-muted">
                    <tr>
                      <th className="px-2 py-1.5">Component</th>
                      <th className="px-2 py-1.5">Qty / Output</th>
                      <th className="px-2 py-1.5">Std Unit Cost</th>
                      <th className="px-2 py-1.5">Amount</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {B.ck13n_cost_estimate.level_1_components.slice(0, 10).map((r: Row, i: number) => (
                      <tr key={i}>
                        <td className="px-2 py-1">{r.component_ipc}</td>
                        <td className="px-2 py-1 tabular-nums">{r.qty_per_output} {r.uom}</td>
                        <td className="px-2 py-1 tabular-nums">{money(r.unit_cost)}</td>
                        <td className="px-2 py-1 tabular-nums">{money(r.amount)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {activeTab === 'orders' && (
        <div className="rounded-lg border border-line bg-white p-4 space-y-3">
          <h3 className="text-sm font-medium text-ink">Section C · COR3 Process Order Evidence ({C.total_lines || 0} component lines)</h3>
          <div className="overflow-auto max-h-96">
            <table className="w-full text-xs">
              <thead className="bg-subtle text-left text-muted">
                <tr>
                  <th className="px-2 py-1.5">Order</th>
                  <th className="px-2 py-1.5">Material</th>
                  <th className="px-2 py-1.5">Batch</th>
                  <th className="px-2 py-1.5">Std→Act Qty</th>
                  <th className="px-2 py-1.5">Std→Act Cost</th>
                  <th className="px-2 py-1.5">TP Markup</th>
                  <th className="px-2 py-1.5">Non-TP</th>
                  <th className="px-2 py-1.5">Unexplained</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {(C.component_lines || []).map((ln: Row, i: number) => (
                  <tr key={i}>
                    <td className="px-2 py-1 font-medium">{ln.order_id}</td>
                    <td className="px-2 py-1">{ln.component_ipc}</td>
                    <td className="px-2 py-1 text-muted">{ln.input_batch_id}</td>
                    <td className="px-2 py-1 tabular-nums">{Number(ln.std_qty_allowed).toFixed(1)}→{Number(ln.actual_qty).toFixed(1)}</td>
                    <td className="px-2 py-1 tabular-nums">{money(ln.std_unit_cost)}→{money(ln.actual_unit_cost)}</td>
                    <td className="px-2 py-1 tabular-nums text-wine">{money(ln.tp_markup_variance)}</td>
                    <td className="px-2 py-1 tabular-nums">{money(ln.non_tp_variance)}</td>
                    <td className="px-2 py-1 tabular-nums">{money(ln.unexplained_variance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {activeTab === 'pricing' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="text-sm font-medium text-ink mb-2">Section E · Purchase Orders (D04 ME2N)</h3>
            <div className="overflow-auto max-h-56">
              <table className="w-full text-xs">
                <thead className="bg-subtle text-left text-muted">
                  <tr>
                    <th className="px-2 py-1.5">PO / Receipt</th>
                    <th className="px-2 py-1.5">Material</th>
                    <th className="px-2 py-1.5">Receipt Date</th>
                    <th className="px-2 py-1.5">IC Price</th>
                    <th className="px-2 py-1.5">Underlying Cost</th>
                    <th className="px-2 py-1.5">Rule</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {(E.purchase_orders || []).map((po: Row, i: number) => (
                    <tr key={i}>
                      <td className="px-2 py-1 font-medium">{po.po_id}</td>
                      <td className="px-2 py-1">{po.ipc}</td>
                      <td className="px-2 py-1 tabular-nums">{po.receipt_date}</td>
                      <td className="px-2 py-1 tabular-nums">{money(po.unit_price)}</td>
                      <td className="px-2 py-1 tabular-nums">{money(po.underlying_cost_per_kg)}</td>
                      <td className="px-2 py-1 text-muted">{po.markup_version_id || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="text-sm font-medium text-ink mb-2">Effective-Dated TP Markup Rules (D12)</h3>
            <div className="overflow-auto max-h-48">
              <table className="w-full text-xs">
                <thead className="bg-subtle text-left text-muted">
                  <tr>
                    <th className="px-2 py-1.5">Version</th>
                    <th className="px-2 py-1.5">Lane</th>
                    <th className="px-2 py-1.5">Material</th>
                    <th className="px-2 py-1.5">Prev → Curr</th>
                    <th className="px-2 py-1.5">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {(E.tp_markup_rules || []).map((mv: Row, i: number) => (
                    <tr key={i}>
                      <td className="px-2 py-1 font-medium">{mv.markup_version_id}</td>
                      <td className="px-2 py-1">{mv.seller_entity} → {mv.buyer_entity}</td>
                      <td className="px-2 py-1">{mv.ipc}</td>
                      <td className="px-2 py-1 tabular-nums">{(Number(mv.previous_markup) * 100).toFixed(0)}% → {(Number(mv.current_markup) * 100).toFixed(0)}%</td>
                      <td className="px-2 py-1">{mv.approval_status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {activeTab === 'checks' && (
        <div className="space-y-4">
          <div className="rounded-lg border border-line bg-white p-4 space-y-2">
            <h3 className="text-sm font-medium text-ink">Section F · Reconciliation & Integrity Checks</h3>
            {F.map((chk: Row) => (
              <div key={chk.check_id} className="flex items-start justify-between gap-3 border-b border-line py-2 last:border-0 text-xs">
                <div>
                  <div className="font-medium text-ink">{chk.name}</div>
                  <div className="text-muted">{chk.detail}</div>
                </div>
                <Status ok={chk.passed !== false}>{chk.passed === null ? 'Scoped' : chk.passed ? 'Pass' : 'Flagged'}</Status>
              </div>
            ))}
          </div>

          <div className="rounded-lg border border-line bg-white p-4 space-y-2">
            <h3 className="text-sm font-medium text-ink">Section G · Confidence & Data Gaps</h3>
            {(G.gaps || []).length === 0 ? (
              <p className="text-xs text-emerald-800">All required SAP purchase, TP rule, process order, and GL records verified.</p>
            ) : (
              (G.gaps || []).map((gap: Row, i: number) => (
                <div key={i} className="flex items-start gap-2 rounded border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-950">
                  <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                  <div>
                    <div className="font-medium">{gap.gap_code} ({gap.severity})</div>
                    <div>{gap.detail}</div>
                  </div>
                </div>
              ))
            )}
            <p className="text-xs text-muted">{G.methodology_note}</p>
          </div>
        </div>
      )}

      {/* Section H Footer Actions */}
      <section className="rounded-lg border border-line bg-subtle p-4 space-y-3">
        <h3 className="text-sm font-medium text-ink">Section H · Finance Actions & Governance Handoff</h3>
        <input
          type="text"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          placeholder="Optional audit note for variance confirmation or review escalation..."
          className="w-full rounded-md border border-line bg-white px-3 py-2 text-xs text-ink"
        />
        {feedback && <p className="text-xs font-medium text-wine">{feedback}</p>}
        <div className="flex flex-wrap gap-2">
          <button type="button" disabled={busy} onClick={() => handleReview('CONFIRM_ATTRIBUTION')} className={primary}>
            <FileCheck size={14} className="mr-1.5 inline" />
            Confirm Attribution
          </button>
          {context.actor.permissions.includes('financial.exception.assign') && (
            <button type="button" disabled={busy} onClick={handleEscalateException} className={secondary}>
              <ShieldAlert size={14} className="mr-1.5 inline" />
              Raise Exception
            </button>
          )}
          <button type="button" onClick={() => { context.navigate('reconciliation'); onClose(); }} className={secondary}>
            Verify GL 4010000 <ArrowRight size={13} className="ml-1 inline" />
          </button>
          <button type="button" onClick={() => { context.navigate('impact'); onClose(); }} className={secondary}>
            Flow Explorer <ArrowRight size={13} className="ml-1 inline" />
          </button>
          <button type="button" onClick={() => { context.navigate('cogs'); onClose(); }} className={secondary}>
            Standard COGS <ArrowRight size={13} className="ml-1 inline" />
          </button>
        </div>
      </section>
    </Drawer>
  );
}
