import React, { useState } from 'react';
import {
  ArrowLeftRight,
  BarChart3,
  Bell,
  Box,
  Database,
  DollarSign,
  GitBranch,
  HelpCircle,
  LayoutGrid,
  Sparkles,
  TrendingUp,
  X,
} from 'lucide-react';
import type { DatasetMode, NavPage } from '../types/api';

interface AppShellProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  reportingPeriod: string;
  onReportingPeriodChange: (period: string) => void;
  periods: Array<{ id: string; label: string }>;
  datasetMode: DatasetMode;
  onDatasetModeChange: (mode: DatasetMode) => void;
  assistantOpen: boolean;
  onToggleAssistant: () => void;
  assistantConfigured: boolean;
  warningsCount: number;
  warningsList: string[];
  children: React.ReactNode;
}

const WORKSPACE_ITEMS: Array<{ id: NavPage; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'overview', label: 'Overview', icon: LayoutGrid },
  { id: 'explorer', label: 'Product Flow Explorer', icon: GitBranch },
  { id: 'materials', label: 'Material Details', icon: Box },
  { id: 'impact', label: 'Impact Analysis', icon: ArrowLeftRight },
  { id: 'datasources', label: 'Data Sources', icon: Database },
];

const FUTURE_ITEMS: Array<{ code: string; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { code: 'P05', label: 'Manufacturing Cost Analysis', icon: DollarSign },
  { code: 'P03', label: 'Country Financial Attribution', icon: BarChart3 },
  { code: 'P01', label: 'Product Flow Optimization', icon: TrendingUp },
];

