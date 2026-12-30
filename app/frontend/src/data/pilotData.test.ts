import { describe, expect, it } from 'vitest';
import {
  MODULES,
  computeRouteEconomics,
  getSixMonthWindowLabels,
} from './pilotData';

describe('pilotData', () => {
  it('defines all 12 enterprise modules', () => {
    expect(MODULES).toHaveLength(12);
    const totalTabs = MODULES.reduce((acc, m) => acc + m.tabs.length, 0);
    expect(totalTabs).toBeGreaterThanOrEqual(20);
  });

  it('computes route economics baseline helper cleanly', () => {
    const th = computeRouteEconomics('Thailand', 1000, 5, 20);
    expect(th.landedCost).toBe(187.5);
    expect(th.afterTaxProfit).toBe(34);
    expect(th.feasible).toBe(true);
    expect(th.constraintLabel).toBe('Feasible');

    const ph = computeRouteEconomics('Philippines', 1000, 3, 22);
    expect(ph.feasible).toBe(false);
    expect(ph.constraintLabel).toBe('Infeasible \u00b7 150 kg above capacity');
  });

  it('shifts six-month trend window cleanly per reporting period', () => {
    expect(getSixMonthWindowLabels('2025-12')).toEqual(['Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']);
    expect(getSixMonthWindowLabels('2025-11')).toEqual(['Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov']);
  });
});
