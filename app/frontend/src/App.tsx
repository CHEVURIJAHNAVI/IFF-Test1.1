import {Flow} from './Flow'
import {TransferPricing} from './TransferPricing'
import {Desk,labels,tabsFor} from './Journey';
import React, { useEffect, useState } from 'react';
import { AppSidebar } from './components/shell/AppSidebar';
import { AppTopbar } from './components/shell/AppTopbar';
import { AssistantPanel } from './components/shell/AssistantPanel';
import { ExplainDrawer } from './components/shell/ExplainDrawer';
import { DataReadinessScreen } from './modules/v1/CommandAndReadinessScreens';
import { ProductFlowExplorerScreen, TransferPricingIntelligenceScreen } from './modules/v1/MasterAndFlowScreens';
import { CogsNormalizationScreen, VarianceScreen } from './modules/v1/VarianceAndCogsScreens';
import { CountryProfitabilityScreen, InventoryIntelligenceScreen } from './modules/v1/InventoryAndCountryScreens';
import { CountryProfitabilityWorkspace } from './modules/financeController/country/CountryProfitabilityWorkspace';
import { CloseCockpitV1Screen, ExceptionsAndApprovalsScreen } from './modules/v1/CloseAndExceptionsScreens';
import { ReportsAndAuditScreen } from './modules/v1/ReportsAndConfigScreens';
import { RoleOverviewScreen } from './modules/v2/RoleOverviewScreen';
import { FinanceController, financePages } from './modules/financeController/FinanceController';
import {
  NormalizationMethodologyScreen,
  PricingMasterScreen,
  TaxCustomsImpactScreen,
  TaxExposureScreen,
  TaxOverviewScreen,
} from './modules/tax/TaxWorkspaceScreens';
import {
  BomTraceabilityScreen,
  CapacityConstraintsScreen,
  LandedCostScreen,
  SupplyChainInventoryScreen,
  SupplyChainOverviewScreen,
} from './modules/supplyChain/SupplyChainScreens';
import {
  CfoDecisionCenterScreen,
  CfoOverviewScreen,
  CfoTransferPricingImpactScreen,
} from './modules/cfo/CfoWorkspaceScreens';
import { ExpandableEvidence } from './components/ui/DecisionPrimitives';
import {
  AuditEvidenceScreen,
  FlowOptimizationScreen,
  ForecastAndScenariosScreen,
  GraphDiagnosticsScreen,
} from './modules/v2/ForecastAndAuditScreens';
import { AdminIamScreen, AdminSecurityScreen } from './modules/v2/AdminIamScreens';
import { ActorProfile, DemoPersona, getSessionToken, v1Api } from './services/v1Api';

