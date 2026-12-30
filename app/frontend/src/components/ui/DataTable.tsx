import React, { useMemo, useState } from 'react';
import { ArrowUpDown, ChevronLeft, ChevronRight, Download, Search } from 'lucide-react';

export interface DataColumn<T> {
  key: keyof T & string;
  label: string;
  align?: 'left' | 'right';
  isPrimary?: boolean;
  render?: (row: T) => React.ReactNode;
  sortValue?: (row: T) => string | number;
}

interface DataTableProps<T extends Record<string, unknown>> {
  title: string;
  subtitle?: string;
  columns: DataColumn<T>[];
  rows: T[];
  pageSize?: number;
  searchable?: boolean;
  showCsv?: boolean;
  showFooter?: boolean;
  csvFilename?: string;
  headerActions?: React.ReactNode;
  onPrimaryClick?: (row: T) => void;
  emptyText?: string;
}

function downloadCsv<T extends Record<string, unknown>>(
  filename: string,
  columns: DataColumn<T>[],
  rows: T[]
) {
  const escapeCell = (val: unknown) => {
    const str = String(val ?? '');
    if (/[",\n]/.test(str)) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  };
  const header = columns.map((c) => escapeCell(c.label)).join(',');
  const body = rows.map((r) => columns.map((c) => escapeCell(r[c.key])).join(',')).join('\n');
  const blob = new Blob([`${header}\n${body}`], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function DataTable<T extends Record<string, unknown>>({
  title,
  subtitle,
  columns,
  rows,
  pageSize = 6,
  searchable = true,
  showCsv = true,
  showFooter = true,
  csvFilename = 'export.csv',
  headerActions,
  onPrimaryClick,
  emptyText = 'No matching records found.',
}: DataTableProps<T>) {
  const [search, setSearch] = useState('');
  const [sortKey, setSortKey] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');
  const [page, setPage] = useState(1);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return rows;
    return rows.filter((row) =>
      columns.some((col) => String(row[col.key] ?? '').toLowerCase().includes(q))
    );
  }, [columns, rows, search]);

  const sorted = useMemo(() => {
    if (!sortKey) return filtered;
    const col = columns.find((c) => c.key === sortKey);
    const copy = [...filtered];
    copy.sort((a, b) => {
      const av = col?.sortValue ? col.sortValue(a) : String(a[sortKey] ?? '');
      const bv = col?.sortValue ? col.sortValue(b) : String(b[sortKey] ?? '');
      const cmp =
        typeof av === 'number' && typeof bv === 'number'
          ? av - bv
          : String(av).localeCompare(String(bv), undefined, { numeric: true });
      return sortDir === 'asc' ? cmp : -cmp;
    });
    return copy;
  }, [columns, filtered, sortDir, sortKey]);

  const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const safePage = Math.min(page, totalPages);
  const startIdx = (safePage - 1) * pageSize;
  const pageRows = sorted.slice(startIdx, startIdx + pageSize);

  const handleSort = (key: string) => {
    if (sortKey === key) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortKey(key);
      setSortDir('asc');
    }
    setPage(1);
  };

  return (
    <div className="overflow-hidden rounded-lg border border-line bg-white">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3.5">
        <div>
          <h2 className="text-[16px] font-semibold text-ink">{title}</h2>
          {subtitle && <p className="text-xs text-muted">{subtitle}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {searchable && (
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted"
                aria-hidden="true"
              />
              <input
                type="text"
                value={search}
                onChange={(e) => {
                  setSearch(e.target.value);
                  setPage(1);
                }}
                placeholder="Search records…"
                aria-label={`Search ${title}`}
                className="min-h-10 w-44 rounded-md border border-line bg-[#fcfafb] pl-9 pr-3 text-sm text-ink placeholder:text-muted focus:border-wine focus:outline-none"
              />
            </div>
          )}
          {headerActions}
          {showCsv && (
            <button
              type="button"
              onClick={() => downloadCsv(csvFilename, columns, sorted)}
              className="inline-flex min-h-10 items-center gap-1.5 rounded-md border border-roseedge bg-white px-3 text-sm font-semibold text-wine transition-colors hover:bg-rosewash"
            >
              <Download className="size-4" aria-hidden="true" />
              <span>CSV</span>
            </button>
          )}
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-line bg-white">
              {columns.map((col) => (
                <th
                  key={col.key}
                  className={`whitespace-nowrap px-4 py-3 text-xs font-semibold text-muted ${
                    col.align === 'right' ? 'text-right' : 'text-left'
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => handleSort(col.key)}
                    className={`inline-flex items-center gap-1 hover:text-wine ${
                      col.align === 'right' ? 'flex-row-reverse' : ''
                    }`}
                  >
                    <span>{col.label}</span>
                    <ArrowUpDown className="size-3 text-muted/70" aria-hidden="true" />
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pageRows.length === 0 ? (
              <tr>
                <td colSpan={columns.length} className="px-4 py-8 text-center text-sm text-muted">
                  {emptyText}
                </td>
              </tr>
            ) : (
              pageRows.map((row, idx) => (
                <tr
                  key={idx}
                  className="border-b border-line last:border-b-0 hover:bg-[#faf9fa]"
                >
                  {columns.map((col) => {
                    const cellContent = col.render ? col.render(row) : String(row[col.key] ?? '');
                    return (
                      <td
                        key={col.key}
                        className={`px-4 py-3 text-sm text-ink ${
                          col.align === 'right' ? 'text-right tabular-nums' : 'text-left'
                        }`}
                      >
                        {col.isPrimary && onPrimaryClick ? (
                          <button
                            type="button"
                            onClick={() => onPrimaryClick(row)}
                            className="whitespace-nowrap text-left font-medium text-wine hover:underline"
                          >
                            {cellContent}
                          </button>
                        ) : (
                          cellContent
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {showFooter && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-5 py-2.5 text-xs text-muted">
          <span className="tabular-nums">
            {sorted.length === 0
              ? '0 records'
              : `${startIdx + 1}\u2013${Math.min(startIdx + pageSize, sorted.length)} of ${sorted.length} records`}
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              aria-label="Previous page"
              disabled={safePage <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex size-7 items-center justify-center rounded border border-line text-muted hover:border-roseedge hover:text-wine disabled:opacity-40"
            >
              <ChevronLeft className="size-4" />
            </button>
            <span className="tabular-nums">
              Page {safePage} of {totalPages}
            </span>
            <button
              type="button"
              aria-label="Next page"
              disabled={safePage >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="inline-flex size-7 items-center justify-center rounded border border-line text-muted hover:border-roseedge hover:text-wine disabled:opacity-40"
            >
              <ChevronRight className="size-4" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
