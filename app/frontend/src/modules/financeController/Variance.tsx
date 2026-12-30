import React, { useState } from 'react';
import { v1Api } from '../../services/v1Api';
import { ManufacturingVarianceWorkspace } from './ManufacturingVarianceWorkspace';
import { Cards, Drawer, Drivers, Example, Expand, Fields, Metric, Records, Status, heading,
  input, money, panel, primary, secondary, type Row, type Screen } from './shared';

const basis = {actual_qty: 'Actual quantity', planned_qty: 'Planned quantity', symmetric: 'Symmetric midpoint'};
const ordering = {cost_first: 'Cost first', markup_first: 'Markup first', symmetric: 'Symmetric'};
const labels: Record<string,string> = {RM_PRICE:'Material price', RM_USAGE:'Material usage', WORK_CENTRE:'Work centre',
  OTHER:'Other', UNRESOLVED:'Unresolved', TP_RELATED:'Transfer pricing within price'};
const fields: Record<string,string> = {RM_PRICE:'price_variance', RM_USAGE:'usage_variance', TP_RELATED:'tp_related_component'};
const recordedFields = 'variance_id:Variance|company_code:Company|plant_id:Plant|order_id:Order|variance_type:Category|amount_local:Recorded:$';

export function contributions(d:Row, key:string): Row[] {
  if (key === 'OTHER' || key === 'UNRESOLVED')
    return d.recorded_references.filter((r:Row) => (r.variance_type || 'UNRESOLVED').toUpperCase() === key);
  if (key === 'WORK_CENTRE') return d.work_centres;
  if (!fields[key]) return d.order_lines;
  const field = fields[key];
  return d.order_lines.filter((r:Row) => r[field] != null && Number(r[field]) !== 0)
    .sort((a:Row,b:Row) => Math.abs(Number(b[field])) - Math.abs(Number(a[field])));
}

function OrderEvidence({row:r}: {row:Row}) {
  const [qty,cost] = r.basis === 'actual_qty' ? ['actual quantity','standard cost'] :
    r.basis === 'planned_qty' ? ['planned quantity','actual cost'] : ['mean quantity','mean cost'];
  return <>
    <p>Price = (actual − standard cost) × {qty}. Usage = (actual − planned quantity) × {cost}.</p>
    <Fields values={{Material:r.component_ipc, Plant:r.plant_id, Batch:r.source_references?.[1],
      'Planned → actual quantity':r.planned_qty + ' → ' + r.actual_qty,
      'Standard → actual unit cost':money(r.std_unit_cost) + ' → ' + money(r.actual_unit_cost),
      'Price variance':money(r.price_variance), 'Of which TP':money(r.tp_related_component),
      'Other price movement':money(r.non_tp_price_variance), 'Usage variance':money(r.usage_variance)}} />
    <p>TP attribution uses the batch uplift on actual quantity, capped at the price variance magnitude and signed to match price.</p>
  </>;
}

export function Manufacturing({ c, data:d }: Screen) {
  return <ManufacturingVarianceWorkspace c={c} />;
}

export function Reconciliation({ c, data:d }: Screen) {
  const [detail, show] = useState(c.intent === 1 ? 'Difference' : '');
  const [company, select] = useState('');
  const recorded = d.recorded_count ? d.d01_recorded_total : null;
  const status = !d.gl_available ? 'Unavailable' : d.gl_reconciled ? 'Within tolerance' : 'Outside tolerance';
  const rows = Array.from(new Set([...Object.keys(d.d01_by_category), ...Object.keys(d.categories)]))
    .filter(k => k !== 'TP_RELATED').map(k => ({category:labels[k] ?? k, recorded:d.d01_by_category[k],
      computed:k === 'UNRESOLVED' ? d.unresolved_before_gl : d.categories[k]}));
  const companies:Row[] = [...(d.company_comparison ?? [])].sort((a,b) => Math.abs(Number(b.difference)) - Math.abs(Number(a.difference)));
  const match = (r:Row) => !company || r.company_code === company;
  const raise = c.raise && c.actor.permissions.includes('financial.exception.assign') &&
    <button className={d.gl_reconciled ? secondary : primary} onClick={() => c.raise?.({category:'GL_RECONCILIATION',
      title:'GL 4010000 review · ' + c.period, detail:'Reporting scope ' + c.country + ' within authorized locations. GL ' +
      money(d.gl_4010000_total) + ' less recorded ' + money(recorded) + ' = ' + money(d.gl_reconciliation_diff) +
      '. ' + status + ' (±' + money(d.gl_tolerance) + ').' + (company ? ' Investigate ' + company + '.' : '')})}>Raise GL exception</button>;
  return <>
    <section className={panel}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={heading}>Account 4010000</h2>
        <Status ok={d.gl_reconciled}>{status} · ±{money(d.gl_tolerance)}</Status>
      </div>
      <Cards>
        <Metric title="GL less recorded" value={money(d.gl_reconciliation_diff)} hint={d.gl_available ? d.gl_reconciled ? 'Compare companies' : 'Investigate difference' : 'Check coverage'} click={() => show('Difference')} />
        <Metric title="GL balance" value={money(d.gl_4010000_total)} hint="Ledger entries" click={d.ledger_references.length ? () => show('Ledger') : undefined} />
        <Metric title="Recorded variance" value={money(recorded)} hint="Manufacturing postings" click={d.recorded_count ? () => show('Recorded') : undefined} />
      </Cards>
      {!d.gl_available && <p>Comparison requires both posting sources and complete company access.</p>}
      <div className="flex flex-wrap gap-2">
        <button className={secondary} onClick={() => c.navigate('variance')}>Investigate manufacturing</button>
        {raise}
      </div>
    </section>
    <Expand title="Independent calculation & source coverage">
      <Records title="Category comparison" rows={rows} fields="category:Category|recorded:Recorded:$|computed:Computed:$"
        subtitle={'Computed ' + money(d.order_count || d.recorded_count || d.work_centres.length ? d.computed_total_variance : null) + ' · Excluded from the GL check'} />
      <p>{d.source_references.join(' · ')}</p>
      <Fields values={{'Unresolved before GL':money(d.unresolved_before_gl),'Unresolved after check':money(d.categories.UNRESOLVED)}} />
    </Expand>
    {detail && <Drawer title={detail + ' · GL 4010000'} close={() => {show(''); select('');}}>
      {detail === 'Difference' && !company ? <>
        <Records title="Company balances" rows={companies} fields="company_code:Company|recorded:Recorded:$|ledger:GL:$|difference:GL less recorded:$"
          subtitle="Select a company for its postings. Missing sources have no difference. Tolerance applies to the overall control."
          onSelect={r => select(r.company_code)} />
        {raise}
      </> : <>
        {company && <button className={secondary} onClick={() => select('')}>← All companies · {company}</button>}
        {detail !== 'Ledger' && <Records title="Recorded sources" rows={d.recorded_references.filter(match)} fields={recordedFields} />}
        {detail !== 'Recorded' && <Records title="Ledger sources" rows={d.ledger_references.filter(match)}
          fields="gl_id:Ledger ID|company_code:Company|account_code:Account|net_amount:Balance:$" />}
        {company && raise}
      </>}
    </Drawer>}
  </>;
}
