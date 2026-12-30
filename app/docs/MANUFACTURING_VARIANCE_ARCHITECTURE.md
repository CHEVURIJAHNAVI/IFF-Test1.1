# Manufacturing Variance Intelligence — Architecture

**Workspace:** `D:\UC-02\uc02-product-flow-explorer`  
**Pattern:** **Detect -> Understand -> Investigate -> Validate -> Act** within Finance Controller workspace (`Less data on screen, more intelligence behind screen`).

---

## 1. Layered System Architecture

### Layer 1 — Canonical Ledger & SQLite Foundation (`backend/app/db/state2_db.py`)
- Consumes the supplied State 2 synthetic ERP/SAP tables in `data/uc02_state2.db`:
  - `D01_manufacturing_variance` (`ZPR_VARIANCE`)
  - `D02_gl_variance` (`GL 4010000`)
  - `D03_process_order_component` (`COR3` component consumption & standard/actual costs)
  - `D04_purchase_price_history` (`ME2N` goods receipts, `unit_price`, `underlying_cost_per_kg`)
  - `D05_cost_estimate_component` (`CK13N` multi-level standard cost estimate)
  - `D06_bom_edge`, `D12_tp_markup_version`, `D15_material_plant_master`, `D16_organization_master`, `D18_fx_rate`, `D19_baseline_price`
  - `X_production_output`, `X_workcentre_activity`, `X_batch_lineage`, `X_batch_tp_cost_slice`
- Persists Manufacturing Variance Intelligence workflow artifacts in:
  - `mv_investigations` (`QUEUED | RUNNING | COMPLETED | PARTIAL | FAILED | REVIEW_REQUIRED`, `stale_flag`)
  - `mv_anomaly_alerts` (Median + MAD robust outlier scores, severity, drivers, linked investigation)
  - `mv_review_decisions` (Finance Controller attribution sign-off & escalation decisions)

### Layer 2 — Deterministic Financial Attribution Engine (`backend/app/domains/finance/variance_attribution_engine.py`)
- Strictly uses Python `Decimal` (`ROUND_HALF_UP`) independently of any LLM.
- Reads governed defaults from `config_policies` (`cost_first` decomposition ordering, `actual_qty` price/usage basis, `$1.00` GL tie tolerance).
- Non-official mode selections (`markup_first`, `symmetric`, alternate basis) are explicitly marked `is_simulation_mode = True` (`Simulation Only — Non-Official`).
- Separates manufacturing variance into exact additive buckets:
  1. `tp_markup_variance` (TP Policy Impact)
  2. `underlying_cost_variance` (Non-TP Supplier Cost)
  3. `consumption_variance` (Non-TP Yield/Usage adjusted for actual output)
  4. `work_centre_variance` (Non-TP Conversion Activity)
  5. `fx_variance` (FX Translation Effect)
  6. `other_variance` (Other & Pre-Existing Standard-to-Baseline Gap)
  7. `unexplained_variance` (Missing Purchase/Markup Evidence or GL Breach — never disguised inside Non-TP or TP)
- Enforces invariant: `Total = TP-Related + Non-TP + Unexplained`.
- Resolves multi-level intermediate (`SEMI -> FG`) flows downstream via `X_batch_lineage` (`child_batch_id -> parent_batch_id`) proportionally without double-counting, preserving direct FG variance vs allocated upstream intermediate variance separately.

### Layer 3 — Context Graph & Investigation Service (`knowledge_graph.py`, `variance_investigation_service.py`)
- `trace_variance_investigation_graph(...)`: Constructs a bounded NetworkX `MultiDiGraph` connecting `TP_RULE (D12)` -> `PURCHASE_ORDER (D04)` -> `INPUT_MATERIAL` -> `PROCESS_ORDER (D03)` -> `OUTPUT_PRODUCT` -> `GL_ACCOUNT (D01/D02)`, preserving effective dates, source IDs, and actual/planned flags.
- `run_automated_variance_investigation(...)`: Produces structured 8-section (`A`–`H`) automated investigations with explicit data-gap checks (`PARTIAL` / `REVIEW_REQUIRED` when evidence is incomplete).
- `detect_mv_anomalies_robust(...)`: Flags high-materiality variance outliers using Median + `1.4826 * MAD` robust scaling and percentile ranking.

### Layer 4 — Five Logical Specialist Agents (`backend/app/domains/intelligence/orchestrator.py`)
1. **Manufacturing Variance Orchestrator** — plans scoped execution and synthesizes business conclusions.
2. **Variance Investigation Agent** (`tool_mv_run_investigation`, `tool_mv_anomaly_scan`) — scans orders, receipts, and outliers.
3. **Product Traceability Agent** (`tool_mv_product_impact`, `tool_flow_trace`, `tool_ck13n_cost_drilldown`) — traces `RM -> SEMI -> FG` dependencies.
4. **TP Attribution Agent** (`tool_mv_attribution_breakdown`, `tool_master_precedence`, `tool_policy_rag_search`) — decomposes TP markup vs underlying cost and checks policy clauses.
5. **Financial Validation Agent** (`tool_variance_investigation`) — enforces GL `4010000`, identity, and non-double-counting checks.
- Supports optional live `GEMINI_API_KEY` function calling and deterministic grounded offline synthesis.

### Layer 5 — Proactive Triggers & Event Dispatch (`backend/app/domains/workflows/trigger_engine.py`)
- `evaluate_all_business_triggers(...)` & `dispatch_mv_event(...)` automatically run robust anomaly scans (`MV_T01_ROBUST_SPIKE`, `MV_T02_UNEXPLAINED_VARIANCE`), persist deduplicated triggers into `trigger_events`, create audit exceptions for critical breaches, retry failures visibly, mark prior investigations stale on upstream data/rule changes, and queue follow-up investigations.

### Layer 6 — REST API & Finance Controller Workspace (`v1_routes.py`, `ManufacturingVarianceWorkspace.tsx`, `InvestigationDrawer.tsx`)
- Scoped endpoints under `/api/v1/manufacturing-variance/{summary,trend,anomalies,investigations/run,investigations,investigations/{id},investigations/{id}/review,triggers/dispatch,export}` enforce RBAC permissions and horizontal `FinanceScope`.
- Frontend delivers horizontal filters, 4 KPI cards, AI Manufacturing Intelligence Brief, signed breakdown bars, clickable trend chart with `D12` TP revision markers, Affected Products & Contributing Materials tables, Financial Assurance strip, CSV export, and an 8-section Investigation Drawer preserving existing Finance Controller screens (`Overview`, `Cogs`, `Inventory`, `Reconciliation`, `Exceptions`).
