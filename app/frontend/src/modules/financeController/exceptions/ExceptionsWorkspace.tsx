import React, { useEffect, useMemo, useState, type FormEvent } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  ExternalLink,
  Plus,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Expand, Fields, input, panel, primary, secondary, type Context, type Row } from '../shared';

function fmtAmount(val: unknown, currency: string): string {
  if (val == null || val === '') return 'Impact not yet determined';
  const num = Number(val);
  if (!Number.isFinite(num)) return 'Impact not yet determined';
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency: currency || 'USD',
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(num);
  } catch {
    return `${currency} ${num.toFixed(2)}`;
  }
}

function humanStatus(status: string): string {
  const s = String(status || '').toUpperCase();
  const map: Record<string, string> = {
    DETECTED: 'Detected',
    ASSIGNED: 'Assigned',
    INVESTIGATING: 'Investigating',
    REOPENED: 'Reopened',
    PENDING_VERIFICATION: 'Pending verification',
    AWAITING_CLARIFICATION: 'Awaiting clarification',
    AWAITING_DATA: 'Awaiting data',
    AWAITING_AUTHORIZATION: 'Awaiting authorization',
    VERIFIED_RESOLVED: 'Verified resolved',
    AUTHORIZED_DISPOSITION: 'Authorized disposition',
  };
  return map[s] || s.replace(/_/g, ' ').toLowerCase().replace(/^./, (c) => c.toUpperCase());
}

function StatusPill({ item }: { item: Row }) {
  const s = String(item.status || '').toUpperCase();
  if (s === 'VERIFIED_RESOLVED') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
        <CheckCircle2 className="h-3 w-3" /> Verified resolved
      </span>
    );
  }
  if (s === 'AUTHORIZED_DISPOSITION') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700 border border-stone-200">
        <CheckCircle2 className="h-3 w-3" /> Authorized disposition
      </span>
    );
  }
  if (s.startsWith('AWAITING_')) {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
        <Clock className="h-3 w-3" /> {humanStatus(s)}
      </span>
    );
  }
  if (item.is_blocking) {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-[#711c3a] border border-[#e7d6dc]">
        <ShieldAlert className="h-3 w-3" /> Blocks submission
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700 border border-stone-200">
      {humanStatus(s)}
    </span>
  );
}

