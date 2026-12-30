import React, { useEffect, useState } from 'react';
import { CheckCircle2, Gauge, Layers, Package, Truck } from 'lucide-react';
import {
  AiRecommendationCard,
  CrossRoleWorkflowBoard,
  ExpandableEvidence,
  KpiStrip4,
  PageHeaderCard,
  ProactiveTriggersSection,
} from '../../components/ui/DecisionPrimitives';
import { ActorProfile, v1Api } from '../../services/v1Api';
import { ProductFlowExplorerScreen } from '../v1/MasterAndFlowScreens';
import { InventoryIntelligenceScreen } from '../v1/InventoryAndCountryScreens';

export function SupplyChainOverviewScreen({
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
      v1Api.supplyChainOverview(period, country),
      v1Api.workflowTriggers(period, country),
      v1Api.workflowItems(period),
    ])
      .then(([sc, tr, wf]) => {
        setData(sc);
        setTriggers(tr.triggers || []);
        setWorkflows(wf.items || []);
      })
      .catch((e) => setErr(e.message));
  };
  useEffect(load, [period, country]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Supply Chain operational overview...</div>;

  const s = data.summary || {};

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Operational & Network Visibility"
        title="Supply Chain Workspace"
        whatPageIsAbout={`Monitors ${s.bom_relationships ?? 0} BOM relationships, ${s.active_lanes_evaluated ?? 0} intercompany shipping lanes, and GIT cutoffs for ${period}.`}
        whyMattersToRole="You confirm physical product movement, plant yield/qualification, and stock depletion so Finance & Tax do not model infeasible routes or premature COGS shifts."
        primaryActionLabel="Inspect Constrained Lanes"
        onPrimaryAction={() => onNavigate('capacity')}
        statusBadge={{
          label: (s.constrained_or_unqualified_lanes || 0) > 0 ? `${s.constrained_or_unqualified_lanes} Lane Constraints` : 'All Lanes Qualified',
          tone: (s.constrained_or_unqualified_lanes || 0) > 0 ? 'amber' : 'ok',
        }}
      />

      <KpiStrip4
        items={[
          { label: 'Active Shipping Lanes', value: String(s.active_lanes_evaluated ?? 0), subtitle: 'Intercompany plant-to-plant routes' },
          {
            label: 'Constrained / Unqualified',
            value: String(s.constrained_or_unqualified_lanes ?? 0),
            tone: (s.constrained_or_unqualified_lanes || 0) > 0 ? 'amber' : 'ok',
            subtitle: 'Qualification, capacity, or service alerts',
          },
          { label: 'Open GIT Shipments', value: String(s.open_git_shipments ?? 0), subtitle: `Unreceived cut-off transit lines in ${period}`, tone: 'amber' },
          { label: 'Multi-Level BOM Edges', value: String(s.bom_relationships ?? 0), subtitle: `${s.demand_forecast_lines ?? 0} demand plan rows` },
        ]}
      />

      <AiRecommendationCard
        finding={`${s.open_git_shipments ?? 0} in-transit shipments cross cutoff in ${period}, and ${s.constrained_or_unqualified_lanes ?? 0} route(s) carry qualification or service constraints.`}
        significance="Physical stock depletion and lane capacity dictate when Finance can transition COGS normalization to Phase 2 and which alternative routes are operationally feasible."
        recommendation="Validate Workflow B inventory depletion confirmation and confirm Workflow C operational constraints below."
        confidenceNote={data.scope_note}
        onAskAi={onOpenAi}
      />

      <ProactiveTriggersSection triggers={triggers} onNavigate={onNavigate} />

      <CrossRoleWorkflowBoard actor={actor} workflows={workflows} onUpdated={load} />
    </div>
  );
}

