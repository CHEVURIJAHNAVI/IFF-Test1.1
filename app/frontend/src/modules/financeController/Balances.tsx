import React from 'react';
import { type CogsSummary } from '../../services/v1Api';
import { StandardCogsWorkspace } from './cogs/StandardCogsWorkspace';
import { InventoryWorkspace } from './inventory/InventoryWorkspace';
import { decimal, type Screen } from './shared';

const phases: Record<string,string> = { AUTO:'Automatic by material and plant', PHASE_1:'Estimated', PHASE_2:'Consumption' };

export function cogsCoverage(data:CogsSummary) {
  // A source starting D07 is an average-cost record, never a process order.
  const rows = data.lines.map(line => {
    const orders = line.consumption_orders ?? (line.source_references ?? []).filter(id => id && !id.startsWith('D07:'));
    const consumption = !decimal(line.phase2_consumption_amount) ? false :
      (line.consumption_available ?? (orders.length ? true : undefined));
    // Older clients received an ACC fallback amount even without an observed baseline.
    const estimate = line.estimate_available === false ? false :
      line.estimate_inputs === undefined ? undefined :
        !!line.estimate_available && decimal(line.estimate_inputs?.baseline) && decimal(line.phase1_acc_amount);
    const selected = line.phase_applied === 'PHASE_1' ? estimate : consumption;
    return {...line, orders, estimate, consumption, selected};
  });
  const missing = rows.filter(r => r.selected === false).length;
  const unknown = rows.some(r => r.selected === undefined);
  const estimates = rows.filter(r => r.estimate).length;
  const consumption = rows.filter(r => r.consumption).length;
  const legacy = !data.input_coverage || rows.some(r => !r.transition || r.estimate === undefined);
  return {rows, missing, unknown, estimates, consumption, legacy};
}

function percent(value:unknown) {
  return decimal(value) ? Number((Number(value) * 100).toFixed(4)) + '%' : null;
}

export function Cogs({ c }: Screen) {
  return <StandardCogsWorkspace c={c} />;
}

const methods = {FIFO:'FIFO', WEIGHTED_AVG:'Weighted average', LIFO:'LIFO'};
const aging: Record<string,string> = {'0_30':'0–30 days','31_90':'31–90 days','91_plus':'Over 90 days',unknown:'Age unavailable'};
export function ageKey(age: number | null) {
  return age == null ? 'unknown' : age <= 30 ? '0_30' : age <= 90 ? '31_90' : '91_plus';
}

export function Inventory({ c }: Screen) {
  return <InventoryWorkspace c={c} />;
}
