import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronRight,
  Clock,
  Download,
  FileSpreadsheet,
  FileText,
  Lock,
  Send,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Expand, Fields, input, panel, primary, secondary, type Context, type Row } from '../shared';

function fmtMetricVal(val: unknown, currency?: string | null): string {
  if (val == null || val === '') return '—';
  if (!currency) return String(val);
  const num = Number(val);
  if (!Number.isFinite(num)) return String(val);
  try {
    return new Intl.NumberFormat('en-US', {
      style: 'currency',
      currency,
      maximumFractionDigits: 2,
      minimumFractionDigits: 2,
    }).format(num);
  } catch {
    return `${currency} ${num.toFixed(2)}`;
  }
}

function ReportBadge({ status }: { status: string }) {
  const s = (status || 'Draft').toUpperCase();
  if (s === 'APPROVED' || s === 'VALIDATED') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
        <CheckCircle2 className="h-3 w-3" /> {status}
      </span>
    );
  }
  if (s === 'UPDATED') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700 border border-stone-200">
        Updated
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
      <Clock className="h-3 w-3" /> Draft
    </span>
  );
}

function SubmissionStageBar({ status }: { status: string }) {
  const st = (status || 'DRAFT').toUpperCase();
  const stages = [
    { key: 'PREPARED', label: 'Prepared', done: true },
    { key: 'SUBMITTED', label: 'Submitted', done: ['SUBMITTED', 'UNDER_REVIEW', 'RESUBMITTED', 'CHANGES_REQUESTED', 'APPROVED'].includes(st) },
    { key: 'UNDER_REVIEW', label: 'Under review', done: ['UNDER_REVIEW', 'CHANGES_REQUESTED', 'APPROVED'].includes(st) },
    { key: 'APPROVED', label: 'Approved', done: st === 'APPROVED' },
  ];
  return (
    <div className="grid grid-cols-4 gap-2 pt-2">
      {stages.map((s) => (
        <div key={s.key} className="space-y-1">
          <div className={`h-1.5 rounded-full ${s.done ? 'bg-[#711c3a]' : 'bg-stone-200'}`} />
          <span className={`block text-[11px] font-medium ${s.done ? 'text-[#711c3a]' : 'text-slate-500'}`}>
            {s.label}
          </span>
        </div>
      ))}
    </div>
  );
}

