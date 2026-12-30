import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Info,
  ShieldCheck,
  Sparkles,
  X,
} from 'lucide-react';
import { CountryProfitGroupedBarChart } from '../../components/Infographics';
import {
  CrossRoleWorkflowBoard,
  ExpandableEvidence,
  PageHeaderCard,
} from '../../components/ui/DecisionPrimitives';
import { ActorProfile, v1Api } from '../../services/v1Api';
import { formatCurrencyCompact, formatCurrencyExact } from '../../utils/formatters';
import { ProductFlowExplorerScreen } from '../v1/MasterAndFlowScreens';
import { CountryProfitabilityScreen } from '../v1/InventoryAndCountryScreens';

export function CfoOverviewScreen({
  actor,
  period,
  country,
  currency = 'USD',
  onNavigate,
  onSelectCountry,
  onExplain,
  onOpenAi,
}: {
  actor: ActorProfile;
  period: string;
  country: string;
  currency?: string;
  onNavigate: (pageId: string) => void;
  onSelectCountry?: (countryCode: string) => void;
  onExplain?: (metricId: string) => void;
  onOpenAi: (contextCountry?: string) => void;
}) {
  const [cfoData, setCfoData] = useState<any>(null);
  const [countryAnoms, setCountryAnoms] = useState<any>(null);
  const [parallelStreak, setParallelStreak] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [showBriefEvidence, setShowBriefEvidence] = useState(false);
  const [showAssuranceDetails, setShowAssuranceDetails] = useState(false);
  const [inspectedCountry, setInspectedCountry] = useState<any | null>(null);
  const [inspectedKpi, setInspectedKpi] = useState<any | null>(null);

  useEffect(() => {
    setErr(null);
    setInspectedCountry(null);
    setInspectedKpi(null);
    v1Api
      .cfoOverview(period, country, currency)
      .then(setCfoData)
      .catch((e) => setErr(e.message));
    v1Api.countryAnomalies(period).then(setCountryAnoms).catch(() => {});
    v1Api.parallelStreak(period).then(setParallelStreak).catch(() => {});
  }, [period, country, currency]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!cfoData) {
    return (
      <div className="space-y-4">
        <div className="h-28 animate-pulse rounded-xl border border-line bg-white" />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 animate-pulse rounded-xl border border-line bg-white" />
          ))}
        </div>
      </div>
    );
  }

  const displayCurr = cfoData.currency || currency || 'USD';
  const brief = cfoData.executive_brief || {};
  const kpis: any[] = (cfoData.kpis || []).slice(0, 4);
  const ctryRows: any[] = cfoData.country_rows || [];
  const attentionItems: any[] = (cfoData.requires_attention || []).slice(0, 3);
  const assurance = cfoData.assurance_summary || {};
  const allWorkflows: any[] = cfoData.all_workflows || [];

  const openCountryInvestigation = (countryCode: string) => {
    const match = ctryRows.find((r) => r.country === countryCode);
    if (match) {
      setInspectedKpi(null);
      setInspectedCountry(match);
    } else {
      if (onSelectCountry) onSelectCountry(countryCode);
      onNavigate('country');
    }
  };

  return (
    <div className="space-y-4">
      {/* 1. Compact Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl font-semibold tracking-tight text-navy">Executive Command Center</h1>
            <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-[11px] font-medium text-muted">
              Greater Asia Taste · Synthetic Data
            </span>
          </div>
          <p className="mt-0.5 text-xs text-muted">
            Period {period} · Scope: {country === 'ALL' ? 'All Authorized Geographies' : country} · {cfoData.fx_note}
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs text-muted">
          <span>
            Active: <strong className="font-medium text-ink">{actor.display_name}</strong>
          </span>
        </div>
      </div>

      {/* 2. Executive Intelligence Brief (Primary Focus) */}
      <section className="rounded-xl border border-teal-border bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl space-y-1.5">
            <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-[0.08em] text-navy">
              <Sparkles className="size-3.5" />
              <span>Executive Intelligence Brief</span>
            </div>
            <h2 className="text-[17px] font-semibold leading-snug text-ink">{brief.headline}</h2>
            <p className="text-sm leading-relaxed text-muted">{brief.summary}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowBriefEvidence((v) => !v)}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-subtle px-3 text-xs font-semibold text-ink hover:bg-white"
            >
              <span>{showBriefEvidence ? 'Hide evidence' : brief.secondary_action?.label || 'View supporting evidence'}</span>
              {showBriefEvidence ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
            </button>
            {brief.primary_action && (
              <button
                type="button"
                onClick={() => {
                  if (brief.primary_action.country_code) {
                    openCountryInvestigation(brief.primary_action.country_code);
                  } else {
                    onNavigate(brief.primary_action.target_page || 'country');
                  }
                }}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-navy px-4 text-xs font-semibold text-white transition-colors hover:bg-navy-dark"
              >
                <span>{brief.primary_action.label}</span>
                <ArrowRight className="size-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Progressive Disclosure Level 2/3 Evidence */}
        {showBriefEvidence && brief.evidence && (
          <div className="mt-4 grid gap-3 border-t border-line pt-4 text-xs sm:grid-cols-3">
            <div className="rounded-lg bg-subtle p-3">
              <div className="font-semibold text-navy">Supporting Sources</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
                {(brief.evidence.source_tables || []).map((src: string) => (
                  <li key={src}>{src}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-lg bg-subtle p-3">
              <div className="font-semibold text-navy">Accounting Basis & Assumptions</div>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">
                {(brief.evidence.assumptions || []).map((a: string) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-lg border border-amber-border bg-amber-bg/40 p-3">
              <div className="font-semibold text-amber-dark">Data Boundary</div>
              <p className="mt-1 text-amber-dark">{brief.evidence.synthetic_notice}</p>
            </div>
          </div>
        )}
      </section>

      {/* 3. Four Executive Financial Indicators (Calm, Minimalistic) */}
      <section className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((k) => {
          const compactVal = formatCurrencyCompact(k.value, displayCurr);
          const exactVal = formatCurrencyExact(k.value, displayCurr);
          return (
            <div key={k.id} className="flex flex-col justify-between rounded-xl border border-line bg-white p-4">
              <div>
                <div className="text-xs font-medium text-muted">{k.label}</div>
                <div
                  title={`Exact: ${exactVal}`}
                  className="mt-1.5 text-2xl font-bold tracking-tight text-navy tabular-nums"
                >
                  {compactVal}
                </div>
              </div>
              <div className="mt-2 flex items-end justify-between gap-2 border-t border-line/60 pt-2">
                <span className="text-[11px] leading-snug text-muted">{k.subtitle}</span>
                <button
                  type="button"
                  onClick={() => {
                    setInspectedCountry(null);
                    setInspectedKpi(k);
                  }}
                  className="shrink-0 text-[11px] font-semibold text-navy hover:underline"
                >
                  Details →
                </button>
              </div>
            </div>
          );
        })}
      </section>

      {/* 4. Main Content Grid: Country Profitability Visualization + Requires Your Attention */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-xl border border-line bg-white p-5 lg:col-span-8">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[15px] font-semibold text-navy">Reported vs. Normalized Country Profit</h2>
              <p className="text-xs text-muted">
                Compares statutory entity operating profit against profit normalized for intercompany transfer pricing.
              </p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('country')}
              className="inline-flex items-center gap-1 text-xs font-semibold text-navy hover:underline"
            >
              <span>Full attribution</span>
              <ArrowRight className="size-3.5" />
            </button>
          </div>
          <CountryProfitGroupedBarChart
            currency={displayCurr}
            selectedCountry={inspectedCountry?.country || null}
            rows={ctryRows.map((r) => ({
              country: r.country,
              reported: Number(r.reported_display ?? r.reported_profit) || 0,
              normalized: Number(r.normalized_display ?? r.normalized_profit) || 0,
            }))}
            onSelectCountry={(ctyCode) => openCountryInvestigation(ctyCode)}
          />
        </div>

        {/* Right Column: Max 3 Prioritized Recommended Actions */}
        <div className="flex flex-col justify-between rounded-xl border border-line bg-white p-5 lg:col-span-4">
          <div>
            <div className="mb-3 flex items-center justify-between gap-2">
              <h2 className="text-[15px] font-semibold text-navy">Requires Your Attention</h2>
              <button
                type="button"
                onClick={() => onOpenAi(inspectedCountry?.country)}
                className="text-xs font-semibold text-navy hover:underline"
              >
                Ask AI →
              </button>
            </div>

            {attentionItems.length === 0 ? (
              <div className="rounded-lg border border-line bg-subtle p-4 text-xs text-muted">
                No urgent items require your attention for {period}.
              </div>
            ) : (
              <div className="space-y-2.5">
                {attentionItems.map((item) => (
                  <div key={item.action_id} className="rounded-lg border border-line bg-subtle/50 p-3">
                    <div className="flex items-center justify-between gap-2">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                          item.priority === 'HIGH'
                            ? 'border-amber-border bg-amber-bg text-amber-dark'
                            : 'border-line bg-white text-muted'
                        }`}
                      >
                        {item.status_label}
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          if (item.country_code) {
                            openCountryInvestigation(item.country_code);
                          } else {
                            onNavigate(item.target_page || 'decisions');
                          }
                        }}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-navy hover:underline"
                      >
                        <span>{item.cta}</span>
                        <ArrowRight className="size-3" />
                      </button>
                    </div>
                    <div className="mt-1.5 text-xs font-semibold text-ink">{item.title}</div>
                    <p className="mt-0.5 text-[11px] leading-snug text-muted">{item.finding}</p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="mt-3 border-t border-line pt-2.5 text-right">
            <button
              type="button"
              onClick={() => onNavigate('decisions')}
              className="text-xs font-medium text-muted hover:text-navy hover:underline"
            >
              View all reviews in Decision Center →
            </button>
          </div>
        </div>
      </section>

      {/* 5. Financial Assurance & Governance Strip */}
      <section className="rounded-xl border border-line bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5 text-xs">
            <div className="flex items-center gap-1.5 font-semibold text-navy">
              <ShieldCheck className="size-4" />
              <span>Financial Assurance</span>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium ${
                assurance.group_reconciliation_verified ? 'border-ok-border bg-ok-bg text-ok' : 'border-danger-border bg-danger-bg text-danger'
              }`}
            >
              {assurance.group_reconciliation_verified ? <CheckCircle2 className="size-3" /> : <AlertTriangle className="size-3" />}
              {assurance.group_reconciliation_label}
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium ${
                assurance.variance_ledger_reconciled ? 'border-ok-border bg-ok-bg text-ok' : 'border-amber-border bg-amber-bg text-amber-dark'
              }`}
            >
              {assurance.variance_reconciliation_label}
            </span>
            <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-muted">
              Close: {assurance.close_status_label}
            </span>
            <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-muted">
              Specialist reviews pending: {assurance.pending_specialist_reviews ?? 0}
            </span>
            <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-muted">
              Exceptions: {assurance.unresolved_exceptions ?? 0}
            </span>
            <span className="text-ink">{assurance.ready_status_message}</span>
          </div>

          <button
            type="button"
            onClick={() => setShowAssuranceDetails((v) => !v)}
            className="inline-flex items-center gap-1 text-xs font-semibold text-navy hover:underline"
          >
            <span>{showAssuranceDetails ? 'Hide assurance details' : 'Inspect assurance & reviews'}</span>
            {showAssuranceDetails ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
          </button>
        </div>

        {/* Progressive Disclosure Level 3 Assurance & Specialist Sign-Offs */}
        {showAssuranceDetails && (
          <div className="mt-4 space-y-4 border-t border-line pt-4 text-xs">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div className="rounded-lg bg-subtle p-3">
                <div className="text-muted">Group Transfer Pricing Net Elimination</div>
                <div className="mt-1 font-mono text-sm font-semibold text-ok">
                  {formatCurrencyExact(assurance.net_tp_elimination_check ?? '0.00', displayCurr)}
                </div>
                <div className="mt-0.5 text-[11px] text-muted">Verified sum across authorized entities</div>
              </div>
              <div className="rounded-lg bg-subtle p-3">
                <div className="text-muted">General Ledger Tie-Out Difference</div>
                <div className="mt-1 font-mono text-sm font-semibold text-ok">
                  {formatCurrencyExact(assurance.gl_tie_diff ?? '0.00', displayCurr)}
                </div>
                <div className="mt-0.5 text-[11px] text-muted">Control account 4010000 reconciliation</div>
              </div>
              <div className="rounded-lg bg-subtle p-3">
                <div className="text-muted">Methodology Provenance</div>
                {onExplain ? (
                  <button
                    type="button"
                    onClick={() => onExplain('country_bridge')}
                    className="mt-1 font-semibold text-navy hover:underline"
                  >
                    Open Formula & Source Evidence →
                  </button>
                ) : (
                  <div className="mt-1 font-semibold text-ink">Available in Country Performance</div>
                )}
              </div>
            </div>

            {(parallelStreak || countryAnoms) && (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {parallelStreak && (
                  <div className="rounded-lg border border-line bg-subtle/40 p-3">
                    <div className="text-muted">Parallel Run Streak vs Finance Excel (Rule R35 · D29)</div>
                    <div className="mt-1 font-mono text-sm font-semibold text-navy">
                      {parallelStreak.current_consecutive_streak} / {parallelStreak.required_consecutive_n} Consecutive Closes
                      <span className="ml-2 text-[11px] font-normal text-muted">
                        ({parallelStreak.cutover_eligible ? 'Cutover Ready (Pending Sign-off)' : 'Parallel Active'})
                      </span>
                    </div>
                  </div>
                )}
                {countryAnoms && (
                  <div className="rounded-lg border border-line bg-subtle/40 p-3">
                    <div className="text-muted">Country Adjustment Anomaly Scan (UC6/4 · {countryAnoms.periods_evaluated}m history)</div>
                    <div className="mt-1 text-xs font-semibold text-ink">
                      {countryAnoms.anomaly_count > 0
                        ? `${countryAnoms.anomaly_count} statistical outlier(s): ${countryAnoms.anomalies.map((a: any) => `${a.country} (z=${a.composite_score})`).join(', ')}`
                        : 'No statistical outliers vs historical & peer baseline'}
                    </div>
                  </div>
                )}
              </div>
            )}

            <div className="rounded-lg border border-line p-3">
              <div className="mb-2 font-semibold text-navy">Specialist Validation Progress (Tax, Finance & Supply Chain)</div>
              <div className="space-y-2">
                {allWorkflows.map((wf) => (
                  <div key={wf.workflow_id} className="flex flex-wrap items-center justify-between gap-2 border-b border-line/60 pb-2 last:border-0 last:pb-0">
                    <div>
                      <span className="font-medium text-ink">{wf.title}</span>
                      <span className="ml-2 font-mono text-[10px] text-muted">({wf.status})</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-[11px]">
                      <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 ${wf.tax_validated ? 'bg-ok-bg text-ok' : 'bg-amber-bg text-amber-dark'}`}>
                        {wf.tax_validated ? <CheckCircle2 className="size-3" /> : <Clock className="size-3" />} Tax
                      </span>
                      <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 ${wf.finance_validated ? 'bg-ok-bg text-ok' : 'bg-amber-bg text-amber-dark'}`}>
                        {wf.finance_validated ? <CheckCircle2 className="size-3" /> : <Clock className="size-3" />} Finance
                      </span>
                      <span className={`inline-flex items-center gap-1 rounded px-2 py-0.5 ${wf.supply_chain_validated ? 'bg-ok-bg text-ok' : 'bg-amber-bg text-amber-dark'}`}>
                        {wf.supply_chain_validated ? <CheckCircle2 className="size-3" /> : <Clock className="size-3" />} Supply Chain
                      </span>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {(assurance.recent_audit_events || []).length > 0 && (
              <div className="rounded-lg bg-subtle p-3">
                <div className="mb-1.5 font-semibold text-navy">Recent Governance Audit Trail</div>
                <div className="space-y-1 text-[11px] text-muted">
                  {(assurance.recent_audit_events || []).map((ev: any) => (
                    <div key={ev.event_id} className="flex flex-wrap justify-between gap-2">
                      <span>
                        <strong className="text-ink">{ev.actor_role}</strong> — {ev.action} ({ev.resource_id})
                      </span>
                      <span className="font-mono text-[10px]">{String(ev.created_at || '').slice(0, 19)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Level 2/3 Contextual Country Investigation Drawer (In-Context, No Forced Navigation) */}
      {inspectedCountry && (
        <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Country Investigation Drawer">
          <div className="fixed inset-0 bg-navy/25" onClick={() => setInspectedCountry(null)} />
          <div className="relative z-10 flex h-dvh w-[min(100%,460px)] flex-col justify-between overflow-y-auto bg-white p-6 shadow-2xl">
            <div className="space-y-4">
              <div className="flex items-start justify-between border-b border-line pb-3">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-navy">Country Investigation · {period}</div>
                  <h3 className="mt-0.5 text-lg font-semibold text-ink">{inspectedCountry.country_name}</h3>
                  <p className="text-xs text-muted">
                    Role: {inspectedCountry.entity_role || 'Operating Entity'} · Entity Ref: <span className="font-mono">{inspectedCountry.entity_id}</span>
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => setInspectedCountry(null)}
                  aria-label="Close investigation drawer"
                  className="rounded-md p-1 text-muted hover:bg-subtle hover:text-ink"
                >
                  <X className="size-4" />
                </button>
              </div>

              <div className="space-y-2.5 text-sm">
                <div className="flex items-center justify-between rounded-lg border border-line bg-subtle/50 px-3.5 py-2.5">
                  <span className="text-xs text-muted">Reported Operating Profit</span>
                  <span className="font-mono font-semibold text-ink">
                    {formatCurrencyExact(inspectedCountry.reported_display ?? inspectedCountry.reported_profit, displayCurr)}
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line bg-subtle/50 px-3.5 py-2.5">
                  <span className="text-xs text-muted">Transfer Pricing Adjustment</span>
                  <span className="font-mono font-semibold text-navy">
                    {Number(inspectedCountry.tp_adjustment) >= 0 ? '+' : ''}
                    {formatCurrencyExact(inspectedCountry.tp_adjustment_display ?? inspectedCountry.tp_adjustment, displayCurr)}
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-teal-border bg-teal-bg/40 px-3.5 py-2.5">
                  <span className="text-xs font-semibold text-navy">Normalized Operating Profit</span>
                  <span className="font-mono text-base font-bold text-navy">
                    {formatCurrencyExact(inspectedCountry.normalized_display ?? inspectedCountry.normalized_profit, displayCurr)}
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3.5 py-2.5">
                  <span className="text-xs text-muted">External Customs Duties (Non-Eliminable)</span>
                  <span className="font-mono text-xs font-semibold text-amber-dark">
                    {formatCurrencyExact(inspectedCountry.duties_display ?? inspectedCountry.external_duties_non_eliminable, displayCurr)}
                  </span>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3.5 py-2.5">
                  <span className="text-xs text-muted">Incremental Duty from TP Increase</span>
                  <span className="font-mono text-xs font-semibold text-ink">
                    {formatCurrencyExact(inspectedCountry.extra_tp_duty_display ?? inspectedCountry.extra_tp_duty, displayCurr)}
                  </span>
                </div>
              </div>

              <div className="rounded-lg border border-line bg-subtle p-3.5 text-xs text-muted">
                <div className="mb-1 flex items-center gap-1.5 font-semibold text-ink">
                  <Info className="size-3.5 text-navy" /> Interpretation Note
                </div>
                Normalized profitability removes internal intercompany pricing markups to reflect operational country margin. Statutory reported figures govern local tax filings; custom duties represent cash external outflows.
              </div>
            </div>

            <div className="mt-6 space-y-2 border-t border-line pt-4">
              <button
                type="button"
                onClick={() => {
                  const code = inspectedCountry.country;
                  setInspectedCountry(null);
                  if (onSelectCountry) onSelectCountry(code);
                  onNavigate('country');
                }}
                className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-navy text-xs font-semibold text-white hover:bg-navy-dark"
              >
                Open Full Country Performance <ArrowRight className="size-3.5" />
              </button>
              <button
                type="button"
                onClick={() => {
                  const code = inspectedCountry.country;
                  setInspectedCountry(null);
                  onOpenAi(code);
                }}
                className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-lg border border-navy bg-white text-xs font-semibold text-navy hover:bg-subtle"
              >
                <Sparkles className="size-3.5" /> Ask AI about {inspectedCountry.country_name}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Level 2/3 KPI Detail & Methodology Drawer */}
      {inspectedKpi && (
        <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="Indicator Detail Drawer">
          <div className="fixed inset-0 bg-navy/25" onClick={() => setInspectedKpi(null)} />
          <div className="relative z-10 flex h-dvh w-[min(100%,440px)] flex-col justify-between overflow-y-auto bg-white p-6 shadow-2xl">
            <div className="space-y-4">
              <div className="flex items-start justify-between border-b border-line pb-3">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-navy">Executive Metric Breakdown</div>
                  <h3 className="mt-0.5 text-lg font-semibold text-ink">{inspectedKpi.label}</h3>
                </div>
                <button
                  type="button"
                  onClick={() => setInspectedKpi(null)}
                  aria-label="Close metric drawer"
                  className="rounded-md p-1 text-muted hover:bg-subtle"
                >
                  <X className="size-4" />
                </button>
              </div>

              <div className="rounded-lg border border-teal-border bg-teal-bg/40 p-4">
                <div className="text-xs text-muted">Exact Period Total ({displayCurr})</div>
                <div className="mt-1 font-mono text-2xl font-bold text-navy">
                  {formatCurrencyExact(inspectedKpi.value, displayCurr)}
                </div>
                {displayCurr !== 'USD' && (
                  <div className="mt-1 text-xs text-muted">USD Ledger Equivalent: {formatCurrencyExact(inspectedKpi.usd_value, 'USD')}</div>
                )}
              </div>

              <p className="text-xs leading-relaxed text-ink">{inspectedKpi.detail?.explanation}</p>

              {inspectedKpi.id === 'group_operating_profit' && (
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Reported Group Operating Profit</span>
                    <span className="font-mono font-semibold">{formatCurrencyExact(inspectedKpi.detail?.reported_profit, displayCurr)}</span>
                  </div>
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Normalized Group Operating Profit</span>
                    <span className="font-mono font-semibold">{formatCurrencyExact(inspectedKpi.detail?.normalized_profit, displayCurr)}</span>
                  </div>
                  <div className="flex justify-between rounded border border-ok-border bg-ok-bg p-2.5">
                    <span className="text-ok">Net Intercompany Elimination</span>
                    <span className="font-mono font-semibold text-ok">{formatCurrencyExact(inspectedKpi.detail?.net_tp_elimination, displayCurr)}</span>
                  </div>
                </div>
              )}

              {inspectedKpi.id === 'external_customs_duties' && (
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Total External Customs Duties</span>
                    <span className="font-mono font-semibold">{formatCurrencyExact(inspectedKpi.detail?.external_duties, displayCurr)}</span>
                  </div>
                  <div className="flex justify-between rounded border border-amber-border bg-amber-bg/50 p-2.5">
                    <span className="text-amber-dark">Incremental Duty Due to Higher TP</span>
                    <span className="font-mono font-semibold text-amber-dark">{formatCurrencyExact(inspectedKpi.detail?.incremental_tp_duty, displayCurr)}</span>
                  </div>
                </div>
              )}

              {inspectedKpi.id === 'inventory_transit_exposure' && (
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Stock on Hand TP Reserve</span>
                    <span className="font-mono font-semibold">{formatCurrencyExact(inspectedKpi.detail?.soh_tp_reserve, displayCurr)}</span>
                  </div>
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Goods in Transit Exposure</span>
                    <span className="font-mono font-semibold">{formatCurrencyExact(inspectedKpi.detail?.git_exposure, displayCurr)}</span>
                  </div>
                  <div className="flex justify-between rounded border border-line bg-subtle/50 p-2.5">
                    <span className="text-muted">Old-Markup Stock Layer Value</span>
                    <span className="font-mono">{formatCurrencyExact(inspectedKpi.detail?.old_markup_stock_value, displayCurr)}</span>
                  </div>
                  <div className="flex justify-between rounded border border-line bg-subtle/50 p-2.5">
                    <span className="text-muted">Revised-Markup Stock Layer Value</span>
                    <span className="font-mono">{formatCurrencyExact(inspectedKpi.detail?.new_markup_stock_value, displayCurr)}</span>
                  </div>
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Expected COGS Recognition Horizon</span>
                    <span className="font-mono font-semibold">~{inspectedKpi.detail?.expected_recognition_days} days</span>
                  </div>
                </div>
              )}

              {inspectedKpi.id === 'optimization_benefit' && (
                <div className="space-y-2 text-xs">
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Governance Maturity Tier</span>
                    <span className="font-semibold text-navy">{inspectedKpi.detail?.tier}</span>
                  </div>
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Preferred Modeled Route</span>
                    <span className="font-semibold text-ink">{inspectedKpi.detail?.top_route}</span>
                  </div>
                  <div className="flex justify-between rounded border border-line p-2.5">
                    <span className="text-muted">Baseline Route</span>
                    <span className="text-muted">{inspectedKpi.detail?.baseline_route}</span>
                  </div>
                </div>
              )}
            </div>

            <div className="mt-6 space-y-2 border-t border-line pt-4">
              {inspectedKpi.id === 'inventory_transit_exposure' && (
                <button
                  type="button"
                  onClick={() => {
                    setInspectedKpi(null);
                    onNavigate('forecast');
                  }}
                  className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-navy text-xs font-semibold text-white"
                >
                  Open Forecast & Recognition Outlook <ArrowRight className="size-3.5" />
                </button>
              )}
              {inspectedKpi.id === 'optimization_benefit' && (
                <button
                  type="button"
                  onClick={() => {
                    setInspectedKpi(null);
                    onNavigate('optimization');
                  }}
                  className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-lg bg-navy text-xs font-semibold text-white"
                >
                  Compare Strategic Route Scenarios <ArrowRight className="size-3.5" />
                </button>
              )}
              {onExplain && (
                <button
                  type="button"
                  onClick={() => {
                    const metric = inspectedKpi.id === 'inventory_transit_exposure' ? 'inventory_attribution' : 'country_bridge';
                    setInspectedKpi(null);
                    onExplain(metric);
                  }}
                  className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-lg border border-navy bg-white text-xs font-semibold text-navy hover:bg-subtle"
                >
                  Inspect Calculation Formula & Source Evidence →
                </button>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function CfoTransferPricingImpactScreen({ period, country }: { period: string; country: string }) {
  const [cfoData, setCfoData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.cfoOverview(period, country).then(setCfoData).catch((e) => setErr(e.message));
  }, [period, country]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!cfoData) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Transfer Pricing Impact view...</div>;

  const lc = cfoData.lifecycle_non_double_counting || {};

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Understand · Executive Impact Attribution"
        title="Transfer Pricing Impact & Lifecycle View"
        whatPageIsAbout="Explains how one transfer price revision moves across inventory reserves, plant variances, and COGS—without double counting—before shifting country profit."
        whyMattersToRole="Prevents misreading normalized variances and warehouse reserves as additive costs on group profitability."
      />

      <div className="rounded-xl border border-teal-border bg-teal-bg/40 p-5">
        <div className="text-xs font-semibold uppercase tracking-wide text-navy">Single Exposure Lifecycle (Do Not Sum Across Stages)</div>
        <p className="mt-1 text-sm text-ink">{lc.statement}</p>
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <div className="rounded-lg border border-line bg-white p-3.5">
            <div className="text-[11px] font-medium text-muted">1. Closing Warehouse Reserve (SOH)</div>
            <div className="mt-1 font-mono text-lg font-semibold text-navy">${Number(lc.soh_tp_reserve_usd || 0).toLocaleString()}</div>
            <div className="text-[11px] text-muted">Still capitalized on Balance Sheet</div>
          </div>
          <div className="rounded-lg border border-line bg-white p-3.5">
            <div className="text-[11px] font-medium text-muted">2. Manufacturing Variance Attribution</div>
            <div className="mt-1 font-mono text-lg font-semibold text-navy">${Number(lc.manufacturing_variance_usd || 0).toLocaleString()}</div>
            <div className="text-[11px] text-muted">Separated Price vs Usage drivers</div>
          </div>
          <div className="rounded-lg border border-line bg-white p-3.5">
            <div className="text-[11px] font-medium text-muted">3. Standard COGS Normalization</div>
            <div className="mt-1 font-mono text-lg font-semibold text-navy">${Number(lc.cogs_normalization_usd || 0).toLocaleString()}</div>
            <div className="text-[11px] text-muted">Recognized upon finished goods sale</div>
          </div>
        </div>
      </div>

      <ExpandableEvidence title="Interactive Product-Flow Dependency Network" subtitle="Trace affected countries, entities, and finished flavors from raw material revisions" defaultOpen={true}>
        <ProductFlowExplorerScreen tabIndex={0} />
      </ExpandableEvidence>

      <ExpandableEvidence title="Country Attribution Table & Bilateral Check" subtitle="Inspect detailed country-by-country EBIT adjustments">
        <CountryProfitabilityScreen period={period} country={country} onExplain={() => {}} tabIndex={0} />
      </ExpandableEvidence>
    </div>
  );
}

export function CfoDecisionCenterScreen({
  actor,
  period,
}: {
  actor: ActorProfile;
  period: string;
}) {
  const [workflows, setWorkflows] = useState<any[]>([]);
  const [err, setErr] = useState<string | null>(null);

  const load = () => {
    setErr(null);
    v1Api.workflowItems(period).then((r) => setWorkflows(r.items || [])).catch((e) => setErr(e.message));
  };
  useEffect(load, [period]);

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Decide · Executive Approvals"
        title="Executive Decision Center"
        whatPageIsAbout="Consolidated approval queue for Transfer Pricing changes (Workflow A), COGS Phase transitions (Workflow B), and Flow Optimizations (Workflow C)."
        whyMattersToRole="Executive approval is server-gated until Tax, Finance Controller, and Supply Chain specialists complete mandatory validations."
      />
      {err && <div className="rounded-xl border border-danger-border bg-danger-bg p-4 text-xs text-danger">{err}</div>}
      <CrossRoleWorkflowBoard actor={actor} workflows={workflows} onUpdated={load} />
    </div>
  );
}
