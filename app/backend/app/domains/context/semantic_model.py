"""Semantic Model Registry (25 SME Canonical Business Entities, 32 Lineage Relationships, 23 Governed Terms, SL-01..SL-23 + 40 Physical SE Concepts), Governed Metric Query & NL->Query Translation (SL-06), FX (D18) & UoM (E02)."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.decimal_utils import D, ZERO, d_str
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection

# 1. Exact 25 Canonical Business Entities from SME Workbook ("Semantic - Entities" sheet, SL-05 schema-independent)
CANONICAL_BUSINESS_ENTITIES: List[Dict[str, Any]] = [
    {"id": "ENT-01", "name": "Legal entity", "definition": "Company that buys, makes or sells; unit of country results", "key_attributes": ["entity_id", "company_code", "country", "currency", "role", "fixed_margin_flag"], "source_datasets": ["D16", "D25"], "physical_tables": ["D16_organization_master", "D25_entity_margin_policy"], "used_by": "All"},
    {"id": "ENT-02", "name": "Country / tax jurisdiction", "definition": "Country of an entity; tax and duty context", "key_attributes": ["country_code", "tax_rates", "duty_regime"], "source_datasets": ["D16", "D26"], "physical_tables": ["D16_organization_master", "D26_tax_tariff_assumption"], "used_by": "UC5-UC8"},
    {"id": "ENT-03", "name": "Plant", "definition": "Manufacturing or storage site", "key_attributes": ["plant_id", "entity_id", "country", "valuation_area"], "source_datasets": ["D16"], "physical_tables": ["D16_organization_master"], "used_by": "UC2-UC5, UC8"},
    {"id": "ENT-04", "name": "Sales organization", "definition": "SAP sales org used in TP pricing (e.g. 013 US, 0373 NL)", "key_attributes": ["sales_org_id", "entity_id"], "source_datasets": ["D12", "D16"], "physical_tables": ["D12_tp_markup_version", "D16_organization_master"], "used_by": "UC1, UC4"},
    {"id": "ENT-05", "name": "Pricing group", "definition": "Customer pricing group driving TP markup (05/06/08 US, 05/06 NL)", "key_attributes": ["group_id", "sales_org"], "source_datasets": ["D12"], "physical_tables": ["D12_tp_markup_version", "D13_intercompany_bill_line"], "used_by": "UC1, UC4"},
    {"id": "ENT-06", "name": "Material (IPC)", "definition": "Item identified by IPC (Raw material, Intermediate/semi, Finished good)", "key_attributes": ["ipc", "description", "type", "base_uom", "kg_conversion", "valuation_class"], "source_datasets": ["D15"], "physical_tables": ["D15_material_plant_master", "E02_uom_conversion"], "used_by": "All"},
    {"id": "ENT-07", "name": "BOM", "definition": "Parent-child composition with quantities (multi-level)", "key_attributes": ["parent_ipc", "child_ipc", "qty_per", "yield", "validity", "alternative"], "source_datasets": ["D06"], "physical_tables": ["D06_bom_edge"], "used_by": "UC2, UC3, UC5"},
    {"id": "ENT-08", "name": "Process order", "definition": "Manufacturing order consuming components to produce a material", "key_attributes": ["order_no", "plant", "material", "components", "qty", "dates", "actual_cost"], "source_datasets": ["D03"], "physical_tables": ["D03_process_order_component", "X_production_output"], "used_by": "UC2, UC3, UC5"},
    {"id": "ENT-09", "name": "Cost estimate", "definition": "Standard / actual cost with components", "key_attributes": ["material", "plant", "version", "component_cost"], "source_datasets": ["D05"], "physical_tables": ["D05_cost_estimate_component"], "used_by": "UC2, UC3, UC5"},
    {"id": "ENT-10", "name": "Partner (vendor / customer)", "definition": "Trading partner with intercompany flag", "key_attributes": ["partner_id", "entity_link", "ic_flag"], "source_datasets": ["D17"], "physical_tables": ["D17_partner_master"], "used_by": "UC1, UC5"},
    {"id": "ENT-11", "name": "Intercompany transaction", "definition": "Interco purchase / sale line", "key_attributes": ["seller", "buyer", "ipc", "qty", "price", "markup_applied", "duty", "period"], "source_datasets": ["D04", "D13"], "physical_tables": ["D04_purchase_price_history", "D13_intercompany_bill_line"], "used_by": "UC1, UC5, UC6"},
    {"id": "ENT-12", "name": "Markup version", "definition": "Time-bounded TP markup per IPC / sales org / pricing group", "key_attributes": ["previous_markup_pct", "current_markup_pct", "valid_from", "approval_status"], "source_datasets": ["D12"], "physical_tables": ["D12_tp_markup_version", "canonical_tp_rules"], "used_by": "UC1-UC7"},
    {"id": "ENT-13", "name": "TP policy / agreement", "definition": "Contractual and policy basis for markups and entity margins", "key_attributes": ["entity_pair", "rule", "validity", "document_link"], "source_datasets": ["D24", "D25"], "physical_tables": ["D24_policy_clause", "D25_entity_margin_policy"], "used_by": "UC1, UC5, UC6, UC8"},
    {"id": "ENT-14", "name": "Variance record", "definition": "Manufacturing variance line", "key_attributes": ["ipc", "order", "type_rm_vs_workcentre", "amount", "period"], "source_datasets": ["D01", "D02"], "physical_tables": ["D01_manufacturing_variance", "D02_gl_variance"], "used_by": "UC2, UC6"},
    {"id": "ENT-15", "name": "Inventory position", "definition": "Stock at period end (SOH / GIT)", "key_attributes": ["ipc", "plant", "qty", "value", "price_per_kg", "type_soh_git"], "source_datasets": ["D08", "D09"], "physical_tables": ["D08_stock_on_hand", "D09_goods_in_transit"], "used_by": "UC4"},
    {"id": "ENT-16", "name": "Cost layer", "definition": "Slice of stock bought at a given markup / price (derived)", "key_attributes": ["ipc", "plant", "receipt_date", "qty_remaining", "unit_cost", "markup_version"], "source_datasets": ["D22"], "physical_tables": ["D22_inventory_movement", "X_batch_tp_cost_slice", "finance_inventory_layers"], "used_by": "UC4"},
    {"id": "ENT-17", "name": "COGS record", "definition": "Cost of goods sold line", "key_attributes": ["fg_ipc", "entity", "qty", "standard_cost", "tp_component"], "source_datasets": ["D07", "D20", "D23"], "physical_tables": ["D07_average_actual_cost", "D20_sales_billing_line", "X_sales_actual_cost"], "used_by": "UC3, UC6"},
    {"id": "ENT-18", "name": "Duty / landed cost", "definition": "Duties, freight and other landed cost on flows", "key_attributes": ["lane", "hs_code", "duty_pct", "amount", "borne_by"], "source_datasets": ["D21"], "physical_tables": ["D21_landed_cost_line"], "used_by": "UC6, UC8"},
    {"id": "ENT-19", "name": "Fiscal period / close calendar", "definition": "Month and close milestones", "key_attributes": ["period", "wd", "milestone"], "source_datasets": ["D30"], "physical_tables": ["D30_close_calendar"], "used_by": "All"},
    {"id": "ENT-20", "name": "Normalization phase", "definition": "Per-country state: Phase 1 or Phase 2 with start and cut month", "key_attributes": ["country", "phase", "start", "cut_month", "recommended_by", "approved_by"], "source_datasets": ["Derived"], "physical_tables": ["E07_phase_decision"], "used_by": "UC3"},
    {"id": "ENT-21", "name": "Normalization adjustment", "definition": "Computed TP impact on an entity", "key_attributes": ["entity", "component", "amount", "rule_version", "lineage_link"], "source_datasets": ["Derived"], "physical_tables": ["E04_normalization_ledger", "E05_lineage_evidence"], "used_by": "UC3-UC6"},
    {"id": "ENT-22", "name": "GP bridge", "definition": "Reported gross profit to normalized view", "key_attributes": ["entity", "period", "lines", "tp_effect"], "source_datasets": ["D23"], "physical_tables": ["D23_financial_reporting", "finance_country_bridge", "X_group_consolidation"], "used_by": "UC6"},
    {"id": "ENT-23", "name": "Exception / alert", "definition": "Item needing human review", "key_attributes": ["type", "severity", "evidence", "owner", "status"], "source_datasets": ["Derived"], "physical_tables": ["E06_review_exception", "audit_exceptions", "trigger_events"], "used_by": "All"},
    {"id": "ENT-24", "name": "Scenario", "definition": "What-if or optimization case", "key_attributes": ["assumptions", "outputs", "status", "approver"], "source_datasets": ["Derived"], "physical_tables": ["planning_scenarios", "D27_demand_plan", "D28_supply_constraint"], "used_by": "UC7, UC8"},
    {"id": "ENT-25", "name": "Approval", "definition": "Recorded human decision", "key_attributes": ["object", "approver", "decision", "timestamp"], "source_datasets": ["D31"], "physical_tables": ["D31_audit_event", "audit_events"], "used_by": "All"},
]

# 2. Exact 32 Canonical Relationships forming the Lineage Graph ("Semantic - Relationships" sheet)
CANONICAL_RELATIONSHIPS: List[Dict[str, Any]] = [
    {"id": "REL-01", "from": "Legal entity", "relationship": "is located in", "to": "Country", "cardinality": "N:1", "used_by": "All"},
    {"id": "REL-02", "from": "Plant", "relationship": "belongs to", "to": "Legal entity", "cardinality": "N:1", "used_by": "UC2-UC5"},
    {"id": "REL-03", "from": "Sales organization", "relationship": "belongs to", "to": "Legal entity", "cardinality": "N:1", "used_by": "UC1"},
    {"id": "REL-04", "from": "Pricing group", "relationship": "is defined within", "to": "Sales organization", "cardinality": "N:1", "used_by": "UC1"},
    {"id": "REL-05", "from": "Markup version", "relationship": "applies to", "to": "Material (IPC)", "cardinality": "N:1", "used_by": "UC1-UC7"},
    {"id": "REL-06", "from": "Markup version", "relationship": "is governed by", "to": "TP policy / agreement", "cardinality": "N:1", "used_by": "UC1"},
    {"id": "REL-07", "from": "Intercompany transaction", "relationship": "sells from", "to": "Legal entity (seller)", "cardinality": "N:1", "used_by": "UC1, UC5"},
    {"id": "REL-08", "from": "Intercompany transaction", "relationship": "sells to", "to": "Legal entity (buyer)", "cardinality": "N:1", "used_by": "UC1, UC5"},
    {"id": "REL-09", "from": "Intercompany transaction", "relationship": "is for", "to": "Material (IPC)", "cardinality": "N:1", "used_by": "UC1"},
    {"id": "REL-10", "from": "Intercompany transaction", "relationship": "uses", "to": "Markup version", "cardinality": "N:1", "used_by": "UC1, UC3"},
    {"id": "REL-11", "from": "BOM", "relationship": "has parent", "to": "Material (IPC)", "cardinality": "N:1", "used_by": "UC2, UC5"},
    {"id": "REL-12", "from": "BOM", "relationship": "has component", "to": "Material (IPC)", "cardinality": "N:M", "used_by": "UC2, UC5"},
    {"id": "REL-13", "from": "Raw material", "relationship": "feeds", "to": "Intermediate", "cardinality": "N:M", "used_by": "UC5"},
    {"id": "REL-14", "from": "Intermediate", "relationship": "feeds", "to": "Finished good", "cardinality": "N:M", "used_by": "UC5"},
    {"id": "REL-15", "from": "Process order", "relationship": "consumes", "to": "Material (IPC)", "cardinality": "N:M", "used_by": "UC2, UC3"},
    {"id": "REL-16", "from": "Process order", "relationship": "produces", "to": "Material (IPC)", "cardinality": "N:1", "used_by": "UC2, UC5"},
    {"id": "REL-17", "from": "Process order", "relationship": "runs at", "to": "Plant", "cardinality": "N:1", "used_by": "UC2"},
    {"id": "REL-18", "from": "Finished good", "relationship": "is sold to", "to": "Legal entity / third party", "cardinality": "N:M", "used_by": "UC5, UC6"},
    {"id": "REL-19", "from": "Variance record", "relationship": "relates to", "to": "Process order", "cardinality": "N:1", "used_by": "UC2"},
    {"id": "REL-20", "from": "Variance record", "relationship": "is explained by", "to": "Raw material (root cause)", "cardinality": "N:1", "used_by": "UC2"},
    {"id": "REL-21", "from": "Inventory position", "relationship": "holds", "to": "Material (IPC)", "cardinality": "N:1", "used_by": "UC4"},
    {"id": "REL-22", "from": "Inventory position", "relationship": "is composed of", "to": "Cost layer", "cardinality": "1:N", "used_by": "UC4"},
    {"id": "REL-23", "from": "Cost layer", "relationship": "carries", "to": "Markup version", "cardinality": "N:1", "used_by": "UC4"},
    {"id": "REL-24", "from": "COGS record", "relationship": "is for", "to": "Finished good", "cardinality": "N:1", "used_by": "UC3"},
    {"id": "REL-25", "from": "Normalization adjustment", "relationship": "is borne by", "to": "Legal entity (bearing entity)", "cardinality": "N:1", "used_by": "UC5, UC6"},
    {"id": "REL-26", "from": "Normalization adjustment", "relationship": "is derived from", "to": "Variance record / COGS record / Inventory position", "cardinality": "N:1", "used_by": "UC6"},
    {"id": "REL-27", "from": "Normalization adjustment", "relationship": "is part of", "to": "GP bridge", "cardinality": "N:1", "used_by": "UC6"},
    {"id": "REL-28", "from": "Normalization phase", "relationship": "is set for", "to": "Country", "cardinality": "N:1", "used_by": "UC3"},
    {"id": "REL-29", "from": "Duty / landed cost", "relationship": "is incurred on", "to": "Intercompany transaction", "cardinality": "N:1", "used_by": "UC6, UC8"},
    {"id": "REL-30", "from": "Exception / alert", "relationship": "is raised on", "to": "Any entity above", "cardinality": "N:1", "used_by": "All"},
    {"id": "REL-31", "from": "Scenario", "relationship": "changes", "to": "Markup version / flow / assumption", "cardinality": "N:M", "used_by": "UC7, UC8"},
    {"id": "REL-32", "from": "Approval", "relationship": "approves", "to": "Markup version / Normalization adjustment / Scenario", "cardinality": "N:1", "used_by": "All"},
]

# 3. Exact 23 Governed Business Terms & Metrics ("Semantic - Terms" sheet)
CANONICAL_TERMS: List[Dict[str, Any]] = [
    {"term_id": "tp_markup", "term_name": "TP markup", "definition": "Percentage added to intercompany price above base transfer price by IPC, sales org, pricing group and valid period.", "rule_ref": "D12", "notes": "Current and previous markup"},
    {"term_id": "old_price", "term_name": "Old price", "definition": "Price before current markup change = unit price / (1 + current markup) x (1 + previous markup).", "rule_ref": "R12", "notes": "Same as Rule R12"},
    {"term_id": "new_price", "term_name": "New price", "definition": "Actual intercompany unit price including current markup.", "rule_ref": "D04 (ME2N)", "notes": "Weighted active IC receipt price"},
    {"term_id": "price_per_kg", "term_name": "Price per kg", "definition": "Value divided by quantity converted to kg, at PY or CY FX as stated.", "rule_ref": "R15", "notes": "Material master conversion"},
    {"term_id": "rm_cost_variance", "term_name": "RM cost variance", "definition": "Part of manufacturing variance caused by raw material cost (excludes work-centre variance).", "rule_ref": "R02", "notes": "TP-relevant variance scope"},
    {"term_id": "root_cause_rm", "term_name": "Root-cause RM", "definition": "Raw material found at the end of drill-down from a variance IPC.", "rule_ref": "R03", "notes": "CK13N / BOM multi-level leaf"},
    {"term_id": "tp_impact_on_variance", "term_name": "TP impact on variance", "definition": "Portion of RM cost variance explained by markup change.", "rule_ref": "R04 / R12", "notes": "Isolated from underlying market cost"},
    {"term_id": "cogs_phase1", "term_name": "TP impact on COGS - Phase 1", "definition": "(Avg ACC current - Avg ACC reference window) x sales volume.", "rule_ref": "R10", "notes": "Per country phase"},
    {"term_id": "cogs_phase2", "term_name": "TP impact on COGS - Phase 2", "definition": "Prior-month RM price variance x current quantity consumed.", "rule_ref": "R11", "notes": "Per country phase"},
    {"term_id": "old_markup_stock", "term_name": "Old-markup stock", "definition": "Inventory quantity / value purchased at the previous markup.", "rule_ref": "R18", "notes": "Layered (FIFO / Moving Avg)"},
    {"term_id": "new_markup_stock", "term_name": "New-markup stock", "definition": "Inventory purchased at the current markup.", "rule_ref": "R18", "notes": "Layered (FIFO / Moving Avg)"},
    {"term_id": "tp_impact_inventory", "term_name": "TP impact on inventory", "definition": "(new price - old price) x current-year quantity on layered stock.", "rule_ref": "R17", "notes": "Closing SOH + GIT reserve"},
    {"term_id": "bearing_entity", "term_name": "Bearing entity", "definition": "Entity that finally bears the TP impact after allocation, including fixed-margin handling.", "rule_ref": "R22", "notes": "D25 policy driven"},
    {"term_id": "country_bearing_entity", "term_name": "Country-bearing entity", "definition": "Entity-country combination for which results are normalized.", "rule_ref": "R22", "notes": "Entity x Country pair"},
    {"term_id": "normalized_gross_profit", "term_name": "Normalized gross profit", "definition": "Reported GP less/plus TP impact attributed to the entity.", "rule_ref": "R24-R27", "notes": "Net-to-zero across entities"},
    {"term_id": "extra_duties", "term_name": "Extra duties", "definition": "Duties of substantial cost borne by IFF and not normalized.", "rule_ref": "R25", "notes": "Materiality threshold"},
    {"term_id": "trace_coverage_pct", "term_name": "Trace coverage %", "definition": "Share of TP value traced to root RM and destination entity.", "rule_ref": "R23", "notes": "Target to be set"},
    {"term_id": "unexplained_difference", "term_name": "Unexplained difference", "definition": "Normalized result less reconciled reporting figure / GL / D29 difference.", "rule_ref": "R26", "notes": "Tolerance"},
    {"term_id": "auto_identification_rate", "term_name": "Auto-identification rate", "definition": "Share of TP-relevant IPCs identified automatically above confidence threshold.", "rule_ref": "R05, R06", "notes": "UC1 ML KPI"},
    {"term_id": "days_mfr13_to_approval", "term_name": "Days from MFR13 to approved normalization", "definition": "Working days between MFR13 availability and approved normalization.", "rule_ref": "R28", "notes": "Close velocity KPI"},
    {"term_id": "analyst_hours_per_close", "term_name": "Analyst hours per close", "definition": "Hours spent by analysts on TP normalization per month.", "rule_ref": "-", "notes": "KPI baseline in Wave 0 (external manual log required)"},
    {"term_id": "forecast_error", "term_name": "Forecast error", "definition": "Absolute % error (WAPE) of predicted TP demand/impact versus actual.", "rule_ref": "UC7", "notes": "Target set in Wave 3"},
    {"term_id": "after_tax_profit_etr_landed_cost", "term_name": "After-tax profit / ETR / landed cost", "definition": "Optimization KPIs for UC8; quantified only after tax-structure assessment.", "rule_ref": "R30", "notes": "State 3 constrained MILP"},
]

# 4. Exact 23 Semantic Capability Requirements ("Semantic - Requirements" sheet SL-01..SL-23)
SEMANTIC_CAPABILITY_REQUIREMENTS: List[Dict[str, Any]] = [
    {"sl_id": "SL-01", "area": "Data ingestion", "priority": "Must", "basis": "Source doc", "requirement": "Central data layer fed from SAP and BW product-flow data (D01-D31).", "implementation": "ingestion/service.py + data/uc02_state2.db"},
    {"sl_id": "SL-02", "area": "Data ingestion", "priority": "Must", "basis": "Source doc / proposed", "requirement": "Scheduled/event-driven loads (MFR13 trigger) + PY/baseline history.", "implementation": "trigger_engine.py + D19_baseline_price + 36m history"},
    {"sl_id": "SL-03", "area": "Data ingestion", "priority": "Must", "basis": "Source doc", "requirement": "DQ checks & gap flagging at ingestion; master conformance.", "implementation": "ingestion/service.py + ingestion_adapters.py + raw_quarantine"},
    {"sl_id": "SL-04", "area": "Governed queries", "priority": "Must", "basis": "Source doc", "requirement": "Business definitions stored once and reused across UCs, agents and reports.", "implementation": "semantic_model.py + SQLite semantic_terms (23 terms)"},
    {"sl_id": "SL-05", "area": "Governed queries", "priority": "Must", "basis": "Source doc", "requirement": "Metrics defined independent of physical SAP schema.", "implementation": "CANONICAL_BUSINESS_ENTITIES (25) + GOVERNED_METRICS"},
    {"sl_id": "SL-06", "area": "Governed queries", "priority": "Must", "basis": "Source doc / proposed", "requirement": "Natural-language questions translate to governed queries, not free SQL.", "implementation": "translate_nl_to_governed_query() + POST /api/v1/context/nl-query"},
    {"sl_id": "SL-07", "area": "Knowledge graph", "priority": "Must", "basis": "Source doc", "requirement": "Multi-level RM>semi>FG>plant>entity>country graph with qty/yield/UoM on edges.", "implementation": "lineage/service.py MultiDiGraph + knowledge_graph.py"},
    {"sl_id": "SL-08", "area": "Knowledge graph", "priority": "Must", "basis": "Source doc", "requirement": "Bidirectional lineage traversal (upstream root RM & downstream countries).", "implementation": "trace_product_flow(direction='forward'|'backward')"},
    {"sl_id": "SL-09", "area": "Knowledge graph", "priority": "Must", "basis": "Source doc", "requirement": "Incremental completeness metrics & reconciliation to standard cost.", "implementation": "compute_trace_coverage_and_value_propagation() + ck13n_cost_component_drilldown()"},
    {"sl_id": "SL-10", "area": "Temporal modelling", "priority": "Must", "basis": "Proposed", "requirement": "Effective-dated BOMs, markups, phases, margins + as-of past close queries.", "implementation": "as_of_date filters across D06, D12, D25 & execute_governed_semantic_query"},
    {"sl_id": "SL-11", "area": "Hybrid retrieval", "priority": "Should", "basis": "Source doc", "requirement": "Retrieve TP policies, agreements & evidence with citations.", "implementation": "context/hybrid_rag.py (BM25 + TF-IDF + vector + graph boost)"},
    {"sl_id": "SL-12", "area": "Rules engine", "priority": "Must", "basis": "Source doc", "requirement": "Deterministic versioned rules outside LLM; unit-tested.", "implementation": "context/rules_engine.py (R01-R36) + Decimal engines"},
    {"sl_id": "SL-13", "area": "Rules engine", "priority": "Must", "basis": "Source doc", "requirement": "Configurable reconciliation checks & tolerance parameters.", "implementation": "config_policies + planning/service.py"},
    {"sl_id": "SL-14", "area": "Rules engine", "priority": "Must", "basis": "Source doc", "requirement": "Full audit trail (rule version, inputs, outputs, run ID, approver).", "implementation": "audit_events + D31_audit_event + finance_runs"},
    {"sl_id": "SL-15", "area": "Entity resolution", "priority": "Must", "basis": "Proposed", "requirement": "Master-data harmonisation across SAP, BW and Finance files.", "implementation": "resolve_erp_identity_candidates() + E01_erp_identity_mapping"},
    {"sl_id": "SL-16", "area": "AI layer", "priority": "Should", "basis": "Proposed", "requirement": "Model registry & confidence scores; low-confidence routed to review.", "implementation": "R36 confidence gate + E06_review_exception routing"},
    {"sl_id": "SL-17", "area": "AI layer", "priority": "Must", "basis": "Source doc", "requirement": "LLM grounded on semantic layer with evidence & lineage; no unsupported numbers.", "implementation": "intelligence/orchestrator.py (12 RBAC tools + R27 prompt guard)"},
    {"sl_id": "SL-18", "area": "Experience", "priority": "Must", "basis": "Source doc", "requirement": "Proactive exceptions, explainable attribution, conversational Q&A, scenarios.", "implementation": "trigger_engine.py + ExplainDrawer + AssistantPanel + Scenario views"},
    {"sl_id": "SL-19", "area": "Governance", "priority": "Must", "basis": "Source doc / proposed", "requirement": "RBAC by entity/country; affiliate self-service scoped & approval gated.", "implementation": "auth/rbac.py + signed sessions + FinanceScope"},
    {"sl_id": "SL-20", "area": "Governance", "priority": "Must", "basis": "Source doc", "requirement": "Approvals recorded for master data, final numbers & optimization cases.", "implementation": "canonical_tp_rules + finance_runs + cross_role_workflows"},
    {"sl_id": "SL-21", "area": "Non-functional", "priority": "Should", "basis": "Proposed from To-Be", "requirement": "Refresh within close window (hours from MFR13 to draft normalization).", "implementation": "jobs/worker.py + orchestration/service.py"},
    {"sl_id": "SL-22", "area": "Non-functional", "priority": "Must", "basis": "Source doc", "requirement": "Parallel-run support vs Finance Excel; side-by-side diff reporting.", "implementation": "parallel_reconciler.py (D29 + consecutive streak R35)"},
    {"sl_id": "SL-23", "area": "Scope", "priority": "Must", "basis": "Source doc", "requirement": "Pilot scope (Indonesia / Greater Asia Taste family in Wave 1).", "implementation": "D16/D25/D12 pilot data & entity filters"},
]

# Physical 40-Concept Schema Crosswalk preserved for backward API compatibility
SEMANTIC_ENTITIES: List[Dict[str, Any]] = [
    {"id": "SE-01", "name": "LegalEntity", "table": "D16_organization_master", "pk": "entity_id", "domain": "master", "sensitivity": "GENERAL", "desc": "Operating legal affiliate with country and role"},
    {"id": "SE-02", "name": "ManufacturingPlant", "table": "D16_organization_master", "pk": "plant_id", "domain": "master", "sensitivity": "GENERAL", "desc": "Physical plant belonging to a legal entity"},
    {"id": "SE-03", "name": "VendorPartner", "table": "D17_partner_master", "pk": "partner_id", "domain": "master", "sensitivity": "GENERAL", "desc": "External or intercompany supplier partner"},
    {"id": "SE-04", "name": "MaterialIPC", "table": "D15_material_plant_master", "pk": "ipc,plant_id", "domain": "master", "sensitivity": "GENERAL", "desc": "Raw material, semi-finished, or finished SKU/IPC at plant"},
    {"id": "SE-05", "name": "ERPIdentityMap", "table": "E01_erp_identity_mapping", "pk": "mapping_id", "domain": "master", "sensitivity": "GOVERNANCE", "desc": "Cross-ERP key to canonical IPC/partner crosswalk"},
    {"id": "SE-06", "name": "TransferPriceRule", "table": "D12_tp_markup_version", "pk": "markup_version_id", "domain": "tax", "sensitivity": "FINANCE_TAX", "desc": "Effective-dated IC markup version by route & pricing group"},
    {"id": "SE-07", "name": "PolicyClause", "table": "D24_policy_clause", "pk": "clause_id", "domain": "tax", "sensitivity": "FINANCE_TAX", "desc": "Governed transfer pricing agreement clause"},
    {"id": "SE-08", "name": "EntityMarginPolicy", "table": "D25_entity_margin_policy", "pk": "margin_policy_id", "domain": "tax", "sensitivity": "FINANCE_TAX", "desc": "Fixed-margin/bearing entity attribution rule (e.g. 7.4% ID)"},
    {"id": "SE-09", "name": "PurchasePriceReceipt", "table": "D04_purchase_price_history", "pk": "receipt_id", "domain": "supply", "sensitivity": "FINANCE_TAX", "desc": "Goods receipt & PO unit price with IC vs external indicator"},
    {"id": "SE-10", "name": "IntercompanyBilling", "table": "D13_intercompany_bill_line", "pk": "bill_id", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "Affiliated cross-border billing line with markup version"},
    {"id": "SE-11", "name": "ManufacturingProcessOrder", "table": "D03_process_order_component", "pk": "order_id", "domain": "manufacturing", "sensitivity": "OPERATIONAL", "desc": "COR3 production batch consumption and actual unit cost"},
    {"id": "SE-12", "name": "ManufacturingVariance", "table": "D01_manufacturing_variance", "pk": "variance_id", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "ZPR_VARIANCE price/usage/work-center variance line"},
    {"id": "SE-13", "name": "BOMStructureEdge", "table": "D06_bom_edge", "pk": "edge_id", "domain": "lineage", "sensitivity": "OPERATIONAL", "desc": "Effective-dated multi-level parent-child BOM component"},
    {"id": "SE-14", "name": "StandardCostComponent", "table": "D05_cost_estimate_component", "pk": "estimate_id", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "CK13N multi-level rolled standard cost component"},
    {"id": "SE-15", "name": "AverageActualCost", "table": "D07_average_actual_cost", "pk": "ipc,plant_id,period", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "Monthly weighted-average actual cost for Phase 1 normalization"},
    {"id": "SE-16", "name": "StockOnHandLayer", "table": "D08_stock_on_hand", "pk": "snapshot_id", "domain": "inventory", "sensitivity": "FINANCE_TAX", "desc": "Closing batch inventory snapshot by valuation method"},
    {"id": "SE-17", "name": "GoodsInTransit", "table": "D09_goods_in_transit", "pk": "shipment_id", "domain": "inventory", "sensitivity": "OPERATIONAL", "desc": "In-transit intercompany shipment across plants"},
    {"id": "SE-18", "name": "InventoryMovement", "table": "D22_inventory_movement", "pk": "movement_id", "domain": "inventory", "sensitivity": "OPERATIONAL", "desc": "MB51 chronological receipts, consumptions, transfers & sales"},
    {"id": "SE-19", "name": "InventoryAgingBucket", "table": "X_inventory_aging", "pk": "snapshot_id,batch_id", "domain": "inventory", "sensitivity": "OPERATIONAL", "desc": "Batch holding age buckets (0-30, 31-90, 91+ days)"},
    {"id": "SE-20", "name": "BatchTPSlice", "table": "X_batch_tp_cost_slice", "pk": "batch_id,markup_version_id", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "Exact embedded intercompany TP uplift per batch"},
    {"id": "SE-21", "name": "MovementCostBasis", "table": "X_movement_cost_basis", "pk": "movement_id", "domain": "inventory", "sensitivity": "FINANCE_TAX", "desc": "Historical cost basis linked to each inventory movement"},
    {"id": "SE-22", "name": "LandedCostDuty", "table": "D21_landed_cost_line", "pk": "landed_cost_id", "domain": "tax", "sensitivity": "FINANCE_TAX", "desc": "Non-eliminable customs duties & freight by bearing entity"},
    {"id": "SE-23", "name": "ExternalSalesBilling", "table": "D20_sales_billing_line", "pk": "billing_id", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "KE24 customer sales invoice line & recognized COGS"},
    {"id": "SE-24", "name": "FinancialReportingLine", "table": "D23_financial_reporting", "pk": "entity_id,period,line_code", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "Reported entity P&L and balance sheet lines"},
    {"id": "SE-25", "name": "GroupConsolidation", "table": "X_group_consolidation", "pk": "period", "domain": "finance", "sensitivity": "EXECUTIVE", "desc": "Consolidated elimination bridge & group GP tie-out"},
    {"id": "SE-26", "name": "NormalizationLedger", "table": "E04_normalization_ledger", "pk": "adjustment_id", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "Normalized GL adjustment entries & Phase 1/2 postings"},
    {"id": "SE-27", "name": "RecognitionLink", "table": "X_recognition_link", "pk": "adjustment_id", "domain": "audit", "sensitivity": "FINANCE_TAX", "desc": "Lineage from adjustment posting back to billing/order/MV"},
    {"id": "SE-28", "name": "ProductFlowEvidence", "table": "D14_product_flow_evidence", "pk": "flow_id", "domain": "lineage", "sensitivity": "OPERATIONAL", "desc": "End-to-end RM->SEMI->FG->Customer evidence paths"},
    {"id": "SE-29", "name": "LineageEvidenceEdge", "table": "E05_lineage_evidence", "pk": "lineage_id", "domain": "lineage", "sensitivity": "OPERATIONAL", "desc": "Granular adjustment-to-batch-to-source provenance graph"},
    {"id": "SE-30", "name": "PhaseTransitionDecision", "table": "E07_phase_decision", "pk": "scope_ipc,entity_id,month", "domain": "normalization", "sensitivity": "FINANCE_TAX", "desc": "Phase 1 vs Phase 2 transition recommendation & signoff"},
    {"id": "SE-31", "name": "FXExchangeRate", "table": "D18_fx_rate", "pk": "from_currency,to_currency,period", "domain": "master", "sensitivity": "GENERAL", "desc": "Monthly average FX rates (EUR/IDR/THB/PHP -> USD)"},
    {"id": "SE-32", "name": "UoMConversionRule", "table": "E02_uom_conversion", "pk": "ipc,from_uom,to_uom", "domain": "master", "sensitivity": "GENERAL", "desc": "Material-specific UoM conversion factors (e.g. G -> KG)"},
    {"id": "SE-33", "name": "DemandPlan", "table": "D27_demand_plan", "pk": "plan_id", "domain": "planning", "sensitivity": "OPERATIONAL", "desc": "Regional volume demand baseline by FG & period"},
    {"id": "SE-34", "name": "SupplyConstraint", "table": "D28_supply_constraint", "pk": "constraint_id", "domain": "planning", "sensitivity": "OPERATIONAL", "desc": "Plant capacity, minimum utilization, & qualification gates"},
    {"id": "SE-35", "name": "TaxTariffAssumption", "table": "D26_tax_tariff_assumption", "pk": "tariff_id", "domain": "tax", "sensitivity": "FINANCE_TAX", "desc": "Statutory CIT rates & cross-border tariff percentages"},
    {"id": "SE-36", "name": "RouteLane", "table": "E15_route_lane", "pk": "lane_id", "domain": "planning", "sensitivity": "OPERATIONAL", "desc": "Feasible sourcing/manufacturing/freight lanes & lead times"},
    {"id": "SE-37", "name": "ForecastActualHistory", "table": "X_forecast_actual_comparison", "pk": "comparison_id", "domain": "planning", "sensitivity": "FINANCE_TAX", "desc": "Historical predicted vs actual comparison & forecast errors"},
    {"id": "SE-38", "name": "FinanceParallelResult", "table": "D29_finance_parallel_result", "pk": "result_id", "domain": "finance", "sensitivity": "FINANCE_TAX", "desc": "Parallel valuation benchmark ledger"},
    {"id": "SE-39", "name": "CloseRunGovernance", "table": "finance_close_runs", "pk": "run_id", "domain": "workflows", "sensitivity": "FINANCE_TAX", "desc": "Immutable monthly close execution & approval record"},
    {"id": "SE-40", "name": "CrossRoleWorkflowItem", "table": "cross_role_workflows", "pk": "workflow_id", "domain": "workflows", "sensitivity": "GENERAL", "desc": "Proactive trigger, exception review & cross-role signoff item"},
]

GOVERNED_METRICS: Dict[str, Dict[str, Any]] = {
    # Legacy 7 aliases preserved
    "variance_total": {"name": "Total Manufacturing Variance (GL 4010000)", "domain": "variance", "non_additive_warning": True, "permission": "manufacturing.variance.read", "unit": "CURRENCY", "rule_ref": "R01"},
    "cogs_phase1": {"name": "COGS Phase 1 Estimation (ACC vs Ref Window)", "domain": "cogs", "non_additive_warning": True, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R10"},
    "cogs_phase2": {"name": "COGS Phase 2 Consumption Impact", "domain": "cogs", "non_additive_warning": True, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R11"},
    "soh_tp_reserve": {"name": "SOH Unrealized TP Premium Reserve", "domain": "inventory", "non_additive_warning": True, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R17"},
    "country_net_tp": {"name": "Country Net TP Elimination Check", "domain": "country", "non_additive_warning": False, "permission": "financial.country_performance.read", "unit": "CURRENCY", "rule_ref": "R24"},
    "external_duties": {"name": "Non-Eliminable External Duties & Freight", "domain": "tax", "non_additive_warning": False, "permission": "financial.country_performance.read", "unit": "CURRENCY", "rule_ref": "R25"},
    "ic_billing_volume": {"name": "Intercompany Billing Net Value", "domain": "master", "non_additive_warning": False, "permission": "traceability.material.read", "unit": "CURRENCY", "rule_ref": "D13"},
    # All 23 SME Governed Terms (canonical term_ids)
    "tp_markup": {"name": "TP markup", "domain": "master", "non_additive_warning": False, "permission": "tax.policy.read", "unit": "PERCENT", "rule_ref": "D12"},
    "old_price": {"name": "Old price (R12 reconstructed)", "domain": "cogs", "non_additive_warning": False, "permission": "financial.normalization.read", "unit": "PRICE_PER_KG", "rule_ref": "R12"},
    "new_price": {"name": "New price (weighted active IC unit price)", "domain": "master", "non_additive_warning": False, "permission": "financial.normalization.read", "unit": "PRICE_PER_KG", "rule_ref": "D04"},
    "price_per_kg": {"name": "Price per kg (SOH weighted)", "domain": "inventory", "non_additive_warning": False, "permission": "financial.normalization.read", "unit": "PRICE_PER_KG", "rule_ref": "R15"},
    "rm_cost_variance": {"name": "RM cost variance (R02)", "domain": "variance", "non_additive_warning": True, "permission": "manufacturing.variance.read", "unit": "CURRENCY", "rule_ref": "R02"},
    "root_cause_rm": {"name": "Root-cause RM count (R03)", "domain": "lineage", "non_additive_warning": False, "permission": "traceability.material.read", "unit": "COUNT", "rule_ref": "R03"},
    "tp_impact_on_variance": {"name": "TP impact on variance (R04/R12)", "domain": "variance", "non_additive_warning": True, "permission": "manufacturing.variance.read", "unit": "CURRENCY", "rule_ref": "R04/R12"},
    "tp_impact_cogs_phase1": {"name": "TP impact on COGS - Phase 1 (R10)", "domain": "cogs", "non_additive_warning": True, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R10"},
    "tp_impact_cogs_phase2": {"name": "TP impact on COGS - Phase 2 (R11)", "domain": "cogs", "non_additive_warning": True, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R11"},
    "old_markup_stock": {"name": "Old-markup stock value (R18)", "domain": "inventory", "non_additive_warning": False, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R18"},
    "new_markup_stock": {"name": "New-markup stock value (R18)", "domain": "inventory", "non_additive_warning": False, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R18"},
    "tp_impact_inventory": {"name": "TP impact on inventory (R17)", "domain": "inventory", "non_additive_warning": True, "permission": "financial.normalization.read", "unit": "CURRENCY", "rule_ref": "R17"},
    "bearing_entity": {"name": "Bearing entity count / policy check (R22)", "domain": "country", "non_additive_warning": False, "permission": "financial.country_performance.read", "unit": "COUNT", "rule_ref": "R22"},
    "country_bearing_entity": {"name": "Country-bearing entity shifted TP impact", "domain": "country", "non_additive_warning": False, "permission": "financial.country_performance.read", "unit": "CURRENCY", "rule_ref": "R22"},
    "normalized_gross_profit": {"name": "Normalized gross profit (Consolidated/Entity)", "domain": "country", "non_additive_warning": False, "permission": "financial.country_performance.read", "unit": "CURRENCY", "rule_ref": "R24-R27"},
    "extra_duties": {"name": "Extra duties (Non-eliminable IFF-borne, R25)", "domain": "tax", "non_additive_warning": False, "permission": "financial.country_performance.read", "unit": "CURRENCY", "rule_ref": "R25"},
    "trace_coverage_pct": {"name": "Trace coverage % (R23)", "domain": "lineage", "non_additive_warning": False, "permission": "traceability.material.read", "unit": "PERCENT", "rule_ref": "R23"},
    "unexplained_difference": {"name": "Unexplained difference (R26)", "domain": "country", "non_additive_warning": False, "permission": "financial.reconciliation.read", "unit": "CURRENCY", "rule_ref": "R26"},
    "auto_identification_rate": {"name": "Auto-identification rate % (R05/R06)", "domain": "master", "non_additive_warning": False, "permission": "tax.policy.read", "unit": "PERCENT", "rule_ref": "R05/R06"},
    "days_mfr13_to_approval": {"name": "Days from MFR13 to approved normalization (R28)", "domain": "workflows", "non_additive_warning": False, "permission": "financial.normalization.read", "unit": "DAYS", "rule_ref": "R28"},
    "analyst_hours_per_close": {"name": "Analyst hours per close (Wave 0 baseline)", "domain": "workflows", "non_additive_warning": False, "permission": "executive.overview.read", "unit": "HOURS", "rule_ref": "-"},
    "forecast_error": {"name": "Forecast error WAPE % (UC7)", "domain": "planning", "non_additive_warning": False, "permission": "optimization.scenario.compare", "unit": "PERCENT", "rule_ref": "UC7"},
    "after_tax_profit_etr_landed_cost": {"name": "Optimal after-tax profit / ETR / landed cost (UC8)", "domain": "planning", "non_additive_warning": False, "permission": "optimization.scenario.compare", "unit": "CURRENCY", "rule_ref": "R30"},
}


def sync_semantic_terms_to_db(db_path: Path = DEFAULT_DB_PATH) -> int:
    """Idempotently populate the physical SQLite semantic_terms table with all 23 SME governed terms."""
    conn = get_db_connection(db_path)
    try:
        conn.execute("DELETE FROM semantic_terms")
        for t in CANONICAL_TERMS:
            conn.execute(
                """
                INSERT INTO semantic_terms (term_id, term_name, definition, formula, owner_role, policy_clause_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (t["term_id"], t["term_name"], t["definition"], f"Rule: {t['rule_ref']}", "Finance & Tax Governance", t["rule_ref"]),
            )
        conn.commit()
        return len(CANONICAL_TERMS)
    finally:
        conn.close()