export const AppShell: React.FC<AppShellProps> = ({
  activePage,
  onNavigate,
  reportingPeriod,
  onReportingPeriodChange,
  periods,
  datasetMode,
  onDatasetModeChange,
  assistantOpen,
  onToggleAssistant,
  assistantConfigured,
  warningsCount,
  warningsList,
  children,
}) => {
  const [showHelp, setShowHelp] = useState(false);
  const [showAlerts, setShowAlerts] = useState(false);

  return (
    <div className="min-h-screen flex bg-[#f4f7f9] text-[#172b3a]">
      {/* Fixed Left Sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 w-[72px] lg:w-[250px] bg-[#112c46] text-white flex flex-col border-r border-[#27445e] select-none transition-all">
        {/* Brand Header */}
        <div className="h-[72px] px-4 lg:px-5 flex items-center gap-3 border-b border-[#27445e]">
          <div className="w-9 h-9 rounded-[9px] bg-[#168982] flex items-center justify-center shrink-0 shadow-sm">
            <GitBranch className="w-5 h-5 text-white" />
          </div>
          <div className="hidden lg:block leading-tight">
            <div className="text-[16px] font-bold tracking-tight text-white">TPI</div>
            <div className="text-[10px] font-semibold tracking-[0.09em] text-[#93aab7] uppercase">
              Intelligence Suite
            </div>
          </div>
        </div>

        {/* Workspace Group */}
        <div className="flex-1 overflow-y-auto py-5 px-2.5 lg:px-3 space-y-6">
          <div>
            <div className="hidden lg:block px-3 mb-2 text-[10px] font-bold tracking-[0.09em] text-[#7c96aa] uppercase">
              Workspace
            </div>
            <nav className="space-y-1">
              {WORKSPACE_ITEMS.map((item) => {
                const Icon = item.icon;
                const active = activePage === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onNavigate(item.id)}
                    title={item.label}
                    className={`w-full flex items-center gap-3 px-3 py-2.5 rounded-[7px] text-[13px] font-medium transition-colors text-left ${
                      active
                        ? 'bg-[#1c4b68] text-white shadow-[inset_3px_0_0_#23a79f]'
                        : 'text-[#c9d7df] hover:bg-[#1a3a55] hover:text-white'
                    }`}
                  >
                    <Icon className="w-[18px] h-[18px] shrink-0" />
                    <span className="hidden lg:inline truncate">{item.label}</span>
                  </button>
                );
              })}
            </nav>
          </div>

          <div className="border-t border-[#27445e] pt-5">
            <div className="hidden lg:block px-3 mb-2 text-[10px] font-bold tracking-[0.09em] text-[#7c96aa] uppercase">
              Future Modules
            </div>
            <div className="space-y-1">
              {FUTURE_ITEMS.map((item) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.code}
                    title={`${item.label} (${item.code} · Coming soon)`}
                    className="w-full flex items-center gap-3 px-3 py-2.5 rounded-[7px] text-[#7e97aa] opacity-75 cursor-default"
                  >
                    <Icon className="w-[18px] h-[18px] shrink-0" />
                    <div className="hidden lg:block leading-tight min-w-0">
                      <div className="text-[12.5px] font-medium truncate">{item.label}</div>
                      <div className="text-[9.5px] font-semibold tracking-[0.06em] uppercase text-[#6a8396]">
                        {item.code} · Coming soon
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      </aside>

      {/* Main Content Wrapper */}
      <div
        className={`flex-1 flex flex-col min-w-0 pl-[72px] lg:pl-[250px] transition-all duration-200 ${
          assistantOpen ? 'mr-0 md:mr-[370px]' : ''
        }`}
      >
        {/* Top Header */}
        <header className="sticky top-0 z-30 h-[72px] bg-white border-b border-[#dbe3e8] px-5 lg:px-7 flex items-center justify-between gap-4">
          <div className="min-w-0">
            <h1 className="text-[16px] font-bold text-[#172b3a] leading-[1.4] truncate">
              Transfer Pricing Intelligence
            </h1>
            <div className="text-[12px] text-[#647787] flex items-center gap-1.5 truncate">
              <span>Greater Asia Taste</span>
              <span>·</span>
              <span className="text-[#9a6a18] font-medium">
                Synthetic {datasetMode === 'demo' ? 'Demo' : 'Extended'} Data
              </span>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <div className={`${assistantOpen ? 'hidden 2xl:flex' : 'hidden xl:flex'} items-center border border-[#ccd8df] rounded-[7px] overflow-hidden text-[11px] font-semibold`}>
              <button
                type="button"
                onClick={() => onDatasetModeChange('demo')}
                className={`px-2.5 py-1.5 transition-colors ${
                  datasetMode === 'demo' ? 'bg-[#102a43] text-white' : 'bg-white text-[#647787] hover:bg-[#f5f8fa]'
                }`}
              >
                Demo
              </button>
              <button
                type="button"
                onClick={() => onDatasetModeChange('extended')}
                className={`px-2.5 py-1.5 transition-colors ${
                  datasetMode === 'extended' ? 'bg-[#102a43] text-white' : 'bg-white text-[#647787] hover:bg-[#f5f8fa]'
                }`}
              >
                Extended
              </button>
            </div>

            <div className="hidden sm:flex items-center gap-2">
              <span className="text-[10px] font-bold tracking-[0.07em] uppercase text-[#647787]">
                Reporting Period
              </span>
              <select
                aria-label="Reporting period"
                value={reportingPeriod}
                onChange={(e) => onReportingPeriodChange(e.target.value)}
                className="h-[34px] rounded-[7px] border border-[#ccd8df] bg-white px-2.5 text-[12px] font-medium text-[#172b3a] focus:outline-none focus:ring-2 focus:ring-[#1b8f89]"
              >
                {periods.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="relative">
              <button
                type="button"
                aria-label="Help"
                onClick={() => {
                  setShowHelp((s) => !s);
                  setShowAlerts(false);
                }}
                className="w-[34px] h-[34px] rounded-[7px] border border-[#dbe3e8] bg-white hover:bg-[#f4f7f9] flex items-center justify-center text-[#647787]"
              >
                <HelpCircle className="w-4 h-4" />
              </button>
              {showHelp && (
                <div className="absolute right-0 mt-2 w-80 bg-white border border-[#dbe3e8] rounded-[9px] shadow-lg p-4 z-50 text-[12px]">
                  <div className="flex items-center justify-between mb-2">
                    <span className="font-bold text-[#172b3a]">UC02 P02 Guide</span>
                    <button type="button" onClick={() => setShowHelp(false)}>
                      <X className="w-3.5 h-3.5 text-[#647787]" />
                    </button>
                  </div>
                  <p className="text-[#647787] leading-relaxed mb-2">
                    Explore material-location product flows across countries, legal entities, and manufacturing plants.
                    Solid blue arrows represent intercompany transfers; solid teal arrows represent process-order
                    manufacturing; dashed gray arrows represent planned BOMs.
                  </p>
                  <p className="text-[#9a6a18] text-[11px]">
                    All data is synthetic. Monetary cost & profitability attribution belong to future P05/P03 modules.
                  </p>
                </div>
              )}
            </div>

            <div className="relative">
              <button
                type="button"
                aria-label="Notifications"
                onClick={() => {
                  setShowAlerts((s) => !s);
                  setShowHelp(false);
                }}
                className="relative w-[34px] h-[34px] rounded-[7px] border border-[#dbe3e8] bg-white hover:bg-[#f4f7f9] flex items-center justify-center text-[#647787]"
              >
                <Bell className="w-4 h-4" />
                {warningsCount > 0 && (
                  <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-[#c98b28] text-white text-[9px] font-bold flex items-center justify-center">
                    {warningsCount}
                  </span>
                )}
              </button>
              {showAlerts && (
                <div className="absolute right-0 mt-2 w-80 bg-white border border-[#dbe3e8] rounded-[9px] shadow-lg p-4 z-50 text-[12px]">
                  <div className="flex items-center justify-between mb-2">
                    <span className="font-bold text-[#172b3a]">Data Quality Alerts ({warningsCount})</span>
                    <button type="button" onClick={() => setShowAlerts(false)}>
                      <X className="w-3.5 h-3.5 text-[#647787]" />
                    </button>
                  </div>
                  {warningsList.length === 0 ? (
                    <p className="text-[#647787]">No active warnings.</p>
                  ) : (
                    <ul className="space-y-1.5 max-h-56 overflow-y-auto">
                      {warningsList.map((w, i) => (
                        <li key={i} className="text-[11px] bg-[#fff9eb] border border-[#ead9b3] text-[#806520] rounded p-2">
                          {w}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>

            <button
              type="button"
              onClick={onToggleAssistant}
              className={`h-[34px] px-3 rounded-[7px] border text-[12px] font-semibold flex items-center gap-1.5 transition-colors ${
                assistantOpen
                  ? 'bg-[#087f7a] text-white border-[#087f7a]'
                  : 'bg-[#f0faf8] text-[#08746f] border-[#b9d7d5] hover:bg-[#e1f5f1]'
              }`}
              title={assistantConfigured ? 'Gemini API configured' : 'Deterministic fallback active (Gemini API key unset)'}
            >
              <Sparkles className="w-3.5 h-3.5" />
              <span>Gemini</span>
            </button>

            <div
              className="w-[34px] h-[34px] rounded-full bg-[#dce9f2] text-[#173f5f] text-[11px] font-bold flex items-center justify-center"
              title="Demo User"
            >
              MK
            </div>
          </div>
        </header>

        {/* Main Scrollable Container */}
        <main className="flex-1 w-full max-w-[1680px] mx-auto px-5 lg:px-7 pt-6 pb-10">
          {children}
        </main>
      </div>
    </div>
  );
};
