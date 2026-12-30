import React, { useMemo, useState } from 'react';
import { ArrowRight, Calculator } from 'lucide-react';
import { v1Api } from '../../services/v1Api';
import { ExplainDrawer } from '../../components/shell/ExplainDrawer';
import { Cards, Expand, Fields, Metric, Request, Status, heading, money, panel, primary, secondary,
  type Trace, type Draft, type Context, type Row, type Screen } from './shared';
import { Manufacturing, Reconciliation } from './Variance';
import { Cogs, Inventory } from './Balances';
import { Exceptions } from './Exceptions';
import { ReportsSubmissionsWorkspace } from './reports/ReportsSubmissionsWorkspace';
import { ForecastScenariosWorkspace } from './forecast/ForecastScenariosWorkspace';
import { FlowOptimizationWorkspace } from './optimization/FlowOptimizationWorkspace';
import './finance.css';

function Reports({ c }: Screen) {
  return <ReportsSubmissionsWorkspace c={c} />;
}

function ForecastScenarios({ c }: Screen) {
  return <ForecastScenariosWorkspace c={c} />;
}

function FlowOptimization({ c }: Screen) {
  return <FlowOptimizationWorkspace c={c} />;
}

const destinations: Record<string, [string, React.ComponentType<Screen>, string?]> = {
  overview: ['Finance Workspace', Overview],
  variance: ['Manufacturing Variance', Manufacturing, 'manufacturing_variance'],
  cogs: ['Standard COGS Normalization', Cogs, 'cogs_normalization'],
  inventory: ['Inventory & GIT', Inventory, 'inventory_attribution'],
  reconciliation: ['GL Reconciliation', Reconciliation, 'gl_reconciliation'],
  exceptions: ['Exceptions & Reviews', Exceptions],
  reports: ['Reports & Submissions', Reports],
  forecast: ['Forecast & Scenarios', ForecastScenarios],
  optimization: ['Flow Optimization', FlowOptimization],
};
export const financePages = Object.keys(destinations);

// Collect successive authorized pages before filtering, sorting or counting contributions.
async function summary(fetchPage: (query: Record<string,string>) => Promise<Row>, query: Record<string,string>,
  rows: string, count: string) {
  const response = await fetchPage({ ...query, limit: '500' });
  const records: Row[] = response[rows];
  while (records.length < response[count]) {
    const next = await fetchPage({ ...query, offset: String(records.length), limit: '500' });
    if (!next[rows]?.length || next[count] !== response[count]) throw new Error('Records changed during loading. Refresh this summary.');
    records.push(...next[rows]);
  }
  return response;
}

const questions: Record<string,string> = {
  overview: 'What needs my attention before financial close?',
  variance: 'What caused the manufacturing cost difference?',
  cogs: 'How much product cost comes from transfer-price changes?',
  inventory: 'How much exposure remains in stock or transit?',
  reconciliation: 'Do recorded amounts reconcile with the general ledger?',
  exceptions: 'Which financial issues need my attention?',
  reports: 'Is my reporting package prepared and ready for Controller review?',
  forecast: 'What financial impacts and scenarios should I plan for?',
  optimization: 'How can we improve global after-tax profitability across qualified product flows?',
};

export function FinanceController(props: Context) {
  const [trail, setTrail] = useState<string[]>([]);
  const [trace, setTrace] = useState<Trace>();
  const [draft, setDraft] = useState<Draft>();
  const last = trail[trail.length - 1];
  function visit(page:string, intent = 0, next?:Draft, orders?:Trace) {
    if (!props.actor.navigation.some(n => n.page_id === page)) return;
    setTrace(orders);
    setDraft(next);
    setTrail([...trail, props.page]);
    props.navigate(page,intent);
  }
  function back() {
    setTrace(undefined);
    setDraft(undefined);
    setTrail(trail.slice(0,-1));
    props.navigate(last);
  }
  return <Workspace key={props.page} {...props} navigate={visit} draft={draft}
    trace={trace} traceOrders={orders => visit('variance',1,undefined,orders)}
    raise={next => visit('exceptions',2,next)} previous={last} back={back} />;
}

