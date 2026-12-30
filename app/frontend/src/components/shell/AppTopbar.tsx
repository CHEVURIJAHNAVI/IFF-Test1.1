import {geography} from '../../AnalystHome'
import React from 'react';
import { CalendarDays, MapPin, Database, ChevronRight, Home, Menu, PanelLeftClose, PanelLeftOpen, Sparkles, UserCheck } from 'lucide-react';
import { REPORTING_PERIODS } from '../../data/pilotData';
import { ActorProfile, DemoPersona } from '../../services/v1Api';

function getInitials(name: string) {
  const parts = name.trim().split(/\s+/);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return name.slice(0, 2).toUpperCase();
}

export function AppTopbar({
  actor,
  demoPersonas,
  activePageTitle,
  onNavigateHome,
  period,
  onChangePeriod,
  country,
  onChangeCountry,
  currency,
  onChangeCurrency,
  activeRunId,
  onSwitchPersona,
  onSwitchWorkspace,
  onToggleAi,
  canUseAi,
  collapsed,
  onToggleCollapse,
  onOpenMobile,
}: {
  actor: ActorProfile;
  demoPersonas: DemoPersona[];
  activePageTitle: string;
  onNavigateHome: () => void;
  period: string;
  onChangePeriod: (p: string) => void;
  country: string;
  onChangeCountry: (c: string) => void;
  currency: string;
  onChangeCurrency: (curr: string) => void;
  activeRunId?: string;
  onSwitchPersona: (userId: string) => void;
  onSwitchWorkspace: (roleName: string) => void;
  onToggleAi: () => void;
  canUseAi: boolean;
  collapsed: boolean;
  onToggleCollapse: () => void;
  onOpenMobile: () => void;
}) {
  const countryOptions = actor.scope.countries.includes('*')
    ? ['ALL', 'ID', 'NL', 'TH', 'PH', 'US']
    : actor.scope.countries.length > 1
    ? ['ALL', ...actor.scope.countries]
    : actor.scope.countries;

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-white px-4 py-2.5 sm:px-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        {/* Left: Collapse & Breadcrumb */}
        <div className="flex min-w-0 items-center gap-2 text-sm">
          <button
            type="button"
            onClick={onOpenMobile}
            aria-label="Open menu"
            className="inline-flex size-9 items-center justify-center rounded-md border border-line text-ink hover:bg-subtle lg:hidden"
          >
            <Menu className="size-4" />
          </button>
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label="Toggle sidebar" data-expanded={!collapsed}
            className="hidden size-8 items-center justify-center rounded-md border border-line text-muted hover:bg-subtle hover:text-navy lg:inline-flex"
          >
            {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
          </button>
          <button
            type="button"
            onClick={onNavigateHome}
            aria-label="Workspace overview"
            className="inline-flex size-8 items-center justify-center rounded-md text-muted hover:bg-subtle hover:text-teal"
          >
            <Home className="size-4" />
          </button>
          <ChevronRight className="size-4 text-muted" />
          <span className="truncate font-medium text-ink">{activePageTitle}</span>
          {activeRunId && (
            <span className="hidden rounded-full border border-teal-border bg-teal-bg px-2.5 py-0.5 font-mono text-[11px] font-medium text-ink md:inline-block">
              Run {activeRunId}
            </span>
          )}
        </div>

        {/* Right: Compact Context Selectors & Persona Switcher */}
        <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          <div className="context-picker"><CalendarDays aria-hidden="true" size={17}/><select
            aria-label="Reporting period"
            value={period}
            onChange={(e) => onChangePeriod(e.target.value)}
            className="h-8 rounded-md border border-line bg-white px-2 text-xs font-medium text-ink focus:border-teal focus:outline-none"
          >
            {REPORTING_PERIODS.map((p) => (
              <option key={p.id} value={p.id}>
                {p.label}
              </option>
            ))}
          </select></div>

          <div className="context-picker"><MapPin aria-hidden="true" size={17}/><select
            aria-label="Geography scope"
            value={country}
            onChange={(e) => onChangeCountry(e.target.value)}
            className="h-8 rounded-md border border-line bg-white px-2 text-xs font-medium text-ink focus:border-teal focus:outline-none"
          >
            {countryOptions.map((c) => (
              <option key={c} value={c}>
                {geography[c]||c}
              </option>
            ))}
          </select></div>

          <div className="hidden shrink-0 sm:block">
            <div className="context-picker"><Database aria-hidden="true" size={17}/><select
              aria-label="Display currency"
              value={currency}
              onChange={(e) => onChangeCurrency(e.target.value)}
              className="h-8 rounded-md border border-line bg-white px-2 text-xs font-medium text-ink focus:border-teal focus:outline-none"
            >
              <option value="USD">USD</option>
              <option value="EUR">EUR</option>
              <option value="IDR">IDR</option>
              <option value="THB">THB</option>
              <option value="PHP">PHP</option>
            </select></div>
          </div>

          {/* Authorized multi-role switcher (same authenticated identity) */}
          {actor.authorized_roles.length > 1 && (
            <div className="flex items-center gap-1 rounded-md border border-teal-border bg-teal-bg px-2 py-1">
              <UserCheck className="size-3.5 text-teal" />
              <select
                aria-label="Authorized workspace role"
                value={actor.active_role}
                onChange={(e) => onSwitchWorkspace(e.target.value)}
                className="bg-transparent text-xs font-medium text-ink focus:outline-none"
              >
                {actor.authorized_roles.map((r) => (
                  <option key={r} value={r}>
                    Workspace: {r}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Controlled Demo Role Switcher (4 Consolidated Business Workspaces) */}
          {demoPersonas.length > 0 && (
            <div
              title={actor.proposed_persona_notice}
              className="flex items-center gap-2 rounded-full border border-line bg-subtle py-1 pl-1.5 pr-3"
            >
              <span className="inline-flex size-6 items-center justify-center rounded-full bg-navy text-[10px] font-medium text-white">
                {getInitials(actor.display_name)}
              </span>
              <span className="hidden text-[10px] font-semibold uppercase tracking-wide text-muted md:inline">
                Demo Role
              </span>
              <select
                aria-label="Workspace role switcher"
                value={actor.user_id}
                onChange={(e) => onSwitchPersona(e.target.value)}
                className="max-w-[230px] truncate bg-transparent text-xs font-medium text-ink focus:outline-none"
              >
                {demoPersonas.map((p) => (
                  <option key={p.user_id} value={p.user_id}>
                    {p.primary_role} · {p.display_name}
                  </option>
                ))}
              </select>
            </div>
          )}

          {canUseAi && (
            <button
              type="button"
              aria-label="Ask AI" onClick={onToggleAi}
              className="inline-flex h-8 items-center gap-1.5 rounded-md bg-teal px-3 text-xs font-semibold text-white transition-colors hover:bg-teal-dark"
            >
              <Sparkles className="size-3.5" />
              <span>Ask AI</span>
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
