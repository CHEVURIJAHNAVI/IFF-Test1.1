import React from 'react';

const COUNTRY_NAMES: Record<string, string> = {
  NL: 'Netherlands',
  US: 'USA',
  ID: 'Indonesia',
  TH: 'Thailand',
  PH: 'Philippines',
  SG: 'Singapore',
  JP: 'Japan',
};

export interface CountryNodeInfo {
  country: string;
  role?: string;
}

export interface CountryLinkInfo {
  from: string;
  to: string;
}

/** Image 1 Left: Product network overview (participating countries with solid & dashed curved routes) */
export function ProductNetworkOverviewCard({
  countries,
  links,
  onExplore,
}: {
  countries: CountryNodeInfo[];
  links: CountryLinkInfo[];
  onExplore?: () => void;
}) {
  // Classify countries by supply-chain graph topology
  const inCount = new Map<string, number>();
  const outCount = new Map<string, number>();
  for (const l of links) {
    outCount.set(l.from, (outCount.get(l.from) || 0) + 1);
    inCount.set(l.to, (inCount.get(l.to) || 0) + 1);
  }

  const col0: string[] = [];
  const col1: string[] = [];
  const col2: string[] = [];
  const isolated: string[] = [];

  for (const c of countries) {
    const code = c.country;
    const inc = inCount.get(code) || 0;
    const out = outCount.get(code) || 0;
    if (inc === 0 && out > 0) col0.push(code);
    else if (inc > 0 && out > 0) col1.push(code);
    else if (inc > 0 && out === 0) col2.push(code);
    else isolated.push(code);
  }

  const coords = new Map<string, { x: number; y: number }>();
  const placeCol = (list: string[], x: number, yCenter = 104, gap = 74) => {
    const totalH = Math.max(0, (list.length - 1) * gap);
    const startY = yCenter - totalH / 2;
    list.forEach((code, idx) => coords.set(code, { x, y: startY + idx * gap }));
  };

  placeCol(col0, 74, 102, 78);
  placeCol(col1, 242, 114, 72);
  placeCol(col2, 412, 102, 78);
  isolated.forEach((code, idx) => coords.set(code, { x: 492 + idx * 65, y: 146 }));

  return (
    <div className="flex flex-col justify-between rounded-xl border border-line bg-white p-5">
      <div className="mb-3 flex items-start justify-between gap-2">
        <div>
          <h3 className="text-[15px] font-semibold text-ink">Product network overview</h3>
          <p className="mt-0.5 text-xs text-muted">Countries participating in recorded product flows</p>
        </div>
        <button
          type="button"
          onClick={onExplore}
          className="shrink-0 rounded-full border border-roseedge bg-rosewash px-3 py-1 text-xs font-semibold text-wine hover:bg-wine hover:text-white transition-colors"
        >
          {countries.length} countries
        </button>
      </div>

      <div
        onClick={onExplore}
        className={`rounded-lg border border-line/80 bg-subtle/60 p-2 ${onExplore ? 'cursor-pointer hover:border-roseedge transition-colors' : ''}`}
      >
        <svg viewBox="0 0 540 205" className="h-[195px] w-full">
          {links.map((l, idx) => {
            const p1 = coords.get(l.from);
            const p2 = coords.get(l.to);
            if (!p1 || !p2) return null;
            const x1 = p1.x + 17;
            const y1 = p1.y;
            const x2 = p2.x - 17;
            const y2 = p2.y;
            const cx = (x1 + x2) / 2;
            const isDownstream = col1.includes(l.from);
            return (
              <path
                key={`${l.from}-${l.to}-${idx}`}
                d={`M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`}
                fill="none"
                stroke={isDownstream ? '#711C3A' : '#59142C'}
                strokeWidth={isDownstream ? 1.6 : 1.9}
                strokeDasharray={isDownstream ? '4 4' : undefined}
              />
            );
          })}

          {col2.map((code) => {
            const p = coords.get(code);
            if (!p) return null;
            return (
              <line
                key={`ext-${code}`}
                x1={p.x + 17}
                y1={p.y}
                x2={p.x + 88}
                y2={p.y}
                stroke="#AA7689"
                strokeWidth={1.4}
                strokeDasharray="4 4"
              />
            );
          })}

          {countries.map((c) => {
            const p = coords.get(c.country);
            if (!p) return null;
            return (
              <g key={c.country}>
                <circle
                  cx={p.x}
                  cy={p.y}
                  r={17}
                  fill="#F8F4F5"
                  stroke="#711C3A"
                  strokeWidth={2.2}
                />
                <text
                  x={p.x}
                  y={p.y + 32}
                  textAnchor="middle"
                  className="fill-[#666666] text-[11px] font-medium"
                >
                  {COUNTRY_NAMES[c.country] || c.country}
                </text>
              </g>
            );
          })}
        </svg>
      </div>
    </div>
  );
}

