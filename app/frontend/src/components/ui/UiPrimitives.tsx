import React from 'react';
import {
  AlertCircle,
  AlertTriangle,
  Check,
  CheckCircle2,
  Circle,
  Clock,
  Info,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';

export function PrimaryButton({
  children,
  className = '',
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-md border border-wine bg-wine px-3.5 text-sm font-semibold text-white transition-colors hover:bg-wine-hover disabled:cursor-not-allowed disabled:opacity-45 ${className}`}
    >
      {children}
    </button>
  );
}

export function SecondaryButton({
  children,
  className = '',
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type="button"
      {...props}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-md border border-roseedge bg-white px-3.5 text-sm font-semibold text-wine transition-colors hover:bg-rosewash disabled:cursor-not-allowed disabled:opacity-45 ${className}`}
    >
      {children}
    </button>
  );
}

export function KpiCard({
  title,
  value,
  subtext,
  icon,
}: {
  title: string;
  value: string;
  subtext: string;
  icon?: React.ReactNode;
}) {
  return (
    <div className="rounded-lg border border-line bg-white px-4 py-3.5">
      <div className="flex items-start justify-between gap-2">
        <span className="text-sm font-medium text-muted">{title}</span>
        {icon && (
          <span className="inline-flex size-8 shrink-0 items-center justify-center rounded-md bg-rosewash text-wine">
            {icon}
          </span>
        )}
      </div>
      <div className="mt-1 text-[24px] font-semibold leading-8 tracking-[-0.035em] text-ink tabular-nums">
        {value}
      </div>
      <div className="mt-0.5 text-sm leading-5 text-muted">{subtext}</div>
    </div>
  );
}

const WINE_ATTENTION_STATUSES = new Set([
  'In progress',
  'Blocked',
  'Stale',
  'Requires review',
  'Pending review',
  'Observed · pending review',
  'Critical',
  'Rejected',
]);

export function StatusPill({ status }: { status: string }) {
  const isAttention = WINE_ATTENTION_STATUSES.has(status);
  const pillCls = isAttention
    ? 'border-roseedge bg-rosewash text-wine'
    : 'border-line bg-[#faf9fa] text-ink';

  let Icon = CheckCircle2;
  if (status === 'Completed' || status === 'Ready' || status === 'Confirmed' || status === 'Verified' || status === 'Active' || status === 'Approved' || status === 'Passed') {
    Icon = Check;
  } else if (status === 'In progress' || status === 'Pending review' || status === 'Observed · pending review') {
    Icon = Clock;
  } else if (status === 'Not started' || status === 'Draft' || status.startsWith('Draft')) {
    Icon = Circle;
  } else if (status === 'Blocked' || status === 'Critical' || status === 'Rejected') {
    Icon = ShieldAlert;
  } else if (status === 'Stale' || status === 'Requires review') {
    Icon = AlertCircle;
  } else if (status === 'Inferred') {
    Icon = Info;
  }

  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-semibold ${pillCls}`}
    >
      <Icon className="size-3 shrink-0" aria-hidden="true" />
      <span>{status}</span>
    </span>
  );
}

export function AlertBanner({
  variant = 'info',
  title,
  message,
  action,
}: {
  variant?: 'warning' | 'info' | 'verified';
  title?: string;
  message: string;
  action?: React.ReactNode;
}) {
  const Icon = variant === 'warning' ? AlertTriangle : variant === 'verified' ? ShieldCheck : Info;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-roseedge bg-rosewash px-4 py-3">
      <div className="flex items-start gap-2.5 text-sm leading-5 text-ink">
        <Icon className="mt-0.5 size-4 shrink-0 text-wine" aria-hidden="true" />
        <div>
          {title && <span className="font-semibold text-ink">{title} — </span>}
          <span className={title ? 'text-muted' : 'text-ink'}>{message}</span>
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
