import React, { useState } from 'react';
import { v1Api } from '../../services/v1Api';
import { ManufacturingVarianceWorkspace } from './ManufacturingVarianceWorkspace';
import { FinancialReconciliationWorkspace } from './reconciliation/FinancialReconciliationWorkspace';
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

export function Reconciliation({ c }: Screen) {
  return <FinancialReconciliationWorkspace c={c} />;
}
