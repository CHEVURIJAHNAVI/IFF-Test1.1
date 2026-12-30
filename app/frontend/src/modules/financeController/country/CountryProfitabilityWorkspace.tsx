import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  GitBranch,
  Globe2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import { v1Api } from '../../../services/v1Api';
import { Drawer, Fields, money, panel, primary, secondary, Status, type Row } from '../shared';

const STORAGE_KEY = 'iff_country_workspace_state_v1';

function loadSaved(): { selectedFg?: string; selectedEventIdx?: number } {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    return raw ? JSON.parse(raw) : {};
  } catch {
    return {};
  }
}

function saveState(patch: { selectedFg?: string; selectedEventIdx?: number }) {
  try {
    const prev = loadSaved();
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify({ ...prev, ...patch }));
  } catch {
    // ignore storage errors
  }
}

function compactMoney(val: string | number | undefined | null): string {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return '—';
  const sign = n < 0 ? '−' : '';
  const abs = Math.abs(n);
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1)}K`;
  return `${sign}$${abs.toFixed(0)}`;
}

function signedCompact(val: string | number | undefined | null): string {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return '—';
  const prefix = n > 0 ? '+' : '';
  return `${prefix}${compactMoney(n)}`;
}

function signedExact(val: string | number | undefined | null): string {
  const n = Number(val ?? 0);
  if (!Number.isFinite(n)) return '—';
  const sign = n > 0 ? '+' : n < 0 ? '−' : '';
  return `${sign}${money(Math.abs(n)).replace(/^-/, '')}`;
}

export function CountryProfitabilityWorkspace({
  period,
  country,
  currency,
  tabIndex,
  selectedMaterialOrProduct,
  onNavigate,
  onSelectProduct,
}: {
  period: string;
  country: string;
  currency: string;
  tabIndex: number;
  selectedMaterialOrProduct?: string;
  onNavigate: (page: string, tab?: number) => void;
  onSelectProduct?: (ipc: string) => void;
}) {
  const activeTab = tabIndex === 1 || tabIndex === 2 ? tabIndex : 0; // 0: Overview, 1: Impact Allocation, 2: Product Analysis

  const [bridge, setBridge] = useState<Row | null>(null);
  const [groupBridge, setGroupBridge] = useState<Row | null>(null);
  const [allocMode, setAllocMode] = useState<'OFFICIAL' | 'HISTORICAL_FIXED_MARGIN' | 'PROPOSED_FIXED_MARGIN_SCENARIO'>('OFFICIAL');
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const [banner, setBanner] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Tab 1 progressive disclosure
  const [showCalc, setShowCalc] = useState(false);

  // Tab 2 Impact Allocation state
  const saved = useMemo(() => loadSaved(), []);
  const [selectedEventIdx, setSelectedEventIdx] = useState<number>(saved.selectedEventIdx ?? 0);
  const [showPolicyEvidence, setShowPolicyEvidence] = useState(false);

  // Tab 3 Product Analysis state
  const [prodData, setProdData] = useState<Row | null>(null);
  const [prodLoading, setProdLoading] = useState(false);
  const [prodSearch, setProdSearch] = useState('');
  const [selectedFg, setSelectedFg] = useState<string>(
    (selectedMaterialOrProduct && selectedMaterialOrProduct.includes('FG') ? selectedMaterialOrProduct : '') ||
      saved.selectedFg ||
      ''
  );
  const [countryDrawer, setCountryDrawer] = useState<Row | null>(null);

  async function loadBridge() {
    setLoading(true);
    setErr(null);
    try {
      const [scopedRes, allRes] = await Promise.all([
        v1Api.countryBridge(period, undefined, country, allocMode, currency),
        country !== 'ALL'
          ? v1Api.countryBridge(period, undefined, 'ALL', allocMode, currency)
          : Promise.resolve(null),
      ]);
      setBridge(scopedRes);
      setGroupBridge(allRes || scopedRes);
    } catch (e: any) {
      setErr(e?.message || 'Unable to load Country Profitability data');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    loadBridge();
  }, [period, country, currency, allocMode]);

  useEffect(() => {
    if (activeTab !== 2) return;
    setProdLoading(true);
    v1Api
      .countryProducts(period, selectedFg || undefined, currency)
      .then((res) => {
        setProdData(res);
        if (!selectedFg && res?.selected_product?.fg_ipc) {
          setSelectedFg(res.selected_product.fg_ipc);
          saveState({ selectedFg: res.selected_product.fg_ipc });
        }
      })
      .catch((e) => setErr(e?.message || 'Unable to load product profitability'))
      .finally(() => setProdLoading(false));
  }, [activeTab, period, selectedFg, currency]);

  async function handleValidate() {
    setBusy(true);
    setBanner(null);
    setErr(null);
    try {
      const res = await v1Api.countryValidate({
        period,
        country,
        comment: 'Validated by Finance Analyst in Country Profitability workspace',
      });
      setBanner(`Country profitability validated (${res.validation_id}) and marked ready for Controller review.`);
      await loadBridge();
    } catch (e: any) {
      setErr(e?.message || 'Validation failed');
    } finally {
      setBusy(false);
    }
  }

  if (loading && !bridge) {
    return (
      <section className={panel}>
        <p className="text-[14px] text-slate-600">Loading Country Profitability workspace…</p>
      </section>
    );
  }

  if (err && !bridge) {
    return (
      <section className={panel}>
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-rose-800">
            <AlertTriangle className="h-5 w-5" />
            <span className="text-[14px] font-medium">{err}</span>
          </div>
          <button className={secondary} onClick={loadBridge}>
            <RefreshCw className="h-4 w-4 inline mr-1" /> Retry
          </button>
        </div>
      </section>
    );
  }

  if (!bridge) return null;

  const rows: Row[] = bridge.country_rows || [];
  const allRows: Row[] = groupBridge?.country_rows || rows;
  const focusRow: Row | null =
    country !== 'ALL'
      ? rows[0] || null
      : [...allRows].sort((a, b) => Math.abs(Number(b.tp_adjustment || 0)) - Math.abs(Number(a.tp_adjustment || 0)))[0] || null;

  const groupTotals = bridge.group_totals || {};
  const groupCons = bridge.group_consolidation || {};
  const validations = bridge.validations || {};
  const isValidated = Boolean(validations[country] || validations['ALL']);
  const netZeroOk = groupTotals.net_to_zero_verified !== false;
  const reconDiff = Math.abs(Number(groupCons.reconciliation_difference || 0));
  const reconOk = reconDiff <= 1.0;

  const repProfit = country === 'ALL' ? groupTotals.total_reported_profit : focusRow?.reported_profit ?? '0.00';
  const tpAdj = country === 'ALL' ? groupTotals.net_tp_adjustment : focusRow?.tp_adjustment ?? '0.00';
  const normProfit = country === 'ALL' ? groupTotals.total_normalized_profit : focusRow?.normalized_profit ?? '0.00';

  // ============================================================================
  // TAB 1: PROFITABILITY OVERVIEW
  // ============================================================================
  if (activeTab === 0) {
    const hasUnresolvedAdj = Math.abs(Number(tpAdj || 0)) > 0.01 && !isValidated;

    return (
      <div className="space-y-4">
        {/* Priority 1: Adjustments requiring attention & Next Action */}
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="flex items-center gap-2">
                <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                  {country === 'ALL' ? 'All Authorized Entities' : `${country} (${focusRow?.entity_id || ''})`} · {period}
                </p>
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold border ${
                    isValidated
                      ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                      : 'bg-amber-50 text-amber-800 border-amber-200'
                  }`}
                >
                  {isValidated ? <CheckCircle2 className="h-3 w-3" /> : <Clock className="h-3 w-3" />}
                  {isValidated ? 'Validated' : 'Preliminary'}
                </span>
              </div>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                Profitability Overview
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                {hasUnresolvedAdj
                  ? 'Profitability adjustment requires validation — review the transfer pricing allocation before finalizing this month’s results.'
                  : isValidated
                  ? 'Country profitability adjustment is validated and included in the consolidated reporting package.'
                  : 'No net transfer pricing adjustment remains across this consolidated scope.'}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {!isValidated ? (
                <button className={primary} onClick={() => onNavigate('country', 1)}>
                  Review impact allocation <ArrowRight className="h-4 w-4 inline ml-1" />
                </button>
              ) : (
                <button className={primary} onClick={() => onNavigate('country', 2)}>
                  Open Product Analysis <ArrowRight className="h-4 w-4 inline ml-1" />
                </button>
              )}
              <button
                className={secondary}
                disabled={busy || !netZeroOk || !reconOk || isValidated}
                onClick={handleValidate}
              >
                {isValidated ? 'Validated' : busy ? 'Validating…' : 'Validate & save'}
              </button>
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

          {/* Priority 2: 3 Primary Financial Metrics */}
          <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-4 pt-3 border-t border-stone-100">
            <div>
              <span className="text-[12px] text-slate-500 block">Reported EBIT</span>
              <span className="text-[26px] font-bold tabular-nums text-slate-900">
                {compactMoney(repProfit)}
              </span>
              <span className="text-[12px] text-slate-500 block">Financial records ({currency})</span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">TP adjustment</span>
              <span className="text-[26px] font-bold tabular-nums text-[#711c3a]">
                {signedCompact(tpAdj)}
              </span>
              <span className="text-[12px] text-slate-500 block">
                {isValidated ? 'Validated' : 'Preliminary'} · Recognized P&amp;L impact
              </span>
            </div>
            <div>
              <span className="text-[12px] text-slate-500 block">Normalized EBIT</span>
              <span className="text-[26px] font-bold tabular-nums text-emerald-800">
                {compactMoney(normProfit)}
              </span>
              <span className="text-[12px] text-slate-500 block">Management reporting basis</span>
            </div>
          </div>
        </section>

        {/* Priority 3 & 4: What changed profitability? & Reconciliation Status */}
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <div>
              <h3 className="text-[18px] font-semibold text-slate-900">What changed profitability?</h3>
              <p className="text-[13px] text-slate-600">
                Recognized TP adjustments vs. genuine external duties and operational costs (non-double-counting enforced).
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Status ok={netZeroOk && reconOk}>
                {netZeroOk && reconOk ? 'Group reconciled ($0.00 net TP)' : 'Check reconciliation'}
              </Status>
            </div>
          </div>

          {/* Simple entity comparison strip when ALL, or driver summary when single country */}
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3 mb-3">
            {(country === 'ALL' ? allRows : rows).map((r) => (
              <div key={r.entity_id} className="rounded-lg border border-stone-200 p-3 text-[13px]">
                <div className="flex items-center justify-between font-semibold text-slate-900">
                  <span>
                    {r.country} · {r.entity_id}
                  </span>
                  <span className="text-[#711c3a] tabular-nums">{signedCompact(r.tp_adjustment)}</span>
                </div>
                <p className="text-[12px] text-slate-600 mt-1">
                  Reported {compactMoney(r.reported_profit)} → Normalized {compactMoney(r.normalized_profit)}
                </p>
                <p className="text-[11px] text-slate-500 mt-0.5">
                  External duties (non-eliminable): {money(r.external_duties_non_eliminable)}
                </p>
              </div>
            ))}
          </div>

          {/* Non-double-counting disclosure */}
          <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-[12px] text-amber-950 mb-3">
            <strong>Recognition &amp; cost separation:</strong> Manufacturing variance, standard COGS, and inventory reserves
            are not summed blindly. Unrealized inventory exposure ({money(focusRow?.stock_value || 0)} stock /{' '}
            {money(focusRow?.git_value || 0)} GIT) remains separate from P&amp;L, and external duties (
            {money(groupTotals.total_external_duties_non_eliminable || 0)}) are preserved as genuine costs.
          </div>

          {/* Priority 5: Progressive disclosure View Calculation */}
          <button
            className="flex items-center gap-1.5 text-[13px] font-semibold text-[#711c3a]"
            onClick={() => setShowCalc((v) => !v)}
          >
            {showCalc ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
            View calculation &amp; exact P&amp;L bridge
          </button>

          {showCalc && (
            <div className="mt-3 rounded-lg border border-stone-200 bg-stone-50 p-4 space-y-3">
              <Fields
                values={{
                  'Reported Revenue': money(focusRow?.net_sales ?? groupCons.external_revenue ?? 0),
                  'Standard / Actual COGS': `${money(focusRow?.standard_cogs || 0)} / ${money(focusRow?.actual_cogs || 0)}`,
                  'Manufacturing Variance (D01)': money(focusRow?.manufacturing_variance || 0),
                  'Reported EBIT (Margin %)': `${money(repProfit)} (${focusRow?.reported_margin_pct ?? '—'}%)`,
                  'Recognized TP Adjustment': signedExact(tpAdj),
                  'External Duties & Freight (Non-eliminable)': money(
                    focusRow?.external_duties_non_eliminable ?? groupTotals.total_external_duties_non_eliminable ?? 0
                  ),
                  'Normalized EBIT (Margin %)': `${money(normProfit)} (${focusRow?.normalized_margin_pct ?? '—'}%)`,
                  'Group Net TP Elimination': `${money(groupTotals.net_tp_adjustment || 0)} (${netZeroOk ? 'Verified $0.00' : 'Mismatch'})`,
                  'Consolidation Bridge GP Diff': `$${groupCons.reconciliation_difference ?? '0.0000'}`,
                }}
              />
              <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-200">
                <button className={secondary} onClick={() => onNavigate('reconciliation', 0)}>
                  Financial Reconciliation
                </button>
                <button className={secondary} onClick={() => onNavigate('cogs', 0)}>
                  Standard COGS
                </button>
                <button className={secondary} onClick={() => onNavigate('inventory', 0)}>
                  Inventory &amp; GIT
                </button>
                <button className={secondary} onClick={() => onNavigate('reports', 0)}>
                  Reports &amp; Submissions
                </button>
              </div>
            </div>
          )}
        </section>
      </div>
    );
  }

  // ============================================================================
  // TAB 2: IMPACT ALLOCATION
  // ============================================================================
  if (activeTab === 1) {
    const tpEvents: Row[] = bridge.tp_events || [];
    const selEvent = tpEvents[selectedEventIdx] || tpEvents[0] || null;
    const bearingList: Row[] = bridge.bearing_attributions || [];
    const primaryBearing = bearingList[0] || null;

    return (
      <div className="space-y-4">
        <section className={panel}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
                Impact Allocation · {period}
              </p>
              <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
                Which entity ultimately bears the TP impact?
              </h2>
              <p className="mt-1 text-[14px] text-slate-600">
                Compare originating bilateral transfer pricing shifts against governed fixed-margin bearing policies.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-[13px]">
              <select
                aria-label="Allocation policy mode"
                value={allocMode}
                onChange={(e) => setAllocMode(e.target.value as any)}
                className="rounded-lg border border-stone-300 bg-white px-3 py-1.5"
              >
                <option value="OFFICIAL">Official Statutory Basis (Approved Rules)</option>
                <option value="HISTORICAL_FIXED_MARGIN">Analytical: Historical Fixed Margin (7.4%)</option>
                <option value="PROPOSED_FIXED_MARGIN_SCENARIO">Analytical: Full Pass-Through Scenario</option>
              </select>
              <button className={primary} onClick={() => onNavigate('country', 2)}>
                Product Analysis <ArrowRight className="h-4 w-4 inline ml-1" />
              </button>
            </div>
          </div>

          {allocMode !== 'OFFICIAL' && (
            <div className="mt-3 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[12px] text-amber-950">
              <strong>Analytical Simulation Only ({allocMode}):</strong> Unapproved or draft fixed-margin policies do not
              alter official statutory management reporting.
            </div>
          )}
        </section>

        {/* Bilateral Selected TP Event */}
        <div className="grid grid-cols-1 lg:grid-cols-[340px_1fr] gap-4 items-start">
          <section className={panel}>
            <div className="flex items-center justify-between mb-2">
              <h3 className="text-[18px] font-semibold text-slate-900">Originating TP events</h3>
              <span className="text-[12px] text-slate-500">{tpEvents.length}</span>
            </div>
            {tpEvents.length === 0 ? (
              <p className="text-[13px] text-slate-600">No intercompany TP shifts recorded in {period}.</p>
            ) : (
              <div className="divide-y divide-stone-100 max-h-[440px] overflow-y-auto">
                {tpEvents.slice(0, 12).map((ev, idx) => {
                  const isSel = idx === selectedEventIdx;
                  return (
                    <button
                      key={`${ev.ipc}-${ev.seller_entity}-${ev.buyer_entity}-${idx}`}
                      onClick={() => {
                        setSelectedEventIdx(idx);
                        saveState({ selectedEventIdx: idx });
                      }}
                      className={`w-full text-left py-2.5 px-2.5 rounded-lg transition-colors ${
                        isSel ? 'bg-[#faf2f5] border-l-4 border-[#711c3a]' : 'hover:bg-stone-50'
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <span className="text-[13px] font-semibold text-slate-900 line-clamp-1">
                          {ev.material_name || ev.ipc}
                        </span>
                        <span className="text-[13px] font-semibold tabular-nums text-[#711c3a] shrink-0">
                          {compactMoney(ev.tp_shift_amount)}
                        </span>
                      </div>
                      <p className="text-[12px] text-slate-500 mt-0.5">
                        {ev.seller_country || ev.seller_entity} → {ev.buyer_country || ev.buyer_entity} ·{' '}
                        {ev.previous_markup_pct}% → {ev.current_markup_pct}%
                      </p>
                    </button>
                  );
                })}
              </div>
            )}
          </section>

          <div className="space-y-4">
            {selEvent && (
              <section className={panel}>
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-stone-100 pb-3">
                  <div>
                    <p className="text-[12px] text-slate-500">
                      Selected transfer pricing event · {selEvent.ipc} · Policy {selEvent.markup_version_id}
                    </p>
                    <h3 className="text-[22px] font-bold text-slate-900 mt-0.5">
                      {selEvent.material_name || selEvent.ipc}
                    </h3>
                  </div>
                  <span className="text-[13px] font-semibold text-slate-700">
                    Markup {selEvent.previous_markup_pct}% → {selEvent.current_markup_pct}% ({selEvent.qty} kg)
                  </span>
                </div>

                {/* Bilateral Entity Shift Visual */}
                <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-3 items-center rounded-xl border border-stone-200 bg-stone-50 p-4">
                  <div>
                    <span className="text-[11px] uppercase tracking-wider text-slate-500 block">
                      Supplying entity ({selEvent.seller_country})
                    </span>
                    <span className="text-[16px] font-bold text-slate-900">{selEvent.seller_entity}</span>
                    <span className="text-[18px] font-bold tabular-nums text-rose-700 block mt-0.5">
                      −{compactMoney(selEvent.tp_shift_amount)}
                    </span>
                    <span className="text-[11px] text-slate-500">Normalized profit offset</span>
                  </div>

                  <div className="text-center">
                    <span className="text-[12px] font-semibold text-[#711c3a] block">Group net internal TP</span>
                    <span className="text-[20px] font-bold tabular-nums text-emerald-800 block">$0.00</span>
                    <span className="text-[11px] text-slate-500">Balanced bilateral shift</span>
                  </div>

                  <div className="sm:text-right">
                    <span className="text-[11px] uppercase tracking-wider text-slate-500 block">
                      Receiving entity ({selEvent.buyer_country})
                    </span>
                    <span className="text-[16px] font-bold text-slate-900">{selEvent.buyer_entity}</span>
                    <span className="text-[18px] font-bold tabular-nums text-emerald-800 block mt-0.5">
                      +{compactMoney(selEvent.tp_shift_amount)}
                    </span>
                    <span className="text-[11px] text-slate-500">Material cost neutralized</span>
                  </div>
                </div>
              </section>
            )}

            {/* Applicable Margin Policy & Bearing Entity Governance */}
            <section className={panel}>
              <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
                <div>
                  <h3 className="text-[18px] font-semibold text-slate-900">Applicable margin policy</h3>
                  <p className="text-[12px] text-slate-500">
                    Unapproved or draft fixed-margin policies are never applied automatically to official results.
                  </p>
                </div>
                <span className="rounded-full bg-amber-50 border border-amber-200 px-2.5 py-0.5 text-xs font-semibold text-amber-800">
                  {primaryBearing ? `${primaryBearing.approval_status} · ${primaryBearing.allocation_method}` : 'Variable margin'}
                </span>
              </div>

              {primaryBearing ? (
                <div className="space-y-3 text-[13px]">
                  <p className="text-slate-700">
                    <strong>{primaryBearing.originating_entity}</strong> has a{' '}
                    <strong>{primaryBearing.fixed_margin_pct}% fixed-margin</strong> policy (
                    {primaryBearing.margin_policy_id}) designating{' '}
                    <strong>{primaryBearing.bearing_entity}</strong> as bearing counterparty. Because its status is{' '}
                    <strong>{primaryBearing.approval_status}</strong> ({primaryBearing.allocation_method}), official
                    normalization retains <strong>{money(primaryBearing.retained_impact)}</strong> in{' '}
                    {primaryBearing.originating_entity}.
                  </p>
                  <button
                    className="flex items-center gap-1.5 font-semibold text-[#711c3a]"
                    onClick={() => setShowPolicyEvidence((v) => !v)}
                  >
                    {showPolicyEvidence ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                    View policy evidence &amp; target margin comparison
                  </button>
                  {showPolicyEvidence && (
                    <Fields
                      values={{
                        'Policy ID': primaryBearing.margin_policy_id,
                        'Fixed margin %': `${primaryBearing.fixed_margin_pct}% of ${primaryBearing.margin_base}`,
                        'Entity net sales': money(primaryBearing.net_sales),
                        'Target fixed-margin EBIT': money(primaryBearing.target_fixed_profit),
                        'Standard TP adjustment': money(primaryBearing.standard_tp_adjustment),
                        'Authorized bearing entity': primaryBearing.bearing_entity,
                        'Applied to official bridge': primaryBearing.applied_to_bridge ? 'Yes (Scenario)' : 'No (Held separate)',
                      }}
                    />
                  )}
                  <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-100">
                    <button className={secondary} onClick={() => onNavigate('policies', 2)}>
                      Open TP Master Data
                    </button>
                    <button className={secondary} onClick={() => onNavigate('exceptions', 0)}>
                      Raise policy exception
                    </button>
                  </div>
                </div>
              ) : (
                <p className="text-[13px] text-slate-600">Standard variable margin policies apply across all entities.</p>
              )}
            </section>
          </div>
        </div>
      </div>
    );
  }

  // ============================================================================
  // TAB 3: PRODUCT ANALYSIS
  // ============================================================================
  const products: Row[] = prodData?.products || [];
  const filteredProds = prodSearch.trim()
    ? products.filter((p) => `${p.fg_ipc} ${p.product_name}`.toLowerCase().includes(prodSearch.toLowerCase()))
    : products;
  const selProd = prodData?.selected_product;
  const stages: Row[] = prodData?.journey_stages || [];
  const ctryProf: Row[] = prodData?.country_profitability || [];
  const grpProd = prodData?.group_product_summary || {};

  return (
    <div className="space-y-4">
      {/* Searchable Finished Product Selector */}
      <section className={panel}>
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <p className="text-[12px] font-semibold uppercase tracking-wider text-[#711c3a]">
              Product Analysis · {period}
            </p>
            <h2 className="mt-1 text-[26px] font-bold tracking-tight text-slate-900">
              {selProd?.product_name || 'Select a finished product'}
            </h2>
            <p className="mt-1 text-[14px] text-slate-600">
              {selProd
                ? `${selProd.fg_ipc} · External sales ${money(selProd.external_revenue)} (${selProd.qty} kg sold in ${selProd.selling_countries?.join(', ')})`
                : 'Select a finished product to trace profitability across countries.'}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            <input
              type="search"
              value={prodSearch}
              onChange={(e) => setProdSearch(e.target.value)}
              placeholder="Search finished product…"
              className="w-48 rounded-lg border border-stone-300 px-3 py-1.5"
            />
            <select
              aria-label="Select finished product"
              value={selectedFg}
              onChange={(e) => {
                setSelectedFg(e.target.value);
                saveState({ selectedFg: e.target.value });
                onSelectProduct?.(e.target.value);
              }}
              className="rounded-lg border border-stone-300 bg-white px-3 py-1.5 max-w-[280px]"
            >
              {filteredProds.map((p) => (
                <option key={p.fg_ipc} value={p.fg_ipc}>
                  {p.fg_ipc} · {p.product_name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Product Manufacturing Journey Flow */}
        {stages.length > 0 && (
          <div className="mt-4 pt-3 border-t border-stone-100">
            <span className="text-[12px] font-semibold text-slate-500 block mb-2">
              Product manufacturing journey
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {stages.map((st, idx) => (
                <React.Fragment key={`${st.country}-${st.entity_id}`}>
                  <div className="rounded-lg border border-stone-200 bg-stone-50 px-3 py-2 text-[13px]">
                    <span className="font-bold text-slate-900">{st.country}</span>
                    <span className="text-[12px] text-slate-600 block">{st.role}</span>
                  </div>
                  {idx < stages.length - 1 && <ArrowRight className="h-4 w-4 text-[#711c3a] shrink-0" />}
                </React.Fragment>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Profitability by Country */}
      {prodLoading ? (
        <section className={panel}>
          <p className="text-[14px] text-slate-600">Tracing product profitability across countries…</p>
        </section>
      ) : (
        <section className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <div>
              <h3 className="text-[18px] font-semibold text-slate-900">Profitability by country</h3>
              <p className="text-[12px] text-slate-500">
                Estimated product contribution (common operating expenses not allocated at SKU level). Click any country to inspect evidence.
              </p>
            </div>
            <div className="flex items-center gap-4 text-right">
              <div>
                <span className="text-[11px] text-slate-500 block">Group pre-tax profit</span>
                <span className="text-[20px] font-bold tabular-nums text-slate-900">
                  {compactMoney(grpProd.group_normalized_profit || 0)}
                </span>
              </div>
              <div>
                <span className="text-[11px] text-slate-500 block">Group net TP adjustment</span>
                <span className="text-[20px] font-bold tabular-nums text-emerald-800">
                  {signedExact(grpProd.group_net_tp_adjustment || 0)}
                </span>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
            {ctryProf.map((cp) => (
              <button
                key={`${cp.country}-${cp.entity_id}`}
                onClick={() => setCountryDrawer(cp)}
                className="text-left rounded-xl border border-stone-200 hover:border-[#711c3a] hover:bg-[#faf5f7] p-4 transition-colors space-y-2"
              >
                <div className="flex items-center justify-between">
                  <span className="text-[16px] font-bold text-slate-900">{cp.country}</span>
                  <span className="text-[11px] font-medium text-slate-500">{cp.entity_id}</span>
                </div>
                <p className="text-[12px] text-slate-600">{cp.role}</p>
                <p className="text-[12px] font-semibold text-[#711c3a]">
                  TP adjustment: {signedCompact(cp.tp_adjustment)}
                </p>
                <div className="grid grid-cols-2 gap-2 pt-2 border-t border-stone-100 text-[12px]">
                  <div>
                    <span className="text-slate-500 block">Reported</span>
                    <span className="font-bold tabular-nums text-slate-900">{compactMoney(cp.reported_profit)}</span>
                  </div>
                  <div>
                    <span className="text-slate-500 block">Normalized</span>
                    <span className="font-bold tabular-nums text-emerald-800">{compactMoney(cp.normalized_profit)}</span>
                  </div>
                </div>
              </button>
            ))}
          </div>

          <div className="flex flex-wrap gap-2 mt-4 pt-3 border-t border-stone-100">
            <button
              className={secondary}
              onClick={() => {
                if (selProd?.fg_ipc) onSelectProduct?.(selProd.fg_ipc);
                onNavigate('impact', 1);
              }}
            >
              <GitBranch className="h-4 w-4 inline mr-1" /> Open BOM Explorer
            </button>
            <button className={secondary} onClick={() => onNavigate('variance', 1)}>
              Manufacturing Variance
            </button>
            <button className={secondary} onClick={() => onNavigate('cogs', 0)}>
              Standard COGS
            </button>
          </div>
        </section>
      )}

      {/* Contextual Country Detail Drawer */}
      {countryDrawer && (
        <Drawer
          title={`${countryDrawer.country} · ${countryDrawer.entity_id} (${selProd?.fg_ipc})`}
          close={() => setCountryDrawer(null)}
        >
          <div className="space-y-4 text-[13px]">
            <p className="text-slate-600">{countryDrawer.estimation_note}</p>
            <Fields
              values={{
                'Entity & Plant': `${countryDrawer.entity_id} · ${countryDrawer.plant_id}`,
                'Journey role': countryDrawer.role,
                'External revenue': money(countryDrawer.external_revenue),
                'Intercompany revenue': money(countryDrawer.intercompany_revenue),
                'Manufacturing / COGS cost': money(countryDrawer.manufacturing_cost),
                'Logistics & duties': money(countryDrawer.logistics_duties),
                'Reported product contribution': money(countryDrawer.reported_profit),
                'TP adjustment': signedExact(countryDrawer.tp_adjustment),
                'Normalized product contribution': money(countryDrawer.normalized_profit),
              }}
            />
            {countryDrawer.materials?.length > 0 && (
              <div>
                <h4 className="font-semibold text-slate-900 mb-1">Materials in stage</h4>
                <ul className="list-disc pl-5 text-slate-700 space-y-0.5">
                  {countryDrawer.materials.map((m: string) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </div>
            )}
            <Fields
              values={{
                'Supporting orders': (countryDrawer.supporting_orders || []).join(', ') || '—',
                'Supporting billings': (countryDrawer.supporting_billings || []).join(', ') || '—',
              }}
            />
            <div className="flex flex-wrap gap-2 pt-2 border-t border-stone-200">
              <button className={primary} onClick={() => onNavigate('impact', 1)}>
                Trace BOM &amp; Flow
              </button>
              <button className={secondary} onClick={() => onNavigate('exceptions', 0)}>
                Raise exception
              </button>
            </div>
          </div>
        </Drawer>
      )}
    </div>
  );
}
