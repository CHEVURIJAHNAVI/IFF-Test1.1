import React from 'react';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Box,
  CalendarCheck,
  Database,
  FileSpreadsheet,
  GitBranch,
  Globe,
  Layers,
  LayoutGrid,
  Home, Search, ChevronRight,
  Scale,
  Settings,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
  X,
  CheckCircle2,
  ClipboardCheck,
  Truck,
  Gauge,
} from 'lucide-react';
import { NavItem } from '../../services/v1Api';

const PAGE_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  overview: LayoutGrid,
  country: Globe,
  impact: GitBranch,
  tp_exposure: GitBranch,
  policies: Layers,
  pricing_master: Scale,
  tax_customs: Layers,
  methodology: ClipboardCheck,
  bom_traceability: Layers,
  capacity: Gauge,
  landed_cost: Truck,
  decisions: CheckCircle2,
  variance: BarChart3,
  cogs: Activity,
  inventory: Box,
  reconciliation: Scale,
  forecast: TrendingUp,
  optimization: Sparkles,
  exceptions: AlertTriangle,
  close: CalendarCheck,
  reports: FileSpreadsheet,
  audit_evidence: ShieldCheck,
  data_quality: Database,
  graph_diag: Activity,
  admin_iam: Users,
  admin_security: Settings,
};

