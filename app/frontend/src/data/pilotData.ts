export type ModuleId =
  | 'command'
  | 'readiness'
  | 'pricing'
  | 'flow'
  | 'variance'
  | 'cogs'
  | 'inventory'
  | 'country'
  | 'close'
  | 'exceptions'
  | 'reports'
  | 'config';

export interface ModuleConfig {
  id: ModuleId;
  navLabel: string;
  breadcrumbTitle: string;
  h1Title: string;
  kickerSection: string;
  subtitle: string;
  section: 'COMMAND & DATA' | 'INTELLIGENCE ENGINES' | 'CLOSE & GOVERNANCE';
  tabs: string[];
}

export const MODULES: ModuleConfig[] = [
  {
    id: 'command',
    navLabel: 'Executive Command Centre',
    breadcrumbTitle: 'Executive Command Centre',
    h1Title: 'Executive Command Centre',
    kickerSection: 'COMMAND',
    subtitle: 'Consolidated State 2 KPIs, GL tie-out health, net-to-zero invariance, and close status.',
    section: 'COMMAND & DATA',
    tabs: ['Executive Summary'],
  },
  {
    id: 'readiness',
    navLabel: 'Data Readiness Centre',
    breadcrumbTitle: 'Data Readiness Centre',
    h1Title: 'Data Readiness Centre',
    kickerSection: 'COMPONENT C1',
    subtitle: 'Source adapters, SHA-256 checksum snapshots, quarantine queue, and I01–I12 integrity gates.',
    section: 'COMMAND & DATA',
    tabs: ['55-Table Health', 'Snapshot Import', 'Invalid Fixtures (I01–I12)'],
  },
  {
    id: 'pricing',
    navLabel: 'Transfer Pricing Intelligence',
    breadcrumbTitle: 'Transfer Pricing Intelligence',
    h1Title: 'Transfer Pricing Intelligence',
    kickerSection: 'COMPONENT C2',
    subtitle: 'Effective-dated IC lanes, rule precedence, NL/US/External isolation, and approval workflow.',
    section: 'INTELLIGENCE ENGINES',
    tabs: ['Active Lanes & Shifts', 'Precedence & Isolation', 'Propose / Approve Rule'],
  },
  {
    id: 'flow',
    navLabel: 'Product-Flow Explorer',
    breadcrumbTitle: 'Product-Flow Explorer',
    h1Title: 'Product-Flow Explorer',
    kickerSection: 'COMPONENT C3',
    subtitle: 'NetworkX MultiDiGraph forward/backward tracing, multi-level BOM explosion, and batch genealogy.',
    section: 'INTELLIGENCE ENGINES',
    tabs: ['Graph Lineage Trace', 'BOM Explosion', 'Batch Genealogy'],
  },
  {
    id: 'variance',
    navLabel: 'Manufacturing Variance',
    breadcrumbTitle: 'Manufacturing Variance',
    h1Title: 'Manufacturing Variance',
    kickerSection: 'COMPONENT C4',
    subtitle: 'Price vs Usage split, Cost vs Markup decomposition, and GL 4010000 reconciliation.',
    section: 'INTELLIGENCE ENGINES',
    tabs: ['Period Variance & GL', 'Interactive Calculators'],
  },
  {
    id: 'cogs',
    navLabel: 'COGS Normalization',
    breadcrumbTitle: 'COGS Normalization',
    h1Title: 'COGS Normalization',
    kickerSection: 'COMPONENT C5',
    subtitle: 'Phase 1 ACC proxy vs Phase 2 consumption, R12 old-price recovery, R13 switch & R14 BOM shadow.',
    section: 'INTELLIGENCE ENGINES',
    tabs: ['Two-Phase Summary', 'Phase Transition & BOM Shadow'],
  },
  {
    id: 'inventory',
    navLabel: 'Inventory Intelligence',
    breadcrumbTitle: 'Inventory Intelligence',
    h1Title: 'Inventory Intelligence',
    kickerSection: 'COMPONENT C6',
    subtitle: 'Mixed-cost SOH layers (FIFO/Weighted Avg/LIFO), unreceived GIT deduction, and aging.',
    section: 'INTELLIGENCE ENGINES',
    tabs: ['SOH & GIT Balances', 'Layer & P&L Split Lab'],
  },
  {
    id: 'country',
    navLabel: 'Country Profitability',
    breadcrumbTitle: 'Country Profitability',
    h1Title: 'Country Profitability',
    kickerSection: 'COMPONENT C7',
    subtitle: 'Reported vs Normalized country EBIT, bearing-entity policies, duties segregation, and net-to-zero tie.',
    section: 'INTELLIGENCE ENGINES',
    tabs: ['Country P&L Bridge', 'Bilateral Invariance Check'],
  },
  {
    id: 'close',
    navLabel: 'Financial Close Cockpit',
    breadcrumbTitle: 'Financial Close Cockpit',
    h1Title: 'Financial Close Cockpit',
    kickerSection: 'COMPONENT C8',
    subtitle: '14-step orchestrated close pipeline, MFR13 preliminary vs final gate, and immutable approval.',
    section: 'CLOSE & GOVERNANCE',
    tabs: ['Run Pipeline & History', 'Close Calendar & MFR13'],
  },
  {
    id: 'exceptions',
    navLabel: 'Exceptions & Approvals',
    breadcrumbTitle: 'Exceptions & Approvals',
    h1Title: 'Exceptions & Approvals',
    kickerSection: 'GOVERNANCE',
    subtitle: 'RBAC exception queue, segregation-of-duties review, and correlation-tracked audit trail.',
    section: 'CLOSE & GOVERNANCE',
    tabs: ['Exception Queue', 'Audit Event Log'],
  },
  {
    id: 'reports',
    navLabel: 'Reports & Audit',
    breadcrumbTitle: 'Reports & Audit',
    h1Title: 'Reports & Audit',
    kickerSection: 'REPORTING & EXPLAINABILITY',
    subtitle: 'CSV/XLSX watermarked packs, D24 policy glossary, and policy-grounded read-only Q&A.',
    section: 'CLOSE & GOVERNANCE',
    tabs: ['Watermarked Exports', 'Policy Glossary (D24)', 'Grounded Assistant'],
  },
  {
    id: 'config',
    navLabel: 'Configuration & State 3 Lab',
    breadcrumbTitle: 'Configuration & State 3 Lab',
    h1Title: 'Configuration & State 3 Lab',
    kickerSection: 'ADMINISTRATION & PLANNING',
    subtitle: 'Policy thresholds configuration and strictly segregated State 3 what-if route simulation.',
    section: 'CLOSE & GOVERNANCE',
    tabs: ['Policy Configuration', 'State 3 Route Optimizer'],
  },
];

