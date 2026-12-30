export function formatDateShort(iso?: string | null): string {
  if (!iso) return '—';
  const parts = iso.split('-');
  if (parts.length !== 3) return iso;
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const m = Number(parts[1]) - 1;
  if (m < 0 || m > 11) return iso;
  return `${parts[2]} ${months[m]} ${parts[0]}`;
}

export function materialBadgeInfo(materialType: string): {
  short: string;
  label: string;
  stripeColor: string;
  pillBg: string;
  pillText: string;
} {
  const t = materialType.toLowerCase();
  if (t.includes('raw')) {
    return {
      short: 'RAW',
      label: 'Raw material',
      stripeColor: '#c98b28',
      pillBg: '#fff8e8',
      pillText: '#8b681f',
    };
  }
  if (t.includes('intermediate')) {
    return {
      short: 'INT',
      label: 'Intermediate',
      stripeColor: '#3973a8',
      pillBg: '#eef5fb',
      pillText: '#386890',
    };
  }
  return {
    short: 'FIN',
    label: 'Finished product',
    stripeColor: '#13847d',
    pillBg: '#e9f8f5',
    pillText: '#14756f',
  };
}

export function relTypeBadgeInfo(relType: string): {
  label: string;
  bg: string;
  text: string;
  stroke: string;
} {
  if (relType === 'intercompany_transfer') {
    return { label: 'IC transfer', bg: '#eef5fb', text: '#346a93', stroke: '#3973a8' };
  }
  if (relType === 'manufacturing') {
    return { label: 'Manufacturing', bg: '#e9f8f5', text: '#13776e', stroke: '#13847d' };
  }
  return { label: 'Planned BOM', bg: '#f1f5f8', text: '#5e6d7a', stroke: '#8b98a5' };
}

export function downloadCsv(filename: string, headers: string[], rows: Array<Array<string | number | null | undefined>>) {
  const escape = (val: string | number | null | undefined) => {
    const s = val === null || val === undefined ? '' : String(val);
    return `"${s.replace(/"/g, '""')}"`;
  };
  const csv = [headers.map(escape).join(','), ...rows.map((r) => r.map(escape).join(','))].join('\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function formatCurrencyCompact(rawVal: string | number | null | undefined, currency = 'USD'): string {
  const num = Number(rawVal ?? 0);
  if (Number.isNaN(num)) return '$0';
  const sign = num < 0 ? '-' : '';
  const abs = Math.abs(num);
  const sym = currency.toUpperCase() === 'USD' ? '$' : `${currency.toUpperCase()} `;

  if (abs >= 1_000_000_000) return `${sign}${sym}${(abs / 1_000_000_000).toFixed(1)}B`;
  if (abs >= 1_000_000) return `${sign}${sym}${(abs / 1_000_000).toFixed(1)}M`;
  if (abs >= 10_000) return `${sign}${sym}${(abs / 1_000).toFixed(1)}k`;
  if (abs >= 1_000) return `${sign}${sym}${Math.round(abs).toLocaleString('en-US')}`;
  if (abs === 0) return `${sym}0`;
  return `${sign}${sym}${abs.toLocaleString('en-US', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
}

export function formatCurrencyExact(rawVal: string | number | null | undefined, currency = 'USD'): string {
  const num = Number(rawVal ?? 0);
  if (Number.isNaN(num)) return '$0.00';
  const sign = num < 0 ? '-' : '';
  const abs = Math.abs(num);
  const sym = currency.toUpperCase() === 'USD' ? '$' : `${currency.toUpperCase()} `;
  return `${sign}${sym}${abs.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
