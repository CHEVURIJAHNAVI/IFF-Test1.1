import React, { useState, type FormEvent } from 'react';
import { v1Api } from '../../services/v1Api';
import { Drawer, Expand, Fields, Records, Request, heading, input, panel, primary, secondary,
  type Row, type Screen, type Context } from './shared';

const high = (r:Row) => ['HIGH','CRITICAL'].includes(r.severity);
export function queueCounts(rows: Row[]) {
  const open = rows.filter(r => r.status === 'OPEN');
  return {open:open.length, urgent:open.filter(high).length, owned:open.filter(r => r.owner_role).length,
    resolved:rows.filter(r => r.status === 'RESOLVED').length};
}

const severityOrder = ['CRITICAL','HIGH','MEDIUM','LOW'];
export function priority(a:Row,b:Row) {
  const rank = (r:Row) => severityOrder.includes(r.severity) ? severityOrder.indexOf(r.severity) : severityOrder.length;
  return Number(b.status === 'OPEN') - Number(a.status === 'OPEN') || rank(a) - rank(b)
    || String(b.created_at ?? '').localeCompare(String(a.created_at ?? ''));
}

function History({ id }: { id?:string }) {
  return <Request load={() => v1Api.auditEvents()}>{data =>
    <Records title="Application audit history" subtitle="Latest 100 authorized application events across all periods. Restricted users see their own events."
      rows={data.application_audit_events.filter((r:Row) => !id || r.resource_id === id)}
      fields="event_id:Event|created_at:Time|actor_role:Role|action:Action|resource_id:Record|correlation_id:Correlation" />
  }</Request>;
}

function Raise({ c, saved }: { c:Context; saved: () => void }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const read = (name:string) => String(form.get(name) ?? '').trim();
    if (!read('title') || !read('detail') || !read('owner_role')) {
      setError('Enter a title, description and review owner.');
      return;
    }
    setPending(true);
    try {
      await v1Api.createException({period:c.period, run_id:c.runId, category:read('category'), severity:read('severity'),
        title:read('title'), detail:read('detail'), owner_role:read('owner_role')});
      saved();
    } catch (e) {
      setError(String(e));
      setPending(false);
    }
  }
  return <form onSubmit={submit} className="grid gap-4">
    <p>New review for {c.period}{c.runId && ' · ' + c.runId}</p>
    <label>Category <select name="category" className={input} defaultValue={c.draft?.category ?? ''} required>
      <option value="">Choose category</option><option value="GL_RECONCILIATION">GL reconciliation</option>
      <option value="MANUFACTURING_VARIANCE">Manufacturing variance</option><option value="COGS">COGS</option>
      <option value="INVENTORY">Inventory & GIT</option><option value="OTHER">Other</option>
    </select></label>
    <label>Severity <select name="severity" className={input} defaultValue="" required>
      <option value="">Choose severity</option>{['LOW','MEDIUM','HIGH','CRITICAL'].map(v => <option key={v}>{v}</option>)}
    </select></label>
    <label>Title <input className={input + ' w-full'} required name="title" defaultValue={c.draft?.title} /></label>
    <label>Financial discrepancy and supporting references <textarea className={input + ' w-full'} rows={4} name="detail" defaultValue={c.draft?.detail} required /></label>
    <label>Owner role <input className={input + ' w-full'} required name="owner_role" /></label>
    {error && <p role="alert">{error}</p>}
    <button className={primary} disabled={pending}>{pending ? 'Creating…' : 'Create open exception'}</button>
  </form>;
}

