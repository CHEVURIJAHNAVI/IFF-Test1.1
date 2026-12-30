import React, { useEffect, useState } from 'react';
import { CheckCircle2, FileCheck2, Globe, Layers, Search, ShieldAlert } from 'lucide-react';
import {
  AiRecommendationCard,
  CrossRoleWorkflowBoard,
  ExpandableEvidence,
  KpiStrip4,
  PageHeaderCard,
  ProactiveTriggersSection,
} from '../../components/ui/DecisionPrimitives';
import { ActorProfile, v1Api } from '../../services/v1Api';
import { ProductFlowExplorerScreen, TransferPricingIntelligenceScreen } from '../v1/MasterAndFlowScreens';
import { CountryProfitabilityScreen } from '../v1/InventoryAndCountryScreens';

export function TaxOverviewScreen({
  actor,
  period,
  country,
  onNavigate,
  onOpenAi,
}: {
  actor: ActorProfile;
  period: string;
  country: string;
  onNavigate: (pageId: string) => void;
  onOpenAi: () => void;
}) {
  const [data, setData] = useState<any>(null);
  const [triggers, setTriggers] = useState<any[]>([]);
  const [workflows, setWorkflows] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    setErr(null);
    Promise.all([
      v1Api.taxOverview(period, country),
      v1Api.workflowTriggers(period, country),
      v1Api.workflowItems(period),
    ])
      .then(([tx, tr, wf]) => {
        setData(tx);
        setTriggers(tr.triggers || []);
        setWorkflows(wf.items || []);
      })
      .catch((e) => setErr(e.message));
  };
  useEffect(load, [period, country]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Tax & Pricing governance overview...</div>;

  const s = data.summary || {};

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Transfer Pricing & Tax Governance"
        title="Tax & Pricing Workspace"
        whatPageIsAbout={`Oversees ${s.active_markup_versions ?? 0} markup schedules, ${s.jurisdiction_tax_assumptions ?? 0} statutory tax/duty lanes, and methodology governance for ${period}.`}
        whyMattersToRole="Your sign-off gates whether intercompany markup changes, COGS phase transitions, and tax-efficient product flows meet arm's-length compliance."
        primaryActionLabel="Inspect Pricing Master"
        onPrimaryAction={() => onNavigate('pricing_master')}
        statusBadge={{
          label: (s.pending_markup_approvals || 0) > 0 ? `${s.pending_markup_approvals} Pending Reviews` : 'Policies Aligned',
          tone: (s.pending_markup_approvals || 0) > 0 ? 'amber' : 'ok',
        }}
      />

      <KpiStrip4
        items={[
          {
            label: 'Active Markup Versions',
            value: String(s.active_markup_versions ?? 0),
            subtitle: `${s.pending_markup_approvals ?? 0} pending tax/rule approval`,
            tone: (s.pending_markup_approvals || 0) > 0 ? 'amber' : 'default',
          },
          {
            label: 'IC Billed Volume (Period)',
            value: `$${Number(s.intercompany_billed_value || 0).toLocaleString()}`,
            subtitle: `${s.intercompany_invoice_lines ?? 0} intercompany invoice lines`,
          },
          {
            label: 'Intercompany Duties Paid',
            value: `$${Number(s.total_intercompany_duties || 0).toLocaleString()}`,
            subtitle: 'External customs duties (not eliminated)',
            tone: 'amber',
          },
          {
            label: 'Phase Transition Reviews',
            value: String(s.phase_transition_reviews ?? 0),
            subtitle: 'E07 recommended vs approved delta',
          },
        ]}
      />

      <AiRecommendationCard
        finding={`Detected ${s.active_markup_versions ?? 0} effective-dated markup versions and ${s.jurisdiction_tax_assumptions ?? 0} tax/tariff assumptions governing ${period}.`}
        significance="When transfer prices increase without matching statutory documentation or customs review, Indonesia/Thailand taxable income and external duties shift unevenly."
        recommendation="Validate pending Workflow A markup governance and Workflow C alternative route compliance before CFO sign-off."
        confidenceNote={data.governance_note}
        onAskAi={onOpenAi}
      />

      <ProactiveTriggersSection triggers={triggers} onNavigate={onNavigate} />

      <CrossRoleWorkflowBoard actor={actor} workflows={workflows} onUpdated={load} />
    </div>
  );
}