function Workspace(c: Context & {previous?:string; back:()=>void}) {
  const [title, Page, metric] = destinations[c.page];
  const [attempt, set] = useState(0);
  const [settingsOpen, showSettings] = useState(false);
  const [drawer, evidence] = useState('');
  const context = useMemo(() => {
    const options: Record<string,string> = { variance_basis: c.varianceBasis,
      decomposition_mode: c.decompositionMode, inventory_method: c.inventoryMethod };
    if (c.phase !== 'AUTO') options.phase_override = c.phase;
    if (c.country !== 'ALL') options.country = c.country;
    return options;
  }, [c.varianceBasis, c.decompositionMode, c.inventoryMethod, c.phase, c.country]);
  const scope = c.actor.scope;
  const restricted = [scope.countries, scope.entities, scope.plants].some(list => !list.includes('*'));
  const geography = c.page === 'exceptions' ? restricted ? 'Your submissions' : 'All authorized reviews'
    : c.country === 'ALL' ? restricted ? 'Authorized locations' : 'Global' : c.country;
  const query = { period: c.period, ...(c.runId ? {run_id: c.runId} : {}), ...context };
  const load = () => {
    switch (c.page) {
      case 'overview': return v1Api.workspaceIntelligence({ ...query, currency: 'USD' });
      case 'exceptions': return Promise.resolve({});
      case 'cogs': return Promise.resolve({});
      case 'inventory': return Promise.resolve({});
      case 'variance': return Promise.resolve({});
      case 'reconciliation': return Promise.resolve({});
      case 'reports': return Promise.resolve({});
      case 'forecast': return Promise.resolve({});
      case 'optimization': return Promise.resolve({});
      default: return summary(v1Api.varianceSummary, {...query, include_evidence:'true'}, 'order_lines', 'total_order_lines');
    }
  };
  return <div className="fc space-y-4 text-sm text-ink">
    {c.previous && <button className="text-xs hover:underline" onClick={c.back}>← Back to {destinations[c.previous][0]}</button>}
    <header className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h1 className="text-xl font-medium tracking-tight sm:text-[22px]">{questions[c.page]}</h1>
        <div className="mt-1 text-xs text-muted">{title} · {c.period} · {geography} · Synthetic data
          {c.page !== 'exceptions' && <> · USD{c.currency !== 'USD' && ' (no ledger conversion)'}</>}
          {c.runId && <> · Run linked · Current period calculations</>}
          {c.phase !== 'AUTO' && ['overview','cogs'].includes(c.page) && ' · Phase override'}
        </div>
      </div>
      {metric && <button className={secondary} onClick={() => evidence(metric)}><Calculator className="mr-2 inline" size={15} />Calculation & evidence</button>}
    </header>
    {attempt > 0 && c.page === 'exceptions' && <p role="status">Review queue updated.</p>}
    <Request key={JSON.stringify([query,attempt])} load={load}>
      {data => <Page c={{...c, intent: attempt || settingsOpen ? 0 : c.intent, settingsOpen, showSettings}}
        data={data} evidence={evidence} refresh={() => set(attempt + 1)} />}
    </Request>
    {drawer && <ExplainDrawer metricId={drawer} period={c.period} runId={c.runId} context={context} onClose={() => evidence('')} />}
  </div>;
}

type Investigation = { title:string; reason:string; page:string; intent?:number };
export function investigations(f:Row, controls:Row) {
  const issues: Investigation[] = [];
  const missing: Investigation[] = [];
  const open = controls.critical_exceptions;
  if (f.data_blocked) issues.push({title:'Critical data block', reason:'Review close checks', page:'close'});
  if (f.gl_difference == null) missing.push({title:'GL comparison', reason:'Incomplete coverage', page:'reconciliation'});
  else if (!controls.gl_reconciled) issues.push({title:'GL outside tolerance',reason:money(f.gl_difference),page:'reconciliation',intent:1});
  if (controls.urgent_open) issues.push({title:'High or critical reviews', reason:controls.urgent_open + ' open',page:'exceptions',intent:3});
  if (controls.cogs_inputs_missing) missing.push({title:'COGS input coverage', reason:controls.cogs_inputs_missing + ' rows incomplete',page:'cogs',intent:1});
  if (f.reference_difference == null) {
    if (!controls.cogs_inputs_missing) missing.push({title:'COGS reference',reason:'Unavailable for this scope',page:'cogs'});
  } else if (Number(f.reference_difference) !== 0) issues.push({title:'COGS reference difference', reason:money(f.reference_difference), page:'cogs',intent:1});
  if (controls.net_to_zero_verified === false) issues.push({title:'Group elimination',reason:'Review residual',page:'country'});
  if (open > (controls.urgent_open ?? 0)) issues.push({title:'Review queue',reason:open + ' open in total',page:'exceptions',intent:1});
  if (f.reserve == null || f.transit_unverified) missing.push({title:'Inventory coverage',reason:'Check stock and transit',page:'inventory'});
  return {issues,missing};
}

