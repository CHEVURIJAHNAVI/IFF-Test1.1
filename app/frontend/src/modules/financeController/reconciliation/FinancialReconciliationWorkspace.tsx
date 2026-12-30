import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  FileSpreadsheet,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Upload,
} from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Fields, money, panel, primary, secondary, Status, type Context, type Row } from '../shared';

function StatusBadge({ status }: { status: string }) {
  const s = (status || 'RECONCILED').toUpperCase();
  if (s === 'RECONCILED' || s === 'WITHIN_TOLERANCE' || s === 'VALIDATED' || s === 'NOT_APPLICABLE') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-800 border border-emerald-200">
        <CheckCircle2 className="h-3 w-3" />{' '}
        {s === 'WITHIN_TOLERANCE' ? 'Within tolerance' : s === 'NOT_APPLICABLE' ? 'Not applicable' : s === 'VALIDATED' ? 'Validated' : 'Reconciled'}
      </span>
    );
  }
  if (s === 'MISSING_REFERENCE' || s === 'NOT_COMPARABLE') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-stone-100 px-2.5 py-0.5 text-xs font-semibold text-stone-700 border border-stone-200">
        <Clock className="h-3 w-3" /> {s === 'NOT_COMPARABLE' ? 'Not comparable' : 'Missing reference'}
      </span>
    );
  }
  if (s === 'STALE') {
    return (
      <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-800 border border-amber-200">
        <Clock className="h-3 w-3" /> Stale
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 whitespace-nowrap shrink-0 rounded-full bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-800 border border-rose-200">
      <ShieldAlert className="h-3 w-3" /> {s === 'OUT_OF_TOLERANCE' ? 'Difference found' : 'Review required'}
    </span>
  );
}

