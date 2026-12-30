import React, { useEffect, useRef, useState, type ReactNode } from 'react';
import { ArrowUpRight, ChevronDown, CircleAlert, CircleCheck, X } from 'lucide-react';
import { DataTable, type DataColumn } from '../../components/ui/DataTable';
import type { ActorProfile } from '../../services/v1Api';

export type Row = Record<string, any>;
type Setter = (value: string) => void;
export type Trace = { orders:string[]; plant:string; product:string };
export type Draft = { category: string; title: string; detail: string };
export type Context = {
  material?: string;
  order?: string;
  actor: ActorProfile; period: string; country: string; currency: string; runId?: string;
  phase: string; setPhase: Setter; inventoryMethod: string; setInventoryMethod: Setter;
  varianceBasis: string; setVarianceBasis: Setter; decompositionMode: string; setDecompositionMode: Setter;
  page: string; intent: number; navigate: (page: string, intent?: number) => void;
  trace?: Trace; traceOrders?: (trace: Trace) => void;
  draft?: Draft; raise?: (draft: Draft) => void;
  openAssistant: () => void;
  settingsOpen?: boolean; showSettings?: (open: boolean) => void;
};
export type Screen = { c: Context; data: Row; evidence: Setter; refresh: () => void };

export const primary = 'rounded-md bg-wine hover:bg-wine-hover px-4 py-2 text-white font-medium disabled:opacity-50';
export const secondary = 'rounded-md border border-line bg-white px-3 py-2 text-ink font-medium hover:bg-rosewash disabled:opacity-50';
export const panel = 'min-w-0 rounded-lg border border-line bg-white p-4 sm:p-5 space-y-4';
export const input = 'max-w-full rounded-md border border-line bg-white px-3 py-2 text-ink';
export const heading = 'text-base font-medium text-ink';

export function decimal(value: unknown) {
  return value != null && /^-?\d+(\.\d+)?$/.test(String(value)) && Number.isFinite(Number(value));
}

// Format backend decimal strings without rounding large balances through Number.
export function money(value: unknown): string {
  if (!decimal(value)) return 'Unavailable';
  const [whole, fraction = ''] = String(value).replace(/^-/, '').split('.');
  return (String(value).startsWith('-') ? '−' : '') + '$' +
    whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + fraction.padEnd(2, '0');
}

export function Status({ ok, children }: { ok: boolean; children: ReactNode }) {
  const Icon = ok ? CircleCheck : CircleAlert;
  return <span className={'inline-flex items-center gap-2 font-medium ' + (ok ? 'text-ok' : 'text-amber-dark')}>
    <Icon size={16} aria-hidden />{children}
  </span>;
}

export function Cards({ children }: { children: ReactNode }) {
  return <div className="fc-cards">{children}</div>;
}

export function Metric({ title, value, hint, click }: {
  title: string; value: string; hint: string; click?: () => void;
}) {
  const body = <>
    <span className="flex items-center justify-between gap-2">{title}{click && <ArrowUpRight size={15} aria-hidden />}</span>
    <span className="block tabular-nums">{value}</span>
    <span className="text-xs text-muted">{hint}</span>
  </>;
  return click ? <button type="button" onClick={click}>{body}</button> : <div>{body}</div>;
}

export function Expand({ title, children, settings }: { title: string; children: ReactNode; settings?: Context }) {
  const [local, toggle] = useState(false);
  const open = settings?.settingsOpen ?? local;
  const set = settings?.showSettings ?? toggle;
  return <section className="rounded-lg border border-line">
    <button type="button" aria-expanded={open} className="flex w-full items-center justify-between gap-4 p-4 text-left font-medium hover:bg-subtle" onClick={() => set(!open)}>
      {title}<ChevronDown size={16} className={open ? 'rotate-180' : ''} />
    </button>
    {open && <div className="space-y-4 border-t border-line p-4">{children}</div>}
  </section>;
}

