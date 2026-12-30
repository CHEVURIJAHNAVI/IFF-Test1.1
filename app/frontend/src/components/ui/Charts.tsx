import React, { useState } from 'react';

export interface SimpleBarDatum {
  label: string;
  value: number;
  highlight?: boolean;
  displayValue?: string;
}

export function BarChartCard({
  title,
  subtitle,
  data,
  maxValue = 100,
  yTicks = [0, 25, 50, 75, 100],
  valueFormatter = (v) => `${v}`,
  targetLine,
  rightHeader,
}: {
  title: string;
  subtitle?: string;
  data: SimpleBarDatum[];
  maxValue?: number;
  yTicks?: number[];
  valueFormatter?: (v: number) => string;
  targetLine?: { value: number; label: string };
  rightHeader?: React.ReactNode;
}) {
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const W = 520;
  const H = 210;
  const padL = 44;
  const padR = 16;
  const padT = 16;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const slotW = plotW / Math.max(1, data.length);
  const barW = Math.min(44, slotW * 0.52);

  return (
    <div className="rounded-lg border border-line bg-white p-4">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[16px] font-semibold text-ink">{title}</h2>
          {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
        </div>
        {rightHeader}
      </div>

      {selectedIdx !== null && data[selectedIdx] && (
        <div className="mb-2 inline-flex items-center gap-2 rounded-full border border-roseedge bg-rosewash px-2.5 py-0.5 text-xs font-semibold text-wine tabular-nums">
          <span>
            {data[selectedIdx].label}:{' '}
            {data[selectedIdx].displayValue ?? valueFormatter(data[selectedIdx].value)}
          </span>
        </div>
      )}

      <svg viewBox={`0 0 ${W} ${H}`} className="h-52 w-full" role="img" aria-label={title}>
        {yTicks.map((tick) => {
          const y = padT + plotH - (tick / maxValue) * plotH;
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#e9e3e5" strokeWidth="1" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#666666">
                {valueFormatter(tick)}
              </text>
            </g>
          );
        })}

        {targetLine && (
          <g>
            <line
              x1={padL}
              y1={padT + plotH - (targetLine.value / maxValue) * plotH}
              x2={W - padR}
              y2={padT + plotH - (targetLine.value / maxValue) * plotH}
              stroke="#8d4961"
              strokeWidth="1.5"
              strokeDasharray="5 4"
            />
            <rect
              x={padL + 6}
              y={padT + plotH - (targetLine.value / maxValue) * plotH - 18}
              width={74}
              height={15}
              rx={3}
              fill="#ffffff"
              fillOpacity={0.9}
            />
            <text
              x={padL + 10}
              y={padT + plotH - (targetLine.value / maxValue) * plotH - 7}
              textAnchor="start"
              fontSize="11"
              fontWeight="600"
              fill="#8d4961"
            >
              {targetLine.label}
            </text>
          </g>
        )}

        {data.map((d, idx) => {
          const bh = Math.max(2, (d.value / maxValue) * plotH);
          const x = padL + idx * slotW + (slotW - barW) / 2;
          const y = padT + plotH - bh;
          const isSelected = selectedIdx === idx;
          const fill = d.highlight || isSelected ? '#711c3a' : '#c6a4b0';
          return (
            <g
              key={d.label}
              role="button"
              tabIndex={0}
              aria-pressed={isSelected}
              aria-label={`${d.label}: ${d.displayValue ?? valueFormatter(d.value)}`}
              onClick={() => setSelectedIdx((cur) => (cur === idx ? null : idx))}
              onKeyDown={(e) => {
                if (e.key === 'Enter' || e.key === ' ') {
                  e.preventDefault();
                  setSelectedIdx((cur) => (cur === idx ? null : idx));
                }
              }}
              className="cursor-pointer outline-none"
            >
              <rect x={x} y={y} width={barW} height={bh} rx="4" fill={fill} />
              <text
                x={x + barW / 2}
                y={H - 8}
                textAnchor="middle"
                fontSize="11"
                fontWeight={d.highlight ? '600' : '400'}
                fill={d.highlight ? '#711c3a' : '#666666'}
              >
                {d.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export interface GroupedBarDatum {
  label: string;
  seriesA: number;
  seriesB: number;
  highlightA?: boolean;
}

export function GroupedBarChartCard({
  title,
  subtitle,
  data,
  legendA,
  legendB,
  maxValue = 60,
  yTicks = [0, 15, 30, 45, 60],
  valueFormatter = (v) => `$${v}`,
}: {
  title: string;
  subtitle?: string;
  data: GroupedBarDatum[];
  legendA: string;
  legendB: string;
  maxValue?: number;
  yTicks?: number[];
  valueFormatter?: (v: number) => string;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const W = 540;
  const H = 215;
  const padL = 44;
  const padR = 16;
  const padT = 16;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const slotW = plotW / Math.max(1, data.length);
  const bw = Math.min(24, slotW * 0.3);

  return (
    <div className="rounded-lg border border-line bg-white p-4">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[16px] font-semibold text-ink">{title}</h2>
          {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-3 text-xs text-muted">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm bg-[#c6a4b0]" />
            {legendA}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm bg-[#8d4961]" />
            {legendB}
          </span>
        </div>
      </div>

      {selected && (
        <div className="mb-2 inline-flex rounded-full border border-roseedge bg-rosewash px-2.5 py-0.5 text-xs font-semibold text-wine">
          {selected}
        </div>
      )}

      <svg viewBox={`0 0 ${W} ${H}`} className="h-52 w-full" role="img" aria-label={title}>
        {yTicks.map((tick) => {
          const y = padT + plotH - (tick / maxValue) * plotH;
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#e9e3e5" strokeWidth="1" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#666666">
                {valueFormatter(tick)}
              </text>
            </g>
          );
        })}

        {data.map((d, idx) => {
          const cx = padL + idx * slotW + slotW / 2;
          const hA = Math.max(2, (d.seriesA / maxValue) * plotH);
          const hB = Math.max(2, (d.seriesB / maxValue) * plotH);
          return (
            <g
              key={d.label}
              onClick={() =>
                setSelected(
                  `${d.label}: ${legendA} ${valueFormatter(d.seriesA)} · ${legendB} ${valueFormatter(d.seriesB)}`
                )
              }
              className="cursor-pointer"
            >
              <rect
                x={cx - bw - 2}
                y={padT + plotH - hA}
                width={bw}
                height={hA}
                rx="3"
                fill={d.highlightA ? '#711c3a' : '#c6a4b0'}
              />
              <rect
                x={cx + 2}
                y={padT + plotH - hB}
                width={bw}
                height={hB}
                rx="3"
                fill="#8d4961"
              />
              <text x={cx} y={H - 8} textAnchor="middle" fontSize="11" fill="#666666">
                {d.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export interface WaterfallStep {
  label: string;
  start: number;
  end: number;
  displayValue: string;
  accent?: boolean;
}

export function WaterfallChartCard({
  title,
  subtitle,
  steps,
  maxValue = 800,
  yTicks = [0, 200, 400, 600, 800],
  valueFormatter = (v) => `$${v}`,
}: {
  title: string;
  subtitle?: string;
  steps: WaterfallStep[];
  maxValue?: number;
  yTicks?: number[];
  valueFormatter?: (v: number) => string;
}) {
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const W = 520;
  const H = 210;
  const padL = 46;
  const padR = 16;
  const padT = 18;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;
  const slotW = plotW / Math.max(1, steps.length);
  const bw = Math.min(48, slotW * 0.52);

  return (
    <div className="rounded-lg border border-line bg-white p-4">
      <div className="mb-3">
        <h2 className="text-[16px] font-semibold text-ink">{title}</h2>
        {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
      </div>

      {selectedIdx !== null && steps[selectedIdx] && (
        <div className="mb-2 inline-flex rounded-full border border-roseedge bg-rosewash px-2.5 py-0.5 text-xs font-semibold text-wine tabular-nums">
          {steps[selectedIdx].label}: {steps[selectedIdx].displayValue}
        </div>
      )}

      <svg viewBox={`0 0 ${W} ${H}`} className="h-52 w-full" role="img" aria-label={title}>
        {yTicks.map((tick) => {
          const y = padT + plotH - (tick / maxValue) * plotH;
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#e9e3e5" strokeWidth="1" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#666666">
                {valueFormatter(tick)}
              </text>
            </g>
          );
        })}

        {steps.map((s, idx) => {
          const lo = Math.min(s.start, s.end);
          const hi = Math.max(s.start, s.end);
          const yTop = padT + plotH - (hi / maxValue) * plotH;
          const yBot = padT + plotH - (lo / maxValue) * plotH;
          const bh = Math.max(3, yBot - yTop);
          const x = padL + idx * slotW + (slotW - bw) / 2;
          return (
            <g
              key={s.label}
              onClick={() => setSelectedIdx((cur) => (cur === idx ? null : idx))}
              className="cursor-pointer"
            >
              <rect
                x={x}
                y={yTop}
                width={bw}
                height={bh}
                rx="4"
                fill={s.accent ? '#711c3a' : '#c6a4b0'}
              />
              <text
                x={x + bw / 2}
                y={yTop - 5}
                textAnchor="middle"
                fontSize="11"
                fontWeight="600"
                fill={s.accent ? '#711c3a' : '#666666'}
              >
                {s.displayValue}
              </text>
              <text x={x + bw / 2} y={H - 8} textAnchor="middle" fontSize="11" fill="#666666">
                {s.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function LineChartCard({
  title,
  subtitle,
  points,
  maxValue = 200,
  yTicks = [0, 50, 100, 150, 200],
  valueFormatter = (v) => `${v}`,
}: {
  title: string;
  subtitle?: string;
  points: Array<{ label: string; value: number }>;
  maxValue?: number;
  yTicks?: number[];
  valueFormatter?: (v: number) => string;
}) {
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null);
  const W = 520;
  const H = 210;
  const padL = 46;
  const padR = 24;
  const padT = 18;
  const padB = 30;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const coords = points.map((p, idx) => {
    const x =
      points.length === 1
        ? padL + plotW / 2
        : padL + (idx / (points.length - 1)) * plotW;
    const y = padT + plotH - (p.value / maxValue) * plotH;
    return { ...p, x, y };
  });

  const poly = coords.map((c) => `${c.x},${c.y}`).join(' ');

  return (
    <div className="rounded-lg border border-line bg-white p-4">
      <div className="mb-3">
        <h2 className="text-[16px] font-semibold text-ink">{title}</h2>
        {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
      </div>

      {selectedIdx !== null && coords[selectedIdx] && (
        <div className="mb-2 inline-flex rounded-full border border-roseedge bg-rosewash px-2.5 py-0.5 text-xs font-semibold text-wine tabular-nums">
          {coords[selectedIdx].label}: {valueFormatter(coords[selectedIdx].value)}
        </div>
      )}

      <svg viewBox={`0 0 ${W} ${H}`} className="h-52 w-full" role="img" aria-label={title}>
        {yTicks.map((tick) => {
          const y = padT + plotH - (tick / maxValue) * plotH;
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#e9e3e5" strokeWidth="1" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#666666">
                {valueFormatter(tick)}
              </text>
            </g>
          );
        })}

        <polyline fill="none" stroke="#711c3a" strokeWidth="2.5" points={poly} />

        {coords.map((c, idx) => (
          <g
            key={c.label}
            onClick={() => setSelectedIdx((cur) => (cur === idx ? null : idx))}
            className="cursor-pointer"
          >
            <circle
              cx={c.x}
              cy={c.y}
              r={selectedIdx === idx ? 5.5 : 4}
              fill={selectedIdx === idx ? '#711c3a' : '#ffffff'}
              stroke="#711c3a"
              strokeWidth="2.2"
            />
            <text x={c.x} y={H - 8} textAnchor="middle" fontSize="11" fill="#666666">
              {c.label}
            </text>
          </g>
        ))}
      </svg>
    </div>
  );
}

export function StackedInventoryChartCard({
  title,
  subtitle,
  label,
  oldQty,
  newQty,
}: {
  title: string;
  subtitle?: string;
  label: string;
  oldQty: number;
  newQty: number;
}) {
  const total = oldQty + newQty;
  const maxVal = Math.max(20, Math.ceil(total / 20) * 20);
  const ticks = [0, maxVal * 0.25, maxVal * 0.5, maxVal * 0.75, maxVal].map((x) => Math.round(x));
  const W = 520;
  const H = 210;
  const padL = 52;
  const padR = 20;
  const padT = 18;
  const padB = 30;
  const plotH = H - padT - padB;
  const barW = 72;
  const x = padL + (W - padL - padR - barW) / 2;
  const hOld = (oldQty / maxVal) * plotH;
  const hNew = (newQty / maxVal) * plotH;
  const yOld = padT + plotH - hOld;
  const yNew = yOld - hNew;

  return (
    <div className="rounded-lg border border-line bg-white p-4">
      <div className="mb-3 flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-[16px] font-semibold text-ink">{title}</h2>
          {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
        </div>
        <div className="flex items-center gap-3 text-xs text-muted">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm bg-wine" />
            Prior FIFO cost layers
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-sm bg-wine-mid" />
            Latest FIFO layer
          </span>
        </div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="h-52 w-full" role="img" aria-label={title}>
        {ticks.map((tick) => {
          const y = padT + plotH - (tick / maxVal) * plotH;
          return (
            <g key={tick}>
              <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#e9e3e5" strokeWidth="1" />
              <text x={padL - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#666666">
                {tick} kg
              </text>
            </g>
          );
        })}
        <rect x={x} y={yOld} width={barW} height={hOld} fill="#711c3a" />
        <rect x={x} y={yNew} width={barW} height={hNew} rx="3" fill="#8d4961" />
        <text x={x + barW / 2} y={yNew - 6} textAnchor="middle" fontSize="11" fontWeight="600" fill="#711c3a">
          {total.toFixed(1)} kg ({oldQty.toFixed(1)} + {newQty.toFixed(1)})
        </text>
        <text x={x + barW / 2} y={H - 8} textAnchor="middle" fontSize="11" fill="#666666">
          {label}
        </text>
      </svg>
    </div>
  );
}