export function AppSidebar({
  navigation,
  activePage,
  onNavigate,
  canUseAi,
  onOpenAi,
  collapsed,
  mobileOpen,
  onCloseMobile,
  roleLabel, finance, scopeLabel, profile,
}: {
  navigation: NavItem[];
  activePage: string;
  onNavigate: (pageId: string) => void;
  canUseAi: boolean;
  onOpenAi: () => void;
  collapsed: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  profile?: React.ReactNode; roleLabel: string; finance: boolean; scopeLabel: string;
}) {
  const sections = [
    { title: 'Investigate', icon: Search, pages: ['policies','impact','variance'] },
    { title: 'Normalize', icon: Layers, pages: ['cogs','inventory'] },
    { title: 'Validate & Report', icon: ClipboardCheck, pages: ['country','reconciliation','exceptions','close','reports'] },
    { title: 'Plan & Optimize', icon: TrendingUp, pages: ['forecast','optimization'] },
  ];
  const current = activePage==='overview'&&roleLabel==='Finance Analyst'?'Investigate':sections.find(g => g.pages.includes(activePage))?.title;
  const [expanded, expand] = React.useState(current);
  React.useEffect(() => expand(current), [activePage, current, roleLabel]);
  function visit(id: string) {
    if (id === 'overview') expand(roleLabel==='Finance Analyst'?'Investigate':undefined);
    onNavigate(id);
    onCloseMobile();
  }
  const row = 'flex w-full items-center gap-3 rounded-lg px-3 py-3 text-left text-[14px] font-medium leading-5 transition-colors hover:bg-white/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-white';
  const selected = 'bg-[#91405b] text-white';
  const initials = roleLabel.split(' ').slice(0,2).map(word => word[0]).join('');
  const renderNav = (isCollapsed: boolean, isMobile = false) => (
    <div className={(isCollapsed?"rail ":"full-nav ")+"flex h-full flex-col bg-[#68132f] text-white select-none"}>
      {/* Enterprise Brand Header */}
      <div className="flex items-center justify-between gap-2.5 border-b border-white/10 px-4 pt-5 pb-4">
        <button
          type="button"
          aria-label='IFF Intelligence home' onClick={() => visit('overview')}
          className="flex items-center gap-2.5 text-left focus:outline-none"
        >
          <div className="flex size-6 shrink-0 items-center justify-center text-rose-200">
            <GitBranch className="size-5" />
          </div>
          {!isCollapsed && (
            <div className="min-w-0">
              <div className="text-[18px] font-semibold leading-5 tracking-[-0.02em] text-white">
                IFF Intelligence
              </div>
              <div className="mt-1 text-xs text-white/70">{roleLabel}</div>
            </div>
          )}
        </button>
        {isMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation"
            className="inline-flex size-9 items-center justify-center rounded-md text-white hover:bg-white/10 hover:text-white"
          >
            <X className="size-5" />
          </button>
        )}
      </div>

      {/* Permission-Filtered Intent Groups */}
      <nav aria-label="Employee workspace navigation" className="min-h-0 flex-1 space-y-1 overflow-y-auto px-2 py-5">
        {finance && !isCollapsed ? <>
          {navigation.some(n => n.page_id === 'overview') && (
            <button type="button" className={row + (activePage === 'overview' ? ' '+selected : '')}
              aria-current={activePage === 'overview' ? 'page' : undefined} onClick={() => visit('overview')}>
              <Home size={21}/>{roleLabel === 'Finance Analyst' ? 'Analyst Workspace' : 'Controller Workspace'}
            </button>
          )}
          {sections.map(({title, icon: Icon, pages}) => {
            const items = pages.flatMap(id => navigation.filter(n => n.page_id === id));
            if (!items.length) return null;
            const open = expanded === title;
            return <div key={title}>
              <button type="button" aria-expanded={open} className={row + (current === title && !open ? ' '+selected : '')}
                onClick={() => expand(open ? undefined : title)}>
                <Icon size={19}/><span className="flex-1">{title}</span>
                <ChevronRight size={16} className={'text-white/70 transition-transform '+(open?'rotate-90':'')}/>
              </button>
              {open && <div className="nav-tree ml-5 space-y-1 border-l border-white/20 pl-2">
                {items.map(n => <button type="button" key={n.page_id} onClick={() => visit(n.page_id)}
                  aria-current={activePage === n.page_id ? 'page' : undefined}
                  className={'block w-full rounded-md px-3 py-2 text-left text-[13px] hover:bg-white/10 '+(activePage === n.page_id ? selected : 'text-white/80')}>
                  {n.label}
                </button>)}
              </div>}
            </div>
          })}
          {navigation.filter(n=>n.page_id!=='overview' && !sections.some(g=>g.pages.includes(n.page_id))).map(n=>
            <button key={n.page_id} type="button" className={row} onClick={()=>visit(n.page_id)}>{n.label}</button>)}
        </> : <>
        {Array.from(new Set(navigation.map((n) => n.group))).map((group) => {
          const items = navigation.filter((n) => n.group === group);
          if (items.length === 0) return null;
          return (
            <div key={group}>
              {!isCollapsed && (
                <div className="mb-1.5 px-2.5 text-[10.5px] font-semibold uppercase tracking-[0.1em] text-white/80">
                  {group}
                </div>
              )}
              <div className="space-y-0.5">
                {items.map((item) => {
                  const Icon = PAGE_ICONS[item.page_id] || LayoutGrid;
                  const active = activePage === item.page_id;
                  return (
                    <button
                      key={item.page_id}
                      type="button"
                      onClick={() => {
                        onNavigate(item.page_id);
                        onCloseMobile();
                      }}
                      title={item.label}
                      className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[12.5px] leading-snug transition-colors ${
                        active
                          ? 'bg-navy-active font-medium text-white'
                          : 'font-medium text-white hover:bg-white/10 hover:text-white'
                      }`}
                    >
                      <Icon className="size-4 shrink-0" />
                      {!isCollapsed && <span className="break-words">{item.label}</span>}
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}

        </>}
      </nav>
      {canUseAi && <div className="px-3 pb-5">
        <button type="button" aria-label="AI Assistant" onClick={()=>{onOpenAi();onCloseMobile();}}
          className="flex w-full items-center gap-3 rounded-lg border border-white/40 px-2.5 py-2.5 text-sm font-medium hover:bg-white/10">
          <Sparkles size={18} className="shrink-0 text-rose-200"/>{!isCollapsed && 'AI Assistant'}
        </button>
      </div>}
      {profile&&!isCollapsed?<details className="identity">
        <summary><span>FA</span>Finance Analyst<ChevronRight size={18}/></summary>
        <div>{scopeLabel}{profile}</div>
      </details>:<div title={roleLabel+' · '+scopeLabel} className="flex items-center gap-3 border-t border-white/10 px-3 py-4">
        <span className="grid size-10 shrink-0 place-items-center rounded-full border border-white/30 text-xs font-semibold">{initials}</span>
        {!isCollapsed && <div className="min-w-0">
          <div className="truncate text-sm font-medium">{roleLabel}</div>
          <details className="text-xs text-white/70"><summary className="cursor-pointer list-none">Authorized scope</summary>{scopeLabel}</details>
        </div>}
      </div>}
    </div>
  );

  return (
    <>
      <aside className={`hidden shrink-0 lg:block ${collapsed ? 'w-16' : 'w-[248px]'}`}>
        <div className="sticky top-0 h-dvh">{renderNav(collapsed)}</div>
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-navy/40" onClick={onCloseMobile} />
          <div className="relative z-10 h-dvh w-[248px]">{renderNav(false, true)}</div>
        </div>
      )}
    </>
  );
}
