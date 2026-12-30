import React, { useMemo, useState } from 'react';
import { Box, ChevronLeft, ChevronRight, Factory, Minus, Plus, RotateCcw, Users } from 'lucide-react';

const COUNTRY_NAMES: Record<string, string> = {
  NL: 'Netherlands',
  US: 'USA',
  ID: 'Indonesia',
  TH: 'Thailand',
  PH: 'Philippines',
  SG: 'Singapore',
  MY: 'Malaysia',
};

export interface GraphNodeRaw {
  id: string;
  node_type: string;
  ipc: string;
  plant_id: string;
  entity_id: string;
  country: string;
  material_description?: string;
  material_type?: string;
  base_uom?: string;
  depth?: number;
}

export interface GraphEdgeRaw {
  source: string;
  target: string;
  edge_id?: string;
  relationship: string;
  source_record_id: string;
  quantity: string;
  uom: string;
  transaction_date?: string;
  evidence_quality: string;
  evidence_type?: string;
}

interface DisplayNode {
  id: string;
  stage: 0 | 1 | 2 | 3;
  title: string;
  subtitle: string;
  qtyLabel: string;
  kind: 'rm' | 'mfg' | 'market';
  rawIds: string[];
}

interface DisplayEdge {
  id: string;
  source: string;
  target: string;
  qty: number;
  uom: string;
  txCount: number;
  confirmedCount: number;
  potentialCount: number;
  sampleRefs: string[];
  relationships: string[];
}

function fmtQty(q: number, uom = 'kg'): string {
  const rounded = Math.abs(q - Math.round(q)) < 0.05 ? Math.round(q).toLocaleString('en-US') : q.toLocaleString('en-US', { maximumFractionDigits: 1 });
  return `${rounded} ${uom.toLowerCase()}`;
}

