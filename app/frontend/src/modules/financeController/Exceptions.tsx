import React from 'react';
import { ExceptionsWorkspace } from './exceptions/ExceptionsWorkspace';
import type { Row, Screen } from './shared';

const high = (r: Row) => ['HIGH', 'CRITICAL'].includes(r.severity);
export function queueCounts(rows: Row[]) {
  const open = rows.filter((r) => r.status === 'OPEN');
  return {
    open: open.length,
    urgent: open.filter(high).length,
    owned: open.filter((r) => r.owner_role).length,
    resolved: rows.filter((r) => r.status === 'RESOLVED').length,
  };
}

const severityOrder = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'];
export function priority(a: Row, b: Row) {
  const rank = (r: Row) => (severityOrder.includes(r.severity) ? severityOrder.indexOf(r.severity) : severityOrder.length);
  return (
    Number(b.status === 'OPEN') - Number(a.status === 'OPEN') ||
    rank(a) - rank(b) ||
    String(b.created_at ?? '').localeCompare(String(a.created_at ?? ''))
  );
}

export function Exceptions({ c }: Screen) {
  return <ExceptionsWorkspace c={c} />;
}