export function PricingMasterScreen({
  period,
  country,
}: {
  period: string;
  country: string;
}) {
  const [data, setData] = useState<any>(null);
  const [tpClass, setTpClass] = useState<any>(null);
  const [icChanges, setIcChanges] = useState<any>(null);
  const [query, setQuery] = useState('');
  const [handoffMsg, setHandoffMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.taxOverview(period, country).then(setData).catch((e) => setErr(e.message));
    v1Api.classifyTpMaterials(period).then(setTpClass).catch(() => {});
    v1Api.masterIcChanges(period).then(setIcChanges).catch(() => {});
  }, [period, country]);

  const sendHandoff = async (mv: any) => {
    try {
      const wf = await v1Api.workflowHandoff({
        workflow_type: 'WORKFLOW_A',
        title: `Markup Review: ${mv.ipc} (${mv.seller_entity} -> ${mv.buyer_entity})`,
        target_role: 'Finance Controller',
        period,
        country: 'ALL',
        material_id: mv.ipc,
        summary: `Tax Specialist flagged markup ${mv.markup_version_id} (${mv.previous_markup} -> ${mv.current_markup}) for Finance attribution & Supply Chain feasibility check.`,
      });
      setHandoffMsg(`Submitted Workflow A handoff ${wf.workflow_id} to Finance Controller.`);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Pricing Master & Markups...</div>;

  const q = query.trim().toLowerCase();
  const markups = (data.markups || []).filter(
    (m: any) =>
      !q ||
      String(m.ipc).toLowerCase().includes(q) ||
      String(m.seller_entity).toLowerCase().includes(q) ||
      String(m.buyer_entity).toLowerCase().includes(q) ||
      String(m.markup_version_id).toLowerCase().includes(q),
  );

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Govern · Pricing Master"
        title="Pricing Master & Markups"
        whatPageIsAbout="Inspect effective-dated intercompany markup revisions (D12), baseline reference prices (D19), and initiate Workflow A cross-role evaluations."
        whyMattersToRole="Prevents unapproved markup shifts or pricing-group overrides from distorting downstream country margins and customs declarations."
      />

      {handoffMsg && (
        <div className="flex items-center gap-2 rounded-lg border border-ok-border bg-ok-bg p-3 text-xs font-medium text-ok">
          <CheckCircle2 className="size-4" /> {handoffMsg}
        </div>
      )}

      {tpClass && (
        <div className="rounded-xl border border-line bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div className="flex items-center gap-2 font-semibold text-navy">
              <FileCheck2 className="size-4 text-teal" />
              <span>UC1/2 &amp; R05–R08 Automated TP Classification &amp; Change Monitor</span>
            </div>
            <div className="flex flex-wrap gap-2">
              <span className="rounded-full border border-ok-border bg-ok-bg px-2.5 py-0.5 font-semibold text-ok">
                Auto-ID Rate: {tpClass.auto_identification_rate_pct}%
              </span>
              <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-muted">
                TP-Relevant: {tpClass.tp_relevant_count} / {tpClass.total_evaluated}
              </span>
              <span className="rounded-full border border-amber-border bg-amber-bg px-2.5 py-0.5 text-amber-dark">
                R36 Review Queue: {tpClass.r36_review_queue_count}
              </span>
              <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-muted">
                R07 Price Steps: {(icChanges?.price_step_anomalies || []).length}
              </span>
            </div>
          </div>
        </div>
      )}

      <div className="rounded-xl border border-line bg-white p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold text-navy">
            <Layers className="size-4" /> Effective-Dated Markup Versions (D12)
          </h2>
          <div className="relative">
            <Search className="pointer-events-none absolute top-2.5 left-2.5 size-3.5 text-muted" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter material or entity..."
              className="h-8 rounded-md border border-line pl-8 pr-3 text-xs text-ink focus:border-navy focus:outline-none"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-line text-[11px] font-semibold uppercase text-muted">
                <th className="py-2 pr-3">Version ID</th>
                <th className="py-2 pr-3">Material</th>
                <th className="py-2 pr-3">Seller → Buyer</th>
                <th className="py-2 pr-3">Prev → Curr Markup</th>
                <th className="py-2 pr-3">Effective Window</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2">Cross-Role Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {markups.slice(0, 20).map((m: any) => (
                <tr key={m.markup_version_id} className="hover:bg-subtle/50">
                  <td className="py-2 pr-3 font-mono font-semibold text-navy">{m.markup_version_id}</td>
                  <td className="py-2 pr-3 font-mono">{m.ipc}</td>
                  <td className="py-2 pr-3">
                    {m.seller_entity} → {m.buyer_entity}
                  </td>
                  <td className="py-2 pr-3 font-mono">
                    {(Number(m.previous_markup || 0) * 100).toFixed(1)}% → {(Number(m.current_markup || 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-2 pr-3 text-muted">
                    {m.valid_from} .. {m.valid_to}
                  </td>
                  <td className="py-2 pr-3">
                    <span className="rounded-full border border-line bg-subtle px-2 py-0.5 text-[10px] font-semibold">{m.approval_status}</span>
                  </td>
                  <td className="py-2">
                    <button
                      type="button"
                      onClick={() => sendHandoff(m)}
                      className="rounded-md border border-navy px-2.5 py-1 text-[11px] font-semibold text-navy hover:bg-subtle"
                    >
                      Trigger Workflow A
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <ExpandableEvidence title="Baseline Prices & Precedence Engine (D19 & Precedence Rules)" subtitle="Inspect pre-revision weighted reference baselines and rule hierarchy">
        <TransferPricingIntelligenceScreen tabIndex={1} />
      </ExpandableEvidence>
    </div>
  );
}

export function TaxExposureScreen({
  period,
  country,
}: {
  period: string;
  country: string;
}) {
  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Investigate · Exposure Scope"
        title="Transfer Pricing Exposure & Lot Isolation"
        whatPageIsAbout="Traces affected seller lanes to downstream plants and finished goods without conflating unrelated supplier lots or routes."
        whyMattersToRole="Establishes statutory transfer-pricing exposure boundaries across entities and customs borders."
      />
      <ProductFlowExplorerScreen tabIndex={0} />
      <ExpandableEvidence title="Country Operating Profit & Duty Attribution" subtitle={`Entity-level profit shift vs external duties for ${period}`}>
        <CountryProfitabilityScreen period={period} country={country} onExplain={() => {}} tabIndex={0} />
      </ExpandableEvidence>
    </div>
  );
}

export function TaxCustomsImpactScreen({
  period,
  country,
}: {
  period: string;
  country: string;
}) {
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.taxOverview(period, country).then(setData).catch((e) => setErr(e.message));
  }, [period, country]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Tax & Customs Assumptions...</div>;

  const tariffs = data.tax_tariffs || [];
  const s = data.summary || {};

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Investigate · Tax & Customs"
        title="Tax & Customs Impact Assessment"
        whatPageIsAbout="Evaluates statutory corporate income tax differentials and non-recoverable external customs duties by intercompany trade lane."
        whyMattersToRole="External customs duties paid on higher transfer prices reduce group after-tax cash even though internal markups eliminate at group consolidation."
      />

      <KpiStrip4
        items={[
          { label: 'Total IC Duties (Period)', value: `$${Number(s.total_intercompany_duties || 0).toLocaleString()}`, tone: 'amber', subtitle: 'Tracked separately from internal profit shift' },
          { label: 'Tax & Tariff Assumptions', value: String(tariffs.length), subtitle: 'D26 jurisdictional tariff schedule rows' },
          { label: 'Countries Covered', value: String(new Set(tariffs.map((t: any) => t.jurisdiction)).size), subtitle: 'Synthetic APAC & EU tax jurisdictions' },
          { label: 'Approved Assumptions', value: String(tariffs.filter((t: any) => String(t.approval_status).toUpperCase() === 'APPROVED').length), tone: 'ok', subtitle: 'Policy-verified planning parameters' },
        ]}
      />

      <div className="rounded-xl border border-line bg-white p-5">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <Globe className="size-4" /> Jurisdictional Corporate Tax & Customs Tariff Matrix (D26)
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-line text-[11px] font-semibold uppercase text-muted">
                <th className="py-2 pr-3">Assumption ID</th>
                <th className="py-2 pr-3">Jurisdiction / Lane</th>
                <th className="py-2 pr-3">Tax / Tariff Type</th>
                <th className="py-2 pr-3">Rate</th>
                <th className="py-2 pr-3">HS Code & Basis</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {tariffs.map((t: any) => (
                <tr key={t.assumption_id} className="hover:bg-subtle/50">
                  <td className="py-2 pr-3 font-mono font-semibold text-navy">{t.assumption_id}</td>
                  <td className="py-2 pr-3">
                    {t.jurisdiction} {t.lane_id ? `· ${t.lane_id}` : ''} ({t.origin_country} → {t.destination_country})
                  </td>
                  <td className="py-2 pr-3 font-medium">{t.tax_type}</td>
                  <td className="py-2 pr-3 font-mono font-semibold">{(Number(t.rate || 0) * 100).toFixed(2)}%</td>
                  <td className="py-2 pr-3 text-muted">
                    {t.hs_code || 'N/A'} · {t.basis}
                  </td>
                  <td className="py-2">
                    <span className="rounded-full border border-line bg-subtle px-2 py-0.5 text-[10px] font-semibold">{t.approval_status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function NormalizationMethodologyScreen({
  period,
  country,
}: {
  period: string;
  country: string;
}) {
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    v1Api.taxOverview(period, country).then(setData).catch((e) => setErr(e.message));
  }, [period, country]);

  const handoffPhaseB = async (p: any) => {
    try {
      const wf = await v1Api.workflowHandoff({
        workflow_type: 'WORKFLOW_B',
        title: `Methodology Validation: ${p.scope_ipc} (${p.entity_id})`,
        target_role: 'Finance Controller',
        period,
        country: 'ALL',
        material_id: p.scope_ipc,
        summary: `Tax methodology review for ${p.phase_id}: recommended ${p.recommended_phase} vs approved ${p.approved_phase} (old stock ${(Number(p.old_stock_share || 0) * 100).toFixed(1)}%).`,
      });
      setMsg(`Created Workflow B review ${wf.workflow_id} for Finance & Supply Chain.`);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Normalization Methodology...</div>;

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Investigate · Policy Methodology"
        title="Normalization Methodology & Conventions"
        whatPageIsAbout="Governs R13 Phase 1 to Phase 2 transition thresholds, R07 cost vs. markup decomposition ordering, and C6 FIFO/Weighted-Average conventions."
        whyMattersToRole="Methodological conventions directly alter country profit attribution and must remain consistent with statutory transfer-pricing policies."
      />

      {msg && (
        <div className="flex items-center gap-2 rounded-lg border border-ok-border bg-ok-bg p-3 text-xs font-medium text-ok">
          <CheckCircle2 className="size-4" /> {msg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-xl border border-line bg-white p-5">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
            <FileCheck2 className="size-4" /> Active Policy Parameters (Config Store)
          </h2>
          <div className="space-y-2.5">
            {(data.policies || []).map((pol: any) => (
              <div key={pol.policy_key} className="rounded-lg border border-line bg-subtle/40 p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-navy">{pol.policy_key}</span>
                  <span className="rounded-full border border-line bg-white px-2.5 py-0.5 font-mono font-semibold text-ink">{pol.policy_value}</span>
                </div>
                <p className="mt-1 text-muted">{pol.description}</p>
                <div className="mt-1 text-[10px] text-muted">Version: {pol.policy_version} · Updated by: {pol.updated_by}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-line bg-white p-5">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
            <ShieldAlert className="size-4" /> E07 Phase Transition Decisions
          </h2>
          <div className="space-y-2.5">
            {(data.phase_decisions || []).slice(0, 8).map((p: any) => (
              <div key={p.phase_id} className="rounded-lg border border-line bg-subtle/40 p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-navy">
                    {p.entity_id} · {p.scope_ipc} ({p.month})
                  </span>
                  <button
                    type="button"
                    onClick={() => handoffPhaseB(p)}
                    className="rounded border border-navy px-2 py-0.5 text-[10px] font-semibold text-navy hover:bg-white"
                  >
                    Route Workflow B
                  </button>
                </div>
                <div className="mt-1 flex flex-wrap gap-3 text-[11px] text-ink">
                  <span>Recommended: <strong>{p.recommended_phase}</strong></span>
                  <span>Approved: <strong>{p.approved_phase}</strong></span>
                  <span>Old Stock Share: <strong>{(Number(p.old_stock_share || 0) * 100).toFixed(1)}%</strong></span>
                </div>
                <p className="mt-1 text-[11px] text-muted">{p.reason}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
