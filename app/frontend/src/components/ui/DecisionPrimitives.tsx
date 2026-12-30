import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  MessageSquare,
  Send,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { ActorProfile, v1Api } from '../../services/v1Api';

export function PageHeaderCard({
  eyebrow,
  title,
  whatPageIsAbout,
  whyMattersToRole,
  primaryActionLabel,
  onPrimaryAction,
  statusBadge,
}: {
  eyebrow: string;
  title: string;
  whatPageIsAbout: string;
  whyMattersToRole: string;
  primaryActionLabel?: string;
  onPrimaryAction?: () => void;
  statusBadge?: { label: string; tone?: 'ok' | 'amber' | 'danger' | 'neutral' };
}) {
  const badgeCls =
    statusBadge?.tone === 'ok'
      ? 'border-ok-border bg-ok-bg text-ok'
      : statusBadge?.tone === 'amber'
      ? 'border-amber-border bg-amber-bg text-amber'
      : statusBadge?.tone === 'danger'
      ? 'border-danger-border bg-danger-bg text-danger'
      : 'border-line bg-subtle text-ink';

  return (
    <div className="rounded-xl border border-line bg-white p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="max-w-3xl space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-[0.08em] text-teal">{eyebrow}</span>
            {statusBadge && (
              <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${badgeCls}`}>
                {statusBadge.label}
              </span>
            )}
          </div>
          <h1 className="text-xl font-semibold tracking-tight text-navy">{title}</h1>
          <p className="text-sm text-ink">{whatPageIsAbout}</p>
          <p className="text-xs text-muted">{whyMattersToRole}</p>
        </div>
        {primaryActionLabel && onPrimaryAction && (
          <button
            type="button"
            onClick={onPrimaryAction}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-navy px-4 text-xs font-semibold text-white transition-colors hover:bg-navy-dark"
          >
            <span>{primaryActionLabel}</span>
            <ArrowRight className="size-3.5" />
          </button>
        )}
      </div>
    </div>
  );
}

export function KpiStrip4({
  items,
}: {
  items: Array<{
    label: string;
    value: string;
    subtitle?: string;
    tone?: 'default' | 'ok' | 'amber' | 'danger';
  }>;
}) {
  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {items.slice(0, 4).map((k) => {
        const valCls =
          k.tone === 'ok'
            ? 'text-ok'
            : k.tone === 'amber'
            ? 'text-amber'
            : k.tone === 'danger'
            ? 'text-danger'
            : 'text-navy';
        return (
          <div key={k.label} className="rounded-xl border border-line bg-white p-4">
            <div className="text-xs font-medium text-muted">{k.label}</div>
            <div className={`mt-1.5 font-mono text-2xl font-semibold tracking-tight ${valCls}`}>{k.value}</div>
            {k.subtitle && <div className="mt-1 text-xs text-muted">{k.subtitle}</div>}
          </div>
        );
      })}
    </div>
  );
}

export function AiRecommendationCard({
  finding,
  significance,
  recommendation,
  confidenceNote,
  onAskAi,
}: {
  finding: string;
  significance: string;
  recommendation: string;
  confidenceNote?: string;
  onAskAi?: () => void;
}) {
  return (
    <div className="rounded-xl border border-teal-border bg-teal-bg/40 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-2.5">
          <span className="mt-0.5 inline-flex size-7 shrink-0 items-center justify-center rounded-lg bg-navy text-white">
            <Sparkles className="size-3.5" />
          </span>
          <div className="space-y-1 text-sm">
            <div className="text-xs font-semibold uppercase tracking-wide text-navy">Contextual AI Intelligence Brief</div>
            <p className="font-medium text-ink">{finding}</p>
            <p className="text-xs text-muted">{significance}</p>
            <p className="text-xs font-semibold text-navy">Recommended next action: {recommendation}</p>
            {confidenceNote && <p className="text-[11px] text-muted">{confidenceNote}</p>}
          </div>
        </div>
        {onAskAi && (
          <button
            type="button"
            onClick={onAskAi}
            className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md border border-navy bg-white px-3 text-xs font-semibold text-navy hover:bg-subtle"
          >
            <Sparkles className="size-3.5" /> Inspect with AI
          </button>
        )}
      </div>
    </div>
  );
}

export function ProactiveTriggersSection({
  triggers,
  onNavigate,
}: {
  triggers: any[];
  onNavigate: (pageId: string) => void;
}) {
  if (!triggers || triggers.length === 0) return null;
  return (
    <div className="rounded-xl border border-line bg-white p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-navy">Proactive Events Requiring Attention</h2>
          <p className="text-xs text-muted">
            Deterministic event triggers scanned from State 2 billing, BOM, inventory, phase, and data-quality records.
          </p>
        </div>
        <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-xs font-semibold text-ink">
          {triggers.length} active trigger(s)
        </span>
      </div>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {triggers.map((t) => {
          const isHigh = t.severity === 'HIGH';
          return (
            <div key={t.trigger_id} className="rounded-lg border border-line bg-subtle/40 p-3.5">
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <span
                    className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                      isHigh ? 'border-amber-border bg-amber-bg text-amber' : 'border-line bg-white text-ink'
                    }`}
                  >
                    <AlertTriangle className="size-3" /> {t.severity}
                  </span>
                  <span className="font-mono text-[11px] text-muted">{t.category}</span>
                </div>
                <span className="text-[11px] font-semibold text-navy">{t.responsible_role}</span>
              </div>
              <div className="mt-1.5 text-sm font-semibold text-ink">{t.title}</div>
              <div className="mt-1 text-xs text-ink">{t.what_happened}</div>
              <div className="mt-1 text-[11px] text-muted">{t.why_it_matters}</div>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2 text-[11px]">
                <span className="font-mono font-semibold text-navy">{t.quantified_impact}</span>
                <button
                  type="button"
                  onClick={() => onNavigate(t.target_page || 'overview')}
                  className="inline-flex items-center gap-1 font-semibold text-navy hover:underline"
                >
                  Open {t.target_page} <ArrowRight className="size-3" />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function CrossRoleWorkflowBoard({
  actor,
  workflows,
  onUpdated,
}: {
  actor: ActorProfile;
  workflows: any[];
  onUpdated: () => void;
}) {
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const act = async (wfId: string, action: string) => {
    setBusyId(wfId);
    setErr(null);
    setMsg(null);
    try {
      await v1Api.workflowAct(wfId, action, notes[wfId] || '');
      setNotes((prev) => ({ ...prev, [wfId]: '' }));
      setMsg(`Action ${action} recorded in immutable audit trail for ${wfId}.`);
      onUpdated();
    } catch (e: any) {
      setErr(e.message || 'Workflow action failed');
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="rounded-xl border border-line bg-white p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-navy">Cross-Role Collaboration & Governance Workflows</h2>
          <p className="text-xs text-muted">
            Structured handoffs across Tax, Finance Controller, Supply Chain, and CFO with backend validation gates.
          </p>
        </div>
        <span className="rounded-full border border-line bg-subtle px-2.5 py-0.5 text-xs font-semibold text-ink">
          {workflows.length} active item(s)
        </span>
      </div>

      {err && (
        <div className="mb-3 flex items-start gap-2 rounded-lg border border-danger-border bg-danger-bg p-3 text-xs text-danger">
          <ShieldAlert className="mt-0.5 size-4 shrink-0" />
          <div>{err}</div>
        </div>
      )}
      {msg && (
        <div className="mb-3 flex items-start gap-2 rounded-lg border border-ok-border bg-ok-bg p-3 text-xs text-ok">
          <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
          <div>{msg}</div>
        </div>
      )}

      <div className="space-y-4">
        {workflows.map((wf) => (
          <div key={wf.workflow_id} className="rounded-lg border border-line bg-subtle/30 p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-navy">{wf.workflow_id}</span>
                  <span className="rounded-full border border-line bg-white px-2 py-0.5 text-[11px] font-semibold text-ink">
                    {wf.status}
                  </span>
                  <span className="text-[11px] text-muted">Current owner: {wf.current_owner_role}</span>
                </div>
                <h3 className="mt-1 text-sm font-semibold text-ink">{wf.title}</h3>
                <p className="mt-0.5 text-xs text-muted">{wf.summary}</p>
              </div>
              <div className="text-right">
                <div className="text-[11px] text-muted">Exposure / Value</div>
                <div className="font-mono text-sm font-semibold text-navy">${Number(wf.quantified_impact_usd || 0).toLocaleString()}</div>
              </div>
            </div>

            {/* Gate Badges */}
            <div className="mt-3 flex flex-wrap gap-2 text-[11px]">
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-semibold ${
                  wf.tax_validated ? 'border-ok-border bg-ok-bg text-ok' : 'border-amber-border bg-amber-bg text-amber'
                }`}
              >
                {wf.tax_validated ? <CheckCircle2 className="size-3" /> : <Clock className="size-3" />}
                Tax Policy {wf.tax_validated ? `(${wf.tax_validated_by})` : 'Pending'}
              </span>
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-semibold ${
                  wf.finance_validated ? 'border-ok-border bg-ok-bg text-ok' : 'border-amber-border bg-amber-bg text-amber'
                }`}
              >
                {wf.finance_validated ? <CheckCircle2 className="size-3" /> : <Clock className="size-3" />}
                Finance Attribution {wf.finance_validated ? `(${wf.finance_validated_by})` : 'Pending'}
              </span>
              <span
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 font-semibold ${
                  wf.supply_chain_validated ? 'border-ok-border bg-ok-bg text-ok' : 'border-amber-border bg-amber-bg text-amber'
                }`}
              >
                {wf.supply_chain_validated ? <CheckCircle2 className="size-3" /> : <Clock className="size-3" />}
                Supply Chain Feasibility {wf.supply_chain_validated ? `(${wf.supply_chain_validated_by})` : 'Pending'}
              </span>
            </div>

            {/* Role Actions */}
            <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
              <input
                value={notes[wf.workflow_id] || ''}
                onChange={(e) => setNotes((prev) => ({ ...prev, [wf.workflow_id]: e.target.value }))}
                placeholder="Add rationale or review note..."
                className="h-8 min-w-[220px] flex-1 rounded-md border border-line bg-white px-2.5 text-xs text-ink focus:border-navy focus:outline-none"
              />
              {actor.persona_key === 'tax_specialist' && (
                <button
                  type="button"
                  disabled={busyId === wf.workflow_id || wf.tax_validated}
                  onClick={() => act(wf.workflow_id, 'VALIDATE_TAX')}
                  className="h-8 rounded-md bg-navy px-3 text-xs font-semibold text-white hover:bg-navy-dark disabled:opacity-50"
                >
                  {wf.tax_validated ? 'Tax Validated' : 'Validate Tax & Policy'}
                </button>
              )}
              {actor.persona_key === 'finance_controller' && (
                <button
                  type="button"
                  disabled={busyId === wf.workflow_id || wf.finance_validated}
                  onClick={() => act(wf.workflow_id, 'VALIDATE_FINANCE')}
                  className="h-8 rounded-md bg-navy px-3 text-xs font-semibold text-white hover:bg-navy-dark disabled:opacity-50"
                >
                  {wf.finance_validated ? 'Finance Validated' : 'Validate Financial Impact'}
                </button>
              )}
              {actor.persona_key === 'supply_chain' && (
                <button
                  type="button"
                  disabled={busyId === wf.workflow_id || wf.supply_chain_validated}
                  onClick={() => act(wf.workflow_id, 'VALIDATE_SUPPLY_CHAIN')}
                  className="h-8 rounded-md bg-navy px-3 text-xs font-semibold text-white hover:bg-navy-dark disabled:opacity-50"
                >
                  {wf.supply_chain_validated ? 'Operational Validated' : 'Confirm Feasibility'}
                </button>
              )}
              {actor.persona_key === 'cfo' && (
                <>
                  <button
                    type="button"
                    disabled={busyId === wf.workflow_id}
                    onClick={() => act(wf.workflow_id, 'APPROVE')}
                    className="h-8 rounded-md bg-ok px-3 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-50"
                  >
                    Approve Decision
                  </button>
                  <button
                    type="button"
                    disabled={busyId === wf.workflow_id}
                    onClick={() => act(wf.workflow_id, 'REQUEST_CLARIFICATION')}
                    className="h-8 rounded-md border border-amber bg-amber-bg px-3 text-xs font-semibold text-amber"
                  >
                    Request Clarification
                  </button>
                  <button
                    type="button"
                    disabled={busyId === wf.workflow_id}
                    onClick={() => act(wf.workflow_id, 'REJECT')}
                    className="h-8 rounded-md border border-danger bg-danger-bg px-3 text-xs font-semibold text-danger"
                  >
                    Reject
                  </button>
                </>
              )}
              <button
                type="button"
                disabled={busyId === wf.workflow_id}
                onClick={() => act(wf.workflow_id, 'COMMENT')}
                className="inline-flex h-8 items-center gap-1 rounded-md border border-line bg-white px-3 text-xs font-medium text-ink hover:bg-subtle"
              >
                <Send className="size-3" /> Post Comment
              </button>
            </div>

            {/* Thread */}
            {wf.comments && wf.comments.length > 0 && (
              <div className="mt-2.5 space-y-1 border-t border-line/70 pt-2">
                {wf.comments.slice(-3).map((c: any) => (
                  <div key={c.comment_id} className="flex items-start gap-2 text-[11px] text-muted">
                    <MessageSquare className="mt-0.5 size-3 shrink-0 text-navy" />
                    <div>
                      <span className="font-semibold text-ink">{c.actor_name}</span> ({c.actor_role}) ·{' '}
                      <span className="font-mono text-[10px]">{c.action}</span>: {c.comment_text}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

export function ExpandableEvidence({
  title,
  subtitle,
  defaultOpen = false,
  children,
}: {
  title: string;
  subtitle?: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="rounded-xl border border-line bg-white">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between gap-2 px-5 py-3.5 text-left hover:bg-subtle/50"
      >
        <div>
          <div className="text-sm font-semibold text-navy">{title}</div>
          {subtitle && <div className="text-xs text-muted">{subtitle}</div>}
        </div>
        {open ? <ChevronUp className="size-4 text-muted" /> : <ChevronDown className="size-4 text-muted" />}
      </button>
      {open && <div className="border-t border-line p-5">{children}</div>}
    </div>
  );
}
