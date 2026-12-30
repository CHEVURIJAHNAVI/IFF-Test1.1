import React, { useState } from 'react';
import { Bot, Send, ShieldCheck, X } from 'lucide-react';
import { v1Api } from '../../services/v1Api';

const ROLE_SUGGESTED_QUESTIONS: Record<string, string[]> = {
  finance_controller: [
    'Why did Indonesia profitability decrease?',
    'How much variance is due to transfer pricing?',
    'Which pricing impacts remain in inventory?',
    'Is GL 4010000 reconciliation verified for this period?',
  ],
  tax_specialist: [
    'Which intercompany markup changes are active or pending?',
    'What is the external customs duty burden across trade lanes?',
    'Which E07 phase transition rules affect COGS recognition?',
    'How do Netherlands and Indonesia tax impacts compare?',
  ],
  supply_chain: [
    'Which shipping lanes have qualification or capacity constraints?',
    'Where is unreceived Goods-in-Transit creating inventory cutoff risk?',
    'Trace downstream finished products from raw materials in the network',
    'Compare stock depletion status across entities for Phase 2 readiness',
  ],
  cfo: [
    'Summarize normalized vs reported profit across countries',
    'Why must variance, COGS, and SOH reserve not be summed?',
    'Compare Netherlands vs Thailand profit impact',
    'What after-tax upside exists in compliant State 3 routing?',
  ],
};

export function AssistantPanel({
  period,
  activePage = 'overview',
  activeCountry,
  activeMaterial,
  runId,
  personaKey,
  initialQuestion,
  onClose,
}: {
  period: string;
  activePage?: string;
  activeCountry?: string;
  activeMaterial?: string;
  runId?: string;
  personaKey?: string;
  initialQuestion?: string;
  onClose?: () => void;
}) {
  const suggested = ROLE_SUGGESTED_QUESTIONS[personaKey || 'cfo'] || ROLE_SUGGESTED_QUESTIONS.cfo;
  const [question, setQuestion] = useState(initialQuestion || suggested[0]);
  const [res, setRes] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  React.useEffect(() => {
    if (initialQuestion) {
      ask(initialQuestion);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialQuestion]);

  const ask = async (overrideQ?: string) => {
    const q = overrideQ ?? question;
    if (!q.trim()) return;
    setLoading(true);
    setErr(null);
    try {
      const out = await v1Api.askAi({
        question: q,
        period,
        active_page: activePage,
        active_country: activeCountry !== 'ALL' ? activeCountry : undefined,
        active_material: activeMaterial,
        run_id: runId,
      });
      setRes(out);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  };

  const s = res?.structured_response;

  return (
    <div className="flex h-full flex-col rounded-xl border border-line bg-white p-5">
      <div className="flex items-start justify-between gap-2 border-b border-line pb-3">
        <div className="flex items-center gap-2.5">
          <span className="inline-flex size-8 items-center justify-center rounded-lg bg-teal-bg text-teal">
            <Bot className="size-4" />
          </span>
          <div>
            <h3 className="text-sm font-semibold text-navy">RBAC-Scoped AI Decision Copilot</h3>
            <p className="text-xs text-muted">Deterministic engines · Enforces active role & territory bounds</p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-full border border-ok-border bg-ok-bg px-2.5 py-0.5 text-[11px] font-semibold text-ok">
            <ShieldCheck className="size-3.5" /> Scoped Verified
          </span>
          {onClose && (
            <button
              type="button"
              onClick={onClose}
              aria-label="Close AI assistant"
              className="inline-flex size-8 items-center justify-center rounded-md text-muted hover:bg-subtle"
            >
              <X className="size-4" />
            </button>
          )}
        </div>
      </div>

      <div className="mt-4 flex gap-2">
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && ask()}
          placeholder="Ask about country impact, variance drivers, inventory exposure, or route tax spread..."
          className="min-h-10 flex-1 rounded-md border border-line px-3 text-sm text-ink focus:border-teal focus:outline-none"
        />
        <button
          type="button"
          onClick={() => ask()}
          disabled={loading}
          className="inline-flex min-h-10 items-center gap-1.5 rounded-md bg-teal px-4 text-sm font-semibold text-white hover:bg-teal-dark disabled:opacity-50"
        >
          <Send className="size-4" />
          <span>{loading ? 'Analyzing...' : 'Ask'}</span>
        </button>
      </div>

      <div className="mt-2.5 flex flex-wrap gap-1.5">
        {suggested.map((q) => (
          <button
            key={q}
            type="button"
            onClick={() => {
              setQuestion(q);
              ask(q);
            }}
            className="rounded-full border border-line bg-subtle px-2.5 py-1 text-[11px] text-muted hover:border-teal hover:bg-teal-bg hover:text-teal-dark"
          >
            {q}
          </button>
        ))}
      </div>

      {err && <div className="mt-3 rounded-md border border-danger-border bg-danger-bg p-3 text-xs text-danger-dark">{err}</div>}

      {s && (
        <div className="mt-4 flex-1 space-y-3 overflow-y-auto rounded-lg border border-line bg-subtle p-4 text-xs">
          <div className="flex items-center justify-between text-[11px] font-semibold uppercase tracking-wide text-muted">
            <span>Mode: {res.mode}</span>
            <span>Role: {res.actor_role}</span>
          </div>
          <div className="rounded-md border border-line bg-white p-3">
            <div className="font-semibold text-navy">1. Finding</div>
            <p className="mt-1 whitespace-pre-line text-sm text-ink leading-relaxed">{s.finding}</p>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <div className="rounded-md border border-line bg-white p-3">
              <div className="font-semibold text-teal-dark">2. Business Significance</div>
              <p className="mt-1 text-muted">{s.business_significance}</p>
            </div>
            <div className="rounded-md border border-line bg-white p-3">
              <div className="font-semibold text-navy">3. Supporting Evidence</div>
              <ul className="mt-1 list-disc pl-4 text-muted">
                {(s.supporting_evidence || []).map((ev: string) => (
                  <li key={ev} className="font-mono text-[11px]">{ev}</li>
                ))}
              </ul>
            </div>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            <div className="rounded-md border border-line bg-white p-3">
              <div className="font-semibold text-navy">4. Assumptions</div>
              <p className="mt-1 text-muted">{Array.isArray(s.assumptions) ? s.assumptions.join(' ') : s.assumptions}</p>
            </div>
            <div className="rounded-md border border-amber-border bg-amber-bg p-3">
              <div className="font-semibold text-amber-dark">5. Uncertainty / Missing Info</div>
              <p className="mt-1 text-amber-dark">{s.uncertainty_or_missing_info}</p>
            </div>
          </div>
          <div className="rounded-md border border-teal-border bg-teal-bg p-3">
            <div className="font-semibold text-teal-dark">6. Recommended Action</div>
            <p className="mt-1 font-medium text-ink">{s.recommended_action}</p>
          </div>
        </div>
      )}
    </div>
  );
}