const PAGE_METADATA: Record<string, { kicker: string; subtitle: string; tabs?: string[] }> = {
  overview: {
    kicker: 'DECISION BRIEFING',
    subtitle: 'Prioritized insights, verified KPIs, and recommended next actions tailored to your role.',
  },
  country: {
    kicker: 'COUNTRY ATTRIBUTION',
    subtitle: 'Reported vs. normalized entity operating profit, bearing policies, and external customs duties.',
    tabs: ['Country P&L Bridge', 'Bilateral Invariance Check'],
  },
  impact: {
    kicker: 'PRODUCT-FLOW LINEAGE',
    subtitle: 'Interactive cross-country dependency tracing, multi-level BOM explosions, and batch genealogy.',
    tabs: ['Product Flow Graph', 'Multi-Level BOM', 'Batch Genealogy'],
  },
  policies: {
    kicker: 'INTERCOMPANY MASTER & TAX',
    subtitle: 'Effective-dated transfer pricing markups, supplier lot isolation, and dual-control approvals.',
    tabs: ['Active Lanes & Shifts', 'Precedence & Isolation', 'Propose / Approve Rule'],
  },
  pricing_master: {
    kicker: 'GOVERN · PRICING MASTER',
    subtitle: 'Effective-dated intercompany markup schedules, reference baselines, and workflow handoffs.',
  },
  tp_exposure: {
    kicker: 'INVESTIGATE · TRANSFER PRICING EXPOSURE',
    subtitle: 'Cross-country transfer pricing exposure tracing and lifecycle attribution without double counting.',
  },
  tax_customs: {
    kicker: 'INVESTIGATE · TAX & CUSTOMS',
    subtitle: 'Jurisdictional corporate income tax rates and external customs duty assessments.',
  },
  methodology: {
    kicker: 'GOVERN · METHODOLOGY',
    subtitle: 'Phase transition rules, decomposition conventions, and policy governance.',
  },
  bom_traceability: {
    kicker: 'UNDERSTAND · BOM TRACEABILITY',
    subtitle: 'Multi-level Bills of Materials, process order yields, and input consumption lineage.',
  },
  capacity: {
    kicker: 'INVESTIGATE · CAPACITY & CONSTRAINTS',
    subtitle: 'Plant capacity limits, route qualifications, and operational compliance.',
  },
  landed_cost: {
    kicker: 'INVESTIGATE · LANDED COST',
    subtitle: 'Logistics unit costs, customs exposure, and lane trade-offs.',
  },
  decisions: {
    kicker: 'DECIDE · EXECUTIVE DECISION CENTER',
    subtitle: 'Cross-role approvals gated by Tax, Finance Controller, and Supply Chain specialist sign-offs.',
  },
  variance: {
    kicker: 'MANUFACTURING VARIANCE',
    subtitle: 'Isolate external RM transfer-price increases from plant usage efficiency and GL tie-out.',
    tabs: ['Period Variance & GL', 'Attribution Calculators'],
  },
  cogs: {
    kicker: 'STANDARD COGS NORMALIZATION',
    subtitle: 'Two-phase ACC proxy vs. actual consumption normalization and pre-revision stock carve-outs.',
    tabs: ['Two-Phase Summary', 'Phase Transition & BOM Shadow'],
  },
  inventory: {
    kicker: 'INVENTORY & GIT',
    subtitle: 'Warehouse Stock-on-Hand cost layers (FIFO / Weighted Avg / LIFO) and unreceived Goods in Transit.',
    tabs: ['SOH & GIT Balances', 'Layer & P&L Split Lab'],
  },
  reconciliation: {
    kicker: 'GL RECONCILIATION & CONTROLS',
    subtitle: 'GL 4010000 control account tie-out and group internal adjustment net-to-zero verification.',
  },
  forecast: {
    kicker: 'FORECAST & SCENARIOS',
    subtitle: 'Projected inventory depletion timing and P&L realization sensitivity across demand speeds.',
  },
  optimization: {
    kicker: 'FLOW OPTIMIZATION',
    subtitle: 'Compare global sourcing routes on after-tax profit gated by Tax, customs, and plant capacity.',
  },
  exceptions: {
    kicker: 'EXCEPTIONS & REVIEWS',
    subtitle: 'Prioritized governance exceptions, plant variance explanations, and immutable audit trail.',
    tabs: ['Exception Queue', 'Audit Event Log'],
  },
  close: {
    kicker: 'FINANCIAL CLOSE COCKPIT',
    subtitle: '14-step orchestrated close pipeline, MFR13 readiness gate, and segregation-of-duties approval.',
    tabs: ['Close Pipeline & History', 'Close Calendar & MFR13'],
  },
  reports: {
    kicker: 'WATERMARKED PACKS & POLICY GLOSSARY',
    subtitle: 'Scope-bounded CSV & Excel exports, D24 policy clauses, and contextual AI exploration.',
    tabs: ['Watermarked Exports', 'Policy Glossary (D24)', 'AI Decision Copilot'],
  },
  audit_evidence: {
    kicker: 'INDEPENDENT AUDIT WORKSPACE',
    subtitle: 'Read-only formula provenance, approval separation verification, and correlation-tracked logs.',
  },
  data_quality: {
    kicker: 'DATA QUALITY & SNAPSHOTS',
    subtitle: '55-table ingestion health, SHA-256 snapshot tracking, and I01–I12 invalid-data gates.',
    tabs: ['Table Health', 'Snapshot Import', 'Validation Gates (I01–I12)'],
  },
  graph_diag: {
    kicker: 'PIPELINE & GRAPH DIAGNOSTICS',
    subtitle: 'NetworkX MultiDiGraph structural metrics and lineage edge distribution.',
  },
  admin_iam: {
    kicker: 'IDENTITY & ACCESS MANAGEMENT',
    subtitle: 'User provisioning, 9 proposed personas, country/entity/plant scopes, and approval limits.',
  },
  admin_security: {
    kicker: 'SECURITY & PLATFORM SETTINGS',
    subtitle: 'Permission change audit logs, active sessions, and policy threshold configuration.',
  },
};