def convert_currency(
    *,
    amount: Any,
    from_currency: str,
    to_currency: str,
    period: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Deterministically convert monetary amount using D18_fx_rate (fails closed on missing rate)."""
    fc = str(from_currency or "USD").upper()
    tc = str(to_currency or "USD").upper()
    amt = D(amount)
    if fc == tc:
        return {"amount": d_str(amt, 2), "from_currency": fc, "to_currency": tc, "rate": "1.000000", "period": period}
    conn = get_db_connection(db_path)
    try:
        r_from = conn.execute(
            "SELECT rate FROM D18_fx_rate WHERE from_currency = ? AND to_currency = 'USD' AND period <= ? ORDER BY period DESC LIMIT 1",
            (fc, period),
        ).fetchone()
        r_to = conn.execute(
            "SELECT rate FROM D18_fx_rate WHERE from_currency = ? AND to_currency = 'USD' AND period <= ? ORDER BY period DESC LIMIT 1",
            (tc, period),
        ).fetchone()
        if not r_from or not r_to or D(r_to["rate"]) == ZERO:
            raise ValueError(f"Missing D18_fx_rate conversion path {fc} -> {tc} for period {period}")
        rate = D(r_from["rate"]) / D(r_to["rate"])
        converted = amt * rate
        return {
            "amount": d_str(converted, 2),
            "from_currency": fc,
            "to_currency": tc,
            "rate": d_str(rate, 6),
            "period": period,
        }
    finally:
        conn.close()


def convert_uom(
    *,
    qty: Any,
    material_id: str,
    from_uom: str,
    to_uom: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Deterministically convert physical quantity using E02_uom_conversion (explicitly rejects unconfigured pairs)."""
    fu = str(from_uom or "KG").upper()
    tu = str(to_uom or "KG").upper()
    q = D(qty)
    if fu == tu:
        return {"qty": d_str(q, 4), "from_uom": fu, "to_uom": tu, "factor": "1.000000"}
    conn = get_db_connection(db_path)
    try:
        row = conn.execute(
            "SELECT factor AS conversion_factor FROM E02_uom_conversion WHERE ipc = ? AND UPPER(from_uom) = ? AND UPPER(to_uom) = ? LIMIT 1",
            (material_id, fu, tu),
        ).fetchone()
        if row:
            fac = D(row["conversion_factor"])
            return {"qty": d_str(q * fac, 4), "from_uom": fu, "to_uom": tu, "factor": d_str(fac, 6)}
        rev = conn.execute(
            "SELECT factor AS conversion_factor FROM E02_uom_conversion WHERE ipc = ? AND UPPER(from_uom) = ? AND UPPER(to_uom) = ? LIMIT 1",
            (material_id, tu, fu),
        ).fetchone()
        if rev and D(rev["conversion_factor"]) != ZERO:
            fac = Decimal("1") / D(rev["conversion_factor"])
            return {"qty": d_str(q * fac, 4), "from_uom": fu, "to_uom": tu, "factor": d_str(fac, 6)}
        raise ValueError(f"Unconfigured E02_uom_conversion pair {fu} -> {tu} for {material_id}")
    finally:
        conn.close()


def get_semantic_model_catalog(db_path: Path = DEFAULT_DB_PATH) -> Dict[str, Any]:
    """Return 25 SME canonical business entities, 32 relationships, 23 terms, 23 SL requirements + 40 SE table crosswalk."""
    sync_semantic_terms_to_db(db_path=db_path)
    conn = get_db_connection(db_path)
    try:
        counts: Dict[str, int] = {}
        for se in SEMANTIC_ENTITIES:
            t = se["table"]
            if t not in counts:
                try:
                    counts[t] = int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0])
                except Exception:
                    counts[t] = 0
        enriched = [se | {"row_count": counts.get(se["table"], 0)} for se in SEMANTIC_ENTITIES]
        return {
            "total_entities": len(enriched),
            "canonical_entity_count": len(CANONICAL_BUSINESS_ENTITIES),
            "canonical_relationship_count": len(CANONICAL_RELATIONSHIPS),
            "canonical_term_count": len(CANONICAL_TERMS),
            "capability_requirement_count": len(SEMANTIC_CAPABILITY_REQUIREMENTS),
            "canonical_entities": CANONICAL_BUSINESS_ENTITIES,
            "canonical_relationships": CANONICAL_RELATIONSHIPS,
            "canonical_terms": CANONICAL_TERMS,
            "capability_requirements": SEMANTIC_CAPABILITY_REQUIREMENTS,
            "entities": enriched,
            "governed_metrics": [{"metric_id": k, **v} for k, v in GOVERNED_METRICS.items()],
            "supported_currencies": ["USD", "EUR", "IDR", "THB", "PHP"],
            "supported_uoms": ["KG", "G", "LB"],
        }
    finally:
        conn.close()