export function FinancialReconciliationWorkspace({ c }: { c: Context }) {
  const activeTab = c.intent >= 0 && c.intent <= 3 ? c.intent : 0; // 0: Summary, 1: Differences, 2: Excel, 3: Consolidation

  const [ws, setWs] = useState<Row | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Drawers & progressive disclosure
  const [selectedCheck, setSelectedCheck] = useState<Row | null>(null);
  const [selectedDiff, setSelectedDiff] = useState<Row | null>(null);
  const [showMinorDiffs, setShowMinorDiffs] = useState(false);
  const [selectedCompRow, setSelectedCompRow] = useState<Row | null>(null);
  const [showAllCompRows, setShowAllCompRows] = useState(false);

  // CSV Import state
  const [importOpen, setImportOpen] = useState(false);
  const [csvText, setCsvText] = useState('');
  const [workbookVer, setWorkbookVer] = useState('FIN-REF-2025.12');

  const country = c.country || 'ALL';
  const currency = c.currency || 'USD';

  async function loadWorkspace() {
    setLoading(true);
    setErr(null);
    try {
      const res = await v1Api.reconciliationWorkspace({ period: c.period, country, currency });
      setWs(res);
    } catch (e: any) {
      setErr(e?.message || 'Unable to load Financial Reconciliation workspace');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadWorkspace();
  }, [c.period, country, currency]);

  async function handleValidateReconciliation() {
    setBusy(true);
    setErr(null);
    setBanner(null);
    try {
      const out = await v1Api.reconciliationValidate({
        period: c.period,
        country,
        comment: 'Validated by Finance Analyst after checking GL, D29 parallel, and consolidation controls',
      });
      setBanner(`Reconciliation validated (${out.validation_id}) and marked ready for reporting.`);
      await loadWorkspace();
    } catch (e: any) {
      setErr(e?.message || 'Validation failed');
    } finally {
      setBusy(false);
    }
  }

  async function handleImportCsv() {
    if (!csvText.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      const out = await v1Api.reconciliationImportReference({ csv_text: csvText, workbook_version: workbookVer });
      setBanner(`Imported ${out.inserted} finance reference record(s) (${out.workbook_version}).`);
      setImportOpen(false);
      setCsvText('');
      await loadWorkspace();
    } catch (e: any) {
      setErr(e?.message || 'Import failed');
    } finally {
      setBusy(false);
    }
  }

  if (loading && !ws) {
    return (
      <section className={panel}>
        <p className="text-[14px] text-slate-600">Loading Financial Reconciliation controls…</p>
      </section>
    );
  }

  if (err && !ws) {
    return (
      <section className={panel}>
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-rose-800">
            <AlertTriangle className="h-5 w-5" />
            <span className="text-[14px] font-medium">{err}</span>
          </div>
          <button className={secondary} onClick={loadWorkspace}>
            <RefreshCw className="h-4 w-4 inline mr-1" /> Retry
          </button>
        </div>
      </section>
    );
  }

  if (!ws) return null;

  const summary = ws.summary || {};
  const checks: Row[] = ws.checks || [];
  const differences: Row[] = ws.differences || [];
  const minorDiffs: Row[] = ws.minor_differences || [];
  const parallel = ws.parallel_comparison || {};
  const consolidation = ws.consolidation || {};
  const isValidated = Boolean(summary.validation_record);
  const allReady = Boolean(summary.ready_for_reporting);

  // ============================================================================
  // TAB 1: RECONCILIATION SUMMARY
  // ============================================================================
  if (activeTab === 0) {
    return (
      <div className="space-y-4">
        {/* Priority 1 & 2: Blocking differences or Success State */}
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                {country === 'ALL' ? 'All Authorized Entities' : country} · {c.period} · {currency}
              </p>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                {differences.length > 0
                  ? `Resolve ${differences.length} financial difference${differences.length === 1 ? '' : 's'}`
                  : allReady
                  ? 'All required reconciliation checks passed'
                  : 'Reconciliation review required'}
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                {differences.length > 0
                  ? 'Investigate unresolved mismatches or missing references before proceeding to Reports & Submissions.'
                  : allReady
                  ? 'Your validated financial results can proceed to reporting (separate from Controller approval and final close).'
                  : 'Review pending checks below before marking reconciliation complete.'}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {differences.length > 0 || !allReady ? (
                <button className={primary} onClick={() => c.navigate('reconciliation', 1)}>
                  Review differences <ArrowRight className="h-4 w-4 inline ml-1" />
                </button>
              ) : (
                <>
                  <button className={primary} onClick={() => c.navigate('reports', 0)}>
                    Prepare reports <ArrowRight className="h-4 w-4 inline ml-1" />
                  </button>
                  <button
                    className={secondary}
                    disabled={busy || isValidated}
                    onClick={handleValidateReconciliation}
                  >
                    {isValidated ? 'Snapshot validated' : busy ? 'Validating…' : 'Validate snapshot'}
                  </button>
                </>
              )}
            </div>
          </div>

          {banner && (
            <div className="mt-3 rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-[13px] text-emerald-900">
              {banner}
            </div>
          )}
          {err && (
            <div className="mt-3 rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-[13px] text-rose-900">
              {err}
            </div>
          )}
        </section>

        {/* Priority 3: Reconciliation Progress (5 Financial Components) */}
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h3 className="text-[18px] font-semibold text-slate-900">Reconciliation progress</h3>
              <p className="text-[13px] text-slate-600">
                <strong>
                  {summary.checks_passed ?? 0} of {summary.checks_total ?? 5} checks passed
                </strong>{' '}
                · Select any component to inspect calculated vs. reference figures and exact differences.
              </p>
            </div>
            <div className="flex gap-2">
              <button className={secondary} onClick={() => c.navigate('reconciliation', 2)}>
                Finance Excel Comparison
              </button>
              <button className={secondary} onClick={() => c.navigate('reconciliation', 3)}>
                Consolidation Checks
              </button>
            </div>
          </div>

          <div className="divide-y divide-stone-100">
            {checks.map((ch) => (
              <button
                key={ch.check_id}
                onClick={() => setSelectedCheck(ch)}
                className="w-full text-left py-3 px-2.5 rounded-lg hover:bg-stone-50 flex flex-wrap items-center justify-between gap-3 transition-colors"
              >
                <div className="min-w-0">
                  <p className="text-[14px] font-semibold text-slate-900">{ch.label}</p>
                  <p className="text-[12px] text-slate-500 truncate">{ch.methodology}</p>
                </div>
                <div className="flex items-center gap-4 shrink-0">
                  <div className="text-right text-[12px] tabular-nums">
                    <span className="text-slate-500 block">Exact diff</span>
                    <span className="font-semibold text-slate-900">{money(ch.difference)}</span>
                  </div>
                  <StatusBadge status={ch.status} />
                </div>
              </button>
            ))}
          </div>
        </section>

        {/* Check Detail Drawer */}
        {selectedCheck && (
          <Drawer title={`${selectedCheck.label} · Reconciliation Evidence`} close={() => setSelectedCheck(null)}>
            <div className="space-y-4 text-[13px]">
              <div className="flex items-center justify-between">
                <span className="text-slate-600">{selectedCheck.methodology}</span>
                <StatusBadge status={selectedCheck.status} />
              </div>
              <Fields
                values={{
                  'Calculated amount': money(selectedCheck.calculated_amount),
                  'Expected / Reference amount': money(selectedCheck.reference_amount),
                  'Exact difference': money(selectedCheck.difference),
                  'Applicable tolerance': `±${money(selectedCheck.tolerance)}`,
                  Period: c.period,
                  Scope: `${country} · ${currency}`,
                }}
              />
              <div>
                <h4 className="font-semibold text-slate-900 mb-1">Source records</h4>
                <ul className="list-disc pl-5 text-slate-700 space-y-0.5">
                  {(selectedCheck.source_records || []).map((sr: string) => (
                    <li key={sr}>{sr}</li>
                  ))}
                </ul>
              </div>
              <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-200">
                <button
                  className={primary}
                  onClick={() => {
                    const p = selectedCheck.target_page;
                    const t = selectedCheck.target_tab ?? 0;
                    setSelectedCheck(null);
                    c.navigate(p, t);
                  }}
                >
                  Open {selectedCheck.label}
                </button>
                <button
                  className={secondary}
                  onClick={() => {
                    setSelectedCheck(null);
                    c.navigate('exceptions', 0);
                  }}
                >
                  Open Exceptions
                </button>
              </div>
            </div>
          </Drawer>
        )}
      </div>
    );
  }

  // ============================================================================
  // TAB 2: DIFFERENCES
  // ============================================================================
  if (activeTab === 1) {
    return (
      <div className="space-y-4">
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                Differences · {country} · {c.period}
              </p>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                {differences.length} unresolved
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                {differences.length === 0
                  ? 'No out-of-tolerance or blocking financial discrepancies found.'
                  : 'Select a difference to inspect root-cause evidence, source records, and resolution path.'}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              {minorDiffs.length > 0 && (
                <button className={secondary} onClick={() => setShowMinorDiffs((v) => !v)}>
                  {showMinorDiffs
                    ? 'Hide within-tolerance rounding'
                    : `Show within-tolerance rounding (${minorDiffs.length})`}
                </button>
              )}
              <button className={secondary} onClick={loadWorkspace}>
                <RefreshCw className="h-4 w-4 inline mr-1" /> Re-check
              </button>
            </div>
          </div>
        </section>

        {differences.length === 0 ? (
          <section className="rounded-xl border border-emerald-200 bg-emerald-50/70 px-4 py-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-[13px] text-emerald-950">
              <CheckCircle2 className="h-4 w-4 text-emerald-700" />
              <span>
                <strong>All differences resolved or within tolerance.</strong> Proceed to Finance Excel Comparison or
                Consolidation Checks.
              </span>
            </div>
            <button className={primary} onClick={() => c.navigate('reconciliation', 2)}>
              Finance Excel Comparison →
            </button>
          </section>
        ) : (
          <section className={panel}>
            <div className="divide-y divide-stone-100">
              {differences.map((d) => (
                <div key={d.difference_id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-[11px] font-semibold uppercase tracking-wider text-rose-700">
                        {d.priority} priority
                      </span>
                      <span className="text-[12px] text-slate-500">· {d.entity_id}</span>
                    </div>
                    <p className="text-[15px] font-semibold text-slate-900 mt-0.5">{d.title}</p>
                    <p className="text-[12px] text-slate-600">{d.possible_cause}</p>
                  </div>
                  <div className="flex items-center gap-3 shrink-0">
                    <span className="text-[18px] font-bold tabular-nums text-[#711c3a]">
                      {d.absolute_diff !== '—' ? money(d.absolute_diff) : 'Action'}
                    </span>
                    <button className={primary} onClick={() => setSelectedDiff(d)}>
                      Investigate difference →
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {showMinorDiffs && minorDiffs.length > 0 && (
          <section className={panel}>
            <h3 className="text-[16px] font-semibold text-slate-900 mb-2">
              Within-tolerance rounding &amp; minor differences (preserved unrounded)
            </h3>
            <div className="divide-y divide-stone-100">
              {minorDiffs.map((m) => (
                <div key={m.difference_id} className="py-2.5 flex flex-wrap items-center justify-between gap-3 text-[13px]">
                  <div>
                    <p className="font-semibold text-slate-900">{m.title}</p>
                    <p className="text-[12px] text-slate-500">{m.possible_cause}</p>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="font-mono font-semibold text-slate-800">${m.absolute_diff}</span>
                    <button className={secondary} onClick={() => setSelectedDiff(m)}>
                      Details
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {selectedDiff && (
          <Drawer title={selectedDiff.title} close={() => setSelectedDiff(null)}>
            <div className="space-y-4 text-[13px]">
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded border border-stone-200 p-2.5">
                  <span className="text-[11px] text-slate-500 block">System calculation</span>
                  <span className="text-[16px] font-bold tabular-nums">
                    {selectedDiff.system_amount !== '—' ? money(selectedDiff.system_amount) : '—'}
                  </span>
                </div>
                <div className="rounded border border-stone-200 p-2.5">
                  <span className="text-[11px] text-slate-500 block">Financial reference</span>
                  <span className="text-[16px] font-bold tabular-nums">
                    {selectedDiff.reference_amount !== '—' ? money(selectedDiff.reference_amount) : '—'}
                  </span>
                </div>
                <div className="rounded border border-[#e7d6dc] bg-[#faf5f7] p-2.5">
                  <span className="text-[11px] text-[#711c3a] block">Exact difference</span>
                  <span className="text-[16px] font-bold tabular-nums text-[#711c3a]">
                    ${selectedDiff.absolute_diff}
                  </span>
                </div>
              </div>

              <div>
                <h4 className="font-semibold text-slate-900">Possible cause ({selectedDiff.root_cause_category})</h4>
                <p className="text-slate-600 mt-1">{selectedDiff.possible_cause}</p>
              </div>

              <div>
                <h4 className="font-semibold text-slate-900 mb-1">Supporting evidence</h4>
                <ul className="list-disc pl-5 text-slate-700 space-y-0.5">
                  {(selectedDiff.supporting_evidence || []).map((ev: string) => (
                    <li key={ev}>{ev}</li>
                  ))}
                </ul>
              </div>

              <p className="text-[12px] text-slate-500">
                Resolution requires updating source records/calculations or logging a documented exception disposition.
              </p>

              <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-200">
                <button
                  className={primary}
                  onClick={() => {
                    const p = selectedDiff.target_page || 'variance';
                    const t = selectedDiff.target_tab ?? 0;
                    setSelectedDiff(null);
                    c.navigate(p, t);
                  }}
                >
                  Investigate source
                </button>
                <button
                  className={secondary}
                  onClick={() => {
                    if (c.raise) {
                      c.raise({
                        category: selectedDiff.component || 'RECONCILIATION',
                        title: selectedDiff.title,
                        detail: `${selectedDiff.possible_cause} (Diff: $${selectedDiff.absolute_diff})`,
                      });
                    } else {
                      c.navigate('exceptions', 0);
                    }
                    setSelectedDiff(null);
                  }}
                >
                  Raise exception
                </button>
              </div>
            </div>
          </Drawer>
        )}
      </div>
    );
  }

  // ============================================================================
  // TAB 3: FINANCE EXCEL COMPARISON
  // ============================================================================
  if (activeTab === 2) {
    const comparisons: Row[] = parallel.comparisons || [];
    const hasRef = comparisons.length > 0;
    const consec = parallel.consecutive_closes || {};

    // Group by component for clean Priority Guide summary
    const byComp = ['VARIANCE', 'GROSS_PROFIT', 'STOCK_VALUE', 'GIT_VALUE'].map((comp) => {
      const items = comparisons.filter((x) => x.component === comp);
      const out = items.filter((x) => x.status !== 'WITHIN_TOLERANCE').length;
      const maxDiff = items.reduce((mx, x) => Math.max(mx, Number(x.absolute_diff || 0)), 0);
      return { comp, count: items.length, out, maxDiff };
    });

    return (
      <div className="space-y-4">
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                  {country === 'ALL' ? 'All Entities' : country} · {c.period}
                </p>
                <Status ok={hasRef}>{hasRef ? 'Reference available' : 'Reference not available'}</Status>
              </div>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                Finance Excel Comparison
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                Independent benchmark against Finance workbook records (D29_finance_parallel_result). Differences
                prompt investigation of both methods without forcing the app to match an incorrect spreadsheet.
              </p>
            </div>
            <button className={secondary} onClick={() => setImportOpen((v) => !v)}>
              <Upload className="h-4 w-4 inline mr-1" /> Import Finance Reference CSV
            </button>
          </div>

          {importOpen && (
            <div className="mt-4 rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-2 text-[13px]">
              <p className="font-semibold text-slate-900">
                Upload / paste Finance parallel reference CSV (entity_id, period, component, amount, currency)
              </p>
              <input
                type="text"
                value={workbookVer}
                onChange={(e) => setWorkbookVer(e.target.value)}
                placeholder="Workbook version label"
                className="rounded border border-stone-300 bg-white px-2.5 py-1.5 text-[13px] w-64"
              />
              <textarea
                rows={4}
                value={csvText}
                onChange={(e) => setCsvText(e.target.value)}
                placeholder="entity_id,period,component,amount,currency&#10;DEMO-E-ID,2025-12,VARIANCE,170462.79,USD"
                className="w-full rounded border border-stone-300 bg-white p-2 font-mono text-[12px]"
              />
              <div className="flex gap-2">
                <button className={primary} disabled={busy || !csvText.trim()} onClick={handleImportCsv}>
                  Validate &amp; Import
                </button>
                <button className={secondary} onClick={() => setImportOpen(false)}>
                  Cancel
                </button>
              </div>
            </div>
          )}

          {!hasRef ? (
            <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-4 text-[13px] text-amber-950">
              <strong>Reference not available</strong> for {country} in {c.period}. Import a Finance reference file to
              perform parallel comparison.
            </div>
          ) : (
            <div className="mt-4 grid grid-cols-1 sm:grid-cols-4 gap-4 pt-3 border-t border-stone-100">
              <div>
                <span className="text-[12px] text-slate-500 block">Records compared</span>
                <span className="text-[24px] font-bold tabular-nums text-slate-900">{parallel.total_rows ?? 0}</span>
              </div>
              <div>
                <span className="text-[12px] text-slate-500 block">Within tolerance</span>
                <span className="text-[24px] font-bold tabular-nums text-emerald-800">
                  {parallel.matched_within_tolerance ?? 0}
                </span>
              </div>
              <div>
                <span className="text-[12px] text-slate-500 block">Require investigation</span>
                <span className="text-[24px] font-bold tabular-nums text-[#711c3a]">
                  {parallel.out_of_tolerance_count ?? 0}
                </span>
              </div>
              <div>
                <span className="text-[12px] text-slate-500 block">Consecutive close streak</span>
                <span className="text-[24px] font-bold tabular-nums text-slate-900">
                  {consec.current_consecutive_streak ?? 0} / {consec.required_consecutive_n ?? 3}
                </span>
              </div>
            </div>
          )}
        </section>

        {hasRef && (
          <section className={panel}>
            <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
              <h3 className="text-[18px] font-semibold text-slate-900">Comparison by financial component</h3>
              <button
                className="text-[13px] font-semibold text-[#711c3a] hover:underline"
                onClick={() => setShowAllCompRows((v) => !v)}
              >
                {showAllCompRows ? 'Hide cell-level records' : `View all ${comparisons.length} reference cells`}
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
              {byComp.map((b) => (
                <div key={b.comp} className="rounded-lg border border-stone-200 p-3 text-[13px]">
                  <p className="font-semibold text-slate-900">
                    {b.comp === 'VARIANCE'
                      ? 'Manufacturing variance'
                      : b.comp === 'GROSS_PROFIT'
                      ? 'Country profitability'
                      : b.comp === 'STOCK_VALUE'
                      ? 'Stock on Hand'
                      : 'Goods in Transit'}
                  </p>
                  <p className="text-[12px] text-slate-500 mt-0.5">
                    {b.count} entity cell{b.count === 1 ? '' : 's'} · Max diff ${b.maxDiff.toFixed(4)}
                  </p>
                  <div className="mt-2">
                    <StatusBadge status={b.count === 0 ? 'MISSING_REFERENCE' : b.out > 0 ? 'OUT_OF_TOLERANCE' : 'WITHIN_TOLERANCE'} />
                  </div>
                </div>
              ))}
            </div>

            {showAllCompRows && (
              <div className="mt-4 divide-y divide-stone-100 border-t border-stone-100">
                {comparisons.map((row) => (
                  <button
                    key={row.reference_id}
                    onClick={() => setSelectedCompRow(row)}
                    className="w-full text-left py-2.5 px-2 hover:bg-stone-50 flex flex-wrap items-center justify-between gap-2 text-[13px]"
                  >
                    <div>
                      <span className="font-semibold text-slate-900">
                        {row.entity_id} · {row.component}
                      </span>
                      <span className="text-[12px] text-slate-500 block">
                        Ref {money(row.expected_amount)} vs. App {money(row.calculated_amount)} ({row.workbook_version} {row.cell_ref})
                      </span>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="font-mono text-[12px] text-slate-700">Diff ${row.absolute_diff}</span>
                      <StatusBadge status={row.status} />
                    </div>
                  </button>
                ))}
              </div>
            )}
          </section>
        )}

        {selectedCompRow && (
          <Drawer
            title={`${selectedCompRow.entity_id} · ${selectedCompRow.component}`}
            close={() => setSelectedCompRow(null)}
          >
            <div className="space-y-4 text-[13px]">
              <Fields
                values={{
                  'Finance reference value': money(selectedCompRow.expected_amount),
                  'Application value': money(selectedCompRow.calculated_amount),
                  'Exact absolute difference': `$${selectedCompRow.absolute_diff}`,
                  'Percentage difference': `${selectedCompRow.pct_diff}%`,
                  'Applicable tolerance': `±$${selectedCompRow.tolerance_abs} or ${selectedCompRow.tolerance_pct}%`,
                  'Workbook & Cell': `${selectedCompRow.workbook_version} · ${selectedCompRow.cell_ref}`,
                  Status: selectedCompRow.status,
                }}
              />
              <p className="text-[12px] text-slate-500">
                Note: The Finance workbook is an independent comparison reference, not automatically the authoritative result.
              </p>
            </div>
          </Drawer>
        )}
      </div>
    );
  }

  // ============================================================================
  // TAB 4: CONSOLIDATION CHECKS
  // ============================================================================
  const entityShifts: Row[] = consolidation.entity_shifts || [];
  const integrity: Row[] = consolidation.integrity_checks || [];
  const lifecycle: Row = consolidation.lifecycle_exposure || {};

  return (
    <div className="space-y-4">
      <section className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
              Consolidation Checks · {c.period} · {currency}
            </p>
            <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
              Net internal TP reallocation: {money(consolidation.net_tp_reallocation || 0)}
            </h2>
            <p className="mt-1 text-[14px] text-slate-600">
              Qualifying internal entity TP adjustments offset each other while external duties and genuine costs remain preserved.
            </p>
          </div>
          <Status ok={!!consolidation.net_to_zero_verified}>
            {consolidation.net_to_zero_verified ? 'Balanced ($0.00 net TP)' : 'Consolidation mismatch'}
          </Status>
        </div>

        {/* Entity TP Shifts */}
        <div className="mt-4 grid grid-cols-2 sm:grid-cols-5 gap-3 pt-3 border-t border-stone-100">
          {entityShifts.map((es) => (
            <div key={es.entity_id} className="rounded-lg border border-stone-200 p-3">
              <span className="text-[12px] text-slate-500 block">
                {es.country} ({es.entity_id})
              </span>
              <span
                className={`text-[18px] font-bold tabular-nums ${
                  Number(es.tp_adjustment) > 0
                    ? 'text-emerald-800'
                    : Number(es.tp_adjustment) < 0
                    ? 'text-rose-700'
                    : 'text-slate-800'
                }`}
              >
                {Number(es.tp_adjustment) > 0 ? `+${money(es.tp_adjustment)}` : money(es.tp_adjustment)}
              </span>
              <span className="text-[11px] text-slate-500 block mt-0.5">
                {Number(es.tp_adjustment) > 0 ? 'Cost normalized' : Number(es.tp_adjustment) < 0 ? 'Margin offset' : 'Neutral'}
              </span>
            </div>
          ))}
        </div>
      </section>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* 5 Financial Integrity Checks */}
        <section className={panel}>
          <h3 className="text-[18px] font-semibold text-slate-900 mb-3">Financial integrity checks</h3>
          <div className="divide-y divide-stone-100">
            {integrity.map((ic) => (
              <div key={ic.id} className="py-2.5 flex items-start justify-between gap-3 text-[13px]">
                <div className="min-w-0">
                  <p className="font-semibold text-slate-900">{ic.label}</p>
                  <p className="text-[12px] text-slate-500">{ic.detail}</p>
                </div>
                <span className="shrink-0 whitespace-nowrap">
                  <Status ok={!!ic.passed}>{ic.passed ? 'Passed' : 'Review'}</Status>
                </span>
              </div>
            ))}
          </div>
        </section>

        {/* Lifecycle Non-Double-Counting Conservation */}
        <section className={panel}>
          <h3 className="text-[18px] font-semibold text-slate-900 mb-1">Where is the TP exposure?</h3>
          <p className="text-[12px] text-slate-500 mb-3">{lifecycle.non_additive_note}</p>
          <div className="space-y-2.5">
            <div className="rounded-lg border border-stone-200 p-3 flex justify-between items-center text-[13px]">
              <span>Remaining inventory &amp; GIT reserve</span>
              <strong className="tabular-nums text-slate-900">{money(lifecycle.remaining_inventory_tp || 0)}</strong>
            </div>
            <div className="rounded-lg border border-stone-200 p-3 flex justify-between items-center text-[13px]">
              <span>Embedded in manufacturing variance</span>
              <strong className="tabular-nums text-slate-900">{money(lifecycle.manufacturing_embedded_tp || 0)}</strong>
            </div>
            <div className="rounded-lg border border-[#e7d6dc] bg-[#faf5f7] p-3 flex justify-between items-center text-[13px]">
              <span>Recognized through external sales</span>
              <strong className="tabular-nums text-[#711c3a]">{money(lifecycle.recognized_sold_tp || 0)}</strong>
            </div>
          </div>
          <div className="flex flex-wrap gap-2 mt-4 pt-3 border-t border-stone-100">
            <button className={primary} onClick={() => c.navigate('reports', 0)}>
              Proceed to Reports &amp; Submissions
            </button>
            <button className={secondary} onClick={() => c.navigate('country', 0)}>
              Country Profitability
            </button>
          </div>
        </section>
      </div>
    </div>
  );
}