export default function App() {
  const [receipt,pickReceipt]=useState<any>();
  const [actor, setActor] = useState<ActorProfile | null>(null);
  const [demoPersonas, setDemoPersonas] = useState<DemoPersona[]>([]);
  const [authError, setAuthError] = useState<string | null>(null);

  const [activePage, setActivePage] = useState<string>('overview');
  const [financeVisit, resetFinance] = useState(0);
  const [tabIndex, setTabIndex] = useState(0);

  // Persistent business context preserved across drill-downs
  const [period, setPeriod] = useState('2025-12');
  const [country, setCountry] = useState('ALL');
  const [currency, setCurrency] = useState('USD');
  const [runId, setRunId] = useState<string | undefined>(undefined);
  const [varianceBasis, setVarianceBasis] = useState('actual_qty');
  const [decompositionMode, setDecompositionMode] = useState('cost_first');
  const [inventoryMethod, setInventoryMethod] = useState('FIFO');
  const [phase, setPhase] = useState('AUTO');

  const [explainMetric, setExplainMetric] = useState<string | null>(null);
  const [aiOpen, setAiOpen] = useState(false);
  const [aiContextCountry, setAiContextCountry] = useState<string | undefined>(undefined);
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);

  const syncActorCountryBounds = (nextActor: ActorProfile) => {
    pickReceipt(undefined); setPhase('AUTO');
    setExplainMetric(null);
    setRunId(undefined);
    const allowed = nextActor.scope.countries;
    if (!allowed.includes('*')) {
      setCountry(allowed.length === 1 ? allowed[0] : 'ALL');
    } else {
      setCountry(nextActor.active_role_id==='ROLE-PREP'?'ID':'ALL');
    }
    // Redirect safely to 'overview' if current page is unauthorized in new workspace/persona
    const allowedPages = new Set(nextActor.navigation.map((n) => n.page_id));
    if (allowedPages.size) {
      setActivePage(nextActor.navigation[0]?.page_id || 'overview');
      setTabIndex(0);
    }
  };

  useEffect(() => {
    (async () => {
      try {
        const dp = await v1Api.demoPersonas().catch(() => ({ personas: [], demo_switcher_enabled: false }));
        setDemoPersonas(dp.personas || []);
        const existingActor = getSessionToken() ? await v1Api.authMe().catch(() => null) : null;
        if (existingActor) {
          setActor(existingActor);
          syncActorCountryBounds(existingActor);
          if(['ROLE-PREP','ROLE-REVIEW'].includes(existingActor.active_role_id)){
            try {
              const saved=JSON.parse(sessionStorage.getItem('desk:'+existingActor.user_id)||'null')
              if(saved && tabsFor[saved.page] && existingActor.navigation.some(n=>n.page_id===saved.page)
                && (existingActor.scope.countries.includes('*')||existingActor.scope.countries.includes(saved.country))){
                setActivePage(saved.page);setTabIndex(saved.tab);setPeriod(saved.period);setCountry(saved.country);pickReceipt(saved.receipt);setRunId(saved.runId)
              }
            }catch{}
          }
        } else if (dp.demo_switcher_enabled !== false && (dp.personas || []).length > 0) {
          const login = await v1Api.demoLogin(dp.personas.some(p=>p.user_id==='analyst.finance')?'analyst.finance':'cfo.global');
          setActor(login.actor);
          syncActorCountryBounds(login.actor);
        } else {
          setAuthError('Authentication required: sign in with a valid enterprise session or bearer token.');
        }
      } catch (e: any) {
        setAuthError(e?.message || 'Authentication initialization failed');
      }
    })();
  }, []);

  useEffect(()=>{
    if(actor && ['ROLE-PREP','ROLE-REVIEW'].includes(actor.active_role_id))
      sessionStorage.setItem('desk:'+actor.user_id,JSON.stringify({page:activePage,tab:tabIndex,period,country,receipt,runId}))
  },[actor,activePage,tabIndex,period,country,receipt,runId])
  const handleSwitchPersona = async (userId: string) => {
    try {
      setAuthError(null);
      const out = await v1Api.demoLogin(userId);
      setActor(out.actor);
      syncActorCountryBounds(out.actor);
      setActivePage('overview');
      setTabIndex(0);
    } catch (e: any) {
      setAuthError(e.message);
    }
  };

  const handleSwitchWorkspace = async (roleName: string) => {
    try {
      setAuthError(null);
      const out = await v1Api.switchWorkspace(roleName);
      setActor(out.actor);
      syncActorCountryBounds(out.actor);
      setActivePage('overview');
      setTabIndex(0);
    } catch (e: any) {
      setAuthError(e.message);
    }
  };

  const navigate = (pageId: string, tab = 0, internal = false) => {
    if (!actor) return;
    if (['ROLE-PREP','ROLE-REVIEW'].includes(actor.active_role_id)) {
      if(pageId==='close'){pageId='reports';tab=2}
      else if(internal && pageId==='cogs')tab=tab===2?1:0;
      else if(internal && pageId==='exceptions')tab=0;
      if(tab<0||tab>=(tabsFor[pageId]?.length||1))tab=0;
    }
    const isPermitted = actor.navigation.some((n) => n.page_id === pageId);
    if (!isPermitted) return;
    if (!internal) resetFinance(n => n + 1);
    setExplainMetric(null);
    setActivePage(pageId);
    setTabIndex(tab);
  };

  if (authError && !actor) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-canvas p-6">
        <div className="max-w-md rounded-xl border border-danger-border bg-white p-6 text-sm text-danger-dark">
          Failed to initialize authenticated workspace: {authError}
        </div>
      </div>
    );
  }

  if (!actor) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-canvas p-6 text-sm text-muted">
        Initializing RBAC Decision Intelligence Platform...
      </div>
    );
  }

  const review=actor.active_role_id==='ROLE-REVIEW';
  const guided=review||actor.active_role_id==='ROLE-PREP';
  const navigation=guided?actor.navigation.filter(n=>n.page_id!=='close').map(n=>({...n,label:review&&n.page_id==='overview'?'Controller Workspace':labels[n.page_id]||n.label})):actor.navigation;
  const currentNav = navigation.find((n) => n.page_id === activePage) || actor.navigation[0];
  const meta = PAGE_METADATA[activePage] || { kicker: 'WORKSPACE', subtitle: '' };
  const finance = actor.persona_key === 'finance_controller' && financePages.includes(activePage);
  const ownsHeader =
    (actor.persona_key === 'cfo' && ['overview', 'tp_exposure', 'decisions'].includes(activePage)) ||
    (actor.persona_key === 'tax_specialist' && ['overview', 'pricing_master', 'tp_exposure', 'tax_customs', 'methodology'].includes(activePage)) ||
    (actor.persona_key === 'supply_chain' && ['overview', 'bom_traceability', 'inventory', 'capacity', 'landed_cost'].includes(activePage));
  const tabs = guided ? tabsFor[activePage]||[] : finance ? [] : meta.tabs || [];
  const canUseAi = actor.permissions.includes('ai.assistant.use');
  const scopeLabel = actor.scope.countries.includes('*')
    ? 'Global Scope (Synthetic)'
    : `Countries: ${actor.scope.countries.join(', ')}`;

  const activeTab=tabIndex;
  const renderPage = (tabIndex:number=activeTab) => {
    if (finance) return (
      <>
        <FinanceController
          material={receipt?.flow?.input||receipt?.ipc} order={receipt?.flow?.order}
          key={[actor.user_id, actor.active_role, financeVisit, period, country, runId].join('|')}
          {...{ actor, period, country, currency, runId, phase, setPhase, varianceBasis, setVarianceBasis,
            decompositionMode, setDecompositionMode, inventoryMethod, setInventoryMethod }}
          navigate={(page, intent) => navigate(page, intent, true)}
          page={activePage} intent={tabIndex} openAssistant={() => setAiOpen(true)} />
        {activePage === 'exceptions' && (
          <div className="mt-5">
            <ExpandableEvidence title="Cross-Role Workflows & Specialist Validations (Workflows A / B / C)" subtitle="Validate financial impact or inspect Tax & Supply Chain handoffs for this period">
              <CfoDecisionCenterScreen actor={actor} period={period} />
            </ExpandableEvidence>
          </div>
        )}
      </>
    );

    if (actor.persona_key === 'cfo') {
      if (activePage === 'overview') {
        return (
          <CfoOverviewScreen
            actor={actor}
            period={period}
            country={country}
            currency={currency}
            onNavigate={(p) => navigate(p, 0)}
            onSelectCountry={(c) => setCountry(c)}
            onExplain={setExplainMetric}
            onOpenAi={(cty) => {
              setAiContextCountry(cty || undefined);
              setAiOpen(true);
            }}
          />
        );
      }
      if (activePage === 'tp_exposure') {
        return <CfoTransferPricingImpactScreen period={period} country={country} />;
      }
      if (activePage === 'decisions') {
        return <CfoDecisionCenterScreen actor={actor} period={period} />;
      }
    }

    if (actor.persona_key === 'tax_specialist') {
      if (activePage === 'overview') {
        return <TaxOverviewScreen actor={actor} period={period} country={country} onNavigate={(p) => navigate(p, 0)} onOpenAi={() => setAiOpen(true)} />;
      }
      if (activePage === 'pricing_master') {
        return <PricingMasterScreen period={period} country={country} />;
      }
      if (activePage === 'tp_exposure') {
        return <TaxExposureScreen period={period} country={country} />;
      }
      if (activePage === 'tax_customs') {
        return <TaxCustomsImpactScreen period={period} country={country} />;
      }
      if (activePage === 'methodology') {
        return <NormalizationMethodologyScreen period={period} country={country} />;
      }
      if (activePage === 'exceptions') {
        return (
          <div className="space-y-5">
            <CfoDecisionCenterScreen actor={actor} period={period} />
            <ExceptionsAndApprovalsScreen canAssign={actor.permissions.includes('financial.exception.assign')} canResolve={actor.permissions.includes('financial.exception.resolve')} period={period} tabIndex={tabIndex} />
          </div>
        );
      }
    }

    if (actor.persona_key === 'supply_chain') {
      if (activePage === 'overview') {
        return <SupplyChainOverviewScreen actor={actor} period={period} country={country} onNavigate={(p) => navigate(p, 0)} onOpenAi={() => setAiOpen(true)} />;
      }
      if (activePage === 'bom_traceability') {
        return <BomTraceabilityScreen period={period} country={country} />;
      }
      if (activePage === 'inventory') {
        return <SupplyChainInventoryScreen period={period} country={country} inventoryMethod={inventoryMethod} setInventoryMethod={setInventoryMethod} />;
      }
      if (activePage === 'capacity') {
        return <CapacityConstraintsScreen period={period} country={country} />;
      }
      if (activePage === 'landed_cost') {
        return <LandedCostScreen period={period} country={country} />;
      }
      if (activePage === 'exceptions') {
        return (
          <div className="space-y-5">
            <CfoDecisionCenterScreen actor={actor} period={period} />
            <ExceptionsAndApprovalsScreen canAssign={actor.permissions.includes('financial.exception.assign')} canResolve={actor.permissions.includes('financial.exception.resolve')} period={period} tabIndex={tabIndex} />
          </div>
        );
      }
    }

    switch (activePage) {
      case 'overview':
        return (
          <RoleOverviewScreen
            actor={actor}
            period={period}
            country={country}
            currency={currency}
            runId={runId}
            varianceBasis={varianceBasis}
            decompositionMode={decompositionMode}
            inventoryMethod={inventoryMethod}
            onExplain={setExplainMetric}
            onNavigate={(p) => navigate(p, 0)}
            onSelectCountry={(c) => setCountry(c)}
            onOpenAi={() => setAiOpen(true)}
          />
        );
      case 'country':
        return guided ? (
          <CountryProfitabilityWorkspace
            period={period}
            country={country}
            currency={currency}
            tabIndex={tabIndex}
            selectedMaterialOrProduct={receipt?.ipc}
            onNavigate={navigate}
            onSelectProduct={(ipc) => pickReceipt({ ipc })}
          />
        ) : (
          <CountryProfitabilityScreen
            period={period}
            country={country}
            currency={currency}
            onExplain={setExplainMetric}
            tabIndex={tabIndex}
          />
        );
      case 'impact':
        return <ProductFlowExplorerScreen ipc={receipt?.ipc} batch={receipt?.batch_id} tabIndex={tabIndex} />;
      case 'policies':
        return <TransferPricingIntelligenceScreen record={receipt} at={period} ipc={receipt?.ipc} tabIndex={tabIndex} />;
      case 'variance':
        return (
          <VarianceScreen
            period={period}
            varianceBasis={varianceBasis}
            setVarianceBasis={setVarianceBasis}
            decompositionMode={decompositionMode}
            setDecompositionMode={setDecompositionMode}
            onExplain={setExplainMetric}
            tabIndex={tabIndex}
          />
        );
      case 'cogs':
        return <CogsNormalizationScreen period={period} onExplain={setExplainMetric} tabIndex={tabIndex} />;
      case 'inventory':
        return (
          <InventoryIntelligenceScreen
            period={period}
            inventoryMethod={inventoryMethod}
            setInventoryMethod={setInventoryMethod}
            onExplain={setExplainMetric}
            tabIndex={tabIndex}
          />
        );
      case 'reconciliation':
        return (
          <VarianceScreen
            period={period}
            varianceBasis={varianceBasis}
            setVarianceBasis={setVarianceBasis}
            decompositionMode={decompositionMode}
            setDecompositionMode={setDecompositionMode}
            onExplain={setExplainMetric}
            tabIndex={0}
          />
        );
      case 'forecast':
        return <ForecastAndScenariosScreen period={period} mode={guided?tabIndex:undefined} />;
      case 'optimization':
        return <FlowOptimizationScreen period={period} mode={guided?tabIndex:undefined} />;
      case 'exceptions':
        return <ExceptionsAndApprovalsScreen canAssign={actor.permissions.includes('financial.exception.assign')} canResolve={actor.permissions.includes('financial.exception.resolve')} period={period} tabIndex={tabIndex} />;
      case 'close':
        return (
          <CloseCockpitV1Screen
            canApprove={actor.permissions.includes('financial.normalization.approve')}
            canCalculate={actor.permissions.includes('financial.normalization.calculate')}
            period={period}
            varianceBasis={varianceBasis}
            decompositionMode={decompositionMode}
            inventoryMethod={inventoryMethod}
            onSelectRunId={setRunId}
            tabIndex={tabIndex}
          />
        );
      case 'reports':
        return <ReportsAndAuditScreen period={period} runId={runId} tabIndex={tabIndex} />;
      case 'audit_evidence':
        return <AuditEvidenceScreen period={period} onExplain={setExplainMetric} />;
      case 'data_quality':
        return <DataReadinessScreen tabIndex={tabIndex} />;
      case 'graph_diag':
        return <GraphDiagnosticsScreen period={period} />;
      case 'admin_iam':
        return <AdminIamScreen />;
      case 'admin_security':
        return <AdminSecurityScreen />;
      default:
        return null;
    }
  };

  return (
    <div className={'flex min-h-dvh bg-canvas text-ink'+(guided&&!review?' prep-shell':'')+(guided&&!review&&activePage==='overview'?' prep-home':'')+(guided&&['impact','policies'].includes(activePage)?' pricing-page':'')}>
      <AppSidebar
        profile={guided&&!review?<select aria-label="Switch demo account" value={actor.user_id} onChange={e=>handleSwitchPersona(e.target.value)}>{demoPersonas.map(p=><option key={p.user_id} value={p.user_id}>{p.primary_role} · {p.display_name}</option>)}</select>:undefined}
        finance={actor.persona_key === 'finance_controller'}
        roleLabel={guided ? review ? 'Finance Controller' : 'Finance Analyst' : actor.active_role}
        navigation={navigation}
        activePage={activePage}
        onNavigate={(p) => navigate(p, 0)}
        canUseAi={canUseAi}
        onOpenAi={() => setAiOpen(true)}
        collapsed={collapsed}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
        scopeLabel={scopeLabel}
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopbar
          actor={actor}
          demoPersonas={guided&&!review&&!collapsed?[]:demoPersonas}
          activePageTitle={currentNav?.label || 'Overview'}
          onNavigateHome={() => navigate('overview', 0)}
          period={period}
          onChangePeriod={value => { pickReceipt(undefined); setRunId(undefined); setPeriod(value); }}
          country={country}
          onChangeCountry={value=>{pickReceipt(undefined);setCountry(value)}}
          currency={currency}
          onChangeCurrency={setCurrency}
          activeRunId={runId}
          onSwitchPersona={handleSwitchPersona}
          onSwitchWorkspace={handleSwitchWorkspace}
          onToggleAi={() => setAiOpen((o) => !o)}
          canUseAi={canUseAi}
          collapsed={collapsed}
          onToggleCollapse={() => setCollapsed((c) => !c)}
          onOpenMobile={() => setMobileOpen(true)}
        />

        <main className="mx-auto w-full max-w-[1600px] flex-1 px-4 pt-5 pb-10 sm:px-6">
          {authError && (
            <div className="mb-4 rounded-lg border border-danger-border bg-danger-bg px-4 py-2.5 text-xs text-danger-dark">
              {authError}
            </div>
          )}

          {/* Action-Oriented Minimal Page Header */}
          {!guided && !finance && !ownsHeader && <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
            <div>
              <div className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-[0.08em] text-teal">
                <span>{actor.active_role}</span>
                <span className="text-slate-300">/</span>
                <span>{meta.kicker}</span>
              </div>
              <h1 className="mt-0.5 text-2xl font-semibold tracking-[-0.025em] text-navy">
                {currentNav?.label || 'Workspace'}
              </h1>
              <p className="mt-0.5 text-sm text-muted">{meta.subtitle}</p>
            </div>
            <div className="text-right text-[11px] text-muted">
              <div>Greater Asia Taste · Synthetic Dataset Mode</div>
              <div className="font-medium text-ink">
                User: {actor.display_name} ({actor.user_id})
              </div>
            </div>
          </div>}

          {guided&&(review||activePage!=="overview")&&<div className="mb-5"><p className="text-xs text-muted">Greater Asia Taste · Synthetic data · {period} · {country}</p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight">{currentNav?.label}</h1></div>}
          {tabs.length > 1 && (
            <div className="work-tabs mb-5 flex flex-wrap gap-6 border-b border-line">
              {tabs.map((t, idx) => (
                <button
                  key={t}
                  type="button"
                  aria-pressed={idx===tabIndex} onClick={() => setTabIndex(idx)}
                  className={`-mb-px border-b-2 pb-2.5 text-sm transition-colors ${
                    tabIndex === idx
                      ? 'border-teal font-semibold text-teal-dark'
                      : 'border-transparent font-medium text-muted hover:text-navy'
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
          )}

          {guided&&receipt?.flow&&activePage!=='impact'&&<div className="pf pfRow pfCard"><b>{receipt.material} · {receipt.batch_id} · {receipt.po_id} {receipt.flow.order} {receipt.flow.product}</b><button className="link" onClick={()=>navigate('impact',receipt.flow.tab)}>← Resume investigation</button></div>}
          {guided&&activePage==='impact'?<Flow key={[actor.user_id,period,country,currency].join('|')} period={period} country={country} currency={currency} tab={tabIndex} item={receipt} pick={pickReceipt} go={navigate} review={review}/>:guided&&activePage==='policies'?<TransferPricing key={[actor.user_id,period,country,currency].join('|')} period={period} country={country} currency={currency} tab={tabIndex} item={receipt} pick={pickReceipt} go={navigate} review={review}/>:guided?<Desk key={[actor.user_id,activePage,tabIndex,period,country,currency,receipt?.ipc,receipt?.batch_id].join('|')}
            runId={runId} actor={actor} page={activePage} tab={tabIndex} period={period} country={country} currency={currency} item={receipt}
            pick={pickReceipt} go={navigate} selectRun={setRunId} native={index=>renderPage(index)}/>:renderPage()}

          <footer className="mt-10 flex flex-wrap justify-between gap-2 border-t border-line pt-4 text-[11px] text-muted">
            <span>Synthetic demonstration dataset</span>
            <span>Active session · {actor.acting_mode} · {finance ? 'Financial amounts in USD' : 'Currency: ' + currency}</span>
          </footer>
        </main>
      </div>

      {/* Level 3: Evidence & Calculation Provenance Drawer */}
      <ExplainDrawer
        key={[actor.user_id, actor.active_role, period, explainMetric].join('|')}
        metricId={explainMetric}
        period={period}
        runId={runId}
        onClose={() => setExplainMetric(null)}
      />

      {/* Contextual RBAC-Enforced AI Copilot Drawer */}
      {aiOpen && canUseAi && (
        <div className="fixed inset-0 z-50 flex justify-end" role="dialog" aria-modal="true" aria-label="AI Decision Copilot">
          <div className="fixed inset-0 bg-navy/30" onClick={() => setAiOpen(false)} />
          <div className="relative z-10 h-dvh w-[min(100%,540px)] bg-white p-4 shadow-2xl">
            <AssistantPanel
              key={[actor.user_id, activePage, aiContextCountry || country].join('|')}
              period={period}
              activePage={activePage}
              activeCountry={aiContextCountry || country}
              personaKey={actor.persona_key}
              initialQuestion={
                aiContextCountry
                  ? `Explain ${aiContextCountry} profitability, transfer pricing adjustment, and external duties in ${period}.`
                  : undefined
              }
              runId={runId}
              onClose={() => {
                setAiContextCountry(undefined);
                setAiOpen(false);
              }}
            />
          </div>
        </div>
      )}
    </div>
  );
}