function Overview({ data, c, evidence }: Screen) {
  const f = data.finance;
  const l1 = data.level1_understand;
  const controls = l1.financial_assurance;
  const {issues,missing} = investigations(f,controls);
  const canGo = (page: string) => c.actor.navigation.some(n => n.page_id === page);
  const link = (page:string,intent = 0) => canGo(page) ? () => c.navigate(page,intent) : undefined;
  const reviewFirst = issues.length > 0 || missing.length > 0;
  const row = ({title,reason,page,intent}:Investigation) =>
    <button key={title} disabled={!canGo(page)} className={'flex w-full flex-wrap items-center gap-3 py-3 text-left enabled:hover:bg-subtle ' + (issues[0]?.title === title ? 'font-medium' : '')} onClick={link(page,intent)}>
      <span className="mr-auto">{title}</span><span className="font-medium tabular-nums">{reason}</span>{canGo(page) && (issues[0]?.title === title ? <span className={primary}>Investigate →</span> : <ArrowRight size={16} />)}
    </button>;
  return <>
    <Cards>
      <Metric title="Manufacturing variance" value={money(f.variance)} hint="Production cost" click={link('variance')} />
      <Metric title="COGS adjustment" value={money(f.cogs)} hint={controls.cogs_inputs_missing ? 'Provisional · Incomplete inputs' : c.phase === 'AUTO' ? 'Automatic selection' : 'Phase override'} click={link('cogs')} />
      <Metric title="Inventory TP reserve" value={money(f.reserve)} hint="Held in stock" click={link('inventory',1)} />
      <Metric title="GL difference" value={money(f.gl_difference)} hint={f.gl_difference == null ? 'Incomplete coverage' : controls.gl_reconciled ? 'Within tolerance' : 'Outside tolerance'} click={link('reconciliation')} />
    </Cards>
    <section className={panel}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={heading}>Before close</h2>
        <Status ok={!missing.length && ['Controls passed','Approved run on file'].includes(controls.close_readiness)}>
          {controls.close_readiness}{missing.length > 0 && ' · Limited coverage'}
        </Status>
      </div>
      <div className="divide-y divide-line border-y border-line">
        {issues.length ? issues.map(row) : <p className="py-3">No outstanding issues in the available checks.</p>}
        {missing.length > 0 && <div className="text-muted">{missing.map(row)}</div>}
      </div>
      <div className="flex flex-wrap gap-2">
        {canGo('close') && <button className={reviewFirst ? secondary : primary} onClick={link('close')}>Open financial close</button>}
        {canGo('exceptions') && <button className={secondary} onClick={link('exceptions')}>Review exceptions</button>}
        {c.actor.permissions.includes('ai.assistant.use') && <button className={secondary} onClick={c.openAssistant}>Ask assistant</button>}
      </div>
    </section>
    <Expand title="Methodology, assumptions & evidence">
      <p>{l1.headline}</p><p>{data.level2_investigate.non_double_counting_note}</p>
      <Fields values={{Assumptions: l1.ai_insight.assumptions.join(' '), Scope: l1.ai_insight.uncertainty_or_missing_info}} />
      <div className="flex flex-wrap gap-2">{['variance','cogs','inventory','reconciliation'].map(p =>
        <button key={p} className={secondary} onClick={() => evidence(destinations[p][2]!)}>{destinations[p][0]} evidence</button>)}</div>
    </Expand>
  </>;
}