export function Drawer({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return <dialog ref={ref} aria-label={title} onCancel={close} onClick={e => { if (e.target === ref.current) close(); }}
    className="m-0 ml-auto h-dvh max-h-none w-[min(100%,860px)] max-w-full text-ink backdrop:bg-black/30">
    <div className="min-h-full space-y-5 p-4 sm:p-6">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-lg font-medium">{title}</h2>
        <button type="button" className={secondary} aria-label="Close details" onClick={close}><X size={18} /></button>
      </div>
      {children}
    </div>
  </dialog>;
}

export function Fields({ values }: { values: Row }) {
  return <dl className="divide-y divide-line">
    {Object.entries(values).map(([key, value]) =>
      <div className="flex flex-wrap justify-between gap-2 py-2" key={key}>
        <dt className="text-muted first-letter:uppercase">{key.replace(/_/g,' ')}</dt>
        <dd className="min-w-0 break-words tabular-nums">{value == null ? 'Unavailable' :
          typeof value === 'object' ? <Fields values={value} /> : String(value)}</dd>
      </div>)}
  </dl>;
}

export function Records({ title, rows, fields, onSelect, subtitle, detail, empty }: {
  detail?: (row: Row) => ReactNode; empty?: string;
  title: string; rows: Row[]; fields: string; onSelect?: (r: Row) => void; subtitle?: string;
}) {
  const [selected, set] = useState<Row>();
  const [filters, filter] = useState<Record<string,string>>({});
  const filtered = rows.filter(row => Object.entries(filters).every(([key,v]) => !v || row[key] === v));
  const facets = Object.entries({plant_id:'plants',component_ipc:'components',ipc:'materials'})
    .filter(([key]) => rows.length && rows[0][key] && fields.includes(key + ':'));
  const columns: DataColumn<Row>[] = fields.split('|').map((entry, index) => {
    const [key, label, kind] = entry.split(':');
    return { key, label, isPrimary: index === 0, align: kind ? 'right' : 'left',
      sortValue: row => kind && decimal(row[key]) ? Number(row[key]) : String(row[key] ?? ''),
      render: row => kind === '$' ? money(row[key]) : String(row[key] ?? '—') };
  });
  return <>
    {facets.length > 0 && <div className="flex flex-wrap gap-2">
      {facets.map(([key,label]) => <select key={key} className={input} aria-label={'Filter ' + label}
        value={filters[key] ?? ''} onChange={e => filter({...filters,[key]:e.target.value})}>
        <option value="">All {label}</option>
        {[...new Set(rows.map(row => row[key]).filter(Boolean))].sort().map(v => <option key={v}>{v}</option>)}
      </select>)}
      {Object.values(filters).some(Boolean) && <button type="button" className={secondary} onClick={() => filter({})}>Clear filters</button>}
    </div>}
    <DataTable key={JSON.stringify(filters)} title={title} rows={filtered} columns={columns} subtitle={subtitle}
      pageSize={8} showCsv={false} onPrimaryClick={onSelect ?? set} emptyText={!rows.length && empty ? empty : "No matching records in this scope."} />
    {selected && <Drawer title={title + ' · ' + selected[columns[0].key]} close={() => set(undefined)}>
      {detail ? <>{detail(selected)}<Expand title="Source fields"><Fields values={selected} /></Expand></> : <Fields values={selected} />}
    </Drawer>}
  </>;
}

type Driver = [string, unknown, (() => void)?, boolean?];
export function Drivers({ items, signed = false }: { items: Driver[]; signed?: boolean }) {
  const max = Math.max(1, ...items.map(([,v]) => decimal(v) ? Math.abs(Number(v)) : 0));
  const centered = signed || items.some(([,v]) => Number(v) < 0);
  return <div className="divide-y divide-line">
    {items.map(([label, value, click, subset], i) => {
      const pct = decimal(value) ? Math.abs(Number(value)) / max * (centered ? 50 : 100) : 0;
      const left = centered ? (Number(value) < 0 ? 50 - pct : 50) : 0;
      const Tag = click ? 'button' : 'div';
      return <Tag key={label} onClick={click}
        className="grid w-full grid-cols-[1fr_auto] items-center gap-x-4 gap-y-2 rounded py-3 text-left enabled:hover:bg-rosewash md:grid-cols-[12rem_1fr_10rem]">
        <span className={subset ? "ml-4 border-l-2 border-line pl-3 text-xs" : ""}>{label}</span>
        <span className="relative col-span-2 row-start-2 h-3 rounded-sm bg-subtle md:col-span-1 md:col-start-2 md:row-start-1">
          {centered && <span className="absolute -inset-y-1 left-1/2 border-l border-muted" />}
          <span className="absolute h-full rounded-sm" style={{ width: pct + '%', left: left + '%',
            background: i === 0 ? 'var(--color-wine)' : 'var(--fc-bar)' }} />
        </span>
        <span className="text-right tabular-nums">{money(value)} <span className="inline-block w-4">{click && <ArrowUpRight className="inline" size={14} />}</span></span>
      </Tag>;
    })}
  </div>;
}

export function Request({ load, children }: { load: () => Promise<any>; children: (data: any) => ReactNode }) {
  const [result, set] = useState<{data?: any; error?: string}>({});
  const [attempt, retry] = useState(0);
  // The caller keys this boundary by all filters and actor identity.
  useEffect(() => {
    let live = true;
    load().then(data => { if (live) set({data}); })
      .catch(error => { if (live) set({error: error.message || 'Financial data unavailable'}); });
    return () => { live = false; };
  }, [attempt]);
  if (result.error) return <div role="alert" className={panel}>
    <p>{result.error}</p><button className={secondary} onClick={() => { set({}); retry(attempt + 1); }}>Retry</button>
  </div>;
  if (!('data' in result)) return <p role="status" className={panel}>Loading financial records…</p>;
  if (result.data == null) return <p>No records available for this period.</p>;
  return <>{children(result.data)}</>;
}

export function Example({ label, run }: { label: string; run: () => Promise<Row> }) {
  const [attempt, set] = useState(0);
  return <div className="space-y-2">
    <button type="button" className={secondary} onClick={() => set(attempt + 1)}>{label}</button>
    {attempt > 0 && <Request key={attempt} load={run}>{data => <Fields values={data} />}</Request>}
  </div>;
}