export function ProductNetworkCanvas({
  nodes,
  edges,
  materialId,
  periodLabel,
  relationshipMode,
}: {
  nodes: GraphNodeRaw[];
  edges: GraphEdgeRaw[];
  materialId: string;
  periodLabel?: string;
  relationshipMode: string;
}) {
  const [zoom, setZoom] = useState(100);
  const [panX, setPanX] = useState(0);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<DisplayEdge | null>(null);
  const [viewMode, setViewMode] = useState<'4_STAGE' | 'ALL_HOPS'>('4_STAGE');

  const { displayNodes, displayEdges, customerCount } = useMemo(() => {
    if (!nodes.length) {
      return { displayNodes: [] as DisplayNode[], displayEdges: [] as DisplayEdge[], customerCount: 0 };
    }

    if (viewMode === 'ALL_HOPS') {
      // Map every individual node to 4 visual buckets (0: RM, 1: SEMI/Receiving ID, 2: FG, 3: Market)
      const stageOf = (n: GraphNodeRaw): 0 | 1 | 2 | 3 => {
        if (n.node_type === 'CUSTOMER_MARKET') return 3;
        if (n.node_type === 'FINISHED_GOOD') return 2;
        if (n.node_type === 'INTERMEDIATE') return 1;
        // Origin RM vs receiving RM
        const hasIncoming = edges.some((e) => e.target === n.id);
        return hasIncoming ? 1 : 0;
      };

      const aggEdgeMap = new Map<string, DisplayEdge>();
      const outQty = new Map<string, number>();
      const inQty = new Map<string, number>();

      for (const e of edges) {
        const q = Number(e.quantity) || 0;
        outQty.set(e.source, (outQty.get(e.source) || 0) + q);
        inQty.set(e.target, (inQty.get(e.target) || 0) + q);
        const key = `${e.source}__${e.target}`;
        const cur = aggEdgeMap.get(key) || {
          id: key,
          source: e.source,
          target: e.target,
          qty: 0,
          uom: e.uom || 'KG',
          txCount: 0,
          confirmedCount: 0,
          potentialCount: 0,
          sampleRefs: [],
          relationships: [],
        };
        cur.qty += q;
        cur.txCount += 1;
        if (e.evidence_quality === 'CONFIRMED') cur.confirmedCount += 1;
        else cur.potentialCount += 1;
        if (cur.sampleRefs.length < 6 && !cur.sampleRefs.includes(e.source_record_id)) cur.sampleRefs.push(e.source_record_id);
        if (!cur.relationships.includes(e.relationship)) cur.relationships.push(e.relationship);
        aggEdgeMap.set(key, cur);
      }

      const dNodes: DisplayNode[] = nodes.map((n) => {
        const st = stageOf(n);
        const q = outQty.get(n.id) || inQty.get(n.id) || 0;
        const cName = COUNTRY_NAMES[n.country] || n.country;
        return {
          id: n.id,
          stage: st,
          title: st === 3 ? `Customer · ${n.country}` : cName,
          subtitle: st === 3 ? `${cName} · ${n.ipc}` : `${n.plant_id} · ${n.ipc}`,
          qtyLabel: fmtQty(q, n.base_uom || 'kg'),
          kind: st === 0 ? 'rm' : st === 3 ? 'market' : 'mfg',
          rawIds: [n.id],
        };
      });
      return {
        displayNodes: dNodes,
        displayEdges: Array.from(aggEdgeMap.values()),
        customerCount: dNodes.filter((n) => n.stage === 3).length,
      };
    }

    // Map any plant that manufactures an FG so received intermediate inputs fold into that plant's FG stage
    const plantToFgGroup = new Map<string, string>();
    for (const n of nodes) {
      if (n.node_type === 'FINISHED_GOOD') {
        plantToFgGroup.set(n.plant_id, `FG:${n.plant_id}:${n.ipc}`);
      }
    }

    // Default Figma 4-Stage Collapsed Product Flow (collapses internal plant RM->SEMI->SEMI hops cleanly across the 4 stages)
    const rawGroupOf = (n: GraphNodeRaw): { gid: string; stage: 0 | 1 | 2 | 3; kind: 'rm' | 'mfg' | 'market' } => {
      if (n.node_type === 'CUSTOMER_MARKET') {
        return { gid: `MKT:${n.country}:${n.ipc}`, stage: 3, kind: 'market' };
      }
      if (n.node_type === 'FINISHED_GOOD') {
        return { gid: `FG:${n.plant_id}:${n.ipc}`, stage: 2, kind: 'mfg' };
      }
      const hasIncoming = edges.some((e) => e.target === n.id);
      if (n.material_type === 'RM' && !hasIncoming) {
        return { gid: `RM:${n.plant_id}:${n.ipc}`, stage: 0, kind: 'rm' };
      }
      const fgGroup = plantToFgGroup.get(n.plant_id);
      if (fgGroup) {
        return { gid: fgGroup, stage: 2, kind: 'mfg' };
      }
      // Collapse multi-step internal intermediate transformations per plant into clean stage 1 node
      return { gid: `INT:${n.plant_id}`, stage: 1, kind: 'mfg' };
    };

    const groupMap = new Map<string, { stage: 0 | 1 | 2 | 3; kind: 'rm' | 'mfg' | 'market'; members: GraphNodeRaw[] }>();
    const nodeToGroup = new Map<string, string>();
    for (const n of nodes) {
      const g = rawGroupOf(n);
      nodeToGroup.set(n.id, g.gid);
      const entry = groupMap.get(g.gid) || { stage: g.stage, kind: g.kind, members: [] };
      entry.members.push(n);
      groupMap.set(g.gid, entry);
    }

    const aggEdges = new Map<string, DisplayEdge>();
    const outQty = new Map<string, number>();
    const inQty = new Map<string, number>();

    for (const e of edges) {
      const sg = nodeToGroup.get(e.source);
      const tg = nodeToGroup.get(e.target);
      if (!sg || !tg || sg === tg) continue;
      const q = Number(e.quantity) || 0;
      outQty.set(sg, (outQty.get(sg) || 0) + q);
      inQty.set(tg, (inQty.get(tg) || 0) + q);
      const key = `${sg}__${tg}`;
      const cur = aggEdges.get(key) || {
        id: key,
        source: sg,
        target: tg,
        qty: 0,
        uom: e.uom || 'KG',
        txCount: 0,
        confirmedCount: 0,
        potentialCount: 0,
        sampleRefs: [],
        relationships: [],
      };
      cur.qty += q;
      cur.txCount += 1;
      if (e.evidence_quality === 'CONFIRMED') cur.confirmedCount += 1;
      else cur.potentialCount += 1;
      if (cur.sampleRefs.length < 6 && !cur.sampleRefs.includes(e.source_record_id)) cur.sampleRefs.push(e.source_record_id);
      if (!cur.relationships.includes(e.relationship)) cur.relationships.push(e.relationship);
      aggEdges.set(key, cur);
    }

    const dNodes: DisplayNode[] = Array.from(groupMap.entries()).map(([gid, grp]) => {
      const rep =
        grp.members.find((m) => m.node_type === 'FINISHED_GOOD') ||
        grp.members.find((m) => m.node_type === 'INTERMEDIATE') ||
        grp.members[0];
      const cName = COUNTRY_NAMES[rep.country] || rep.country;
      const orderedMembers = [rep, ...grp.members.filter((m) => m.id !== rep.id)];
      const ipcs = Array.from(new Set(orderedMembers.map((m) => m.ipc.replace(/^DEMO-/, ''))));
      const plants = Array.from(new Set(orderedMembers.map((m) => m.plant_id.replace(/^DEMO-/, ''))));
      const qty = grp.stage === 3 ? inQty.get(gid) || 0 : outQty.get(gid) || inQty.get(gid) || 0;
      const mktLabel = `Customer ${rep.country}`;
      return {
        id: gid,
        stage: grp.stage,
        title: grp.stage === 3 ? mktLabel : cName,
        subtitle:
          grp.stage === 3
            ? `${cName} · ${ipcs[0]}`
            : `${plants[0]} · ${ipcs[0]}`,
        qtyLabel: fmtQty(qty, rep.base_uom || 'kg'),
        kind: grp.kind,
        rawIds: grp.members.map((m) => m.id),
      };
    });

    return {
      displayNodes: dNodes,
      displayEdges: Array.from(aggEdges.values()),
      customerCount: dNodes.filter((n) => n.stage === 3).length,
    };
  }, [nodes, edges, viewMode]);

  // Fixed Figma coordinate geometry inside a crisp 1060px-wide viewBox
  const COL_X = [28, 286, 544, 802];
  const CARD_W = 224;
  const CARD_H = 82;
  const HEADER_H = 38;
  const TOP_PAD = 68;
  const GAP_Y = 28;

  const { positions, svgHeight } = useMemo(() => {
    const byCol: DisplayNode[][] = [[], [], [], []];
    for (const n of displayNodes) byCol[n.stage].push(n);
    for (const col of byCol) col.sort((a, b) => a.title.localeCompare(b.title));

    const maxRows = Math.max(1, ...byCol.map((c) => c.length));
    const totalContentH = maxRows * CARD_H + (maxRows - 1) * GAP_Y;
    const height = Math.max(310, TOP_PAD + totalContentH + 36);

    const pos = new Map<string, { x: number; y: number }>();
    byCol.forEach((col, colIdx) => {
      const colH = col.length * CARD_H + Math.max(0, col.length - 1) * GAP_Y;
      // Center single-node columns vertically between multi-node lanes just like Figma!
      const startY = TOP_PAD + Math.max(0, (totalContentH - colH) / 2);
      col.forEach((n, rowIdx) => {
        pos.set(n.id, {
          x: COL_X[colIdx],
          y: startY + rowIdx * (CARD_H + GAP_Y),
        });
      });
    });
    return { positions: pos, svgHeight: height };
  }, [displayNodes]);

  const activeNodeId = selectedNodeId || displayNodes.find((n) => n.stage === 0)?.id || null;

  const connectedToActive = useMemo(() => {
    const set = new Set<string>();
    if (!activeNodeId) return set;
    set.add(activeNodeId);
    // Walk forward & backward from activeNodeId so primary path glows in solid Wine!
    let changed = true;
    while (changed) {
      changed = false;
      for (const e of displayEdges) {
        if (set.has(e.source) && !set.has(e.target)) {
          // Only cascade from first branch if default, or all connected branches from selected
          set.add(e.target);
          changed = true;
        }
      }
    }
    return set;
  }, [activeNodeId, displayEdges]);

  const STAGE_TITLES = [
    'Raw materials',
    'Intermediate manufacturing',
    'Finished products',
    'External customers',
  ];

  return (
    <div className="overflow-hidden rounded-xl border border-line bg-white">
      {/* Figma Product network header & zoom toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-white px-5 py-3.5">
        <div>
          <h3 className="text-[15px] font-semibold leading-tight text-ink">Product network</h3>
          <p className="mt-0.5 text-xs text-muted">
            {periodLabel || 'Current'} workspace · {materialId} · {customerCount} customer destination{customerCount === 1 ? '' : 's'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => setViewMode((m) => (m === '4_STAGE' ? 'ALL_HOPS' : '4_STAGE'))}
            className="rounded-md border border-roseedge bg-rosewash px-2.5 py-1.5 text-xs font-medium text-wine hover:bg-wine hover:text-white transition-colors"
          >
            {viewMode === '4_STAGE' ? 'Show all sub-hops' : '4-Stage summary'}
          </button>

          <div className="flex items-center rounded-md border border-line bg-white px-1 py-0.5 text-xs text-ink">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.max(70, z - 10))}
              aria-label="Zoom out"
              className="rounded p-1.5 text-muted hover:bg-rosewash hover:text-wine"
            >
              <Minus className="size-3.5" />
            </button>
            <span className="min-w-[44px] text-center font-medium tabular-nums">{zoom}%</span>
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(130, z + 10))}
              aria-label="Zoom in"
              className="rounded p-1.5 text-muted hover:bg-rosewash hover:text-wine"
            >
              <Plus className="size-3.5" />
            </button>
          </div>

          <div className="flex items-center rounded-md border border-line bg-white px-1 py-0.5">
            <button
              type="button"
              onClick={() => setPanX((p) => p - 40)}
              aria-label="Pan left"
              className="rounded p-1.5 text-muted hover:bg-rosewash hover:text-wine"
            >
              <ChevronLeft className="size-3.5" />
            </button>
            <button
              type="button"
              onClick={() => setPanX((p) => p + 40)}
              aria-label="Pan right"
              className="rounded p-1.5 text-muted hover:bg-rosewash hover:text-wine"
            >
              <ChevronRight className="size-3.5" />
            </button>
          </div>

          <button
            type="button"
            onClick={() => {
              setZoom(100);
              setPanX(0);
              setSelectedNodeId(null);
              setSelectedEdge(null);
            }}
            className="inline-flex items-center gap-1.5 rounded-md border border-roseedge bg-white px-3 py-1.5 text-xs font-medium text-ink hover:bg-rosewash hover:text-wine"
          >
            <RotateCcw className="size-3.5" /> Reset
          </button>
        </div>
      </div>

      {/* Dot-grid Interactive SVG + Card Canvas */}
      <div className="graph-dot-grid relative overflow-x-auto p-4">
        <div
          className="relative mx-auto origin-top-left transition-transform duration-150"
          style={{
            width: 1054,
            height: svgHeight,
            transform: `translateX(${panX}px) scale(${zoom / 100})`,
          }}
        >
          {/* 4 Stage Column Header Pills */}
          {STAGE_TITLES.map((title, idx) => (
            <div
              key={title}
              style={{ left: COL_X[idx], width: CARD_W, top: 12, height: HEADER_H }}
              className="absolute flex items-center justify-center rounded-md border border-line/80 bg-[#f6f3f4]/95 px-3 text-xs font-semibold text-ink"
            >
              {title}
            </div>
          ))}

          {/* SVG Cubic Bézier Edges + Midpoint Circular Arrows */}
          <svg
            width={1054}
            height={svgHeight}
            className="pointer-events-none absolute inset-0"
          >
            <defs>
              <marker id="arrow-wine" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M1 1 L7 4 L1 7" fill="none" stroke="#711c3a" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              </marker>
              <marker id="arrow-soft" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">
                <path d="M1 1 L7 4 L1 7" fill="none" stroke="#aa7689" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
              </marker>
            </defs>

            {displayEdges.map((e) => {
              const p1 = positions.get(e.source);
              const p2 = positions.get(e.target);
              if (!p1 || !p2) return null;

              const x1 = p1.x + CARD_W;
              const y1 = p1.y + CARD_H / 2;
              const x2 = p2.x;
              const y2 = p2.y + CARD_H / 2;
              const cx = (x1 + x2) / 2;
              const cy = (y1 + y2) / 2;
              const d = `M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`;

              const isPlannedDash =
                relationshipMode === 'PLANNED_ONLY' ||
                (e.confirmedCount === 0 && e.potentialCount > 0);
              const isPrimary = connectedToActive.has(e.source) && connectedToActive.has(e.target) && !isPlannedDash;

              const strokeColor = isPrimary ? '#711c3a' : '#aa7689';
              const strokeW = isPrimary ? 1.8 : 1.5;

              return (
                <g key={e.id}>
                  <path
                    d={d}
                    fill="none"
                    stroke={strokeColor}
                    strokeWidth={strokeW}
                    strokeDasharray={isPlannedDash ? '5 5' : undefined}
                    markerEnd={strokeColor === '#711c3a' ? 'url(#arrow-wine)' : 'url(#arrow-soft)'}
                  />
                  {/* Centered circular (→) badge */}
                  <g
                    className="pointer-events-auto cursor-pointer"
                    onClick={() => setSelectedEdge(e)}
                  >
                    <circle
                      cx={cx}
                      cy={cy}
                      r={10}
                      fill="#ffffff"
                      stroke={selectedEdge?.id === e.id ? '#711c3a' : '#e3d1d8'}
                      strokeWidth={selectedEdge?.id === e.id ? 1.6 : 1.1}
                    />
                    <path
                      d={`M ${cx - 3.5} ${cy} L ${cx + 3.5} ${cy} M ${cx + 1} ${cy - 2.5} L ${cx + 3.5} ${cy} L ${cx + 1} ${cy + 2.5}`}
                      fill="none"
                      stroke={strokeColor}
                      strokeWidth={1.3}
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </g>
                </g>
              );
            })}
          </svg>

          {/* Interactive Figma Node Cards */}
          {displayNodes.map((n) => {
            const p = positions.get(n.id);
            if (!p) return null;
            const isSelected = activeNodeId === n.id;
            const Icon = n.kind === 'rm' ? Box : n.kind === 'market' ? Users : Factory;

            return (
              <button
                key={n.id}
                type="button"
                onClick={() => setSelectedNodeId(n.id)}
                style={{ left: p.x, top: p.y, width: CARD_W, height: CARD_H }}
                className={`absolute flex flex-col justify-center rounded-lg bg-white px-4 py-3 text-left transition-all ${
                  isSelected
                    ? 'border-[1.5px] border-wine ring-2 ring-wine/10'
                    : 'border border-line hover:border-wine-pale'
                }`}
              >
                <div className="flex items-center gap-2">
                  <Icon className="size-4 shrink-0 text-wine" />
                  <span className="truncate text-[13.5px] font-semibold leading-tight text-ink">
                    {n.title}
                  </span>
                </div>
                <div className="mt-0.5 truncate pl-6 text-[12px] text-muted">{n.subtitle}</div>
                <div className="mt-0.5 pl-6 text-[12.5px] font-semibold text-ink tabular-nums">
                  {n.qtyLabel}
                </div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Edge Inspection Strip when user clicks any circular arrow badge */}
      {selectedEdge && (
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-roseedge bg-rosewash/70 px-5 py-2.5 text-xs">
          <div>
            <span className="font-semibold text-wine">{selectedEdge.source} → {selectedEdge.target}</span>
            <span className="mx-2 text-muted">·</span>
            <span className="font-semibold text-ink">{fmtQty(selectedEdge.qty, selectedEdge.uom)}</span>
            <span className="mx-2 text-muted">·</span>
            <span className="text-muted">
              {selectedEdge.txCount} transaction(s) ({selectedEdge.confirmedCount} confirmed / {selectedEdge.potentialCount} planned) · Refs:{' '}
              <span className="font-mono text-ink">{selectedEdge.sampleRefs.join(', ')}</span>
            </span>
          </div>
          <button
            type="button"
            onClick={() => setSelectedEdge(null)}
            className="font-semibold text-wine hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}
    </div>
  );
}