export function ReportsSubmissionsWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent >= 0 && c.intent <= 2 ? c.intent : 0; // 0: Checklist, 1: Reports, 2: Review & Submissions
  const country = c.country || 'ALL';
  const currency = c.currency || 'USD';

  const canSubmit = c.actor.permissions.includes('financial.normalization.submit') || c.actor.permissions.includes('financial.normalization.calculate');
  const canApprove = c.actor.permissions.includes('financial.normalization.approve');
  const canExport = c.actor.permissions.includes('financial.adjustment.export') || c.actor.permissions.includes('audit.report.export');

  const [ws, setWs] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Selected drawers / previews
  const [previewReport, setPreviewReport] = useState<Row | null>(null);
  const [previewPackage, setPreviewPackage] = useState(false);
  const [snapshotDetail, setSnapshotDetail] = useState<Row | null>(null);
  const [showAiNote, setShowAiNote] = useState(false);

  // Submission / Review forms
  const [subNote, setSubNote] = useState('');
  const [reviewFeedback, setReviewFeedback] = useState('');
  const [compDecisions, setCompDecisions] = useState<Record<string, string>>({});

  const loadWorkspace = async (subId?: string) => {
    setLoading(true);
    setErr(null);
    try {
      const data = await v1Api.reportsWorkspaceOverview({ period: c.period, country, currency, submission_id: subId });
      setWs(data);
    } catch (e: any) {
      setErr(e?.message || 'Failed to load Reports & Submissions workspace.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadWorkspace();
  }, [c.period, country, currency]);

  const handleDownload = async (fmt: 'pdf' | 'xlsx_suite' | 'csv', subId?: string) => {
    setBusy(true);
    setErr(null);
    try {
      await v1Api.reportsWorkspaceDownload({ period: c.period, country, currency, fmt, submission_id: subId });
      setBanner(`Exported ${fmt === 'xlsx_suite' ? '7-sheet Excel workbook' : fmt.toUpperCase()} for ${c.period} (${country}).`);
    } catch (e: any) {
      setErr(e?.message || 'Export failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitPackage = async () => {
    setBusy(true);
    setErr(null);
    setBanner(null);
    try {
      const next = await v1Api.reportsWorkspaceSubmit({
        period: c.period,
        country,
        currency,
        submission_note: subNote,
        parent_submission_id: activeSub?.status === 'CHANGES_REQUESTED' ? activeSub.submission_id : undefined,
      });
      setWs(next);
      setSubNote('');
      setBanner('Reporting package submitted to Finance Controller. Snapshot locked for review.');
    } catch (e: any) {
      setErr(e?.message || 'Submission blocked.');
    } finally {
      setBusy(false);
    }
  };

  const handleControllerDecision = async (decision: 'START_REVIEW' | 'REQUEST_CHANGES' | 'APPROVE') => {
    if (!activeSub) return;
    setBusy(true);
    setErr(null);
    setBanner(null);
    try {
      const compPayload = (activeSub.components || []).map((comp: Row) => ({
        component_key: comp.component_key,
        status: compDecisions[comp.component_key] || 'ACCEPTED',
        comment_text: '',
      }));
      const next = await v1Api.reportsWorkspaceReview(activeSub.submission_id, {
        decision,
        feedback: reviewFeedback,
        component_decisions: decision === 'REQUEST_CHANGES' ? compPayload : undefined,
      });
      setWs(next);
      setReviewFeedback('');
      setBanner(
        decision === 'APPROVE'
          ? `Version ${activeSub.submission_version} approved and permanently locked.`
          : decision === 'REQUEST_CHANGES'
          ? `Correction request sent to Finance Analyst for Version ${activeSub.submission_version}.`
          : 'Submission marked Under review.'
      );
    } catch (e: any) {
      setErr(e?.message || 'Review decision failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleOpenSnapshot = async (submissionId: string) => {
    setBusy(true);
    setErr(null);
    try {
      const detail = await v1Api.reportsSubmissionDetail(submissionId);
      setSnapshotDetail(detail);
    } catch (e: any) {
      setErr(e?.message || 'Could not load snapshot details.');
    } finally {
      setBusy(false);
    }
  };

  if (loading && !ws) {
    return (
      <div className={panel}>
        <p className="text-[14px] text-slate-600">Checking reporting readiness and assembling 7-report suite…</p>
      </div>
    );
  }

  if (!ws) {
    return (
      <div className={panel}>
        <p className="text-[14px] font-medium text-rose-900" role="alert">
          {err || 'Unable to load Reports & Submissions workspace.'}
        </p>
        <button type="button" className={secondary} onClick={() => loadWorkspace()}>
          Retry
        </button>
      </div>
    );
  }

  const checklist: Row = ws.checklist || {};
  const checkItems: Row[] = checklist.items || [];
  const recNext: Row | null = checklist.recommended_next || null;
  const reports: Row[] = ws.reports || [];
  const meta: Row = ws.metadata || {};
  const reviewer: Row = ws.assigned_reviewer || {};
  const activeSub: Row | null = ws.active_submission || null;
  const submissions: Row[] = ws.submissions || [];
  const aiSummary: Row = ws.ai_summary || {};
  const isSelfSubmitter = Boolean(activeSub && activeSub.submitted_by === c.actor.user_id);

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
      {/* TAB 1: MY REPORTING CHECKLIST                                         */}
      {/* ==================================================================== */}
      {activeTab === 0 && (
        <div className="space-y-4">
          <section className={panel}>
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="space-y-1.5 max-w-2xl">
                <div className="flex items-center gap-2">
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold border ${
                      checklist.ready_for_submission
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                        : 'bg-amber-50 text-amber-800 border-amber-200'
                    }`}
                  >
                    {checklist.ready_for_submission ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" /> Ready for review
                      </>
                    ) : (
                      <>
                        <Clock className="h-3 w-3" /> In progress
                      </>
                    )}
                  </span>
                  <span className="text-[12px] text-slate-500">
                    {country === 'ALL' ? 'All authorized entities' : country} · {c.period} · {currency}
                  </span>
                </div>
                <h2 className="text-[26px] font-bold tracking-tight text-slate-900">
                  {checklist.ready_for_submission
                    ? 'Your work is ready for review'
                    : `Complete ${recNext?.label || 'remaining validation'}`}
                </h2>
                <p className="text-[14px] text-slate-600">
                  {checklist.ready_for_submission
                    ? 'All applicable reporting prerequisites have been satisfied.'
                    : `${checklist.total_count - checklist.completed_count} remaining financial ${(checklist.total_count - checklist.completed_count) === 1 ? 'activity requires' : 'activities require'} validation before formal package submission.`}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  className="inline-flex items-center gap-1 rounded-md border border-[#e7d6dc] bg-[#faf5f7] px-3 py-1.5 text-[13px] font-medium text-[#711c3a] hover:bg-[#f3e6eb]"
                  onClick={() => setShowAiNote((v) => !v)}
                >
                  <Sparkles className="h-3.5 w-3.5" /> Readiness brief
                </button>
                {checklist.ready_for_submission ? (
                  <button type="button" className={primary} onClick={() => c.navigate('reports', 2)}>
                    Prepare reporting package →
                  </button>
                ) : (
                  recNext && (
                    <button
                      type="button"
                      className={primary}
                      onClick={() => c.navigate(recNext.target_page, recNext.target_tab ?? 0)}
                    >
                      Continue validation →
                    </button>
                  )
                )}
              </div>
            </div>

            {showAiNote && (
              <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-3.5 text-[13px] text-slate-700 space-y-1">
                <p className="font-semibold text-[#711c3a]">Grounded Reporting Readiness Summary</p>
                <p>{aiSummary.readiness_summary}</p>
                <p className="text-[12px] text-slate-500">
                  Analyst reporting readiness validates assigned normalization work and is separate from global close lock.
                </p>
              </div>
            )}
          </section>

          <section className={panel}>
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[18px] font-semibold text-slate-900">Reporting progress</h3>
              <span className="text-[14px] font-semibold text-[#711c3a]">
                {checklist.completed_count} of {checklist.total_count} completed
              </span>
            </div>

            <div className="divide-y divide-stone-100">
              {checkItems.map((it) => (
                <button
                  key={it.key}
                  type="button"
                  onClick={() => c.navigate(it.target_page, it.target_tab ?? 0)}
                  className="w-full py-3 flex flex-wrap items-center justify-between gap-3 text-left hover:bg-stone-50/70 rounded px-2 -mx-2 transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    {it.completed ? (
                      <CheckCircle2 className="h-5 w-5 text-emerald-700 shrink-0" />
                    ) : (
                      <AlertTriangle className="h-5 w-5 text-amber-600 shrink-0" />
                    )}
                    <div className="min-w-0">
                      <p className="text-[15px] font-semibold text-slate-900">{it.label}</p>
                      <p className="text-[12px] text-slate-500">{it.evidence_detail}</p>
                    </div>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <span
                      className={`text-[13px] font-medium ${
                        it.completed ? 'text-emerald-800' : 'text-amber-800'
                      }`}
                    >
                      {it.status_text}
                    </span>
                    <ChevronRight className="h-4 w-4 text-slate-400" />
                  </div>
                </button>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 2: REPORTS (7-REPORT SUITE + NARRATIVE PREVIEWS + EXPORTS)        */}
      {/* ==================================================================== */}
      {activeTab === 1 && (
        <div className="space-y-4">
          <section className={panel}>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                    {c.period} · {country === 'ALL' ? 'All authorized entities' : country} · {currency}
                  </span>
                  <ReportBadge status={activeSub?.status === 'APPROVED' ? 'Approved' : checklist.ready_for_submission ? 'Validated' : 'Draft'} />
                </div>
                <h2 className="text-[24px] font-bold tracking-tight text-slate-900">Monthly TP reporting package</h2>
                <p className="text-[14px] text-slate-600">
                  All required SME financial reports and supporting evidence consolidated in one scoped package.
                </p>
              </div>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={primary} onClick={() => setPreviewPackage(true)}>
                  Preview package →
                </button>
                {canExport && (
                  <>
                    <button
                      type="button"
                      className={secondary}
                      disabled={busy}
                      onClick={() => handleDownload('pdf', activeSub?.status === 'APPROVED' ? activeSub.submission_id : undefined)}
                    >
                      <FileText className="h-4 w-4 inline mr-1" /> PDF
                    </button>
                    <button
                      type="button"
                      className={secondary}
                      disabled={busy}
                      onClick={() => handleDownload('xlsx_suite', activeSub?.status === 'APPROVED' ? activeSub.submission_id : undefined)}
                    >
                      <FileSpreadsheet className="h-4 w-4 inline mr-1" /> Excel
                    </button>
                  </>
                )}
              </div>
            </div>
          </section>

          <section className={panel}>
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[18px] font-semibold text-slate-900">Individual reports (7-report suite)</h3>
              <span className="text-[12px] text-slate-500">
                Watermark: {meta.watermark || 'DRAFT'}
              </span>
            </div>

            <div className="divide-y divide-stone-100">
              {reports.map((rep) => (
                <div
                  key={rep.report_key}
                  className="py-3.5 flex flex-wrap items-center justify-between gap-3"
                >
                  <div className="min-w-0 space-y-0.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <p className="text-[15px] font-semibold text-slate-900">{rep.title}</p>
                      <ReportBadge status={rep.status} />
                    </div>
                    <p className="text-[12px] text-slate-500">
                      {rep.official_title} · {rep.headline_label}: <strong className="text-slate-700">{fmtMetricVal(rep.headline_value, rep.currency)}</strong>
                    </p>
                  </div>
                  <button
                    type="button"
                    className="inline-flex items-center gap-1 text-[13px] font-semibold text-[#711c3a] hover:underline shrink-0"
                    onClick={() => setPreviewReport(rep)}
                  >
                    Preview report →
                  </button>
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* ==================================================================== */}
      {/* TAB 3: REVIEW & SUBMISSIONS                                           */}
      {/* ==================================================================== */}
      {activeTab === 2 && (
        <div className="space-y-4">
          {/* Active or Ready-to-Submit Submission Card */}
          {!activeSub || activeSub.status === 'DRAFT' ? (
            <section className={panel}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold border ${
                      checklist.ready_for_submission
                        ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                        : 'bg-amber-50 text-amber-800 border-amber-200'
                    }`}
                  >
                    {checklist.ready_for_submission ? 'Ready to submit' : 'Prerequisites pending'}
                  </span>
                  <h2 className="mt-2 text-[24px] font-bold tracking-tight text-slate-900">
                    {c.period} reporting package
                  </h2>
                  <p className="mt-1 text-[14px] text-slate-600">
                    {country === 'ALL' ? 'All authorized entities' : country} · Transfer pricing normalization · {currency}
                  </p>
                </div>
                <div className="text-right">
                  <span className="text-[12px] text-slate-500 block">Assigned reviewer</span>
                  <span className="text-[15px] font-semibold text-slate-900">{reviewer.reviewer_name}</span>
                  <span className="text-[12px] text-slate-500 block mt-1">
                    Submission version: <strong>Version {submissions.length + 1}</strong>
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-2">
                {checkItems.map((it) => (
                  <div key={it.key} className="flex items-center gap-2 text-[13px] text-slate-700">
                    {it.completed ? (
                      <CheckCircle2 className="h-4 w-4 text-emerald-700 shrink-0" />
                    ) : (
                      <AlertTriangle className="h-4 w-4 text-amber-600 shrink-0" />
                    )}
                    <span>{it.label}: {it.status_text}</span>
                  </div>
                ))}
              </div>

              <div className="pt-2 space-y-3 border-t border-stone-100">
                <label className="block text-[13px]">
                  <span className="font-medium text-slate-700">Submission note for Finance Controller (optional)</span>
                  <textarea
                    rows={2}
                    className={input + ' w-full mt-1'}
                    value={subNote}
                    onChange={(e) => setSubNote(e.target.value)}
                    placeholder="Summarize key adjustments or methodology confirmations for review"
                  />
                </label>
                <div className="flex flex-wrap items-center gap-2">
                  {canSubmit && (
                    <button
                      type="button"
                      className={primary}
                      disabled={busy || !checklist.ready_for_submission}
                      onClick={handleSubmitPackage}
                    >
                      <Send className="h-4 w-4 inline mr-1" /> Submit for review
                    </button>
                  )}
                  <button type="button" className={secondary} onClick={() => setPreviewPackage(true)}>
                    Preview package
                  </button>
                  {!checklist.ready_for_submission && (
                    <button
                      type="button"
                      className="text-[13px] font-semibold text-[#711c3a] hover:underline ml-auto"
                      onClick={() => c.navigate('reports', 0)}
                    >
                      Complete {checklist.total_count - checklist.completed_count} pending item(s) in checklist →
                    </button>
                  )}
                </div>
              </div>
            </section>
          ) : (
            <section className={panel}>
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div className="space-y-1">
                  <div className="flex items-center gap-2">
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold border ${
                        activeSub.status === 'APPROVED'
                          ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                          : activeSub.status === 'CHANGES_REQUESTED'
                          ? 'bg-rose-50 text-[#711c3a] border-[#e7d6dc]'
                          : 'bg-amber-50 text-amber-800 border-amber-200'
                      }`}
                    >
                      {activeSub.status === 'APPROVED' ? (
                        <>
                          <Lock className="h-3 w-3" /> Approved and locked
                        </>
                      ) : activeSub.status === 'CHANGES_REQUESTED' ? (
                        'Changes requested'
                      ) : activeSub.status === 'UNDER_REVIEW' ? (
                        'Under review'
                      ) : (
                        'Submitted'
                      )}
                    </span>
                    <span className="text-[12px] text-slate-500">
                      Version {activeSub.submission_version} · {activeSub.country} · {activeSub.currency}
                    </span>
                  </div>
                  <h2 className="text-[24px] font-bold tracking-tight text-slate-900">
                    {activeSub.status === 'APPROVED'
                      ? 'Reporting package approved'
                      : `${c.period} Submission · Version ${activeSub.submission_version}`}
                  </h2>
                  <p className="text-[14px] text-slate-600">
                    Reviewer: <strong className="text-slate-900">{activeSub.reviewer_name || reviewer.reviewer_name}</strong> · Submitted by {activeSub.submitted_by_name || activeSub.submitted_by}
                  </p>
                </div>

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className={secondary}
                    onClick={() => handleOpenSnapshot(activeSub.submission_id)}
                  >
                    View submitted package →
                  </button>
                  {activeSub.status === 'APPROVED' && canExport && (
                    <>
                      <button
                        type="button"
                        className={primary}
                        disabled={busy}
                        onClick={() => handleDownload('pdf', activeSub.submission_id)}
                      >
                        <Download className="h-4 w-4 inline mr-1" /> Download approved reports
                      </button>
                      <button
                        type="button"
                        className={secondary}
                        disabled={busy}
                        onClick={() => handleDownload('xlsx_suite', activeSub.submission_id)}
                      >
                        Excel
                      </button>
                    </>
                  )}
                </div>
              </div>

              <SubmissionStageBar status={activeSub.status} />

              {activeSub.is_stale && (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-[13px] text-amber-950">
                  Source data changed since this snapshot was generated. The submitted package remains locked at its original snapshot numbers.
                </div>
              )}

              {/* Changes Requested Banner & Feedback Breakdown */}
              {activeSub.status === 'CHANGES_REQUESTED' && (
                <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-4 space-y-3">
                  <div>
                    <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                      Finance Controller feedback
                    </p>
                    <p className="mt-1 text-[14px] text-slate-900">{activeSub.review_feedback}</p>
                  </div>
                  <div className="divide-y divide-stone-200/70">
                    {(activeSub.components || []).map((comp: Row) => (
                      <div key={comp.review_item_id} className="py-2 flex items-center justify-between gap-2 text-[13px]">
                        <span className="font-medium text-slate-900">{comp.component_label}</span>
                        <div className="flex items-center gap-2">
                          <span
                            className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                              comp.status === 'CORRECTION_REQUESTED'
                                ? 'bg-rose-100 text-[#711c3a]'
                                : 'bg-emerald-50 text-emerald-800'
                            }`}
                          >
                            {comp.status === 'CORRECTION_REQUESTED' ? 'Correction requested' : 'Accepted'}
                          </span>
                          {comp.status === 'CORRECTION_REQUESTED' && (
                            <button
                              type="button"
                              className="text-[12px] font-semibold text-[#711c3a] hover:underline"
                              onClick={() => c.navigate(comp.target_page, comp.target_tab ?? 0)}
                            >
                              Address feedback →
                            </button>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                  {canSubmit && (
                    <div className="pt-2 border-t border-stone-200 space-y-2">
                      <input
                        type="text"
                        className={input + ' w-full text-[13px]'}
                        value={subNote}
                        onChange={(e) => setSubNote(e.target.value)}
                        placeholder="Describe corrections made before resubmitting"
                      />
                      <button
                        type="button"
                        className={primary}
                        disabled={busy || !checklist.ready_for_submission}
                        onClick={handleSubmitPackage}
                      >
                        Resubmit updated Version {activeSub.submission_version + 1}
                      </button>
                      {!checklist.ready_for_submission && (
                        <p className="text-[12px] text-[#711c3a]">
                          Revalidate all pending checklist items before resubmitting.
                        </p>
                      )}
                    </div>
                  )}
                </div>
              )}

              {/* Approved Governance Note */}
              {activeSub.status === 'APPROVED' && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-3.5 text-[13px] text-emerald-950">
                  <strong>Package approved and locked.</strong> Approved TP reports are ready for authorized distribution. Statutory SAP posting and legal period close remain separate governed workflows.
                </div>
              )}

              {/* Controller Review Action Panel (enforces Segregation of Duties: hidden if self-submitter) */}
              {canApprove && !isSelfSubmitter && ['SUBMITTED', 'UNDER_REVIEW', 'RESUBMITTED'].includes(activeSub.status) && (
                <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3 text-[13px]">
                  <p className="font-semibold text-slate-900">Finance Controller Review Controls</p>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                    {(activeSub.components || []).map((comp: Row) => (
                      <div key={comp.review_item_id} className="flex items-center justify-between gap-2 rounded bg-white border border-stone-200 px-2.5 py-1.5">
                        <span className="font-medium text-slate-800">{comp.component_label}</span>
                        <select
                          className="text-[12px] rounded border border-stone-300 px-1.5 py-0.5"
                          value={compDecisions[comp.component_key] || 'ACCEPTED'}
                          onChange={(e) => setCompDecisions({ ...compDecisions, [comp.component_key]: e.target.value })}
                        >
                          <option value="ACCEPTED">Accepted</option>
                          <option value="CORRECTION_REQUESTED">Request correction</option>
                        </select>
                      </div>
                    ))}
                  </div>
                  <textarea
                    rows={2}
                    className={input + ' w-full'}
                    value={reviewFeedback}
                    onChange={(e) => setReviewFeedback(e.target.value)}
                    placeholder="Controller review comments or required corrections"
                  />
                  <div className="flex flex-wrap gap-2">
                    {activeSub.status !== 'UNDER_REVIEW' && (
                      <button type="button" className={secondary} disabled={busy} onClick={() => handleControllerDecision('START_REVIEW')}>
                        Mark Under Review
                      </button>
                    )}
                    <button
                      type="button"
                      className={secondary}
                      disabled={busy || !reviewFeedback.trim()}
                      onClick={() => handleControllerDecision('REQUEST_CHANGES')}
                    >
                      Request changes
                    </button>
                    <button type="button" className={primary} disabled={busy} onClick={() => handleControllerDecision('APPROVE')}>
                      <ShieldCheck className="h-4 w-4 inline mr-1" /> Approve &amp; lock package
                    </button>
                  </div>
                </div>
              )}
            </section>
          )}

          {/* Version History & Retrieval */}
          {submissions.length > 0 && (
            <section className={panel}>
              <h3 className="text-[18px] font-semibold text-slate-900">Submission versions &amp; approval history</h3>
              <div className="divide-y divide-stone-100">
                {submissions.map((sub) => (
                  <div key={sub.submission_id} className="py-3 flex flex-wrap items-center justify-between gap-3 text-[13px]">
                    <div>
                      <p className="font-semibold text-slate-900">
                        Version {sub.submission_version} · {sub.status} {sub.is_immutable ? '(Immutable snapshot)' : ''}
                      </p>
                      <p className="text-[12px] text-slate-500">
                        Submitted by {sub.submitted_by_name || sub.submitted_by} · {String(sub.submitted_at || sub.created_at).slice(0, 16).replace('T', ' ')}
                        {sub.review_feedback ? ` · Feedback: ${sub.review_feedback}` : ''}
                      </p>
                    </div>
                    <button
                      type="button"
                      className="text-[13px] font-semibold text-[#711c3a] hover:underline"
                      onClick={() => handleOpenSnapshot(sub.submission_id)}
                    >
                      Inspect snapshot →
                    </button>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}

      {/* ==================================================================== */}
      {/* INDIVIDUAL REPORT NARRATIVE PREVIEW DRAWER                            */}
      {/* ==================================================================== */}
      {previewReport && (
        <Drawer title={previewReport.title} close={() => setPreviewReport(null)}>
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <ReportBadge status={previewReport.status} />
              <span className="text-[12px] text-slate-500">
                {country === 'ALL' ? 'All entities' : country} · {c.period} · {currency}
              </span>
            </div>

            <div className="rounded-lg border border-stone-200 bg-stone-50/70 p-4 space-y-2">
              <span className="text-[12px] text-slate-500 block">{previewReport.headline_label}</span>
              <span className="text-[28px] font-bold tabular-nums text-slate-900 block">
                {fmtMetricVal(previewReport.headline_value, previewReport.currency)}
              </span>
              <p className="text-[14px] text-slate-700">{previewReport.narrative}</p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              {(previewReport.metrics || []).map((m: Row) => (
                <div key={m.label} className="rounded-lg border border-stone-200 p-3">
                  <span className="text-[12px] text-slate-500 block">{m.label}</span>
                  <span className="text-[18px] font-bold tabular-nums text-slate-900">
                    {fmtMetricVal(m.value, previewReport.currency)}
                  </span>
                </div>
              ))}
            </div>

            <Expand title={`Supporting details & metadata (${previewReport.row_count} records)`}>
              <Fields
                values={{
                  'Report definition': previewReport.official_title,
                  'Calculation version': meta.run_id || 'LIVE-PRELIM',
                  'Methodology': meta.methodology_version,
                  'Source snapshot': meta.source_snapshot_id || 'CANONICAL-V2',
                  Watermark: meta.watermark,
                }}
              />
              {(previewReport.rows || []).slice(0, 8).map((r: Row, idx: number) => {
                const flatRow = Object.fromEntries(
                  Object.entries(r).map(([k, v]) => [k, Array.isArray(v) ? v.join(', ') : v])
                );
                return (
                  <div key={idx} className="rounded border border-stone-200 p-2.5 text-[12px]">
                    <Fields values={flatRow} />
                  </div>
                );
              })}
            </Expand>

            <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-200">
              {canExport && (
                <>
                  <button
                    type="button"
                    className={primary}
                    disabled={busy}
                    onClick={() => handleDownload('pdf', activeSub?.status === 'APPROVED' ? activeSub.submission_id : undefined)}
                  >
                    <FileText className="h-4 w-4 inline mr-1" /> PDF
                  </button>
                  <button
                    type="button"
                    className={secondary}
                    disabled={busy}
                    onClick={() => handleDownload('xlsx_suite', activeSub?.status === 'APPROVED' ? activeSub.submission_id : undefined)}
                  >
                    <FileSpreadsheet className="h-4 w-4 inline mr-1" /> Excel
                  </button>
                </>
              )}
              <button
                type="button"
                className={secondary}
                onClick={() => {
                  const target = previewReport.target_page;
                  setPreviewReport(null);
                  c.navigate(target, 0);
                }}
              >
                Open {previewReport.title} workspace <ArrowRight className="h-3.5 w-3.5 inline ml-1" />
              </button>
            </div>
          </div>
        </Drawer>
      )}

      {/* ==================================================================== */}
      {/* CONSOLIDATED PACKAGE PREVIEW DRAWER                                   */}
      {/* ==================================================================== */}
      {previewPackage && (
        <Drawer title={`Monthly TP Reporting Package · ${c.period}`} close={() => setPreviewPackage(false)}>
          <div className="space-y-4">
            <Fields
              values={{
                'Reporting period': c.period,
                'Authorized scope': (meta.scoped_entities || []).join(', ') || country,
                Currency: `${meta.currency || currency} (FX ${meta.fx_rate_applied || '1.000000'})`,
                'Run status': meta.run_status,
                Watermark: meta.watermark,
                Methodology: meta.methodology_version,
                Limitations: checklist.blocking_exceptions_count
                  ? `${checklist.blocking_exceptions_count} blocking exception(s) open`
                  : 'None blocking in current scope',
              }}
            />
            <div className="divide-y divide-stone-200 border-y border-stone-200">
              {reports.map((r) => (
                <div key={r.report_key} className="py-2.5 flex items-center justify-between gap-2 text-[13px]">
                  <span className="font-medium text-slate-900">{r.official_title}</span>
                  <span className="tabular-nums font-semibold text-slate-800">
                    {fmtMetricVal(r.headline_value, r.currency)}
                  </span>
                </div>
              ))}
            </div>
            {canExport && (
              <div className="flex flex-wrap gap-2">
                <button type="button" className={primary} disabled={busy} onClick={() => handleDownload('pdf')}>
                  Download consolidated PDF
                </button>
                <button type="button" className={secondary} disabled={busy} onClick={() => handleDownload('xlsx_suite')}>
                  Download 7-Sheet Excel
                </button>
                <button type="button" className={secondary} disabled={busy} onClick={() => handleDownload('csv')}>
                  CSV Summary
                </button>
              </div>
            )}
          </div>
        </Drawer>
      )}

      {/* ==================================================================== */}
      {/* IMMUTABLE SUBMISSION SNAPSHOT & VERSION COMPARISON DRAWER             */}
      {/* ==================================================================== */}
      {snapshotDetail && (
        <Drawer
          title={`Submission Version ${snapshotDetail.submission.submission_version} · ${snapshotDetail.submission.status}`}
          close={() => setSnapshotDetail(null)}
        >
          <div className="space-y-4">
            <Fields
              values={{
                'Submission ID': snapshotDetail.submission.submission_id,
                'Calculation snapshot': snapshotDetail.submission.calculation_snapshot_id,
                Status: snapshotDetail.submission.status,
                Reviewer: snapshotDetail.submission.reviewer_name,
                'Submission note': snapshotDetail.submission.submission_note || 'None',
                'Controller feedback': snapshotDetail.submission.review_feedback || 'None recorded',
                Watermark: snapshotDetail.metadata?.watermark,
              }}
            />

            {snapshotDetail.parent_comparison && (
              <div className="rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-2 text-[13px]">
                <p className="font-semibold text-slate-900">
                  Comparison vs Version {snapshotDetail.parent_comparison.parent_version}
                </p>
                <Fields
                  values={{
                    'Manufacturing variance': `${snapshotDetail.parent_comparison.variance_before} → ${snapshotDetail.parent_comparison.variance_after}`,
                    'Selected COGS adjustment': `${snapshotDetail.parent_comparison.cogs_before} → ${snapshotDetail.parent_comparison.cogs_after}`,
                    'Normalized profit': `${snapshotDetail.parent_comparison.normalized_profit_before} → ${snapshotDetail.parent_comparison.normalized_profit_after}`,
                  }}
                />
              </div>
            )}

            {canExport && (
              <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-200">
                <button
                  type="button"
                  className={primary}
                  disabled={busy}
                  onClick={() => handleDownload('pdf', snapshotDetail.submission.submission_id)}
                >
                  Download snapshot PDF
                </button>
                <button
                  type="button"
                  className={secondary}
                  disabled={busy}
                  onClick={() => handleDownload('xlsx_suite', snapshotDetail.submission.submission_id)}
                >
                  Download snapshot Excel
                </button>
              </div>
            )}
          </div>
        </Drawer>
      )}
    </div>
  );
}