export function BomTraceabilityScreen({ period, country }: { period: string; country: string }) {
  const [data, setData] = useState<any>(null);
  const [cov, setCov] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.supplyChainOverview(period, country).then(setData).catch((e) => setErr(e.message));
    v1Api.lineageCoverage(period).then(setCov).catch(() => {});
  }, [period, country]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Material & BOM Traceability...</div>;

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Understand · Multi-Level Manufacturing"
        title="Material & BOM Traceability"
        whatPageIsAbout="Multi-level Bills of Materials (D06), process order yields, and planned vs. actual input consumption (D03)."
        whyMattersToRole="Explains how raw materials transform across plants and distinguishes BOM structure differences from physical usage variances."
      />

      {cov && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-white px-5 py-3.5 text-xs">
          <div className="font-semibold text-navy">
            R23 End-to-End Traceability Coverage: <span className="text-teal">{cov.trace_coverage_pct}%</span>{' '}
            <span className="font-normal text-muted">(Target {cov.coverage_target_pct}%)</span>
          </div>
          <div className="flex flex-wrap gap-3 tabular-nums text-muted">
            <span>Traced TP Value: <strong className="text-ink">${Number(cov.traced_tp_value_usd || 0).toLocaleString()}</strong></span>
            <span>Unexplained Remainder: <strong className={Number(cov.unexplained_amount_usd || 0) > 0 ? 'text-amber-dark' : 'text-ok'}>${Number(cov.unexplained_amount_usd || 0).toLocaleString()}</strong></span>
            <span>Root RMs Traced: <strong className="text-ink">{cov.distinct_root_rms_traced}</strong></span>
          </div>
        </div>
      )}

      <div className="rounded-xl border border-line bg-white p-5">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <Layers className="size-4" /> Multi-Level BOM Structure & Yield (D06)
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-line text-[11px] font-semibold uppercase text-muted">
                <th className="py-2 pr-3">BOM ID</th>
                <th className="py-2 pr-3">Rev / Alt</th>
                <th className="py-2 pr-3">Plant</th>
                <th className="py-2 pr-3">Component → Output Product</th>
                <th className="py-2 pr-3">Qty Ratio</th>
                <th className="py-2 pr-3">Yield / Scrap</th>
                <th className="py-2">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {(data.bom_edges || []).slice(0, 20).map((b: any, i: number) => (
                <tr key={`${b.bom_id}-${b.revision}-${b.alternative || 'A'}-${b.child_ipc}-${i}`} className="hover:bg-subtle/50">
                  <td className="py-2 pr-3 font-mono font-semibold text-navy">{b.bom_id}</td>
                  <td className="py-2 pr-3 font-mono text-[11px] text-muted">{b.revision} / {b.alternative || 'A'}</td>
                  <td className="py-2 pr-3 font-mono">{b.plant_id}</td>
                  <td className="py-2 pr-3 font-mono">
                    {b.child_ipc} → {b.parent_ipc}
                  </td>
                  <td className="py-2 pr-3">
                    {b.child_qty} {b.child_uom} per {b.parent_batch_qty} {b.parent_uom}
                  </td>
                  <td className="py-2 pr-3 font-mono">
                    {(Number(b.yield_fraction || 1) * 100).toFixed(1)}% / {(Number(b.scrap_fraction || 0) * 100).toFixed(1)}%
                  </td>
                  <td className="py-2">
                    <span className="rounded-full border border-line bg-subtle px-2 py-0.5 text-[10px] font-semibold">{b.status}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <ExpandableEvidence title="Interactive Multi-Level BOM Explorer & Process Order Consumption" subtitle="Inspect graph paths and actual order quantities (D03)">
        <ProductFlowExplorerScreen tabIndex={1} />
      </ExpandableEvidence>
    </div>
  );
}

export function SupplyChainInventoryScreen({
  period,
  country,
  inventoryMethod,
  setInventoryMethod,
}: {
  period: string;
  country: string;
  inventoryMethod: string;
  setInventoryMethod: (m: string) => void;
}) {
  const [data, setData] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.supplyChainOverview(period, country).then(setData).catch((e) => setErr(e.message));
  }, [period, country]);

  const confirmDepletionHandoff = async (row: any) => {
    try {
      const wf = await v1Api.workflowHandoff({
        workflow_type: 'WORKFLOW_B',
        title: `Stock Depletion Confirmed: ${row.scope_ipc} at ${row.entity_id}`,
        target_role: 'Finance Controller',
        period,
        country: 'ALL',
        material_id: row.scope_ipc,
        summary: `Supply Chain confirmed old-stock share at ${(Number(row.old_stock_share || 0) * 100).toFixed(1)}% (${row.turnover_days}d turnover). Ready for Finance COGS Phase transition review.`,
      });
      setMsg(`Handed off depletion confirmation ${wf.workflow_id} to Finance Controller.`);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Investigate · Inventory & Transit Timing"
        title="Inventory Depletion & Goods-in-Transit"
        whatPageIsAbout="Tracks physical warehouse stock depletion against phase thresholds and unreceived intercompany shipments."
        whyMattersToRole="Operational receipt timing and physical stock drawdowns determine when Finance transitions COGS normalization models."
      />

      {msg && (
        <div className="flex items-center gap-2 rounded-lg border border-ok-border bg-ok-bg p-3 text-xs font-medium text-ok">
          <CheckCircle2 className="size-4" /> {msg}
        </div>
      )}
      {err && <div className="rounded-xl border border-danger-border bg-danger-bg p-4 text-xs text-danger">{err}</div>}

      {data && (
        <div className="rounded-xl border border-line bg-white p-5">
          <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
            <Package className="size-4" /> Legacy Stock Depletion & Workflow B Handoff (E07)
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-line text-[11px] font-semibold uppercase text-muted">
                  <th className="py-2 pr-3">Entity · Material</th>
                  <th className="py-2 pr-3">Month</th>
                  <th className="py-2 pr-3">Old Stock %</th>
                  <th className="py-2 pr-3">Turnover Days</th>
                  <th className="py-2 pr-3">Recommended</th>
                  <th className="py-2">Handoff to Finance</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {(data.phase_depletion || []).slice(0, 10).map((p: any) => (
                  <tr key={p.phase_id} className="hover:bg-subtle/50">
                    <td className="py-2 pr-3 font-mono font-semibold text-navy">
                      {p.entity_id} · {p.scope_ipc}
                    </td>
                    <td className="py-2 pr-3">{p.month}</td>
                    <td className="py-2 pr-3 font-mono">{(Number(p.old_stock_share || 0) * 100).toFixed(1)}%</td>
                    <td className="py-2 pr-3 font-mono">{p.turnover_days} d</td>
                    <td className="py-2 pr-3 font-semibold">{p.recommended_phase}</td>
                    <td className="py-2">
                      <button
                        type="button"
                        onClick={() => confirmDepletionHandoff(p)}
                        className="rounded border border-navy px-2.5 py-1 text-[11px] font-semibold text-navy hover:bg-subtle"
                      >
                        Confirm & Notify Finance
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ExpandableEvidence title="Full Stock-on-Hand Layers & In-Transit Shipments" subtitle="Inspect detailed batch cost layers and shipping milestones">
        <InventoryIntelligenceScreen
          period={period}
          inventoryMethod={inventoryMethod}
          setInventoryMethod={setInventoryMethod}
          onExplain={() => {}}
          tabIndex={0}
        />
      </ExpandableEvidence>
    </div>
  );
}

export function CapacityConstraintsScreen({ period, country }: { period: string; country: string }) {
  const [data, setData] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.supplyChainOverview(period, country).then(setData).catch((e) => setErr(e.message));
  }, [period, country]);

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Plant Capacity & Constraints...</div>;

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Investigate · Operational Constraints"
        title="Plant Capacity, Qualification & Service Constraints"
        whatPageIsAbout="Evaluates shipping lanes and manufacturing plants (D28_supply_constraint) for capacity caps, qualification status, and service reliability."
        whyMattersToRole="Prevents shifting production or sourcing to routes that lack qualification, sufficient capacity, or lead-time headroom."
      />
      <div className="rounded-xl border border-line bg-white p-5">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <Gauge className="size-4" /> Lane Qualification & Capacity Matrix (D28)
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-line text-[11px] font-semibold uppercase text-muted">
                <th className="py-2 pr-3">Constraint ID</th>
                <th className="py-2 pr-3">Lane (From → To)</th>
                <th className="py-2 pr-3">Material</th>
                <th className="py-2 pr-3">Capacity</th>
                <th className="py-2 pr-3">Lead Time</th>
                <th className="py-2 pr-3">Service %</th>
                <th className="py-2">Qualified / Compliance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {(data.constraints || []).map((c: any) => {
                const isQual = ['y', 'yes', 'true', '1'].includes(String(c.qualified || '').trim().toLowerCase());
                const isComp = ['compliant', 'approved'].includes(String(c.compliance_status || '').trim().toLowerCase());
                const ok = isQual && isComp;
                return (
                  <tr key={c.constraint_id} className="hover:bg-subtle/50">
                    <td className="py-2 pr-3 font-mono font-semibold text-navy">{c.constraint_id}</td>
                    <td className="py-2 pr-3 font-mono">
                      {c.from_plant} → {c.to_plant}
                    </td>
                    <td className="py-2 pr-3 font-mono">{c.ipc}</td>
                    <td className="py-2 pr-3 font-mono">
                      {Number(c.capacity_qty || 0).toLocaleString()} {c.capacity_uom}
                    </td>
                    <td className="py-2 pr-3">{c.lead_days} d</td>
                    <td className="py-2 pr-3 font-mono">{(Number(c.service_fraction || 0) * 100).toFixed(1)}%</td>
                    <td className="py-2">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                          ok ? 'border-ok-border bg-ok-bg text-ok' : 'border-amber-border bg-amber-bg text-amber'
                        }`}
                      >
                        {isQual ? 'Qualified' : 'Unqualified'} · {c.compliance_status}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export function LandedCostScreen({ period, country }: { period: string; country: string }) {
  const [data, setData] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    v1Api.supplyChainOverview(period, country).then(setData).catch((e) => setErr(e.message));
  }, [period, country]);

  const submitRouteReview = async (c: any) => {
    try {
      const wf = await v1Api.workflowHandoff({
        workflow_type: 'WORKFLOW_C',
        title: `Route Feasibility Submitted: ${c.from_plant} -> ${c.to_plant} (${c.ipc})`,
        target_role: 'Transfer Pricing / Tax Specialist',
        period,
        country: 'ALL',
        material_id: c.ipc,
        summary: `Supply Chain confirmed operational cost ${c.cost_per_unit} ${c.currency}/unit & lead time ${c.lead_days}d for ${c.constraint_id}; routing to Tax for customs & arm's-length sign-off.`,
      });
      setMsg(`Submitted Workflow C review ${wf.workflow_id} to Tax Specialist.`);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  if (err) return <div className="rounded-xl border border-danger-border bg-danger-bg p-5 text-sm text-danger">{err}</div>;
  if (!data) return <div className="rounded-xl border border-line bg-white p-6 text-sm text-muted">Loading Logistics & Landed Cost...</div>;

  return (
    <div className="space-y-5">
      <PageHeaderCard
        eyebrow="Investigate · Total Landed Economics"
        title="Logistics & Landed Cost Comparison"
        whatPageIsAbout="Compares lane conversion, freight unit costs, and transit exposure across active shipments to evaluate alternative sourcing trade-offs."
        whyMattersToRole="Lower plant conversion costs can be offset by higher logistics, customs duties, and tax rates—requiring joint operational and tax review."
      />
      {msg && (
        <div className="flex items-center gap-2 rounded-lg border border-ok-border bg-ok-bg p-3 text-xs font-medium text-ok">
          <CheckCircle2 className="size-4" /> {msg}
        </div>
      )}
      <div className="rounded-xl border border-line bg-white p-5">
        <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold text-navy">
          <Truck className="size-4" /> Lane Unit Cost & Transit Benchmarks
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-line text-[11px] font-semibold uppercase text-muted">
                <th className="py-2 pr-3">Route</th>
                <th className="py-2 pr-3">Material</th>
                <th className="py-2 pr-3">Cost / Unit</th>
                <th className="py-2 pr-3">Lead Days</th>
                <th className="py-2">Workflow C Handoff</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {(data.constraints || []).map((c: any) => (
                <tr key={c.constraint_id} className="hover:bg-subtle/50">
                  <td className="py-2 pr-3 font-mono font-semibold text-navy">
                    {c.from_plant} → {c.to_plant}
                  </td>
                  <td className="py-2 pr-3 font-mono">{c.ipc}</td>
                  <td className="py-2 pr-3 font-mono">
                    {Number(c.cost_per_unit || 0).toFixed(2)} {c.currency}
                  </td>
                  <td className="py-2 pr-3">{c.lead_days} days</td>
                  <td className="py-2">
                    <button
                      type="button"
                      onClick={() => submitRouteReview(c)}
                      className="rounded border border-navy px-2.5 py-1 text-[11px] font-semibold text-navy hover:bg-subtle"
                    >
                      Propose Flow Review (Workflow C)
                    </button>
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
