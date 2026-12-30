import React, { useEffect, useState } from 'react';
import { ArrowRight, GitBranch, Layers, Search, ShieldCheck } from 'lucide-react';
import { ProductNetworkCanvas } from '../../components/ProductNetworkCanvas';
import { v1Api } from '../../services/v1Api';

export function TransferPricingIntelligenceScreen({ tabIndex, ipc = "", record, at }: { record?:any;at?:string;tabIndex: number; ipc?:string }) {
  const [data, setData] = useState<any>(null);
  const [matFilter, setMatFilter] = useState(ipc);
  const [isoResult, setIsoResult] = useState<any>(null);
  const [precResult, setPrecResult] = useState<any>(null);
  const [msg, setMsg] = useState<string | null>(null);

  const [newRule, setNewRule] = useState({
    precedence_level: 1,
    material_id: 'DEMO-RM-001',
    material_group: 'CITRUS',
    supplying_entity: 'DEMO-E-NL',
    receiving_entity: 'DEMO-E-ID',
    supplying_plant: 'DEMO-P-NL1',
    receiving_plant: 'DEMO-P-ID1',
    markup_pct: '0.25',
    unit_price: '150.00',
    effective_from: '2025-07-01',
    effective_to: '2025-12-31',
  });

  const load = () => {
    v1Api.masterIntercompany(matFilter || undefined).then(setData).catch((e) => setMsg(e.message));
  };
  useEffect(load, []);

  const runIsolation = async () => {
    const out = await v1Api.isolateAffected({
      revised_seller_entity: record?.seller_entity||'DEMO-E-NL',
      material_id: matFilter || 'DEMO-RM-001',
      revised_markup_version_id: record?.markup_version_id||'',
    });
    setIsoResult(out);
  };

  const runPrecedence = async () => {
    const out = await v1Api.resolvePrecedence({
      material_id: matFilter||'DEMO-RM-001',
      material_group: record?.pricing_group||'05',
      supplying_entity: record?.seller_entity||'DEMO-E-NL',
      receiving_entity: record?.buyer_entity||'DEMO-E-ID',
      as_of_date: record?.posting_date||(at?at+'-01':'2025-06-15'),
    });
    setPrecResult(out);
  };

  const propose = async () => {
    setMsg(null);
    try {
      await v1Api.proposeRule(newRule);
      setMsg('Proposed new effective-dated TP rule (PENDING_APPROVAL). Note: same user cannot self-approve.');
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  const review = async (ruleId: string, decision: string) => {
    setMsg(null);
    try {
      await v1Api.reviewRule(ruleId, decision, 'Reviewed in UI');
      load();
    } catch (e: any) {
      setMsg(e.message);
    }
  };

  if (!data) return <div className="rounded-lg border border-line bg-white p-6 text-sm text-muted">Loading C2 Intercompany Master...</div>;

  return (
    <div className="space-y-5">
      {msg && <div className="rounded-md border border-amber-border bg-amber-bg px-4 py-2.5 text-sm text-amber-dark">{msg}</div>}

      {tabIndex === 0 && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-line bg-white p-4">
            <input
              value={matFilter}
              onChange={(e) => setMatFilter(e.target.value)}
              placeholder="Filter material IPC (e.g. DEMO-RM-001)"
              className="min-h-10 rounded-md border border-line px-3 text-sm"
            />
            <button type="button" onClick={load} className="rounded-md bg-navy px-4 py-2 text-sm font-semibold text-white">
              Filter Versions
            </button>
            <span className="text-xs text-muted">Showing {data.detected_changes.length} D12 versions · {data.intercompany_lanes.length} IC lanes</span>
          </div>

          <div className="rounded-lg border border-line bg-white p-4">
            <h3 className="mb-3 text-sm font-semibold text-navy">Effective-Dated Markup Revisions & Detected Shifts</h3>
            <div className="max-h-72 overflow-auto">
              <table className="w-full text-left text-xs">
                <thead className="sticky top-0 bg-subtle text-muted">
                  <tr>
                    <th className="px-3 py-2">Version ID</th>
                    <th className="px-3 py-2">IPC</th>
                    <th className="px-3 py-2">Seller → Buyer</th>
                    <th className="px-3 py-2 text-right">Prev Markup</th>
                    <th className="px-3 py-2 text-right">Curr Markup</th>
                    <th className="px-3 py-2">Validity</th>
                    <th className="px-3 py-2">Status</th>
                    <th className="px-3 py-2">Changes Detected</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line tabular-nums">
                  {data.detected_changes.slice(0, 60).map((v: any) => (
                    <tr key={v.markup_version_id} className="hover:bg-subtle">
                      <td className="px-3 py-2 font-mono font-semibold text-navy">{v.markup_version_id}</td>
                      <td className="px-3 py-2">{v.ipc}</td>
                      <td className="px-3 py-2">{v.seller_entity} → {v.buyer_entity}</td>
                      <td className="px-3 py-2 text-right">{v.previous_markup_pct}%</td>
                      <td className="px-3 py-2 text-right font-semibold text-amber-dark">{v.current_markup_pct}%</td>
                      <td className="px-3 py-2 font-mono">{v.valid_from}..{v.valid_to}</td>
                      <td className="px-3 py-2 text-teal-dark font-semibold">{v.approval_status}</td>
                      <td className="px-3 py-2">{v.change_types.join(', ')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tabIndex === 1 && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">Affected Transaction Isolation (H01 / G11)</h3>
            <p className="text-xs text-muted">Proves NL revision only affects NL IC receipts; US and external suppliers remain untouched.</p>
            <button type="button" onClick={runIsolation} className="rounded-md bg-teal px-4 py-2 text-sm font-semibold text-white">
              Run Supplier Lane Isolation Check
            </button>
            {isoResult && (
              <div className="space-y-2 text-xs">
                <div className="font-semibold text-navy">
                  Affected: {isoResult.affected_count} · Isolated Unaffected: {isoResult.unaffected_count}
                </div>
                <pre className="max-h-60 overflow-auto rounded border border-line bg-subtle p-3 font-mono">
                  {JSON.stringify({ affected: isoResult.affected_transactions.slice(0, 5), unaffected: isoResult.unaffected_transactions.slice(0, 5) }, null, 2)}
                </pre>
              </div>
            )}
          </div>

          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">Rule Precedence Engine (Material &gt; Group &gt; Fallback)</h3>
            <p className="text-xs text-muted">Flags ties at the same precedence level for Tax Approver resolution.</p>
            <button type="button" onClick={runPrecedence} className="rounded-md bg-navy px-4 py-2 text-sm font-semibold text-white">
              Resolve DEMO-RM-001 (NL → ID)
            </button>
            {precResult && (
              <pre className="max-h-60 overflow-auto rounded border border-line bg-subtle p-3 font-mono text-xs">
                {JSON.stringify(precResult, null, 2)}
              </pre>
            )}
          </div>
        </div>
      )}

      {tabIndex === 2 && (
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">Propose Effective-Dated TP Rule</h3>
            <div className="grid grid-cols-2 gap-3 text-xs">
              <div>
                <label className="text-muted">Material IPC</label>
                <input value={newRule.material_id} onChange={(e) => setNewRule({ ...newRule, material_id: e.target.value })} className="mt-1 w-full rounded border border-line px-2 py-1.5" />
              </div>
              <div>
                <label className="text-muted">Precedence (1/2/3)</label>
                <input type="number" value={newRule.precedence_level} onChange={(e) => setNewRule({ ...newRule, precedence_level: Number(e.target.value) })} className="mt-1 w-full rounded border border-line px-2 py-1.5" />
              </div>
              <div>
                <label className="text-muted">Markup Fraction (0.25 = 25%)</label>
                <input value={newRule.markup_pct} onChange={(e) => setNewRule({ ...newRule, markup_pct: e.target.value })} className="mt-1 w-full rounded border border-line px-2 py-1.5" />
              </div>
              <div>
                <label className="text-muted">Unit Price (USD)</label>
                <input value={newRule.unit_price} onChange={(e) => setNewRule({ ...newRule, unit_price: e.target.value })} className="mt-1 w-full rounded border border-line px-2 py-1.5" />
              </div>
            </div>
            <button type="button" onClick={propose} className="rounded-md bg-navy px-4 py-2 text-sm font-semibold text-white">
              Submit Proposal
            </button>
          </div>

          <div className="rounded-lg border border-line bg-white p-5 space-y-3">
            <h3 className="text-sm font-semibold text-navy">Custom Rule Change History & RBAC Approval</h3>
            <div className="space-y-2 max-h-72 overflow-auto">
              {(data.custom_rules || []).map((r: any) => (
                <div key={r.rule_id} className="rounded border border-line bg-subtle p-3 text-xs">
                  <div className="flex items-center justify-between font-semibold text-navy">
                    <span>{r.rule_id} · {r.material_id} ({r.supplying_entity}→{r.receiving_entity})</span>
                    <span>{r.approval_status}</span>
                  </div>
                  <div className="mt-1 text-muted">
                    Markup: {r.markup_pct} · Price: ${r.unit_price} · Submitted by: {r.submitted_by}
                  </div>
                  {r.approval_status === 'PENDING_APPROVAL' && (
                    <div className="mt-2 flex gap-2">
                      <button type="button" onClick={() => review(r.rule_id, 'APPROVED')} className="rounded bg-teal px-2.5 py-1 text-white">
                        Approve
                      </button>
                      <button type="button" onClick={() => review(r.rule_id, 'REJECTED')} className="rounded bg-danger px-2.5 py-1 text-white">
                        Reject
                      </button>
                    </div>
                  )}
                </div>
              ))}
              {!(data.custom_rules || []).length && <div className="text-xs text-muted">No proposed overrides yet. Submit one on the left, then switch Role to Tax Approver to approve!</div>}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export function ProductFlowExplorerScreen({ tabIndex, ipc, batch }: { tabIndex: number; ipc?:string; batch?:string }) {
  const [materialId, setMaterialId] = useState(ipc || 'DEMO-RM-001');
  const [materialsCatalog, setMaterialsCatalog] = useState<Array<{ ipc: string; material_description: string; material_type: string; plants: string[] }>>([]);
  const [direction, setDirection] = useState<'forward' | 'backward'>('forward');
  const [relMode, setRelMode] = useState<'ALL' | 'ACTUAL_ONLY' | 'PLANNED_ONLY'>('ALL');
  const [maxDepth, setMaxDepth] = useState(6);
  const [trace, setTrace] = useState<any>(null);
  const [bomRes, setBomRes] = useState<any>(null);
  const [bomParentIpc, setBomParentIpc] = useState(ipc?.includes('-FG-')?ipc:'DEMO-FG-001');
  const [bomPlantId, setBomPlantId] = useState('DEMO-P-TH1');
  const [batchRes, setBatchRes] = useState<any>(null);
  const [batchId, setBatchId] = useState(batch || 'DEMO-B-0000002');
  const [err, setErr] = useState<string | null>(null);

  const runTrace = async (targetMat?: string) => {
    setErr(null);
    try {
      const out = await v1Api.lineageTrace({
        material_id: targetMat ?? materialId,
        direction,
        relationship_mode: relMode,
        max_depth: maxDepth,
      });
      setTrace(out);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  useEffect(() => {
    v1Api.masterMaterials().then((r) => setMaterialsCatalog(r.materials || [])).catch(() => {});
    runTrace();
  }, []);

  const runBom = async () => {
    setErr(null);
    try {
      const out = await v1Api.bomExplode({
        parent_ipc: bomParentIpc,
        plant_id: bomPlantId,
        target_qty: '100',
        target_uom: 'KG',
      });
      setBomRes(out);
    } catch (e: any) {
      setErr(e.message);
    }
  };

  const runBatch = async () => {
    setErr(null);
    try {
      setBatchRes(await v1Api.batchGenealogy(batchId));
    } catch (e: any) {
      setErr(e.message);
    }
  };

  return (
    <div className="space-y-5">
      {err && <div className="rounded-md border border-danger-border bg-danger-bg px-4 py-2 text-sm text-danger">{err}</div>}

      {tabIndex === 0 && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-end gap-3 rounded-lg border border-line bg-white p-4">
            <div>
              <label className="mb-1 block text-xs text-muted">Material IPC ({materialsCatalog.length || 'D15'} master catalog)</label>
              <div className="flex gap-1.5">
                <select value={materialId} onChange={(e) => setMaterialId(e.target.value)} className="min-h-10 rounded border border-line px-3 text-sm">
                  {(materialsCatalog.length > 0
                    ? materialsCatalog
                    : [
                        { ipc: 'DEMO-RM-001', material_description: 'Citrus Oil RM', material_type: 'RM' },
                        { ipc: 'DEMO-RM-013', material_description: 'Citrus Essence RM-013', material_type: 'RM' },
                        { ipc: 'DEMO-SEMI-001', material_description: 'Intermediate', material_type: 'SEMI' },
                        { ipc: 'DEMO-FG-001', material_description: 'Finished Flavor', material_type: 'FG' },
                      ]
                  ).map((m) => (
                    <option key={m.ipc} value={m.ipc}>
                      {m.ipc} ({m.material_type}: {m.material_description})
                    </option>
                  ))}
                </select>
                <input
                  value={materialId}
                  onChange={(e) => setMaterialId(e.target.value)}
                  placeholder="Or type IPC e.g. DEMO-RM-013"
                  className="min-h-10 w-36 rounded border border-line px-2.5 font-mono text-xs"
                />
              </div>
            </div>
            <div>
              <label className="mb-1 block text-xs text-muted">Direction</label>
              <select value={direction} onChange={(e) => setDirection(e.target.value as any)} className="min-h-10 rounded border border-line px-3 text-sm">
                <option value="forward">Forward (RM → FG & Markets)</option>
                <option value="backward">Backward (FG → Root RMs)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-muted">Evidence Mode</label>
              <select value={relMode} onChange={(e) => setRelMode(e.target.value as any)} className="min-h-10 rounded border border-line px-3 text-sm">
                <option value="ALL">All (Confirmed + Planned BOM)</option>
                <option value="ACTUAL_ONLY">Actual Transactions Only (CONFIRMED)</option>
                <option value="PLANNED_ONLY">Planned BOM Only (POTENTIAL)</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-muted">Max Depth</label>
              <input type="number" min={1} max={12} value={maxDepth} onChange={(e) => setMaxDepth(Number(e.target.value))} className="min-h-10 w-20 rounded border border-line px-2 text-sm" />
            </div>
            <button type="button" onClick={() => runTrace()} className="inline-flex min-h-10 items-center gap-1.5 rounded-md bg-navy px-4 text-sm font-semibold text-white">
              <Search className="size-4" /> Trace Graph
            </button>
          </div>

          {trace && (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-5">
                <div className="rounded border border-line bg-white p-3">
                  <div className="text-xs text-muted">Nodes</div>
                  <div className="text-xl font-bold text-navy">{trace.summary.total_nodes}</div>
                </div>
                <div className="rounded border border-line bg-white p-3">
                  <div className="text-xs text-muted">Max Mfg Stages</div>
                  <div className="text-xl font-bold text-teal">{trace.summary.max_mfg_stages}</div>
                </div>
                <div className="rounded border border-line bg-white p-3">
                  <div className="text-xs text-muted">Confirmed vs Potential</div>
                  <div className="text-sm font-bold text-navy">{trace.summary.confirmed_edges} / {trace.summary.potential_edges}</div>
                </div>
                <div className="rounded border border-line bg-white p-3">
                  <div className="text-xs text-muted">Countries Connected</div>
                  <div className="text-sm font-bold text-navy">{(trace.summary.countries || []).join(', ')}</div>
                </div>
                <div className="min-w-0 rounded border border-line bg-white p-3">
                  <div className="text-xs text-muted">Trace Granularity</div>
                  <div className="break-words text-xs font-semibold text-amber-dark">{trace.granularity.replaceAll('_', ' ')}</div>
                </div>
              </div>

              {/* Exact Figma Product Network SVG Canvas */}
              <ProductNetworkCanvas
                nodes={trace.nodes || []}
                edges={trace.edges || []}
                materialId={trace.material_id}
                periodLabel={trace.period === 'ALL' ? 'Full Period' : trace.period}
                relationshipMode={trace.relationship_mode || relMode}
              />

              {/* Source-Backed Edges */}
              <div className="rounded-lg border border-line bg-white p-4">
                <h4 className="mb-2 text-xs font-semibold uppercase text-muted">Traversed Relationship Edges & Source Evidence ({trace.total_edges_found})</h4>
                <div className="max-h-64 overflow-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="sticky top-0 bg-subtle text-muted">
                      <tr>
                        <th className="px-3 py-2">From</th>
                        <th className="px-3 py-2">Relationship</th>
                        <th className="px-3 py-2">To</th>
                        <th className="px-3 py-2 text-right">Qty</th>
                        <th className="px-3 py-2">Quality</th>
                        <th className="px-3 py-2">Source Record</th>
                        <th className="px-3 py-2">Date</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-line">
                      {(trace.edges || []).slice(0, 80).map((e: any, idx: number) => (
                        <tr key={idx}>
                          <td className="px-3 py-1.5 font-mono">{e.source}</td>
                          <td className="px-3 py-1.5 font-semibold text-teal-dark">{e.relationship}</td>
                          <td className="px-3 py-1.5 font-mono">{e.target}</td>
                          <td className="px-3 py-1.5 text-right font-mono">{e.quantity} {e.uom}</td>
                          <td className="px-3 py-1.5">{e.evidence_quality}</td>
                          <td className="px-3 py-1.5 font-mono text-navy">{e.source_record_id}</td>
                          <td className="px-3 py-1.5">{e.transaction_date}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {tabIndex === 1 && (
        <div className="rounded-lg border border-line bg-white p-5 space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="text-sm font-semibold text-navy">Multi-Level Decimal BOM Explosion (D06 + E02 + Yield/Scrap)</h3>
              <p className="text-xs text-muted">Includes strict cycle guard rejecting I06 circular BOM definitions.</p>
            </div>
            <button type="button" onClick={runBom} className="rounded-md bg-teal px-4 py-2 text-sm font-semibold text-white">
              Explode 100 KG DEMO-FG-001 @ DEMO-P-TH1
            </button>
          </div>
          {bomRes && (
            <pre className="max-h-80 overflow-auto rounded border border-line bg-subtle p-4 font-mono text-xs text-navy">
              {JSON.stringify(bomRes, null, 2)}
            </pre>
          )}
        </div>
      )}

      {tabIndex === 2 && (
        <div className="rounded-lg border border-line bg-white p-5 space-y-4">
          <div className="flex gap-2">
            <input value={batchId} onChange={(e) => setBatchId(e.target.value)} className="min-h-10 rounded border border-line px-3 font-mono text-sm" />
            <button type="button" onClick={runBatch} className="rounded-md bg-navy px-4 py-2 text-sm font-semibold text-white">
              Trace Batch Genealogy
            </button>
          </div>
          {batchRes && (
            <pre className="max-h-80 overflow-auto rounded border border-line bg-subtle p-4 font-mono text-xs text-navy">
              {JSON.stringify(batchRes, null, 2)}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