export function ExceptionsWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent >= 0 && c.intent <= 2 ? c.intent : 0; // 0: Open Issues, 1: Awaiting Response, 2: Resolved
  const canCreate = c.actor.permissions.includes('financial.exception.assign');
  const canResolve = c.actor.permissions.includes('financial.exception.resolve');
  const canVerify = canResolve || c.actor.permissions.includes('financial.normalization.calculate');
  const canApprove = c.actor.permissions.includes('financial.normalization.approve');

  const [ws, setWs] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [selected, setSelected] = useState<Row | null>(null);
  const [creating, setCreating] = useState(Boolean(c.draft) && canCreate);
  const [categoryFilter, setCategoryFilter] = useState<string>('ALL');
  const [showAiTriage, setShowAiTriage] = useState(false);

  // Drawer action state
  const [drawerMode, setDrawerMode] = useState<'none' | 'verify' | 'escalate' | 'disposition' | 'respond' | 'reopen'>('none');
  const [actionErr, setActionErr] = useState<string | null>(null);
  const [correctiveText, setCorrectiveText] = useState('');
  const [rootCauseText, setRootCauseText] = useState('');
  const [dispositionReason, setDispositionReason] = useState('');
  const [escTeam, setEscTeam] = useState('Transfer Pricing & Tax');
  const [escType, setEscType] = useState('AWAITING_CLARIFICATION');
  const [escMsg, setEscMsg] = useState('');
  const [respKind, setRespKind] = useState('FOLLOW_UP');
  const [respNote, setRespNote] = useState('');
  const [reopenReason, setReopenReason] = useState('');
  const [showRecords, setShowRecords] = useState(false);

  const country = c.country || 'ALL';
  const currency = c.currency || 'USD';

  const loadWorkspace = async () => {
    setLoading(true);
    setErr(null);
    try {
      const data = await v1Api.exceptionsWorkspace({ period: c.period, country, currency });
      setWs(data);
    } catch (e: any) {
      setErr(e?.message || 'Failed to load Exceptions workspace.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadWorkspace();
  }, [c.period, country, currency]);

  const openIssues: Row[] = ws?.open_issues || [];
  const awaitingIssues: Row[] = ws?.awaiting_response || [];
  const resolvedIssues: Row[] = ws?.resolved_issues || [];
  const summary: Row = ws?.summary || {};
  const readiness: Row = ws?.reporting_readiness || {};
  const aiSummary: Row = ws?.ai_summary || {};
  const recommendedNext: Row | null = ws?.recommended_next || null;

  const categories = useMemo(
    () => Array.from(new Set(openIssues.map((i) => i.exception_type).filter(Boolean))),
    [openIssues]
  );

  const otherOpen = useMemo(() => {
    const rest = recommendedNext ? openIssues.filter((i) => i.exception_id !== recommendedNext.exception_id) : openIssues;
    if (categoryFilter === 'ALL') return rest;
    return rest.filter((i) => i.exception_type === categoryFilter);
  }, [openIssues, recommendedNext, categoryFilter]);

  const openDrawer = (item: Row) => {
    setSelected(item);
    setDrawerMode('none');
    setActionErr(null);
    setShowRecords(false);
    setCorrectiveText('');
    setRootCauseText(item.confirmed_root_cause || '');
    setDispositionReason('');
    setEscTeam(item.responsible_team && item.responsible_team !== 'Finance Analyst' ? item.responsible_team : 'Transfer Pricing & Tax');
    setEscType('AWAITING_CLARIFICATION');
    setEscMsg('');
    setRespKind('FOLLOW_UP');
    setRespNote('');
    setReopenReason('');
  };

  const syncAfterUpdate = (nextWs: Row, updatedBanner?: string) => {
    setWs(nextWs);
    if (selected) {
      const all = [...(nextWs.open_issues || []), ...(nextWs.awaiting_response || []), ...(nextWs.resolved_issues || [])];
      const match = all.find((x: Row) => x.exception_id === selected.exception_id) || null;
      setSelected(match);
    }
    if (updatedBanner) setBanner(updatedBanner);
  };

  const handleEvaluateTriggers = async () => {
    setBusy(true);
    setBanner(null);
    try {
      const res = await v1Api.exceptionsEvaluateTriggers({ period: c.period, country, currency });
      const created = res?.trigger_evaluation?.persistence_summary?.audit_exceptions_created ?? 0;
      setWs(res.workspace);
      setBanner(
        created > 0
          ? `Triggered proactive scan across engines: ${created} new issue(s) added.`
          : 'Proactive rule scan complete — all triggers are already tracked with zero duplicates.'
      );
    } catch (e: any) {
      setErr(e?.message || 'Trigger evaluation failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOrDispose = async (mode: 'VERIFY_RECALCULATE' | 'AUTHORIZED_DISPOSITION') => {
    if (!selected) return;
    setBusy(true);
    setActionErr(null);
    try {
      const res = await v1Api.exceptionsVerify(selected.exception_id, {
        mode,
        corrective_action: correctiveText,
        confirmed_root_cause: rootCauseText || undefined,
        disposition_reason: mode === 'AUTHORIZED_DISPOSITION' ? dispositionReason : undefined,
        period: c.period,
        country,
        currency,
      });
      if (!res.verified) {
        setActionErr(res.blocked_reason || 'Verification recalculation indicates the underlying issue is still unresolved.');
        if (res.workspace) syncAfterUpdate(res.workspace);
        return;
      }
      setDrawerMode('none');
      syncAfterUpdate(
        res.workspace,
        mode === 'VERIFY_RECALCULATE'
          ? `Resolution verified against recalculated evidence (${res.evidence_id}).`
          : `Authorized disposition recorded (${res.evidence_id}).`
      );
    } catch (e: any) {
      setActionErr(e?.message || 'Could not complete verification.');
    } finally {
      setBusy(false);
    }
  };

  const handleEscalate = async () => {
    if (!selected) return;
    setBusy(true);
    setActionErr(null);
    try {
      const nextWs = await v1Api.exceptionsEscalate(selected.exception_id, {
        responsible_team: escTeam,
        request_type: escType,
        message: escMsg,
        period: c.period,
        country,
        currency,
      });
      setDrawerMode('none');
      syncAfterUpdate(nextWs, `Moved to Awaiting Response (${escTeam}). Other non-dependent work can continue.`);
    } catch (e: any) {
      setActionErr(e?.message || 'Escalation failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleRespond = async () => {
    if (!selected) return;
    setBusy(true);
    setActionErr(null);
    try {
      const nextWs = await v1Api.exceptionsRespond(selected.exception_id, {
        action_kind: respKind,
        note: respNote,
        new_owner_team: respKind === 'REASSIGN' ? escTeam : undefined,
        period: c.period,
        country,
        currency,
      });
      setDrawerMode('none');
      syncAfterUpdate(
        nextWs,
        respKind === 'RECORD_RESPONSE'
          ? 'Response recorded. Issue moved to Pending Verification for recalculation.'
          : 'Activity logged on workflow request.'
      );
    } catch (e: any) {
      setActionErr(e?.message || 'Failed to update response log.');
    } finally {
      setBusy(false);
    }
  };

  const handleReopen = async () => {
    if (!selected) return;
    setBusy(true);
    setActionErr(null);
    try {
      const nextWs = await v1Api.exceptionsReopen(selected.exception_id, {
        reason: reopenReason,
        period: c.period,
        country,
        currency,
      });
      setDrawerMode('none');
      syncAfterUpdate(nextWs, 'Issue reopened on recurrence with full prior resolution history preserved.');
    } catch (e: any) {
      setActionErr(e?.message || 'Failed to reopen issue.');
    } finally {
      setBusy(false);
    }
  };

  const handleCreateManual = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const title = String(fd.get('title') ?? '').trim();
    const detail = String(fd.get('detail') ?? '').trim();
    const category = String(fd.get('category') ?? '').trim();
    const severity = String(fd.get('severity') ?? 'HIGH').trim();
    const owner_role = String(fd.get('owner_role') ?? 'Finance Analyst').trim();
    if (!title || !detail || !category) return;
    setBusy(true);
    setActionErr(null);
    try {
      await v1Api.createException({ period: c.period, run_id: c.runId, category, severity, title, detail, owner_role });
      setCreating(false);
      await loadWorkspace();
      setBanner('New exception logged and prioritized in Open Issues.');
    } catch (ex: any) {
      setActionErr(ex?.message || 'Failed to log exception.');
    } finally {
      setBusy(false);
    }
  };

  if (loading && !ws) {
    return (
      <div className={panel}>
        <p className="text-[14px] text-slate-600">Loading prioritized exceptions and control checks…</p>
      </div>
    );
  }

  if (!ws) {
    return (
      <div className={panel}>
        <p className="text-[14px] font-medium text-rose-900" role="alert">
          {err || 'Unable to load the Exceptions workspace.'}
        </p>
        <button type="button" className={secondary} onClick={loadWorkspace}>
          <RefreshCw className="h-4 w-4 inline mr-1" /> Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {err && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-[13px] text-rose-900" role="alert">
          {err}
        </div>
      )}
      {banner && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-[13px] text-emerald-900 flex items-center justify-between gap-2">
          <span>{banner}</span>
          <button type="button" className="text-xs font-medium underline" onClick={() => setBanner(null)}>
            Dismiss
          </button>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 1: OPEN ISSUES                                                    */}
      {/* ==================================================================== */}
      {activeTab === 0 && (
        <div className="space-y-4">
          {openIssues.length === 0 ? (
            <section className={panel}>
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div>
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
                    <CheckCircle2 className="h-3.5 w-3.5" /> Clear queue
                  </span>
                  <h2 className="mt-2 text-[26px] font-bold tracking-tight text-slate-900">You&apos;re all caught up</h2>
                  <p className="mt-1 text-[14px] text-slate-600">No open exceptions require your attention.</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className={primary}
                    onClick={() => c.navigate(readiness.next_recommended_workspace || 'reports', 0)}
                  >
                    {readiness.can_continue_reporting ? 'Continue to reporting' : readiness.next_recommended_label || 'Review reporting checklist'} →
                  </button>
                  <button type="button" className={secondary} disabled={busy} onClick={handleEvaluateTriggers}>
                    <RefreshCw className="h-4 w-4 inline mr-1" /> Scan triggers
                  </button>
                </div>
              </div>
            </section>
          ) : (
            <>
              {/* Header + Priority 1 & 2 Recommended Issue */}
              <section className={panel}>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-[20px] font-semibold text-slate-900">Open Issues</h2>
                    <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-slate-700">
                      {summary.open_count} open
                    </span>
                    {Number(summary.blocking_count) > 0 && (
                      <span className="rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-[#711c3a] border border-[#e7d6dc]">
                        {summary.blocking_count} blocking submission
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 rounded-md border border-[#e7d6dc] bg-[#faf5f7] px-3 py-1.5 text-[13px] font-medium text-[#711c3a] hover:bg-[#f3e6eb]"
                      onClick={() => setShowAiTriage((v) => !v)}
                    >
                      <Sparkles className="h-3.5 w-3.5" /> Triage rationale
                    </button>
                    <button type="button" className={secondary} disabled={busy} onClick={handleEvaluateTriggers}>
                      <RefreshCw className="h-3.5 w-3.5 inline mr-1" /> Scan controls
                    </button>
                    {canCreate && (
                      <button type="button" className={secondary} onClick={() => setCreating(true)}>
                        <Plus className="h-3.5 w-3.5 inline mr-1" /> Log issue
                      </button>
                    )}
                  </div>
                </div>

                {showAiTriage && (
                  <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-3.5 text-[13px] text-slate-700 space-y-1">
                    <p className="font-semibold text-[#711c3a]">Rule-grounded Exception Triage</p>
                    <p>{aiSummary.top_priority_reason}</p>
                    <p className="text-[12px] text-slate-600">{aiSummary.blocking_explanation}</p>
                  </div>
                )}

                {recommendedNext && (
                  <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-4 sm:p-5 flex flex-wrap items-center justify-between gap-4">
                    <div className="space-y-1.5 max-w-2xl">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusPill item={recommendedNext} />
                        <span className="text-[12px] font-medium text-slate-600">
                          Recommended next · {recommendedNext.exception_type}
                        </span>
                      </div>
                      <h3 className="text-[22px] font-bold tracking-tight text-slate-900">
                        {recommendedNext.business_title}
                      </h3>
                      <p className="text-[13px] text-slate-600">{recommendedNext.subtitle}</p>
                      <p className="text-[14px] text-slate-800">{recommendedNext.what_happened}</p>
                    </div>
                    <div className="flex flex-col items-end gap-2">
                      <div className="text-right">
                        <span className="text-[11px] uppercase tracking-wider text-slate-500 block">
                          Estimated exposure
                        </span>
                        <span className="text-[20px] font-bold tabular-nums text-slate-900">
                          {fmtAmount(recommendedNext.financial_impact, recommendedNext.impact_currency)}
                        </span>
                      </div>
                      <button type="button" className={primary} onClick={() => openDrawer(recommendedNext)}>
                        Investigate issue →
                      </button>
                    </div>
                  </div>
                )}
              </section>

              {/* Priority 3 — Other open issues */}
              {openIssues.length > 1 && (
                <section className={panel}>
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <h3 className="text-[18px] font-semibold text-slate-900">Other open issues</h3>
                      <p className="text-[12px] text-slate-500">Ordered by submission blocks, materiality, and deadline</p>
                    </div>
                    {categories.length > 1 && (
                      <select
                        aria-label="Filter open issues by category"
                        className={input + ' text-[13px]'}
                        value={categoryFilter}
                        onChange={(e) => setCategoryFilter(e.target.value)}
                      >
                        <option value="ALL">All categories ({openIssues.length - 1})</option>
                        {categories.map((cat) => (
                          <option key={cat} value={cat}>
                            {cat}
                          </option>
                        ))}
                      </select>
                    )}
                  </div>

                  <div className="divide-y divide-stone-100">
                    {otherOpen.map((item) => (
                      <div
                        key={item.exception_id}
                        className="py-3 flex flex-wrap items-center justify-between gap-3 hover:bg-stone-50/70 rounded px-2 -mx-2 transition-colors"
                      >
                        <div className="min-w-0 space-y-0.5">
                          <div className="flex flex-wrap items-center gap-2">
                            <p className="text-[14px] font-semibold text-slate-900">{item.business_title}</p>
                            <StatusPill item={item} />
                          </div>
                          <p className="text-[13px] text-slate-600">
                            {item.subtitle} · {item.exception_type}
                            {item.financial_impact != null
                              ? ` · ${fmtAmount(item.financial_impact, item.impact_currency)}`
                              : ' · Impact not yet determined'}
                          </p>
                        </div>
                        <button
                          type="button"
                          className="inline-flex items-center gap-1 text-[13px] font-semibold text-[#711c3a] hover:underline shrink-0"
                          onClick={() => openDrawer(item)}
                        >
                          Investigate <ChevronRight className="h-4 w-4" />
                        </button>
                      </div>
                    ))}
                    {otherOpen.length === 0 && (
                      <p className="py-4 text-[13px] text-slate-500">No additional issues match the selected category.</p>
                    )}
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 2: AWAITING RESPONSE                                              */}
      {/* ==================================================================== */}
      {activeTab === 1 && (
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-[20px] font-semibold text-slate-900">Awaiting Response</h2>
                <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
                  {awaitingIssues.length} waiting
                </span>
              </div>
              <p className="mt-1 text-[14px] text-slate-600">{aiSummary.can_continue_while_waiting}</p>
            </div>
            <button type="button" className={secondary} onClick={() => c.navigate('overview', 0)}>
              Continue other work →
            </button>
          </div>

          {awaitingIssues.length === 0 ? (
            <div className="rounded-lg border border-stone-200 bg-stone-50 p-5 text-[14px] text-slate-700">
              No issues are currently awaiting external or cross-team responses.
            </div>
          ) : (
            <div className="divide-y divide-stone-100 pt-2">
              {awaitingIssues.map((item) => (
                <div key={item.exception_id} className="py-3.5 flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-[15px] font-semibold text-slate-900">{item.business_title}</p>
                      <StatusPill item={item} />
                    </div>
                    <p className="text-[13px] text-slate-600">
                      {item.subtitle} · Responsible: <strong className="text-slate-800">{item.responsible_team}</strong>
                      {item.due_at ? ` · Due ${item.due_at}` : ''}
                    </p>
                  </div>
                  <button
                    type="button"
                    className={secondary + ' shrink-0'}
                    onClick={() => openDrawer(item)}
                  >
                    View request →
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* ==================================================================== */}
      {/* TAB 3: RESOLVED                                                       */}
      {/* ==================================================================== */}
      {activeTab === 2 && (
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h2 className="text-[20px] font-semibold text-slate-900">Resolved Issues</h2>
              <p className="mt-1 text-[14px] text-slate-600">
                Auditable resolution history for {c.period}. Historical exception records are immutable and cannot be deleted.
              </p>
            </div>
            <span className="rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
              {resolvedIssues.length} resolved
            </span>
          </div>

          {resolvedIssues.length === 0 ? (
            <div className="rounded-lg border border-stone-200 bg-stone-50 p-5 text-[14px] text-slate-700">
              No resolved exceptions recorded in this period and scope yet.
            </div>
          ) : (
            <div className="divide-y divide-stone-100 pt-2">
              {resolvedIssues.map((item) => (
                <div key={item.exception_id} className="py-3.5 flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-[15px] font-semibold text-slate-900">{item.business_title}</p>
                      <StatusPill item={item} />
                    </div>
                    <p className="text-[13px] text-slate-600">
                      {item.resolution_action || item.confirmed_root_cause || 'Resolution verified'} ·{' '}
                      {item.resolved_by || 'Analyst'}
                      {item.resolved_at ? ` · ${String(item.resolved_at).slice(0, 10)}` : ''}
                    </p>
                  </div>
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 text-[13px] font-semibold text-[#711c3a] hover:underline shrink-0"
                    onClick={() => openDrawer(item)}
                  >
                    View resolution evidence →
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* ==================================================================== */}
      {/* CONTEXTUAL INVESTIGATION & AUDIT DRAWER                               */}
      {/* ==================================================================== */}
      {selected && (
        <Drawer title={selected.business_title} close={() => setSelected(null)}>
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <StatusPill item={selected} />
              {selected.assigned_to_me && (
                <span className="rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                  Assigned to me
                </span>
              )}
              <span className="text-[12px] text-slate-500">
                {selected.subtitle} · Owner: {selected.responsible_team}
              </span>
            </div>

            {actionErr && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-[13px] text-rose-900" role="alert">
                {actionErr}
              </div>
            )}

            {/* What happened & Why it matters */}
            <div className="rounded-lg border border-stone-200 p-4 space-y-3 bg-stone-50/60">
              <div>
                <p className="text-[12px] font-semibold uppercase tracking-wider text-slate-500">What happened?</p>
                <p className="mt-1 text-[14px] text-slate-900">{selected.what_happened}</p>
              </div>
              <div>
                <p className="text-[12px] font-semibold uppercase tracking-wider text-slate-500">Why does it matter?</p>
                <p className="mt-1 text-[14px] text-slate-800">{selected.why_it_matters}</p>
              </div>
              <div className="pt-2 border-t border-stone-200 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <span className="text-[12px] text-slate-500 block">Financial impact</span>
                  <span className="text-[20px] font-bold tabular-nums text-slate-900">
                    {fmtAmount(selected.financial_impact, selected.impact_currency)}
                  </span>
                </div>
                {selected.due_at && (
                  <div className="text-right">
                    <span className="text-[12px] text-slate-500 block">Target resolution</span>
                    <span className="text-[14px] font-semibold text-slate-900">{selected.due_at}</span>
                  </div>
                )}
              </div>
            </div>

            {/* Resolved Before & After verification comparison */}
            {selected.tab_bucket === 'resolved' && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-4 space-y-3">
                <p className="text-[12px] font-semibold uppercase tracking-wider text-emerald-900">
                  Before &amp; After Verification
                </p>
                <div className="grid grid-cols-2 gap-4">
                  <div className="rounded bg-white border border-emerald-100 p-3">
                    <span className="text-[12px] text-slate-500 block">Before resolution</span>
                    <span className="text-[20px] font-bold tabular-nums text-slate-900">
                      {fmtAmount(selected.before_value ?? selected.financial_impact, selected.impact_currency)}
                    </span>
                  </div>
                  <div className="rounded bg-white border border-emerald-100 p-3">
                    <span className="text-[12px] text-slate-500 block">After resolution</span>
                    <span className="text-[20px] font-bold tabular-nums text-emerald-800">
                      {selected.status === 'AUTHORIZED_DISPOSITION'
                        ? 'Authorized disposition'
                        : fmtAmount(selected.after_value, selected.impact_currency)}
                    </span>
                  </div>
                </div>
                <Fields
                  values={{
                    'Confirmed root cause': selected.confirmed_root_cause || 'Verified against updated source evidence',
                    'Corrective action': selected.resolution_action || 'Recalculated and verified',
                    'Resolved by': selected.resolved_by || 'Analyst',
                    'Resolution date': selected.resolved_at ? String(selected.resolved_at).slice(0, 19).replace('T', ' ') : 'Recorded',
                    'Evidence & version': `${selected.resolution_evidence_id || 'Recorded'} · ${selected.calculation_version || 'LIVE'}`,
                  }}
                />
              </div>
            )}

            {/* Affected calculations */}
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
                Affected calculations
              </p>
              <div className="flex flex-wrap gap-2">
                {(selected.affected_calculations || []).map((calc: Row) => (
                  <button
                    key={calc.label}
                    type="button"
                    className="inline-flex items-center gap-1 rounded-md border border-stone-200 bg-white px-2.5 py-1 text-[13px] font-medium text-slate-700 hover:bg-[#faf5f7] hover:border-[#e7d6dc] hover:text-[#711c3a]"
                    onClick={() => {
                      setSelected(null);
                      c.navigate(calc.page, calc.tab ?? 0);
                    }}
                  >
                    {calc.label} <ExternalLink className="h-3 w-3" />
                  </button>
                ))}
              </div>
            </div>

            {/* Action buttons */}
            <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-200">
              {selected.tab_bucket !== 'resolved' && (
                <button
                  type="button"
                  className={primary}
                  onClick={() => {
                    setSelected(null);
                    c.navigate(selected.source_component, selected.source_tab ?? 0);
                  }}
                >
                  {selected.recommended_action_label} →
                </button>
              )}
              {selected.tab_bucket !== 'resolved' && canVerify && (
                <button
                  type="button"
                  className={secondary}
                  onClick={() => setDrawerMode((m) => (m === 'verify' ? 'none' : 'verify'))}
                >
                  Verify &amp; resolve
                </button>
              )}
              {selected.tab_bucket === 'open' && canCreate && (
                <button
                  type="button"
                  className={secondary}
                  onClick={() => setDrawerMode((m) => (m === 'escalate' ? 'none' : 'escalate'))}
                >
                  <Send className="h-3.5 w-3.5 inline mr-1" /> Request clarification / escalate
                </button>
              )}
              {selected.tab_bucket === 'awaiting' && (
                <button
                  type="button"
                  className={secondary}
                  onClick={() => setDrawerMode((m) => (m === 'respond' ? 'none' : 'respond'))}
                >
                  Log follow-up / response
                </button>
              )}
              {selected.tab_bucket !== 'resolved' && canResolve && (!selected.is_blocking || canApprove) && (
                <button
                  type="button"
                  className={secondary}
                  onClick={() => setDrawerMode((m) => (m === 'disposition' ? 'none' : 'disposition'))}
                >
                  Authorized disposition
                </button>
              )}
              {selected.tab_bucket === 'resolved' && canCreate && (
                <button
                  type="button"
                  className={secondary}
                  onClick={() => setDrawerMode((m) => (m === 'reopen' ? 'none' : 'reopen'))}
                >
                  <RotateCcw className="h-3.5 w-3.5 inline mr-1" /> Reopen on recurrence
                </button>
              )}
            </div>

            {/* Inline Drawer Workflow Panels */}
            {drawerMode === 'verify' && (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3 text-[13px]">
                <p className="font-semibold text-slate-900">Recalculate &amp; Verify Resolution</p>
                <p className="text-[12px] text-slate-600">
                  Submitting runs the deterministic financial controls to confirm the underlying gap or variance has been cleared.
                </p>
                <label className="block">
                  <span className="font-medium text-slate-700">Confirmed root cause (optional)</span>
                  <input
                    className={input + ' w-full mt-1'}
                    value={rootCauseText}
                    onChange={(e) => setRootCauseText(e.target.value)}
                    placeholder="e.g., Missing PO receipt posted; markup version MV-NL-ID-001 linked"
                  />
                </label>
                <label className="block">
                  <span className="font-medium text-slate-700">Corrective action taken *</span>
                  <textarea
                    rows={3}
                    className={input + ' w-full mt-1'}
                    value={correctiveText}
                    onChange={(e) => setCorrectiveText(e.target.value)}
                    placeholder="Describe the verified adjustment or corrected input"
                  />
                </label>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className={primary}
                    disabled={busy || !correctiveText.trim()}
                    onClick={() => handleVerifyOrDispose('VERIFY_RECALCULATE')}
                  >
                    Recalculate &amp; Verify
                  </button>
                  <button type="button" className={secondary} onClick={() => setDrawerMode('none')}>
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {drawerMode === 'escalate' && (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3 text-[13px]">
                <p className="font-semibold text-slate-900">Assign / Request Clarification from Owner Team</p>
                <p className="text-[12px] text-slate-600">
                  Creates an internal tracked request in Awaiting Response. Non-dependent normalization work can continue in parallel.
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <label className="block">
                    <span className="font-medium text-slate-700">Responsible team</span>
                    <select className={input + ' w-full mt-1'} value={escTeam} onChange={(e) => setEscTeam(e.target.value)}>
                      <option value="Transfer Pricing & Tax">Transfer Pricing &amp; Tax</option>
                      <option value="Supply Chain">Supply Chain</option>
                      <option value="IT / Data Governance">IT / Data Governance</option>
                      <option value="Plant Operations">Plant Operations</option>
                      <option value="Finance Controller">Finance Controller</option>
                    </select>
                  </label>
                  <label className="block">
                    <span className="font-medium text-slate-700">Request status</span>
                    <select className={input + ' w-full mt-1'} value={escType} onChange={(e) => setEscType(e.target.value)}>
                      <option value="AWAITING_CLARIFICATION">Awaiting clarification</option>
                      <option value="AWAITING_DATA">Awaiting data</option>
                      <option value="AWAITING_AUTHORIZATION">Awaiting authorization</option>
                    </select>
                  </label>
                </div>
                <label className="block">
                  <span className="font-medium text-slate-700">Request &amp; required evidence *</span>
                  <textarea
                    rows={3}
                    className={input + ' w-full mt-1'}
                    value={escMsg}
                    onChange={(e) => setEscMsg(e.target.value)}
                    placeholder="Specify what documentation or master-data update is needed"
                  />
                </label>
                <div className="flex gap-2">
                  <button type="button" className={primary} disabled={busy || !escMsg.trim()} onClick={handleEscalate}>
                    Move to Awaiting Response
                  </button>
                  <button type="button" className={secondary} onClick={() => setDrawerMode('none')}>
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {drawerMode === 'respond' && (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3 text-[13px]">
                <p className="font-semibold text-slate-900">Update Request / Record Received Response</p>
                <label className="block">
                  <span className="font-medium text-slate-700">Action</span>
                  <select className={input + ' w-full mt-1'} value={respKind} onChange={(e) => setRespKind(e.target.value)}>
                    <option value="FOLLOW_UP">Log follow-up note</option>
                    <option value="ADD_EVIDENCE">Add supporting evidence</option>
                    <option value="RECORD_RESPONSE">Record response received (resume verification)</option>
                    <option value="REASSIGN">Reassign responsible team</option>
                  </select>
                </label>
                {respKind === 'REASSIGN' && (
                  <label className="block">
                    <span className="font-medium text-slate-700">New owner team</span>
                    <select className={input + ' w-full mt-1'} value={escTeam} onChange={(e) => setEscTeam(e.target.value)}>
                      <option value="Transfer Pricing & Tax">Transfer Pricing &amp; Tax</option>
                      <option value="Supply Chain">Supply Chain</option>
                      <option value="IT / Data Governance">IT / Data Governance</option>
                      <option value="Finance Controller">Finance Controller</option>
                    </select>
                  </label>
                )}
                <label className="block">
                  <span className="font-medium text-slate-700">Details *</span>
                  <textarea
                    rows={3}
                    className={input + ' w-full mt-1'}
                    value={respNote}
                    onChange={(e) => setRespNote(e.target.value)}
                    placeholder="Record details from the partner team or supporting evidence reference"
                  />
                </label>
                <div className="flex gap-2">
                  <button type="button" className={primary} disabled={busy || !respNote.trim()} onClick={handleRespond}>
                    Save update
                  </button>
                  <button type="button" className={secondary} onClick={() => setDrawerMode('none')}>
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {drawerMode === 'disposition' && (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3 text-[13px]">
                <p className="font-semibold text-slate-900">Record Authorized Disposition</p>
                <p className="text-[12px] text-slate-600">
                  Dispositions remain clearly labeled as authorized exceptions rather than corrected calculations.
                </p>
                <label className="block">
                  <span className="font-medium text-slate-700">Approved disposition reason *</span>
                  <input
                    className={input + ' w-full mt-1'}
                    value={dispositionReason}
                    onChange={(e) => setDispositionReason(e.target.value)}
                    placeholder="e.g., Immaterial rounding below period policy threshold"
                  />
                </label>
                <label className="block">
                  <span className="font-medium text-slate-700">Documentation / audit note *</span>
                  <textarea
                    rows={2}
                    className={input + ' w-full mt-1'}
                    value={correctiveText}
                    onChange={(e) => setCorrectiveText(e.target.value)}
                    placeholder="Supporting rationale for audit trail"
                  />
                </label>
                <div className="flex gap-2">
                  <button
                    type="button"
                    className={primary}
                    disabled={busy || !dispositionReason.trim() || !correctiveText.trim()}
                    onClick={() => handleVerifyOrDispose('AUTHORIZED_DISPOSITION')}
                  >
                    Record Disposition
                  </button>
                  <button type="button" className={secondary} onClick={() => setDrawerMode('none')}>
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {drawerMode === 'reopen' && (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3 text-[13px]">
                <p className="font-semibold text-slate-900">Reopen Issue on Recurrence</p>
                <p className="text-[12px] text-slate-600">
                  All prior resolution evidence stays permanently preserved in the audit log.
                </p>
                <label className="block">
                  <span className="font-medium text-slate-700">Reason for reopening *</span>
                  <textarea
                    rows={2}
                    className={input + ' w-full mt-1'}
                    value={reopenReason}
                    onChange={(e) => setReopenReason(e.target.value)}
                    placeholder="Describe why the discrepancy or evidence gap recurred"
                  />
                </label>
                <div className="flex gap-2">
                  <button type="button" className={primary} disabled={busy || !reopenReason.trim()} onClick={handleReopen}>
                    Reopen Issue
                  </button>
                  <button type="button" className={secondary} onClick={() => setDrawerMode('none')}>
                    Cancel
                  </button>
                </div>
              </div>
            )}

            {/* Progressive Disclosure: Source Records & Audit History */}
            <div className="border-t border-stone-200 pt-3">
              <button
                type="button"
                className="flex w-full items-center justify-between text-[13px] font-semibold text-slate-800 py-1"
                onClick={() => setShowRecords((v) => !v)}
              >
                <span>View records, triggering rule &amp; activity history</span>
                <ChevronDown className={`h-4 w-4 transition-transform ${showRecords ? 'rotate-180' : ''}`} />
              </button>
              {showRecords && (
                <div className="mt-3 space-y-4">
                  <Fields
                    values={{
                      'Exception ID': selected.exception_id,
                      'Triggering rule': selected.trigger_rule_id || selected.category,
                      'Reporting scope': `${selected.reporting_period} · ${selected.country} · ${selected.entity_id || 'Entity scoped'}`,
                      Material: selected.material_name || selected.material_id || 'Multiple / scope-level',
                      Product: selected.product_name || selected.product_id || 'Downstream portfolio',
                      'Source records': (selected.source_record_refs || []).join(', ') || 'Period engine run',
                      'Detected at': selected.detected_at ? String(selected.detected_at).slice(0, 19).replace('T', ' ') : 'Current period',
                      'Calculation version': selected.calculation_version || 'LIVE-STATE2',
                      'Suspected cause': selected.suspected_root_cause || 'Under investigation',
                    }}
                  />
                  <div>
                    <p className="text-[12px] font-semibold uppercase tracking-wider text-slate-500 mb-2">
                      Workflow &amp; Response History
                    </p>
                    {(selected.activity_history || []).length === 0 ? (
                      <p className="text-[12px] text-slate-500">No follow-up events recorded yet.</p>
                    ) : (
                      <div className="space-y-2">
                        {(selected.activity_history || []).map((ev: Row) => (
                          <div key={ev.activity_id} className="rounded border border-stone-200 bg-white p-2.5 text-[12px]">
                            <div className="flex justify-between gap-2 font-semibold text-slate-800">
                              <span>
                                {ev.action} · {ev.actor_role}
                              </span>
                              <span className="text-slate-500 font-normal">
                                {String(ev.created_at || '').slice(0, 16).replace('T', ' ')}
                              </span>
                            </div>
                            <p className="mt-1 text-slate-600">{ev.note}</p>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        </Drawer>
      )}

      {/* ==================================================================== */}
      {/* CREATE EXCEPTION DRAWER                                               */}
      {/* ==================================================================== */}
      {creating && (
        <Drawer title="Log new exception" close={() => setCreating(false)}>
          <form onSubmit={handleCreateManual} className="grid gap-4 text-[13px]">
            <p className="text-slate-600">
              Logging exception for {c.period}
              {country !== 'ALL' ? ` · ${country}` : ''}
              {c.runId ? ` · Run ${c.runId}` : ''}.
            </p>
            <label className="block">
              <span className="font-medium text-slate-700">Category</span>
              <select name="category" className={input + ' w-full mt-1'} defaultValue={c.draft?.category ?? ''} required>
                <option value="">Choose category</option>
                <option value="TP_POLICY">Transfer pricing policy</option>
                <option value="MANUFACTURING_VARIANCE">Manufacturing variance</option>
                <option value="COGS">Standard COGS</option>
                <option value="INVENTORY">Inventory &amp; GIT</option>
                <option value="COUNTRY_BRIDGE">Country profitability</option>
                <option value="GL_RECONCILIATION">Financial reconciliation</option>
                <option value="OTHER">Other / Product lineage</option>
              </select>
            </label>
            <label className="block">
              <span className="font-medium text-slate-700">Severity</span>
              <select name="severity" className={input + ' w-full mt-1'} defaultValue="HIGH" required>
                <option value="CRITICAL">CRITICAL (Blocks submission)</option>
                <option value="HIGH">HIGH</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="LOW">LOW</option>
              </select>
            </label>
            <label className="block">
              <span className="font-medium text-slate-700">Business title</span>
              <input className={input + ' w-full mt-1'} required name="title" defaultValue={c.draft?.title} />
            </label>
            <label className="block">
              <span className="font-medium text-slate-700">What happened &amp; supporting references</span>
              <textarea
                className={input + ' w-full mt-1'}
                rows={4}
                name="detail"
                defaultValue={c.draft?.detail}
                required
              />
            </label>
            <label className="block">
              <span className="font-medium text-slate-700">Responsible team / owner</span>
              <input className={input + ' w-full mt-1'} required name="owner_role" defaultValue="Finance Analyst" />
            </label>
            <div className="flex gap-2">
              <button type="submit" className={primary} disabled={busy}>
                {busy ? 'Creating…' : 'Create open issue'}
              </button>
              <button type="button" className={secondary} onClick={() => setCreating(false)}>
                Cancel
              </button>
            </div>
          </form>
        </Drawer>
      )}
    </div>
  );
}
