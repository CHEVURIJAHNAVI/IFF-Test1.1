# IFF UC02 — Enterprise UX Redesign & Role-Based Access Architecture

> **Governance Notice:** All employee roles (`Role 1`–`Role 9`) and demo accounts documented here are **proposed solution-design personas** built over **synthetic datasets** (`IFF_UC02_State2_Synthetic_Data`, 55 canonical SQLite tables). They do not represent verified IFF organizational job titles or actual IFF financial results.

---

## 1. Existing System Capability Inventory

| # | Backend Module / Service | Existing Endpoints | Purpose | Target Owning Persona(s) |
|---|---|---|---|---|
| 1 | `domains/ingestion/service.py` (C1) | `/api/v1/ingestion/dashboard`, `/import`, `/quarantine/{id}/resolve`, `/invalid-fixtures` | CSV/snapshot ingestion, SHA-256 checksums, I01–I12 validation, quarantine resolution | **Data Administrator** (Primary); CFO sees readiness status only |
| 2 | `domains/master/service.py` (C2) | `/api/v1/master/intercompany`, `/rules`, `/rules/{id}/review`, `/resolve-precedence`, `/isolate-affected` | Dynamic IC lanes, precedence resolution, supplier lot isolation, rule proposal & SoD approval | **TP / Tax Specialist**, **Finance Controller**, **Regional Finance Director** |
| 3 | `domains/lineage/service.py` (C3) + `services/graph_builder.py` / `tracing_engine.py` | `/api/v1/lineage/trace`, `/bom-explode`, `/batch/{id}`, `/api/trace/*` | NetworkX `MultiDiGraph` forward/backward trace, multi-level BOM explosion, batch genealogy | **Supply Chain Manager**, **Plant Controller**, **Finance Controller**, **CFO** |
| 4 | `domains/finance/variance_engine.py` (C4) | `/api/v1/variance/summary`, `/decompose`, `/price-usage-split` | Price vs. usage split (`G01/G04`), Cost vs. markup decomposition (`G02`), GL `4010000` tie-out | **Finance Controller**, **Plant Controller** (plant-scoped) |
| 5 | `domains/normalization/cogs_engine.py` (C5) | `/api/v1/cogs/summary`, `/phase1`, `/phase-transition` | Phase 1 ACC proxy vs. Phase 2 consumption, R12 old-price exclusion, R13 transition advisory | **Finance Controller**, **Regional Finance Director** |
| 6 | `domains/inventory/service.py` (C6) | `/api/v1/inventory/summary`, `/allocate`, `/git-check`, `/pnl-split` | FIFO/Weighted Avg/LIFO SOH layers (`G03/G06`), unreceived GIT deduction (`G07`), aging | **Finance Controller**, **Supply Chain Manager**, **Plant Controller** |
| 7 | `domains/finance/country_engine.py` (C7) | `/api/v1/country/bridge`, `/bilateral-check` | Country Reported vs. Normalized profit (`D23`), bearing-entity rules (`D25`), duties (`D21`), Net-to-Zero check | **CFO**, **Regional Finance Director**, **Finance Controller**, **TP / Tax Specialist** |
| 8 | `domains/orchestration/service.py` (C8) | `/api/v1/close/runs`, `/approve`, `/exceptions`, `/audit/events` | 14-step close pipeline, MFR13 gate, immutable lock, exceptions queue, audit trail | **Finance Controller**, **Regional Finance Director**, **CFO**, **Auditor** |
| 9 | `domains/planning/service.py` | `/api/v1/planning/state3/overview`, `/compare-routes`, `/config/policies` | Segregated what-if route comparison (`G10/G15`), forecast visibility (`D27`), policy store | **CFO**, **Supply Chain Manager**, **TP / Tax Specialist**, **System Administrator** (policies) |
| 10 | `domains/reporting/service.py` & `services/gemini_service.py` | `/api/v1/explain/{metric_id}`, `/assistant/query`, `/reports/export`, `/semantic/glossary` | Formula provenance drawer, watermarked CSV/XLSX exports, Gemini / deterministic grounded Q&A | All authorized business roles (strictly permission & scope filtered) |

---

## 2. Granular RBAC Permission Catalog

- **Executive & Financial Insights:** `executive.overview.read`, `financial.country_performance.read`
- **Normalization & Reconciliation:** `financial.normalization.read`, `financial.normalization.calculate`, `financial.normalization.submit`, `financial.normalization.approve`, `financial.reconciliation.read`, `financial.reconciliation.execute`, `financial.exception.assign`, `financial.exception.resolve`, `financial.adjustment.export`
- **Traceability & Operations:** `traceability.material.read`, `traceability.graph.explore`, `traceability.evidence.read`, `manufacturing.variance.read`, `manufacturing.evidence.submit`
- **Transfer Pricing & Tax:** `tax.policy.read`, `tax.policy.propose`, `tax.policy.approve`, `tax.policy.modify`, `tax.scenario.evaluate`
- **Forecasting & Optimization:** `optimization.scenario.create`, `optimization.scenario.compare`, `optimization.recommendation.review`, `optimization.recommendation.approve`
- **Data Engineering:** `data.dataset.read`, `data.dataset.upload`, `data.pipeline.execute`, `data.quality.manage`, `data.integration.configure`, `data.graph.diagnostics`
- **Audit & Compliance:** `audit.financial_evidence.read`, `audit.history.read`, `audit.report.export`
- **System Administration:** `admin.users.manage`, `admin.roles.manage`, `admin.scopes.manage`, `admin.security.read`, `admin.settings.manage`
- **AI Decision Assistant:** `ai.assistant.use`