export interface DonutSlice {
  label: string;
  value: number;
  displayValue?: string;
  color: string;
}

/** Image 1 Right: Thick ring SVG Donut Chart with center summary & right-hand legend */
export function DonutDistributionCard({
  title,
  subtitle,
  centerValue,
  centerLabel,
  slices,
}: {
  title: string;
  subtitle: string;
  centerValue: string | number;
  centerLabel: string;
  slices: DonutSlice[];
}) {
  const r = 56;
  const c = 2 * Math.PI * r;
  const total = Math.max(
    1,
    slices.reduce((acc, s) => acc + Math.max(0, s.value), 0)
  );
  let offset = 0;

  return (
    <div className="flex flex-col justify-between rounded-xl border border-line bg-white p-5">
      <div className="mb-3">
        <h3 className="text-[15px] font-semibold text-ink">{title}</h3>
        <p className="mt-0.5 text-xs text-muted">{subtitle}</p>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-5 py-2 sm:flex-nowrap">
        <div className="relative flex shrink-0 items-center justify-center">
          <svg width="152" height="152" viewBox="0 0 152 152" className="-rotate-90">
            <circle cx="76" cy="76" r={r} fill="none" stroke="#f4eff1" strokeWidth="26" />
            {slices.map((s) => {
              const frac = Math.max(0, s.value) / total;
              const dash = frac * c;
              const curOffset = offset;
              offset += dash;
              if (dash <= 0) return null;
              return (
                <circle
                  key={s.label}
                  cx="76"
                  cy="76"
                  r={r}
                  fill="none"
                  stroke={s.color}
                  strokeWidth="26"
                  strokeDasharray={`${dash} ${c - dash}`}
                  strokeDashoffset={-curOffset}
                />
              );
            })}
          </svg>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="text-2xl font-bold leading-none text-ink tabular-nums">{centerValue}</span>
            <span className="mt-1 text-[11px] font-medium text-muted">{centerLabel}</span>
          </div>
        </div>

        <div className="min-w-[140px] flex-1 divide-y divide-line text-xs">
          {slices.map((s) => (
            <div key={s.label} className="flex items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0">
              <span className="flex items-center gap-2 text-ink">
                <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: s.color }} />
                <span>{s.label}</span>
              </span>
              <span className="font-semibold text-ink tabular-nums">{s.displayValue ?? s.value}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export interface CountryProfitItem {
  country: string;
  reported: number;
  normalized: number;
}

function fmtK(val: number, currency = 'USD'): string {
  const sym = currency.toUpperCase() === 'USD' ? '$' : '';
  const abs = Math.abs(val);
  const sign = val < 0 ? '-' : '';
  if (abs >= 1_000_000_000) return `${sign}${sym}${(abs / 1_000_000_000).toFixed(1)}B`;
  if (abs >= 1_000_000) return `${sign}${sym}${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 1_000) {
    const k = abs / 1_000;
    const rounded = k >= 10 || Math.abs(k - Math.round(k)) < 0.15 ? Math.round(k).toString() : k.toFixed(1);
    return `${sign}${sym}${rounded}k`;
  }
  return `${sign}${sym}${Math.round(abs).toLocaleString('en-US')}`;
}

function computeNiceStep(span: number): number {
  if (span <= 0) return 10_000;
  const rough = span / 6;
  const mag = Math.pow(10, Math.floor(Math.log10(rough)));
  const norm = rough / mag;
  const niceNorm = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10;
  return Math.max(1, niceNorm * mag);
}

/** Horizontal grouped bar chart handling negative/positive values around a zero baseline */
export function CountryProfitGroupedBarChart({
  rows,
  currency = 'USD',
  selectedCountry,
  onSelectCountry,
}: {
  rows: CountryProfitItem[];
  currency?: string;
  selectedCountry?: string | null;
  onSelectCountry?: (country: string) => void;
}) {
  if (!rows.length) return null;

  const allVals = rows.flatMap((r) => [r.reported, r.normalized, 0]);
  const rawMin = Math.min(...allVals);
  const rawMax = Math.max(...allVals);
  const step = computeNiceStep(Math.max(1, rawMax * 1.12 - rawMin));
  const minVal = rawMin < 0 ? Math.floor(rawMin / step) * step : 0;
  const maxVal = Math.max(step, Math.ceil((rawMax * 1.12) / step) * step);
  const range = Math.max(1, maxVal - minVal);

  const labelW = 92;
  const rightPad = 56;
  const plotW = 470;
  const totalW = labelW + plotW + rightPad;
  const rowH = 38;
  const topPad = 8;
  const axisH = 26;
  const totalH = topPad + rows.length * rowH + axisH;

  const xOf = (v: number) => labelW + ((v - minVal) / range) * plotW;
  const zeroX = xOf(0);

  const ticks: number[] = [];
  for (let t = minVal; t <= maxVal + step * 0.01; t += step) {
    if (ticks.length < 10) ticks.push(Math.round(t));
  }

  return (
    <div className="w-full overflow-x-auto">
      <svg viewBox={`0 0 ${totalW} ${totalH}`} className="w-full min-w-[460px]">
        {/* Vertical gridlines */}
        {ticks.map((t) => {
          const x = xOf(t);
          const isZero = t === 0;
          return (
            <g key={t}>
              <line
                x1={x}
                y1={topPad}
                x2={x}
                y2={topPad + rows.length * rowH}
                stroke={isZero ? '#59142C' : '#E3D1D8'}
                strokeWidth={isZero ? 1.2 : 1}
              />
              <text
                x={x}
                y={topPad + rows.length * rowH + 16}
                textAnchor="middle"
                className="fill-[#666666] text-[10px] tabular-nums"
              >
                {t === 0 ? (currency.toUpperCase() === 'USD' ? '$0' : '0') : fmtK(t, currency)}
              </text>
            </g>
          );
        })}

        {rows.map((r, idx) => {
          const yBase = topPad + idx * rowH + 6;
          const repX1 = Math.min(zeroX, xOf(r.reported));
          const repW = Math.max(2, Math.abs(xOf(r.reported) - zeroX));
          const normX1 = Math.min(zeroX, xOf(r.normalized));
          const normW = Math.max(2, Math.abs(xOf(r.normalized) - zeroX));
          const isSelected = selectedCountry === r.country;

          return (
            <g
              key={r.country}
              onClick={() => onSelectCountry?.(r.country)}
              className={onSelectCountry ? 'cursor-pointer hover:opacity-85' : undefined}
            >
              {isSelected && (
                <rect
                  x={2}
                  y={topPad + idx * rowH + 1}
                  width={totalW - 4}
                  height={rowH - 2}
                  rx={4}
                  fill="#FBF6F8"
                  stroke="#E3D1D8"
                  strokeWidth={1}
                />
              )}
              <text
                x={labelW - 10}
                y={yBase + 16}
                textAnchor="end"
                className={`text-[11px] ${isSelected ? 'fill-[#711C3A] font-semibold' : 'fill-[#222222] font-medium'}`}
              >
                {COUNTRY_NAMES[r.country] || r.country}
              </text>

              {/* Reported Profit Bar (top bar, neutral gray) */}
              <rect x={repX1} y={yBase} width={repW} height={11} rx={2} fill="#BEBABB" />
              <text
                x={r.reported < 0 ? repX1 - 4 : repX1 + repW + 5}
                y={yBase + 9}
                textAnchor={r.reported < 0 ? 'end' : 'start'}
                className="fill-[#666666] text-[10px] font-medium tabular-nums"
              >
                {fmtK(r.reported, currency)}
              </text>

              {/* Normalized Profit Bar (bottom bar, IFF burgundy) */}
              <rect x={normX1} y={yBase + 14} width={normW} height={11} rx={2} fill="#711C3A" />
              <text
                x={r.normalized < 0 ? normX1 - 4 : normX1 + normW + 5}
                y={yBase + 23}
                textAnchor={r.normalized < 0 ? 'end' : 'start'}
                className="fill-[#222222] text-[10.5px] font-semibold tabular-nums"
              >
                {fmtK(r.normalized, currency)}
              </text>
            </g>
          );
        })}
      </svg>

      {/* Legend */}
      <div className="mt-1.5 flex flex-wrap items-center justify-center gap-5 text-xs text-muted">
        <span className="flex items-center gap-2">
          <span className="h-2.5 w-4 rounded-sm bg-[#BEBABB]" />
          <span>Reported profit</span>
        </span>
        <span className="flex items-center gap-2">
          <span className="h-2.5 w-4 rounded-sm bg-[#711C3A]" />
          <span className="font-medium text-ink">Normalized profit</span>
        </span>
        {onSelectCountry && (
          <span className="text-[11px] font-medium text-navy">Click any country to investigate →</span>
        )}
      </div>
    </div>
  );
}

/** Clean horizontal bar chart for Variance / Category breakdowns */
export function HorizontalMetricBars({
  items,
}: {
  items: Array<{ label: string; value: number; display: string; color?: string }>;
}) {
  const maxAbs = Math.max(1, ...items.map((i) => Math.abs(i.value)));
  return (
    <div className="space-y-3">
      {items.map((it) => {
        const pct = Math.min(100, Math.round((Math.abs(it.value) / maxAbs) * 100));
        return (
          <div key={it.label} className="space-y-1">
            <div className="flex items-center justify-between text-xs">
              <span className="font-medium text-ink">{it.label}</span>
              <span className="font-mono font-semibold text-ink tabular-nums">{it.display}</span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-subtle">
              <div
                className="h-full rounded-full transition-all duration-300"
                style={{ width: `${pct}%`, backgroundColor: it.color || '#711C3A' }}
              />
            </div>
          </div>
        );
      })}
    </div>
  );
}
