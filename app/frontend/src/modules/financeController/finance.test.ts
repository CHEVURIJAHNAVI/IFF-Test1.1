import { describe, expect, it } from 'vitest';
import { ageKey, cogsCoverage } from './Balances';
import { investigations } from './FinanceController';
import { contributions } from './Variance';
import { priority, queueCounts } from './Exceptions';
import { money } from './shared';

describe('COGS input coverage', () => {
  const line = {ipc:'FG', plant_id:'TH1', phase_applied:'PHASE_2' as const,
    selected_amount:'2675.29', phase1_acc_amount:'0.00', phase2_consumption_amount:'2675.29',
    source_references:['ORD-1']};
  const summary = {lines:[line], total_lines:1, phase1_acc_total:'0.00',
    phase2_consumption_total:'2675.29', selected_cogs_normalization:'2675.29'};
  it('shows supported consumption without treating absent API fields as missing inputs', () => {
    const result = cogsCoverage(summary);
    expect(result.legacy).toBe(true);
    expect(result.consumption).toBe(1);
    expect(result.missing).toBe(0);
    expect(result.rows[0].estimate).toBeUndefined();
  });
  it('never treats an average-cost reference as a consumption order', () => {
    const result = cogsCoverage({...summary,lines:[{...line,source_references:['D07:FG@TH1']}]});
    expect(result.rows[0].orders).toEqual([]);
    expect(result.unknown).toBe(true);
  });
  it('respects explicit missing evidence and recognizes an observed zero baseline', () => {
    const row = {...line, consumption_available:false, estimate_available:true,
      estimate_inputs:{average_cost:0,baseline:0,unit:'KG',sales_volume:'1'}};
    const result = cogsCoverage({...summary,lines:[row]});
    expect(result.missing).toBe(1);
    expect(result.estimates).toBe(1);
    const fallback = {...row,phase_applied:'PHASE_1' as const,estimate_inputs:{...row.estimate_inputs,baseline:null}};
    expect(cogsCoverage({...summary,lines:[fallback]}).missing).toBe(1);
  });
});

describe('Finance Controller presentation', () => {
  it('keeps signed decimal balances precise and separates zero from missing values', () => {
    expect(money('-9007199254740993.25')).toBe('−$9,007,199,254,740,993.25');
    expect(money('0.00')).toBe('$0.00');
    for (const missing of ['', null, undefined, NaN]) expect(money(missing)).toBe('Unavailable');
  });
  it('matches stock aging boundaries without assuming missing ages are new', () => {
    expect([0,30,31,90,91,null].map(ageKey)).toEqual(['0_30','0_30','31_90','31_90','91_plus','unknown']);
  });
  it('counts only open records for severity and ownership', () => {
    const rows = [
      { status:'OPEN', severity:'HIGH', owner_role:'Controller' },
      { status:'OPEN', severity:'CRITICAL' },
      { status:'RESOLVED', severity:'HIGH', owner_role:'Analyst' },
      { status:'SUBMITTED', severity:'LOW' },
    ];
    expect(queueCounts(rows)).toEqual({ open:2, urgent:2, owned:1, resolved:1 });
  });
  it('prioritizes outstanding issues and separates unavailable checks from failures', () => {
    const f = {gl_difference:'0.50', reference_difference:'0.00', reserve:'0.00'};
    const ok = {critical_exceptions:0, urgent_open:0, gl_reconciled:true,net_to_zero_verified:true};
    expect(investigations(f,ok)).toEqual({issues:[],missing:[]});
    expect(investigations({...f,reference_difference:null},ok).missing[0].page).toBe('cogs');
    const {issues} = investigations({...f,gl_difference:'2.00',reference_difference:'20.00'},
      {...ok,gl_reconciled:false,urgent_open:1,critical_exceptions:1});
    expect(issues.map(i => i.page)).toEqual(['reconciliation','exceptions','cogs']);
  });
  it('filters price, usage and embedded transfer price records independently', () => {
    const d = {order_lines:[
      {price_variance:'0',usage_variance:'2',tp_related_component:'0'},
      {price_variance:'-1',usage_variance:'0',tp_related_component:'0'},
      {price_variance:'3',usage_variance:'0',tp_related_component:'1'}]};
    expect(contributions(d,'RM_PRICE')).toEqual([d.order_lines[2],d.order_lines[1]]);
    expect(contributions(d,'TP_RELATED')).toEqual([d.order_lines[2]]);
    expect(contributions(d,'RM_USAGE')).toEqual([d.order_lines[0]]);
  });
  it('ranks open issues by severity ahead of completed reviews', () => {
    const rows = [{status:'RESOLVED',severity:'HIGH'},{status:'OPEN',severity:'LOW'},{status:'OPEN',severity:'CRITICAL'}];
    expect(rows.sort(priority).map(r => r.severity)).toEqual(['CRITICAL','LOW','HIGH']);
  });
});