export function Exceptions({c, data, refresh}:Screen) {
  const canCreate = c.actor.permissions.includes('financial.exception.assign');
  const canAudit = c.actor.permissions.includes('audit.history.read');
  const [creating, create] = useState(!!c.draft && canCreate);
  const [selected, select] = useState<Row>();
  const [filter, set] = useState(c.intent === 12 ? 'Resolved' : c.intent === 3 ? 'Urgent' : 'Open');
  const [category, setCategory] = useState('');
  const [severity, setSeverity] = useState('');
  const [error, fail] = useState('');
  const [busy, working] = useState(false);
  const rows: Row[] = Array.isArray(data) ? data : [];
  const counts = queueCounts(rows);
  const views = {Open:counts.open,Urgent:counts.urgent,Owned:counts.owned,Resolved:counts.resolved,All:rows.length};
  const visible = rows.filter(r => (!category || category === r.category) && (!severity || severity === r.severity) &&
    (filter === 'All' || (filter === 'Resolved' ? r.status === 'RESOLVED' :
      r.status === 'OPEN' && (filter === 'Urgent' ? high(r) : filter === 'Owned' ? !!r.owner_role : true)))).sort(priority);
  const apply = (value:string) => { set(value); setSeverity(''); setCategory(''); };
  async function resolve(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const note = String(new FormData(event.currentTarget).get('note') ?? '').trim();
    if (!note || !selected) return;
    working(true);
    try { await v1Api.resolveException(selected.exception_id, note); refresh(); }
    catch (e) { fail(String(e)); working(false); }
  }
  return <>
    <section className="space-y-3">
      <div className="fc-views">
        {Object.entries(views).map(([name,count]) => <button key={name} aria-pressed={filter === name}
          onClick={() => apply(name)}>{name === 'Urgent' ? 'High or critical' : name === 'Owned' ? 'With owner' : name} · {count}</button>)}
      </div>
      <div className="flex flex-wrap gap-3">
        {(['category','severity'] as const).map(key => <select key={key} aria-label={key} className={input}
          value={key === 'category' ? category : severity} onChange={e => (key === 'category' ? setCategory : setSeverity)(e.target.value)}>
          <option value="">{key === 'category' ? 'All categories' : 'All severities'}</option>
          {Array.from(new Set(rows.map(r => r[key]).filter(Boolean))).map(v => <option key={v}>{v}</option>)}
        </select>)}
        {canCreate && <button className={primary + ' sm:ml-auto'} onClick={() => create(true)}>Raise exception</button>}
      </div>
      <Records key={[filter,category,severity].join('|')} title="Review queue" rows={visible}
        empty={filter === 'Open' && !counts.open ? 'No open issues in this review scope.' : 'No matching reviews. Change the filters or select All.'}
        subtitle={rows.some(r => r.source === 'quarantine') ? 'Includes open data quarantine across periods.' : 'Period reviews across authorized locations.'}
        fields="title:Exception|category:Category|severity:Severity|owner_role:Owner|status:Status|created_at:Created" onSelect={select} />
    </section>
    {canAudit && <Expand title="Audit history"><History /></Expand>}
    {creating && <Drawer title="Raise exception" close={() => create(false)}><Raise c={c} saved={refresh} /></Drawer>}
    {selected && <Drawer title={selected.title} close={() => { select(undefined); fail(''); }}>
      <p className={heading}>{selected.detail}</p>
      <Fields values={{Status:selected.status,Severity:selected.severity,'Review owner':selected.owner_role ?? 'Unassigned',
        [selected.source === 'quarantine' ? 'Recommended action' : 'Review note']:selected.resolution_note ?? 'None recorded'}} />
      <Expand title="Review references">
        <Fields values={{Reference:selected.exception_id, Period:selected.source === 'quarantine' ? 'All periods' : selected.period,
          Run:selected.run_id, Category:selected.category,
          Updated:selected.updated_at}} />
      </Expand>
      {canAudit && <Expand title="Matching recent events"><History id={selected.exception_id} /></Expand>}
      {c.actor.permissions.includes('financial.exception.resolve') && selected.status === 'OPEN' && selected.exception_id.startsWith('EXC-') &&
        <form onSubmit={resolve}><label>Resolution evidence <textarea className={input} required name="note" /></label>
          <button className={secondary} disabled={busy}>Resolve</button>{error && <p role="alert">{error}</p>}</form>}
    </Drawer>}
  </>;
}