---

## 3. Role-to-Navigation & Data-Scope Matrix (9 Proposed Personas + Scoped Variants)

| Persona | Default Landing | Authorized Nav Intent Groups | Data Scope & Hard Security Boundaries |
|---|---|---|---|
| **Chief Financial Officer (CFO)** | Executive Overview | Overview, Country Performance, Impact Explorer, Forecast & Scenarios, Global Flow Optimization, Financial Controls, Executive Reports, AI Assistant | Global consolidated view (`NL, ID, TH, PH, US`); approval up to `$50M`; **no** raw SAP/dataset ingestion/backend engine knobs |
| **Regional Finance Director** | Regional Overview | Regional Overview, Country Performance, Transfer Pricing Impact, Financial Normalization, Forecast & Scenarios, Review & Approvals, Reports, AI Assistant | Assigned region (`ID, TH, PH`); approval up to `$2M`; blocked from out-of-region entities & admin |
| **Finance Controller** | Finance Workspace | Finance Workspace, Impact Explorer, Manufacturing Variance, Standard COGS Normalization, Inventory & GIT, Country Profit Bridge, GL Reconciliation, Exceptions & Reviews, Financial Close, Reports, AI Assistant | Scoped (`controller.global` for full close walkthrough; `controller.id` locked to `ID / DEMO-E-ID`); can calculate & submit, **cannot self-approve** |
| **TP / Tax Specialist** | TP & Tax Overview | TP & Tax Overview, Transfer Pricing Policies, Markup Revisions, Intercompany Impact Explorer, Country Profitability, Tax & Customs Exposure, Scenario Analysis, Compliance Reviews, Reports, AI Assistant | Global IC & tax exposure scope; can evaluate/review & submit tax compliance approvals; unauthorized policy edits blocked |
| **Supply Chain Manager** | Supply Chain Overview | Supply Chain Overview, Global Product Network, Material & Product Traceability, Inventory Exposure, Demand & Impact Forecasts, Route Optimization, Scenario Comparison, AI Assistant | Supply chain network, inventory, BOM & route scenarios; blocked from GL reconciliation, approvals & raw uploads |
| **Plant / Manufacturing Controller** | Plant Overview | Plant Overview, Manufacturing Performance, Material Cost Impact, Production Variance, BOM Explorer, Inventory Impact, Exceptions, AI Assistant | **Plant-locked** (`DEMO-P-ID1, DEMO-P-ID2` by default); cross-plant queries rejected `403` |
| **Data Administrator** | Data Operations | Data Operations, Data Sources, Dataset Management, Master Data, Semantic Layer, Data Quality, Pipeline Monitoring, Graph Diagnostics, Integration Settings, Audit Logs | Technical operations only; **blocked from confidential Country EBIT / P&L / financial approval endpoints** |
| **Auditor / Compliance Reviewer** | Audit Overview | Audit Overview, Financial Evidence, Reconciliation History, Adjustment History, Approval History, Data Lineage, Compliance Exceptions, Audit Reports | Read-only across historical runs, evidence, & lineage; **all mutation/calculation/approval endpoints rejected `403`** |
| **System Administrator** | User Management | User Management, Roles & Permissions, Access Scope Management, System Settings, Security Monitoring, Platform Audit Logs | Access & platform administration only; **blocked from confidential financial P&L numbers & financial approvals** |

---

## 4. Demo Accounts (Seeded in `auth_users` & `auth_user_scopes`)

- `cfo.global` — *Elena Vance (CFO — Global Consolidated)*
- `director.apac` — *Marcus Tan (Regional Finance Director — ASEAN: ID, TH, PH)*
- `controller.global` — *Alice Chen (Group Finance Controller — All Entities, Prepare/Submit only)*
- `controller.id` — *Budi Santoso (Indonesia Finance Controller — Strictly Scoped to ID / DEMO-E-ID)*
- `tax.specialist` — *Priya Nair (Transfer Pricing & Tax Specialist — Global IC & Tax)*
- `supply.manager` — *Liam O'Connor (Supply Chain Manager — Network, BOM & Route Scenarios)*
- `plant.id1` — *Siti Rahayu (Plant Controller — Assigned to DEMO-P-ID1, DEMO-P-ID2)*
- `data.admin` — *Rajesh Kumar (Data Administrator / Engineer — C1 Ingestion & Graph Diagnostics)*
- `auditor.compliance` — *David Miller (Internal Auditor / Compliance Reviewer — Read-Only)*
- `sys.admin` — *Nadia Al-Mansoor (System Administrator — IAM, Scopes & Security)*
- Legacy test header aliases (`Finance Analyst`, `Finance Approver`, `Tax Approver`, `Data Steward`, `Supply Chain Planner`, `Auditor`, `Administrator`) remain supported for backward-compatible automated test suites while enforcing granular checks and SoD.