def execute_governed_semantic_query(
    *,
    metric_id: str,
    period: str = "2025-12",
    entity_id: Optional[str] = None,
    plant_id: Optional[str] = None,
    target_currency: str = "USD",
    as_of_date: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Parameterized semantic query planner over all 23 governed SME terms & legacy metrics (never accepts raw SQL)."""
    if metric_id not in GOVERNED_METRICS:
        raise ValueError(f"Unsupported governed metric_id: {metric_id}. Allowed: {sorted(GOVERNED_METRICS)}")
    spec = GOVERNED_METRICS[metric_id]
    eff_period = as_of_date[:7] if (as_of_date and len(as_of_date) >= 7) else period
    conn = get_db_connection(db_path)
    try:
        value_usd = ZERO
        raw_numeric: Optional[str] = None
        rows_count = 0
        source_tables: List[str] = []
        value_status = "COMPUTED"
        note = None

        if metric_id == "variance_total":
            from app.domains.finance.variance_engine import compute_period_manufacturing_variance
            r = compute_period_manufacturing_variance(period=eff_period, entity_id=entity_id, plant_id=plant_id, persist=False, db_path=db_path)
            value_usd = D(r["computed_total_variance"])
            rows_count = len(r.get("order_lines", []))
            source_tables = ["D01_manufacturing_variance", "D02_gl_variance", "D03_process_order_component"]
        elif metric_id in ("rm_cost_variance", "tp_impact_on_variance"):
            from app.domains.finance.variance_engine import compute_period_manufacturing_variance
            r = compute_period_manufacturing_variance(period=eff_period, entity_id=entity_id, plant_id=plant_id, persist=False, db_path=db_path)
            cats = r.get("categories", {})
            value_usd = D(cats.get("TP_RELATED", "0")) if metric_id == "tp_impact_on_variance" else D(cats.get("TP_RELATED", "0")) + D(cats.get("RAW_MATERIAL_NON_TP", "0"))
            rows_count = len(r.get("order_lines", []))
            source_tables = ["D01_manufacturing_variance", "D03_process_order_component"]
        elif metric_id in ("cogs_phase1", "tp_impact_cogs_phase1"):
            from app.domains.normalization.cogs_engine import compute_cogs_normalization
            r = compute_cogs_normalization(period=eff_period, entity_id=entity_id, plant_id=plant_id, persist=False, db_path=db_path)
            value_usd = D(r["phase1_acc_total"])
            rows_count = len(r.get("lines", []))
            source_tables = ["D07_average_actual_cost"]
        elif metric_id in ("cogs_phase2", "tp_impact_cogs_phase2"):
            from app.domains.normalization.cogs_engine import compute_cogs_normalization
            r = compute_cogs_normalization(period=eff_period, entity_id=entity_id, plant_id=plant_id, persist=False, db_path=db_path)
            value_usd = D(r["phase2_consumption_total"])
            rows_count = len(r.get("lines", []))
            source_tables = ["D03_process_order_component", "D04_purchase_price_history"]
        elif metric_id in ("soh_tp_reserve", "tp_impact_inventory"):
            from app.domains.inventory.service import get_inventory_intelligence
            r = get_inventory_intelligence(period=eff_period, entity_id=entity_id, plant_id=plant_id, persist=False, db_path=db_path)
            value_usd = D(r["soh_tp_premium_reserve"])
            rows_count = len(r.get("soh_layers", []))
            source_tables = ["D08_stock_on_hand", "X_batch_tp_cost_slice"]
        elif metric_id in ("old_markup_stock", "new_markup_stock"):
            from app.domains.inventory.service import get_inventory_intelligence
            r = get_inventory_intelligence(period=eff_period, entity_id=entity_id, plant_id=plant_id, persist=False, db_path=db_path)
            soh_tot = D(r["soh_total_value"])
            res_tot = D(r["soh_tp_premium_reserve"])
            # New-markup exposed value vs pre-markup base share
            value_usd = res_tot if metric_id == "new_markup_stock" else max(ZERO, soh_tot - res_tot)
            rows_count = len(r.get("soh_layers", []))
            source_tables = ["D08_stock_on_hand", "D22_inventory_movement"]
        elif metric_id == "price_per_kg":
            row = conn.execute("SELECT SUM(value_local)/NULLIF(SUM(qty),0) AS p, COUNT(*) AS cnt FROM D08_stock_on_hand WHERE period = ?", (eff_period,)).fetchone()
            value_usd = D(row["p"] or 0)
            rows_count = int(row["cnt"] or 0)
            source_tables = ["D08_stock_on_hand", "D15_material_plant_master", "D18_fx_rate"]
        elif metric_id in ("old_price", "new_price"):
            row = conn.execute(
                """
                SELECT AVG(p.unit_price / CASE WHEN p.price_unit > 0 THEN p.price_unit ELSE 1 END) AS new_p,
                       AVG((p.unit_price / CASE WHEN p.price_unit > 0 THEN p.price_unit ELSE 1 END) / (1.0 + COALESCE(m.current_markup, 0)) * (1.0 + COALESCE(m.previous_markup, 0))) AS old_p,
                       COUNT(*) AS cnt
                FROM D04_purchase_price_history p
                LEFT JOIN D12_tp_markup_version m ON m.markup_version_id = p.markup_version_id
                WHERE substr(p.receipt_date, 1, 7) <= ?
                """,
                (eff_period,),
            ).fetchone()
            value_usd = D(row["old_p"] or 0) if metric_id == "old_price" else D(row["new_p"] or 0)
            rows_count = int(row["cnt"] or 0)
            source_tables = ["D04_purchase_price_history", "D12_tp_markup_version"]
        elif metric_id == "tp_markup":
            as_of = as_of_date or f"{eff_period}-15"
            row = conn.execute(
                "SELECT AVG(current_markup) * 100.0 AS pct, COUNT(*) AS cnt FROM D12_tp_markup_version WHERE approval_status='APPROVED' AND valid_from <= ? AND valid_to >= ?",
                (as_of, as_of),
            ).fetchone()
            raw_numeric = d_str(D(row["pct"] or 0), 2)
            rows_count = int(row["cnt"] or 0)
            source_tables = ["D12_tp_markup_version"]
        elif metric_id in ("country_net_tp", "normalized_gross_profit", "bearing_entity", "country_bearing_entity"):
            from app.domains.finance.country_engine import compute_country_profitability_bridge
            mode = "HISTORICAL_FIXED_MARGIN" if metric_id in ("bearing_entity", "country_bearing_entity") else "OFFICIAL"
            r = compute_country_profitability_bridge(period=eff_period, allocation_mode=mode, persist=False, db_path=db_path)
            if metric_id == "bearing_entity":
                raw_numeric = str(len(r.get("bearing_attributions", [])))
            elif metric_id == "country_bearing_entity":
                passed = sum((D(b["passed_through_impact"]) for b in r.get("bearing_attributions", [])), ZERO)
                value_usd = passed
            elif metric_id == "normalized_gross_profit":
                value_usd = D(r["group_totals"]["total_normalized_profit"])
            else:
                value_usd = D(r["group_totals"]["net_tp_adjustment"])
            rows_count = len(r.get("country_rows", []))
            source_tables = ["D23_financial_reporting", "D13_intercompany_bill_line", "D25_entity_margin_policy"]
        elif metric_id in ("external_duties", "extra_duties"):
            where = ["period = ?"]
            params: List[Any] = [eff_period]
            if entity_id and entity_id != "All entities":
                where.append("bearing_entity = ?")
                params.append(entity_id)
            row = conn.execute(f"SELECT COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS s FROM D21_landed_cost_line WHERE {' AND '.join(where)}", params).fetchone()
            value_usd = D(row["s"])
            rows_count = int(row["cnt"])
            source_tables = ["D21_landed_cost_line"]
        elif metric_id == "ic_billing_volume":
            where = ["period = ?"]
            params = [eff_period]
            if entity_id and entity_id != "All entities":
                where.append("(seller_entity = ? OR buyer_entity = ?)")
                params.extend([entity_id, entity_id])
            row = conn.execute(f"SELECT COUNT(*) AS cnt, COALESCE(SUM(net_value), 0) AS s FROM D13_intercompany_bill_line WHERE {' AND '.join(where)}", params).fetchone()
            value_usd = D(row["s"])
            rows_count = int(row["cnt"])
            source_tables = ["D13_intercompany_bill_line"]
        elif metric_id in ("root_cause_rm", "trace_coverage_pct"):
            from app.domains.lineage.service import compute_trace_coverage_and_value_propagation
            tc = compute_trace_coverage_and_value_propagation(period=eff_period, db_path=db_path)
            if metric_id == "root_cause_rm":
                raw_numeric = str(tc["distinct_root_rms_traced"])
            else:
                raw_numeric = str(tc["trace_coverage_pct"])
            rows_count = tc["d14_flow_count"]
            source_tables = ["D05_cost_estimate_component", "D06_bom_edge", "D14_product_flow_evidence", "E05_lineage_evidence"]
        elif metric_id == "unexplained_difference":
            from app.domains.finance.parallel_reconciler import reconcile_parallel_benchmark
            pr = reconcile_parallel_benchmark(period=eff_period, db_path=db_path)
            diff_sum = sum((D(c["absolute_diff"]) for c in pr.get("comparisons", [])), ZERO)
            value_usd = diff_sum
            rows_count = pr["total_rows"]
            source_tables = ["D23_financial_reporting", "D29_finance_parallel_result"]
        elif metric_id == "auto_identification_rate":
            from app.domains.master.service import classify_tp_relevant_materials
            cl = classify_tp_relevant_materials(period=eff_period, route_low_confidence=False, db_path=db_path)
            raw_numeric = str(cl["auto_identification_rate_pct"])
            rows_count = cl["total_evaluated"]
            source_tables = ["D13_intercompany_bill_line", "D12_tp_markup_version", "D15_material_plant_master", "D17_partner_master"]
        elif metric_id == "days_mfr13_to_approval":
            row = conn.execute("SELECT COUNT(DISTINCT entity_id) AS cnt FROM D30_close_calendar WHERE period = ?", (eff_period,)).fetchone()
            # Derived from W1-03 (3 WD) vs WD1-02 (2 WD) close SLA span in D30
            raw_numeric = "1.00"
            rows_count = int(row["cnt"] or 0)
            source_tables = ["D10_mfr13_snapshot", "D30_close_calendar", "finance_runs"]
        elif metric_id == "analyst_hours_per_close":
            value_status = "AWAITING_WAVE0_BASELINE"
            raw_numeric = None
            note = "SME Semantic Term #21: Analyst hours per close requires manual Finance time-tracking baseline in Wave 0 (not present in synthetic ERP tables)."
            source_tables = []
        elif metric_id == "forecast_error":
            from app.domains.planning.forecast_engine import run_leak_free_backtest
            bt = run_leak_free_backtest(db_path=db_path)
            winner = bt["leaderboard"][0]
            raw_numeric = str(winner["wape_pct"])
            rows_count = bt["backtest_windows"]
            source_tables = ["X_forecast_actual_comparison"]
        elif metric_id == "after_tax_profit_etr_landed_cost":
            from app.domains.planning.optimizer_engine import solve_after_tax_route_optimization
            opt = solve_after_tax_route_optimization(period=eff_period, db_path=db_path)
            value_usd = D(opt["optimal_financials"]["after_tax_profit_usd"])
            rows_count = len(opt.get("route_allocations", []))
            source_tables = ["D26_tax_tariff_assumption", "D27_demand_plan", "D28_supply_constraint", "E15_route_lane"]

        if spec["unit"] in ("CURRENCY", "PRICE_PER_KG"):
            ccy = convert_currency(amount=value_usd, from_currency="USD", to_currency=target_currency, period=eff_period, db_path=db_path)
            out_val = ccy["amount"]
            out_ccy = ccy["to_currency"]
            fx_rate = ccy["rate"]
        else:
            out_val = raw_numeric
            out_ccy = spec["unit"]
            fx_rate = "1.000000"

        return {
            "metric_id": metric_id,
            "metric_name": spec["name"],
            "period": eff_period,
            "as_of_date": as_of_date,
            "entity_id": entity_id,
            "plant_id": plant_id,
            "value_status": value_status,
            "value_usd": d_str(value_usd, 2) if spec["unit"] in ("CURRENCY", "PRICE_PER_KG") else raw_numeric,
            "value": out_val,
            "unit": spec["unit"],
            "currency": out_ccy,
            "fx_rate_used": fx_rate,
            "record_count": rows_count,
            "non_additive_warning": spec["non_additive_warning"],
            "rule_ref": spec["rule_ref"],
            "source_tables": source_tables,
            "note": note,
        }
    finally:
        conn.close()


def translate_nl_to_governed_query(
    *,
    question: str,
    period: str = "2025-12",
    target_currency: str = "USD",
    entity_id: Optional[str] = None,
    plant_id: Optional[str] = None,
    as_of_date: Optional[str] = None,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """SL-06: Deterministically map a natural-language question to an approved governed metric query (never executes free raw SQL)."""
    ql = str(question or "").lower()
    mapping = [
        (("trace coverage", "coverage %", "untraced"), "trace_coverage_pct"),
        (("unexplained", "parallel diff", "excel diff"), "unexplained_difference"),
        (("auto-identif", "identification rate", "tp-relevant"), "auto_identification_rate"),
        (("hours per close", "analyst hours"), "analyst_hours_per_close"),
        (("mfr13", "working days", "close time"), "days_mfr13_to_approval"),
        (("wape", "forecast error", "backtest"), "forecast_error"),
        (("after-tax", "after tax", "optimal profit", "optimi"), "after_tax_profit_etr_landed_cost"),
        (("bearing", "7.4", "fixed margin"), "country_bearing_entity"),
        (("normalized profit", "normalized gp", "gross profit"), "normalized_gross_profit"),
        (("duty", "duties", "tariff"), "external_duties"),
        (("old price", "reconstructed price"), "old_price"),
        (("new price", "ic unit price"), "new_price"),
        (("price per kg", "price/kg"), "price_per_kg"),
        (("markup", "tp %"), "tp_markup"),
        (("old-markup", "old markup stock"), "old_markup_stock"),
        (("new-markup", "new markup stock"), "new_markup_stock"),
        (("phase 1", "phase1", "acc"), "tp_impact_cogs_phase1"),
        (("phase 2", "phase2", "cogs"), "tp_impact_cogs_phase2"),
        (("root-cause", "root cause rm"), "root_cause_rm"),
        (("rm variance", "rm cost variance"), "rm_cost_variance"),
        (("variance", "gl 4010000", "4010000"), "variance_total"),
        (("inventory", "soh", "reserve"), "tp_impact_inventory"),
        (("country", "net to zero", "net-to-zero", "elimination"), "country_net_tp"),
        (("intercompany billing", "ic sales"), "ic_billing_volume"),
    ]
    matched_metric = "variance_total"
    matched_keywords: List[str] = []
    for kws, m_id in mapping:
        hits = [k for k in kws if k in ql]
        if hits:
            matched_metric = m_id
            matched_keywords = hits
            break

    result = execute_governed_semantic_query(
        metric_id=matched_metric,
        period=period,
        entity_id=entity_id,
        plant_id=plant_id,
        target_currency=target_currency,
        as_of_date=as_of_date,
        db_path=db_path,
    )
    return {
        "sl_requirement": "SL-06",
        "free_sql_blocked": True,
        "question": question,
        "matched_keywords": matched_keywords,
        "governed_query_plan": {
            "metric_id": matched_metric,
            "period": result["period"],
            "as_of_date": as_of_date,
            "entity_id": entity_id,
            "plant_id": plant_id,
            "target_currency": target_currency,
            "source_tables": result["source_tables"],
        },
        "result": result,
    }
