import { describe, expect, it } from 'vitest';
import { formatCurrencyCompact, formatCurrencyExact, formatDateShort, materialBadgeInfo, relTypeBadgeInfo } from './formatters';

describe('formatters', () => {
  it('formats international USD currency cleanly in compact and exact forms', () => {
    expect(formatCurrencyCompact('243557.59', 'USD')).toBe('$243.6k');
    expect(formatCurrencyCompact('-1731.17', 'USD')).toBe('-$1,731');
    expect(formatCurrencyExact('243557.59', 'USD')).toBe('$243,557.59');
  });

  it('formats ISO dates cleanly', () => {
    expect(formatDateShort('2026-04-01')).toBe('01 Apr 2026');
    expect(formatDateShort(null)).toBe('—');
  });

  it('returns distinct badge tokens per material type', () => {
    expect(materialBadgeInfo('raw material').short).toBe('RAW');
    expect(materialBadgeInfo('intermediate product').short).toBe('INT');
    expect(materialBadgeInfo('finished product').short).toBe('FIN');
  });

  it('returns distinct labels and strokes per relationship type', () => {
    expect(relTypeBadgeInfo('intercompany_transfer').label).toBe('IC transfer');
    expect(relTypeBadgeInfo('manufacturing').label).toBe('Manufacturing');
    expect(relTypeBadgeInfo('planned_bom').label).toBe('Planned BOM');
  });
});