export const MODULE_MAP: Record<ModuleId, ModuleConfig> = Object.fromEntries(
  MODULES.map((m) => [m.id, m])
) as Record<ModuleId, ModuleConfig>;

export interface ReportingPeriodOption {
  id: string;
  label: string;
  runCode: string;
  asOf: string;
  monthIndex: number;
}

export const REPORTING_PERIODS: ReportingPeriodOption[] = [
  { id: '2025-12', label: 'December 2025', runCode: '202512', asOf: 'Dec 31, 2025', monthIndex: 11 },
  { id: '2025-11', label: 'November 2025', runCode: '202511', asOf: 'Nov 30, 2025', monthIndex: 10 },
  { id: '2025-10', label: 'October 2025', runCode: '202510', asOf: 'Oct 31, 2025', monthIndex: 9 },
  { id: '2025-09', label: 'September 2025', runCode: '202509', asOf: 'Sep 30, 2025', monthIndex: 8 },
  { id: '2025-08', label: 'August 2025', runCode: '202508', asOf: 'Aug 31, 2025', monthIndex: 7 },
  { id: '2025-07', label: 'July 2025', runCode: '202507', asOf: 'Jul 31, 2025', monthIndex: 6 },
  { id: '2025-06', label: 'June 2025', runCode: '202506', asOf: 'Jun 30, 2025', monthIndex: 5 },
  { id: '2025-05', label: 'May 2025', runCode: '202505', asOf: 'May 31, 2025', monthIndex: 4 },
  { id: '2025-04', label: 'April 2025', runCode: '202504', asOf: 'Apr 30, 2025', monthIndex: 3 },
  { id: '2025-03', label: 'March 2025', runCode: '202503', asOf: 'Mar 31, 2025', monthIndex: 2 },
  { id: '2025-02', label: 'February 2025', runCode: '202502', asOf: 'Feb 28, 2025', monthIndex: 1 },
  { id: '2025-01', label: 'January 2025', runCode: '202501', asOf: 'Jan 31, 2025', monthIndex: 0 },
];

const SHORT_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function getSixMonthWindowLabels(periodId: string): string[] {
  const found = REPORTING_PERIODS.find((p) => p.id === periodId) || REPORTING_PERIODS[0];
  const labels: string[] = [];
  for (let offset = 5; offset >= 0; offset -= 1) {
    const idx = (found.monthIndex - offset + 12) % 12;
    labels.push(SHORT_MONTHS[idx]);
  }
  return labels;
}

export type OptCountry = 'Thailand' | 'Philippines' | 'Indonesia';

export function computeRouteEconomics(
  mfgCountry: OptCountry,
  demand: number,
  dutyPct: number,
  taxPct: number,
) {
  const baseMfgCost: Record<OptCountry, number> = { Thailand: 180, Philippines: 180, Indonesia: 180 };
  const landedCost = Number((baseMfgCost[mfgCountry] * (1 + dutyPct / 100) - (mfgCountry === 'Thailand' ? 1.5 : 0)).toFixed(2));
  const sellingPrice = 230;
  const preTax = sellingPrice - landedCost;
  const afterTaxProfit = Number((preTax * (1 - taxPct / 100)).toFixed(2));
  const capacity: Record<OptCountry, number> = { Thailand: 1200, Philippines: 850, Indonesia: 1200 };
  const over = demand - capacity[mfgCountry];
  const feasible = over <= 0;
  return {
    landedCost,
    afterTaxProfit,
    feasible,
    constraintLabel: feasible ? 'Feasible' : `Infeasible \u00b7 ${over} kg above capacity`,
  };
}
