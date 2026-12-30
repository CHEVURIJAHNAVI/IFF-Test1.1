import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Info,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { CountryProfitGroupedBarChart, HorizontalMetricBars } from '../../components/Infographics';
import { ActorProfile, v1Api } from '../../services/v1Api';

function toneClasses(tone: string) {
  switch (tone) {
    case 'teal':
      return 'border-teal-border bg-teal-bg/40 text-teal-dark';
    case 'amber':
      return 'border-amber-border bg-amber-bg/50 text-amber-dark';
    case 'red':
      return 'border-danger-border bg-danger-bg/60 text-danger-dark';
    case 'green':
      return 'border-ok-border bg-ok-bg/60 text-ok';
    default:
      return 'border-line bg-white text-navy';
  }
}

export function RoleOverviewScreen({
  actor,
  period,
  country,
  currency,
  runId,
  varianceBasis,
  decompositionMode,
  inventoryMethod,
  onExplain,
  onNavigate,
  onSelectCountry,
  onOpenAi,
}: {
  actor: ActorProfile;
  period: string;
  country: string;
  currency: string;
  runId?: string;
  varianceBasis: string;
  decompositionMode: string;
  inventoryMethod: string;
  onExplain: (metricId: string) => void;
  onNavigate: (pageId: string) => void;
  onSelectCountry: (cty: string) => void;
  onOpenAi: () => void;
}) {
  const [ws, setWs] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [showL2, setShowL2] = useState(false);
  const [showAiDetails, setShowAiDetails] = useState(false);

  useEffect(() => {
    setLoading(true);
    setErr(null);
    v1Api
      .workspaceIntelligence({
        period,
        country,
        currency,
        run_id: runId,
        variance_basis: varianceBasis,
        decomposition_mode: decompositionMode,
        inventory_method: inventoryMethod,
      })
      .then(setWs)
      .catch((e) => setErr(e.message))
      .finally(() => setLoading(false));
  }, [actor.user_id, actor.active_role, period, country, currency, runId, varianceBasis, decompositionMode, inventoryMethod]);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-24 animate-pulse rounded-xl border border-line bg-white p-6" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-28 animate-pulse rounded-xl border border-line bg-white p-4" />
          ))}
        </div>
      </div>
    );
  }
  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger-dark">{err}</div>;
  if (!ws) return null;

  const l1 = ws.level1_understand || {};
  const ai = l1.ai_insight || {};
  const kpis: any[] = l1.kpis || [];
  const assurance = l1.financial_assurance;
  const actions: any[] = ws.level4_act || [];
  const countryRows: any[] = ws.level2_investigate?.country_comparison || [];
  const varCats = ws.level2_investigate?.variance_categories;

  return (
    <div className="space-y-5">
      {/* Confidentiality / Scope Boundary Notice where restricted */}
      {ws.confidentiality_boundary && (
        <div className="flex items-center gap-2.5 rounded-lg border border-amber-border bg-amber-bg px-4 py-2.5 text-xs font-medium text-amber-dark">
          <Info className="size-4 shrink-0" />
          <span>{ws.confidentiality_boundary}</span>
        </div>
      )}

      {/* SECTION 2 (Level 1 — Understand): AI-Generated Executive / Role Briefing */}
      <div className="rounded-xl border border-teal-border bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl space-y-1.5">
            <div className="inline-flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-teal">
              <Sparkles className="size-3.5" />
              <span>AI Decision Brief · Verified Deterministic Finding</span>
            </div>
            <h2 className="text-base font-semibold leading-snug text-navy">{l1.headline}</h2>
            <p className="text-xs text-muted">{ai.business_significance}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setShowAiDetails((v) => !v)}
              className="inline-flex items-center gap-1 rounded-md border border-line bg-subtle px-3 py-2 text-xs font-semibold text-ink hover:bg-slate-100"
            >
              <span>{showAiDetails ? 'Hide' : 'Assumptions & Evidence'}</span>
              {showAiDetails ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
            </button>
            {ai.recommended_action?.target_page && (
              <button
                type="button"
                onClick={() => {
                  if (ai.recommended_action.context_country) {
                    onSelectCountry(ai.recommended_action.context_country);
                  }
                  onNavigate(ai.recommended_action.target_page);
                }}
                className="inline-flex items-center gap-1.5 rounded-md bg-teal px-3.5 py-2 text-xs font-semibold text-white hover:bg-teal-dark"
              >
                <span>{ai.recommended_action.label}</span>
                <ArrowRight className="size-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Progressive Disclosure: 6-Part AI Evidence inside expandable block */}
        {showAiDetails && (
          <div className="mt-4 grid gap-3 border-t border-line pt-4 text-xs sm:grid-cols-3">
            <div className="rounded-lg bg-subtle p-3">
              <div className="font-semibold text-navy">Supporting Evidence</div>
              <ul className="mt-1 list-disc pl-4 text-muted">
                {(ai.supporting_evidence || []).map((e: string) => (
                  <li key={e} className="font-mono text-[11px]">{e}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-lg bg-subtle p-3">
              <div className="font-semibold text-navy">Methodology & Assumptions</div>
              <ul className="mt-1 list-disc pl-4 text-muted">
                {(ai.assumptions || []).map((a: string) => (
                  <li key={a}>{a}</li>
                ))}
              </ul>
            </div>
            <div className="rounded-lg border border-amber-border bg-amber-bg/60 p-3">
              <div className="font-semibold text-amber-dark">Uncertainty & Scope Limits</div>
              <p className="mt-1 text-amber-dark">{ai.uncertainty_or_missing_info}</p>
            </div>
          </div>
        )}
      </div>

      {/* SECTION 3 (Level 1 — Max 4 Key Persona KPIs) */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.slice(0, 4).map((k) => (
          <div key={k.id} className={`rounded-xl border p-4 ${toneClasses(k.tone)}`}>
            <div className="text-xs font-medium text-muted">{k.label}</div>
            <div className="mt-2 text-2xl font-bold tracking-tight text-navy tabular-nums">{k.value}</div>
            <div className="mt-1.5 flex items-center justify-between gap-2 text-[11px] text-muted">
              <span className="truncate">{k.hint}</span>
              {k.explain_metric && (
                <button
                  type="button"
                  onClick={() => onExplain(k.explain_metric)}
                  className="shrink-0 font-semibold text-teal hover:underline"
                >
                  Evidence →
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      {/* SECTION 4 & 5: Primary Visualization + Priority Recommended Actions */}
      <div className="grid gap-5 lg:grid-cols-3">
        {/* Left 2/3: Primary Visualization tailored to Persona */}
        <div className="rounded-xl border border-line bg-white p-5 lg:col-span-2">
          {countryRows.length > 0 ? (
            <>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-[15px] font-semibold text-navy">
                    Reported vs. Normalized Country Profit ({period})
                  </h3>
                  <p className="text-xs text-muted">
                    Click any country row to drill directly into country-level attribution preserving period context.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate('country')}
                  className="text-xs font-semibold text-teal hover:underline"
                >
                  Full bridge view →
                </button>
              </div>
              <CountryProfitGroupedBarChart
                rows={countryRows.map((r) => ({
                  country: r.country,
                  reported: Number(r.reported_profit) || 0,
                  normalized: Number(r.normalized_profit) || 0,
                }))}
                onSelectCountry={(c) => {
                  onSelectCountry(c);
                  onNavigate('country');
                }}
              />
            </>
          ) : varCats ? (
            <>
              <div className="mb-3 flex items-center justify-between">
                <div>
                  <h3 className="text-[15px] font-semibold text-navy">Manufacturing Variance Drivers ({period})</h3>
                  <p className="text-xs text-muted">
                    Separates raw material purchase/TP price impact from operational usage and work-centre efficiency.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => onNavigate('variance')}
                  className="text-xs font-semibold text-teal hover:underline"
                >
                  Open orders →
                </button>
              </div>
              <HorizontalMetricBars
                items={[
                  { label: 'RM Price Variance (TP & Purchase Price)', value: Number(varCats.RM_PRICE) || 0, display: `$${varCats.RM_PRICE}`, color: '#787475' },
                  { label: 'RM Usage Variance (Factory Yield)', value: Number(varCats.RM_USAGE) || 0, display: `$${varCats.RM_USAGE}`, color: '#8D4961' },
                  { label: 'Work Centre Conversion Variance', value: Number(varCats.WORK_CENTRE) || 0, display: `$${varCats.WORK_CENTRE}`, color: '#711C3A' },
                ]}
              />
            </>
          ) : (
            <div className="flex h-full flex-col justify-between gap-3">
              <div>
                <h3 className="text-[15px] font-semibold text-navy">Workspace Governance Summary</h3>
                <p className="mt-1 text-xs text-muted">
                  This specialized workspace focuses strictly on your operational responsibilities with minimal noise.
                </p>
              </div>
              <div className="rounded-lg border border-line bg-subtle p-4 text-xs text-ink">
                {l1.headline}
              </div>
            </div>
          )}
        </div>

        {/* Right 1/3: Level 4 — Priority Recommended Actions */}
        <div className="rounded-xl border border-line bg-white p-5">
          <div className="mb-3 flex items-center justify-between">
            <h3 className="text-[15px] font-semibold text-navy">Recommended Next Actions</h3>
            {actor.permissions.includes('ai.assistant.use') && (
              <button
                type="button"
                onClick={onOpenAi}
                className="text-xs font-semibold text-teal hover:underline"
              >
                Ask AI →
              </button>
            )}
          </div>
          <div className="space-y-3">
            {actions.map((act) => (
              <div key={act.action_id} className="rounded-lg border border-line bg-subtle p-3.5">
                <div className="flex items-center justify-between gap-2">
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                      act.priority === 'HIGH'
                        ? 'bg-amber-bg text-amber-dark border border-amber-border'
                        : 'bg-teal-bg text-teal-dark border border-teal-border'
                    }`}
                  >
                    {act.priority}
                  </span>
                  <button
                    type="button"
                    onClick={() => {
                      if (act.context_country) onSelectCountry(act.context_country);
                      onNavigate(act.target_page);
                    }}
                    className="inline-flex items-center gap-1 text-xs font-semibold text-teal hover:underline"
                  >
                    <span>{act.cta}</span>
                    <ArrowRight className="size-3" />
                  </button>
                </div>
                <div className="mt-2 text-xs font-semibold text-navy">{act.title}</div>
                <p className="mt-1 text-[11px] text-muted">{act.relevance}</p>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* SECTION 6: Compact Financial Assurance Strip + Level 2 Progressive Disclosure Toggle */}
      {assurance && (
        <div className="rounded-xl border border-line bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-navy">
                <ShieldCheck className="size-4 text-teal" />
                <span>Financial Assurance</span>
              </div>
              <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium ${assurance.gl_reconciled ? 'border-ok-border bg-ok-bg text-ok' : 'border-danger-border bg-danger-bg text-danger-dark'}`}>
                {assurance.gl_reconciled ? <CheckCircle2 className="size-3" /> : <AlertTriangle className="size-3" />}
                GL 4010000: {assurance.gl_reconciled ? 'Reconciled' : 'Discrepancy'}
              </span>
              <span className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-medium ${assurance.net_to_zero_verified ? 'border-ok-border bg-ok-bg text-ok' : 'border-danger-border bg-danger-bg text-danger-dark'}`}>
                Group Elimination: {assurance.net_to_zero_verified ? 'Net-to-Zero Verified' : 'Check Needed'}
              </span>
              <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 font-medium text-muted">
                Open Exceptions: {assurance.critical_exceptions}
              </span>
              <span className="rounded-full border border-teal-border bg-teal-bg px-2.5 py-0.5 font-semibold text-teal-dark">
                Close: {assurance.close_readiness}
              </span>
            </div>

            <button
              type="button"
              onClick={() => setShowL2((v) => !v)}
              className="inline-flex items-center gap-1 text-xs font-semibold text-navy hover:text-teal"
            >
              <span>{showL2 ? 'Hide technical verification' : 'Inspect reconciliation details'}</span>
              {showL2 ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
            </button>
          </div>

          {showL2 && (
            <div className="mt-4 space-y-3 border-t border-line pt-4 text-xs">
              <div className="rounded-lg border border-amber-border bg-amber-bg/50 px-3.5 py-2 text-amber-dark">
                <strong>Non-Double-Counting Rule:</strong> {ws.level2_investigate?.non_double_counting_note}
              </div>
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="rounded-lg bg-subtle p-3">
                  <div className="text-muted">GL 4010000 Control Total</div>
                  <div className="mt-1 font-mono text-sm font-bold text-navy">${ws.level3_validate?.gl_4010000_total}</div>
                </div>
                <div className="rounded-lg bg-subtle p-3">
                  <div className="text-muted">GL Tie-Out Difference</div>
                  <div className="mt-1 font-mono text-sm font-bold text-ok">${ws.level3_validate?.gl_reconciliation_diff}</div>
                </div>
                <div className="rounded-lg bg-subtle p-3">
                  <div className="text-muted">Formula Provenance</div>
                  <button
                    type="button"
                    onClick={() => onExplain('country_bridge')}
                    className="mt-1 font-semibold text-teal hover:underline"
                  >
                    Open Calculation & Evidence Drawer →
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
