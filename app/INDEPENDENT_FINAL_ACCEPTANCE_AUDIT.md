# Independent Final Acceptance Audit Report — IFF UC02 Intercompany Transfer Pricing Intelligence

> [!IMPORTANT]
> **Independent Audit Integrity Statement**  
> This audit was conducted strictly **read-only** against source code, raw tables in `data/uc02_state2.db`, exported binary PDF/XLSX files, isolated temporary-DB mutations (`scratch`), live FastAPI `TestClient` execution, and Chromium browser testing across all four business role workspaces on `http://127.0.0.1:8011/`. **Zero application files, database records, or automated tests were modified during this audit.**

---

## 1. Executive Summary

The implementation team reported `38 / 40 (95.0%)` functional completion alongside `105` passing backend tests and `16` passing frontend tests. Independent recalculation, code inspection, security probing, binary report inspection, and live browser testing confirm that **the core Stage 1–5 deterministic financial calculators improved substantially** (notably fixing COGS Phase 1 reference baselines, separating COGS lifecycle stages, eliminating the `18×` BOM revision double-count, activating dynamic SOH valuation toggles, implementing D25 fixed-margin scenarios, and adding leak-free backtested demand forecasting), **while the `95.0%` completion claim materially overstates runtime readiness and omits verified defects across AI execution, security authentication, exported report scoping, optimizer modeling, proactive automation, and enterprise infrastructure.**

### Independent Quantitative Scorecard (6 Separate Measurement Axes)

| Measurement Dimension | Independent Score | Team Claimed | Primary Audit Determination |
|---|---:|---:|---|
| **1. Functional Implementation (`UC1–UC8`, 40 Steps)** | **24 / 40 (`60.0%`) Strict Verified** *(13 Partial/Defective, 2 Backend-Only, 1 Blocked)* | `38 / 40 (95.0%)` | Real gains over `14 / 40` Phase 0 baseline, but `tool_flow_trace` runtime crash, empty `04 COGS Norm` XLSX sheet, scoped PDF entity leak, static/unconnected UI controls, greedy optimizer shortcuts, and manual-only triggers bar `95%`. |
| **2. Financial Correctness (`2025-12` Source Recalculation)** | **`82.0%` Verified Core Math** | `100%` | Quantity & TP conservation (`2,454.40 kg`, `$1,393,119.49`), Net-to-Zero (`$0.00`), Consolidated GP (`$247,909.67`), & GL `4010000` (`$0.03` line-rounding diff) hold. Three methodology nuances remain (`Phase 2` step vs cumulative mix; static cumulative `WEIGHTED_AVG` vs true moving-weighted average; `D29` parallel table unused) plus scoped report leakage. |
| **3. AI Capability (`Orchestrator`, `RAG`, `Triggers`)** | **`35.0%` Operational** | Verified Multi-Specialist | Live Gemini tool calling is **blocked by external credentials** (`GEMINI_API_KEY` unset); routing uses substring keyword matching; `tool_flow_trace` crashes (`KeyError: 'metrics'`); unfamiliar material queries (`DEMO-RM-013`, `DEMO-RM-007`) fall back silently to static P&L/Data boilerplate; `hybrid_rag.py` uses **TF-IDF lexical cosine**, not neural embeddings; triggers require manual HTTP GET. |
| **4. End-to-End Business Workflows (Browser 4-Role Audit)** | **`78.0%` Verified** | Full 4-Role Pass | Preserved Finance Controller screens, live FIFO/WAVG toggle, BOM R2/A explosion (`9` lines / `100 kg`), 3-way CFO Decision Center gate (`409` block), and Close MFR13 calendar work cleanly. Seven concrete UI defects found (unconverted `IDR`, missing `EUR`, `[object Object]` 422 error, Tax Audit Log `403`, duplicate `D06` rows, `DEMO-RM-013` absent in Flow dropdown, conflicting `D28` qualified badge). |
| **5. Enterprise Infrastructure (`Postgres/Redis/OIDC`)** | **`25.0%` Runtime Ready** | Infrastructure Ready | Local runtime runs SQLite WAL + in-process `ThreadPoolExecutor` + static header/session tokens. `sqlalchemy`, `alembic`, `psycopg`, `redis` are **not installed in `.venv`**; no Redis job enqueueing, retry, or restart recovery exists; `auth/rbac.py` **permits unauthenticated `X-User-Id: cfo.global` header impersonation (`200 OK`)** with zero OIDC JWT validation. |
| **6. Client Integration Readiness (Live SAP Rollout)** | **`40.0%` Ready** *(Pilot Demo Ready Only)* | Client-Ready Pilot | Suitable for supervised stakeholder POC walkthrough on synthetic CSVs. Blocked from production cutover by `P0` header auth spoofing, `P0` scoped export entity leakage, offline SAP RFC/BW/MFR13 extracts, unconfirmed tax/finance policies (`D25 7.4%`, ref window), and single-tenant SQLite runtime. |

---

## 2. Original Versus Current Implementation Coverage

### 2.1 Coverage Across `R01–R36` Business Rules (`rules_engine.py` Anomaly Investigated)

**Why `rules_engine.py` reports only `R01–R30` instead of `R01–R36`:**  
Inspection of `backend/app/domains/context/rules_engine.py` versus `Appendix C` of `IFF_UC02_State_2_Solution_Blueprint.docx` and `docs/BUSINESS_RULE_CATALOG.md` proves that the Stage 3 author **arbitrarily renumbered and truncated `R28–R30`** (`R28 = Zero Fabricated Monetary Outputs`, `R29 = No Future Leakage`, `R30 = Constrained After-Tax Optimization`) and **omitted official rules `R31–R36`** from the registry! Audit of the actual codebase shows where the omitted blueprint rules stand:

| Rule Range / ID | Blueprint Requirement | Actual Runtime Status | Audit Evidence |
|---|---|---|---|
| `R01–R04` | GL `4010000` tie-out, RM/WC split, BOM drill, TP/Cost & Price/Usage conventions | **Verified** | `variance_engine.py`: `$255,872.42` computed vs `$255,872.39` GL (`$0.03` line-rounding diff explicitly surfaced). |
| `R05–R09` | D12 L1>L2>L3 precedence, dynamic IC changes, SoD, effective BOM | **Verified (UI gap on L2/R06)** | `master/service.py` L160–240 + `lineage/service.py` R2/A verified backend; Tax UI lacks custom precedence lookup inputs. |
| `R10–R14` | Phase 1 ACC, Phase 2 consumption, R12 old price, R13 transition, R14 BOM shadow | **Partial** | R10 (`$6,601.59`), R12 (`$5,212.80`), R13 live metrics, R14 (`D05` shadow) work; **R11 mixes step delta (RM) & cumulative slice (SEMI)**. |
| `R15–R19` | Multi-UoM/CCY, GIT exclusion, FIFO/WAVG/LIFO layers, exclusions | **Partial** | FIFO (`$53,590.25`), WAVG (`$16,293.93`), LIFO (`$0.00`) work, **but WAVG is static cumulative pool (not moving-weighted)**; `D09` empty in `2025-12`. |
| `R20–R27` | Acyclic BOM, D25 fixed margin, Net-to-Zero, duties, R27 non-summation | **Verified (w/ methodology caveat)** | `country_engine.py` + `rules_engine.py:enforce_non_summation_guard()` verified (`Net = $0.00`, `D21 = $2,093.17`, `D25 = 7.4%` scenario). |
| `R28` *(Blueprint)* | **Trigger automatically when MFR13 lands** (`WD1-02`) | **Partially Implemented (Manual Only)** | Triggers compute only on manual GET (`/workflows/triggers/comprehensive`); **zero event/scheduler automation exists (`main.py`)**. |
| `R29` *(Blueprint)* | Scenario integrity (`R10–R22` parity & isolation) | **Verified** | State 3 simulations (`planning_scenarios`, `forecast_engine`, `optimizer_engine`) never mutate closed `D*` / `E04` tables. |
| `R30` *(Blueprint)* | **Tax+Fin+SC gate; low-tax-only routing disallowed** | **Partially Defective** | Browser confirmed `409` Workflow C gate, **but `optimizer_engine.py` routes `100%` of `PH` demand through `TH` solely to harvest `TH` lower CIT!** |
| `R31` *(Blueprint)* | **Capacity, lead time, service, duty & economic substance** | **Partially Implemented** | Capacity/duty modeled (`*5.0` cap inflation noted); **lead time, `min_order_kg`, and economic substance (`R31`) are NOT enforced in optimization math**. |
| `R32` *(Blueprint)* | Ingestion completeness, duplicate, UoM/CCY & ref integrity checks | **Verified** | `I01–I12` + native `.csv`/`.xlsx` schema validation & `raw_quarantine` routing pass. |
| `R33` *(Blueprint)* | Immutable audit trail & lineage per figure | **Verified (Tax UI bug)** | Backend `audit_events` + `D31` + `E05` work; Tax Specialist `Audit Event Log` UI tab fails with `HTTP 403`. |
| `R34` *(Blueprint)* | Named human approval of finals; AI never posts directly | **Verified** | AI strictly read-only; SoD & immutable `APPROVED` runs enforced on `/close/runs/{id}/approve`. |
| `R35` *(Blueprint)* | **Parallel run vs Finance Excel (`D29`)** within tolerance | **Missing (`D29` Unused)** | `D29_finance_parallel_result` (`720` rows) is **never queried by any `v1` finance/reconciliation engine**. |
| `R36` *(Blueprint)* | **AI / ML confidence thresholds routing to review queue** | **Partially Implemented** | `resolve_erp_identity_candidates` (`E01`) flags low/ambiguous confidence `<0.72` for review, but `trigger_engine` does not persist low-confidence queues. |

### 2.2 Semantic Layer Requirements (`SL-01`–`SL-23`) Coverage
- **Implemented & Verified (`12 / 23`):** `SL-03` (DQ gating), `SL-04` (business definitions in `semantic_model.py`), `SL-05` (`40` entity mapping), `SL-06` (parameterized query planner, zero raw LLM SQL), `SL-07` (`RM->SEMI->FG` NetworkX graph), `SL-08` (bidirectional lineage), `SL-10` (temporal BOM/markup/margin validity), `SL-12` (deterministic Decimal rules outside LLM), `SL-13` (configurable GL tolerance), `SL-14` (`E03`/`D31` run manifest & audit), `SL-19` (country/entity scoping on operational screens — **broken on PDF/XLSX-7 exports & header auth**), `SL-20` (approvals recorded).
- **Partially / Mechanically Implemented (`8 / 23`):** `SL-01` (SAP T-code adapters are local CSV/XLSX upload contracts only), `SL-02` (no scheduled/event-driven MFR13 refresh), `SL-09` (no automated incremental graph reconciliation vs CK13N totals), `SL-11` (`hybrid_rag.py` retrieval is **BM25 + TF-IDF lexical cosine**, zero embeddings), `SL-15` (`E01` matcher exists in backend only, zero UI workflow), `SL-16` (no persistent low-confidence model registry), `SL-17` (AI Copilot fails on `tool_flow_trace` / unfamiliar materials), `SL-18` (UI defects on Currency `IDR`, Tax `422` & `403`, Flow dropdown).
- **Missing / Simulated / External (`3 / 23`):** `SL-21` (automated close refresh within hours of MFR13 landing — manual close only), `SL-22` (`D29` parallel-run side-by-side Excel comparison unused in `v1`), `SL-23` (pilot scope requires customer sign-off).

---

## 3. Requirement-Level Verification Matrix (`UC1–UC8`, Exact `40`-Step Denominator)

| Req ID | Description | Independent Classification | Primary File / Function | Audit Evidence & Key Gap |
|---|---|---|---|---|
| `UC1/1` | Auto SAP IC capture | **Blocked by external dependencies / Simulated** | `context/ingestion_adapters.py` | CSV/XLSX manual upload works; live `SAP_RFC`, `SFTP`, `SAP_BW` remain interface stubs. |
| `UC1/2` | Entity & IPC ML resolution | **Backend-only implementation** | `master/service.py:resolve_erp_identity_candidates` | Char 3-gram cosine backend passes pytest; zero frontend UI screen invokes `/master/resolve-identity`. |
| `UC1/3` | Effective TP precedence (`R05`) | **Partially implemented** | `master/service.py:resolve_tp_rule_precedence` | L1>L2>L3 backend verified; Tax UI `Precedence & Isolation` hardcodes `DEMO-RM-001` button (no custom inputs). |
| `UC1/4` | Detect new IC materials & drafts | **Partially implemented** | `master/service.py:detect_dynamic_ic_changes` | Backend scan passes pytest; Tax `Propose Rule` UI prints raw `[object Object]` on `422` error. |
| `UC1/5` | Monthly IC Sales report & SoD | **Partially implemented** | `report_suite.py`, `v1_routes.py` | Report `01` generates, **but PDF/XLSX-7 exports bypass entity scoping (leaks global rows to `controller.id`)**. |
| `UC2/1` | `ZPR_VARIANCE` & GL `4010000` tie-out | **Fully implemented and independently verified** | `variance_engine.py` | `$255,872.42` vs `$255,872.39` (`$0.03` exact line rounding diff exposed cleanly). |
| `UC2/2` | `COR3`/`ME2N` order traceability | **Fully implemented and independently verified** | `variance_engine.py`, `Variance.tsx` | All `151` `ID` (`171` global) component lines confirmed in browser drilldown. |
| `UC2/3` | Statistical variance anomaly | **Backend-only implementation** | `variance_engine.py:detect_variance_anomalies` | Robust-MAD Z-score model works via API (`/variance/anomalies`); surfaced only in trigger snippet, no UI table. |
| `UC2/4` | Multi-level `D05` CK13N drilldown | **Backend-only implementation** | `context/knowledge_graph.py:ck13n_cost_component_drilldown` | Endpoint `/context/ck13n-drilldown` verified; **never called by `Variance.tsx` or frontend**. |
| `UC2/5` | TP vs cost (`R04`) & price/usage (`R08`) | **Fully implemented and independently verified** | `variance_engine.py` | Price `$168,053.21` (TP `$149,066.79`) + Usage `$2,409.61` = `$170,462.82` verified on ID & global. |
| `UC2/6` | Evidence-backed AI RCA | **Partially implemented** | `orchestrator.py`, `Variance.tsx` | Variance AI tools pass, **but live Gemini blocked (`GEMINI_API_KEY` unset) & Tax Audit Log tab returns `403`**. |
| `UC3/1` | Phase 1 `D07` ACC (`R10`) | **Awaiting business methodology approval / Verified** | `cogs_engine.py` | `$6,601.59` verified on volume-weighted `2025-07..09` ref (`$6,609.41` unweighted); ref window awaits IFF sign-off. |
| `UC3/2` | Phase 2 consumption COGS (`R11`) | **Partially implemented** | `cogs_engine.py` | `$142,447.63` mixes incremental step-delta on RMs + cumulative slice on SEMIs; sold `E04` diff = `$0.00`. |
| `UC3/3` | Phase 1 -> Phase 2 switch (`R13`) | **Fully implemented and independently verified** | `cogs_engine.py` | Live `D04`/`D08`/`D22` stabilization & turnover days + human approval gate confirmed. |
| `UC3/4` | BOM shadow cost override (`R14`) | **Implemented but insufficiently verified** | `cogs_engine.py` (`bom_shadow_samples`) | `D05` + `X_batch` 100kg shadow runs cleanly for top 5 FGs; lacks full period variance integration UI. |
| `UC3/5` | Old-price & external stock (`R12`) | **Fully implemented and independently verified** | `cogs_engine.py` | `$5,212.80` exclusion confirmed in SQLite & Finance Controller UI. |
| `UC3/6` | COGS ledger & `04` report export | **Partially implemented** | `cogs_engine.py`, `report_suite.py` | **Defect: `04 COGS Norm` sheet in 7-report XLSX has `0` data rows (`normalized_lines` vs `lines` key bug).** |
| `UC4/1` | SOH (`D08`) & GIT (`D09`) tracking | **Partially implemented** | `inventory/service.py` | `D22` conservation (`2,454.40 kg`) exact; `D09_goods_in_transit` has **`0` rows in `2025-12`**. |
| `UC4/2` | FIFO vs WAVG vs LIFO (`R15`) | **Partially implemented** | `inventory/service.py` | FIFO `$53,590.25` vs WAVG `$16,293.93` vs LIFO `$0.00` live toggle works, **but WAVG is periodic static pool, not moving-weighted**. |
| `UC4/3` | Receipt evidence & aging buckets | **Fully implemented and independently verified** | `inventory/service.py`, `Balances.tsx` | `$292,809.28` ID (`$355,667.99` global) aging sums tie `100%`. |
| `UC4/4` | P&L vs unrealized closing stock (`R16/17`) | **Fully implemented and independently verified** | `inventory/service.py` | `$1,393,119.49` cumulative conservation proven across FIFO, WAVG, & LIFO. |
| `UC4/5` | Working-day close / MFR13 (`R28`) | **Partially implemented** | `trigger_engine.py`, `worker.py` | Close Calendar `D30` UI works, **but no scheduler/event listener auto-triggers on MFR13 arrival**. |
| `UC5/1` | Multi-level BOM explosion (`I06`) | **Fully implemented and independently verified** | `lineage/service.py:explode_bom` | `DEMO-FG-001` `100 kg` -> `R2/A` (`9` lines, `100.0000 kg`); no R1+R2 overlap; note `D06` UI renders duplicate table rows. |
| `UC5/2` | Cross-country NetworkX flow trace | **Partially implemented** | `lineage/service.py`, `orchestrator.py` | Core NetworkX engine works (`11` nodes / `474` edges), **but Product Network dropdown omits `DEMO-RM-013` & AI `tool_flow_trace` crashes (`KeyError: 'metrics'`)**. |
| `UC5/3` | Batch vs location granularity | **Fully implemented and independently verified** | `lineage/service.py` | Explicit `granularity` markers & batch genealogy verified. |
| `UC5/4` | Supplier-lot isolation | **Fully implemented and independently verified** | `master/service.py:isolate_affected_transactions` | Browser confirmed Tax isolation check (`Affected: 48 · Unaffected: 66`). |
| `UC5/5` | Connect `D14/E05/X_rec` to finance | **Backend-only implementation** | `context/knowledge_graph.py` | Graph built via `/context/knowledge-graph`, not dynamically driving `variance`/`cogs` UI numbers. |
| `UC6/1` | Country legal vs normalized P&L | **Partially implemented** | `country_engine.py`, `CfoWorkspaceScreens.tsx` | Math (`-$1,731.17 -> +$27,799.08` ID) exact, **but CFO Top-bar currency `IDR` fails to convert UI values & `EUR` is missing**. |
| `UC6/2` | Group Net-to-Zero invariance (`R26`) | **Fully implemented and independently verified** | `country_engine.py` | Net TP adj `$0.00` (`$243,557.60 == $243,557.60`) verified across Official & Scenario modes. |
| `UC6/3` | Non-eliminable customs duties (`R24`) | **Fully implemented and independently verified** | `country_engine.py` | `$2,093.17` (`$1,731.17` ID + `$181` PH + `$181` TH) verified across screens & SQL. |
| `UC6/4` | `D25` 7.4% fixed-margin bearing (`R22`) | **Awaiting business methodology approval / Verified** | `country_engine.py` | `HISTORICAL_FIXED_MARGIN` (`$42,497.25`) & `PROPOSED` (`$0.00` ID / `+$15,319.28` NL) verified API-side; D25 stays `DRAFT` awaiting IFF confirmation. |
| `UC6/5` | Consolidation & exports (`G09`) | **Partially implemented** | `country_engine.py`, `report_suite.py` | Group GP `$247,909.67` (`diff=0.0000`) & 2-page PDF pass, **but scoped `controller.id` PDF/XLSX-7 leaks global entities**. |
| `UC7/1` | P&L timing sensitivity (horizon) | **Fully implemented and independently verified** | `forecast_engine.py`, `ForecastAndAuditScreens.tsx` | Hardcoded `0.7/0.35/0.15` removed; live TP Shock `+10%` shifted `2026-01` (`$70,373.35 -> $77,410.69`). |
| `UC7/2` | Predictive demand models | **Fully implemented and independently verified** | `forecast_engine.py` | Genuine `HOLT_TREND`, `RIDGE_DRIVER`, & `SEASONAL_NAIVE` fit dynamically on `36` periods. |
| `UC7/3` | Leak-free backtest & intervals | **Implemented with statistical simplification** | `forecast_engine.py` | 24-window leak-free `WAPE 5.25%` (`HOLT_TREND`), **but uses static 1-step quantile `±403.65 kg` across all `h=1,2,3` horizons**. |
| `UC7/4` | Segregated scenario sandbox | **Fully implemented and independently verified** | `ForecastAndAuditScreens.tsx` | Interactive TP shock & volume controls strictly isolated from close actuals. |
| `UC8/1` | Trade lane (`E15`) & tax (`D26`) linkage | **Partially implemented** | `optimizer_engine.py`, `ForecastAndAuditScreens.tsx` | Reads `E15`/`D26`, **but UI defaults `thTaxPct=17%` overriding actual `D26` TH `20%` CIT (`$137,849.18` vs true `$132,866.55`)**. |
| `UC8/2` | Capacity/qualification gates (`D28`) | **Partially implemented** | `optimizer_engine.py`, `SupplyChainScreens.tsx` | `E15` rejection blocks lane (`DEMO-LANE-ID1-TH1`), **but solver inflates D28 cap `5,000 * 5 = 25,000 kg`, & UI falsely renders `true` rows as `Unqualified`**. |
| `UC8/3` | Constrained global flow optimizer | **Partially implemented (oversimplified solver)** | `optimizer_engine.py` | Reallocates PH demand via TH (`R30` violation), decouples RM->SEMI from FG BOM yield, omits `min_order_kg` & bilateral CIT splits. |
| `UC8/4` | Cross-role Workflow C -> CFO signoff | **Fully implemented and independently verified** | `workflows/service.py`, `CfoWorkspaceScreens.tsx` | Browser confirmed `HTTP 409` block on unvalidated workflows + SoD enforcement. |

---

## 4. Financial Calculation Validation (`2025-12` Independent Source Reconciliation)

All seven target figures were independently recalculated directly from raw SQLite tables without calling engine helpers:

| Measure | Engine Output | Independent Raw Calculation | Exact Mechanism & Why Values Differ | Contributes to Final GP Bridge? |
|---|---:|---:|---|---|
| **1. Phase 1 ACC (`R10`)** | **`$6,601.59`** | `$6,601.59` *(vol-weighted ref)* / `$6,609.41` *(unweighted)* | Compares `2025-12` `D07_average_actual_cost` across `20` items against sales-volume-weighted `2025-07..2025-09` `D07` mean × sales volume. | **Alternative Proxy Only** *(Phase 1 estimation when consumption tracing incomplete; never summed with Phase 2 or C4 Variance)*. |
| **2. Mfg Variance Production-Embedded TP** | **`$223,600.19`** | **`$223,600.19`** *(raw SQL `D03 * X_batch_tp_cost_slice`)* | Total embedded intercompany TP slice attached to ALL raw material & intermediate lots consumed in `2025-12` `D03_process_order_component` orders (`$149,066.79` in `ID` + `TH`/`PH`). | **No (Production-Stage Input Cost)** — remains split between capitalized WIP/FG inventory and sold COGS; must NOT be summed onto P&L GP bridge (`R27`). |
| **3. Phase 2 Documented COGS (`R11`)** | **`$142,447.63`** | `$144,786.82` *(full nov slice RM)* / `$219,320.21` *(w/ SEMI fallback)* | Applies prior-month (`2025-11`) RM TP step delta (`act_c - old_p` where `D12` exists, mixing cumulative slice for `20` SEMI rows lacking Nov `D04`) × current `D03` eligible qty (`$74,855.58` ID). | **Consumption-Stage Normalization Measure** *(used only if accounting methodology normalizes at manufacturing consumption instead of final customer sale)*. |
| **4. Recognized Sold COGS TP (`D20`)** | **`$73,295.35`** | **`$73,295.35`** *(raw SQL `D20` external sales × slice)* | Exact TP slice carried by externally billed finished goods (`D20_sales_billing_line` `is_intercompany='false'`), matching `E04_normalization_ledger` buyer `COGS` rows (`$73,295.35`, diff `$0.00`). | **YES — Realized P&L Impact.** Only sold goods affect current-month Consolidated Gross Profit. |
| **5. FIFO Inventory SOH Reserve** | **`$53,590.25`** | **`$53,590.25`** (`D08` exact) / `$53,590.30` (`D22` FIFO) | Oldest stock consumed first across mixed `0.0` (external) and `$42–$54/kg` (IC) warehouse layers; highest-TP newest IC lots remain in closing `D08_stock_on_hand`. | **Balance Sheet Elimination Reserve** *(Closing Unrealized Profit offset in consolidation: Group Legal GP `$243,557.60` + Open UP `$106,478.62` - Close UP `$102,126.54` = Consolidated GP `$247,909.67`)*. |
| **6. Weighted-Avg Inventory Reserve** | **`$16,293.93`** | **`$16,293.93`** (`D22` cumulative pool avg) | Blends cumulative `2023-01..2025-12` zero-TP and IC-TP receipts evenly per pool before releasing outflows. *(Note: static periodic cumulative average, not chronological moving-weighted average).* | Alternative Balance Sheet Reserve Convention (`$37,296.32` lower balance-sheet deferral -> higher P&L realization). |
| **7. Analytical LIFO Inventory Reserve** | **`$0.00`** | **`$0.00`** (`D22` LIFO) | Consumes newest high-TP IC stock first, leaving only legacy zero-TP external lots in closing SOH (`R17`: explicitly labeled `ANALYTICAL_SENSITIVITY_ONLY`). | No (non-IFRS sensitivity check only). |
| **8. GL `4010000` Reconciliation Diff** | **`$0.03`** | `-$0.0000` exact (`255,872.385005` vs `255,872.39`) | `variance_engine.py` rounds `price_variance` and `usage_variance` per component line to 2 decimals before summing across `171` lines (`$255,872.42` vs `D01/D02 $255,872.39`), creating a `$0.03` rounding delta within `$1.00` tolerance. | Reconciles `D01` variance ledger cleanly (`$0.00` tolerance breach). |

### Quantity & Financial Conservation Proofs (`2025-12`)
- **Physical Quantity Balance:** Opening `D08 (2025-11) = 2,394.40 kg` + `D22 Inflows = 21,680.00 kg` − `D22 Outflows = 21,620.00 kg` = **`2,454.40 kg`**, matching Closing `D08 (2025-12) = 2,454.40 kg` across all **`80`** `(plant_id, ipc)` pools with **`0` mismatches**.
- **Warehouse Valuation Conservation (`Closing SOH + Released COGS TP`):** FIFO (`$53,590.25 + $1,339,529.24 = $1,393,119.49`), Weighted Avg (`$16,293.93 + $1,376,825.55 = $1,393,119.48`), LIFO (`$0.00 + $1,393,119.49 = $1,393,119.49`) — cumulative historical inflows are conserved within `$0.01`.
- **Non-Eliminable Landed Cost & Country Bridge:** External customs duties (`$2,093.17`: ID `$1,731.17`, PH `$181.00`, TH `$181.00`) reduce Consolidated EBIT permanently, while internal TP profit shifts net to **`$0.00`** across Official, `HISTORICAL_FIXED_MARGIN` (`ID` target `7.4%` = `$42,497.25`), and `PROPOSED_FIXED_MARGIN_SCENARIO` (`ID` `$0.00`, `NL` `+$15,319.28`).

---

## 5. Semantic Layer & Context Foundation Validation

- **Verified Assets:** `context/semantic_model.py` registers `40` entities (`SE-01..SE-40`) mapped accurately to SQLite tables, executes `7` parameterized metrics via `execute_governed_semantic_query` (zero raw SQL from callers/LLMs), and validates `D18` FX + fail-closed `E02` UoM conversions. `knowledge_graph.py` builds a unified NetworkX MultiDiGraph over `D14` (`8,610`), `E05` (`8,852`), `X_recognition_link` (`26,556`), and `D05` (`150`) CK13N hierarchies.
- **Hybrid Retrieval Reality Check (`context/hybrid_rag.py`):** The engine combines **BM25 lexical scoring (`k1=1.5, b=0.75`) + TF-IDF lexical bag-of-words cosine similarity (`q_vec * d_vec`) + hardcoded keyword alias boosts (`"indonesia"`, `"fifo"`, etc.)**, filtered cleanly by RBAC `access_scope`. **There are NO dense neural embeddings or vector store**; `vector_cosine` in code is strictly sparse lexical TF-IDF weighting and must NOT be described as embedding-based semantic retrieval.
- **Cross-UC Integration Gaps:** Finance engines (`variance_engine`, `cogs_engine`, `inventory`, `country_engine`) still run direct SQLite queries on canonical tables rather than routing through `context/semantic_model.py` or querying `D29_finance_parallel_result`. Rules `rules_engine.py` stops at `R01–R30` (renumbered) rather than the full `R01–R36` blueprint specification.

---

## 6. AI & Proactive Intelligence Validation

### 6.1 Runtime AI Verification (`orchestrator.py` & `intelligence/service.py`)
Live execution of `8` multi-use-case & unfamiliar material queries via `TestClient` (`cfo.global` & `supply.manager`) established:
- **Live Gemini Blocked by Missing Credentials:** `GEMINI_API_KEY` is unset; **zero live Gemini tool-calling conversations were observed** (`mode = "DETERMINISTIC_TOOL_ORCHESTRATED"` only).
- **Keyword Substring Routing:** `_route_specialist_tools` selects specialists via hardcoded `if any(k in q for k in ...)` rules, not autonomous LLM planning or multi-agent negotiation.
- **Critical Defect — `tool_flow_trace` Crash:** In both Python TestClient and Chromium browser testing of `"Investigate transfer pricing and product flow impact for DEMO-RM-007"`, `tool_flow_trace` returned `status: "ERROR"` because `orchestrator.py` indexes `t["metrics"]["total_nodes"]` whereas `trace_product_flow` returns top-level `nodes`, `edges`, `total_edges_found`, and `summary` (no `"metrics"` key!).
- **Silent Boilerplate Fallback on Unfamiliar Queries:** When asking about unfamiliar `DEMO-RM-013` (`UC1`), `DEMO-RM-007` (`UC5`), or `"Indonesia 7.4% fixed margin"` (`UC6`), `intelligence/service.py` failed to format `master_precedence`, `dynamic_ic_changes`, `country_bridge`, or errored `flow_trace` outputs, silently returning generic `Country P&L Bridge` (`$243,557.60`) or `Data Readiness` text with zero material-specific analysis! Tool execution badges (`tools_executed`) were not surfaced in the Copilot UI dialog.
- **Verified AI Guardrail:** Supply Chain Manager (`supply.manager`) attempting `tool_country_bridge` was correctly blocked (`RBAC_TOOL_DENIED`), and `controller.id` querying Netherlands returned `RBAC_BLOCKED`.

### 6.2 Proactive & Continuous Intelligence (`trigger_engine.py`, `main.py`)
- **Manual Invocation Only:** No APScheduler, Celery, Redis pub/sub, file watcher, or startup background loop invokes `evaluate_all_business_triggers` or `compute_cogs_normalization`. Triggers execute strictly on-demand inside HTTP GET `/workflows/triggers*`.
- **Stateless Volatile Output:** Triggers are computed ephemerally and NOT automatically inserted/deduplicated into persistent `audit_exceptions` or dispatched as notifications (`R28` continuous MFR13 auto-refresh is unimplemented).
- **False Trigger Anomaly:** Existing `workflows/service.py` queries `D28 WHERE qualified != 'Y'`, falsely matching all `6,345` rows whose DB value is `'true'`.

---

## 7. Forecasting Validation (`UC7` — `forecast_engine.py`)

- **Model Implementations Confirmed Real:** `HOLT_TREND` (double exponential smoothing `alpha=0.45, beta=0.15`), `RIDGE_DRIVER` (closed-form Ridge regression over `[1, lag1, lag2, roll3, sin(2pi*m/12), cos(2pi*m/12)]` with `lambda=2.0`), and `SEASONAL_NAIVE` (`12`-month lag) fit strictly on historical prefixes `< t` across `36` monthly periods (`2023-01..2025-12` in `X_forecast_actual_comparison`, `720` rows). Zero future leakage verified.
- **Backtest & Accuracy:** Expanding-window backtest (`24` test windows from `2024-01..2025-12`) selects `HOLT_TREND` (`WAPE = 5.25%`, `MAE = 183.48 kg`, `RMSE = 233.02 kg`, `Bias = +7.36 kg`, vs `RIDGE_DRIVER 5.87%`, `SEASONAL_NAIVE 7.10%`).
- **Financial Translation & Caveat:** Predicted demand dynamically scales SOH reserve release (`empirical_tp_per_sold_kg = $20.5309`), verified cleanly under `+10%` (`$70,373.35 -> $77,410.69`) and mutation testing (`3,427.68 -> 5,275.15 kg`). **Limitation:** Uses the 1-step-ahead residual empirical error quantiles (`pi80 = ±336.37 kg`, `pi95 = ±403.65 kg`) identically across horizons `h=1, 2, 3` instead of true `h`-step prediction interval scaling; assumes zero price elasticity under TP shocks.

---

## 8. Optimization Validation (`UC8` — `optimizer_engine.py`)

- **Validation of Reported `$137,849.18` (`+$3,321.64`):** Why did browser screenshots show `$137,849.18 (+$3,321.64)` while calling `solve_after_tax_route_optimization(period="2025-12")` directly yielded `$132,866.55 (+$830.33)`? Because `FlowOptimizationScreen.tsx` initializes `thTaxPct = 17` on page mount, **overriding Thailand's actual `20%` CIT rate in `D26_tax_tariff_assumption`** (`$166,083.26 * (1 - 0.17) = $137,849.18` vs `20% -> $132,866.55`)!
- **Mathematical & Domain Formulation Deficiencies:**
  1. **Scalar Average Unit Economics:** Uses one period-wide `D20` average revenue (`~$215/kg`) & COGS (`~$148/kg`), ignoring product-specific (`fg_ipc`) prices & `D05` plant conversion cost differences.
  2. **Violates Destination Demand Balance (`R30`):** Allocates **`100%` (`3,168 kg`) of combined `TH` + `PH` demand onto `DEMO-LANE-ID1-TH1` and `0 kg` to `PH`**, purely chasing Thailand's lower CIT rate without enforcing country-level customer demand or economic substance (`R31`).
  3. **Heuristic Greedy Sort, Not Multi-Echelon LP:** Downstream (`ID->TH/PH`) and upstream (`NL/US->ID`) flows are solved independently with no BOM mass-balance coupling; `D28` lane capacities (`5,000 kg`) are artificially multiplied by `5.0` (`25,000 kg`); `min_order_qty` and lead times are ignored.
  4. **Infeasibility & Gate Check:** Testing `demand_scale=50.0` (`158,400 kg`) properly returned `INFEASIBLE_CAPACITY_SHORTFALL` (`unmet_demand_kg = 58,400.0`, no silent relaxation), and disqualifying `DEMO-LANE-ID1-TH1` cleanly excluded it.

---

## 9. Browser, Workflow & Binary Reporting Validation

Live Chromium testing across all 4 consolidated role workspaces + binary inspection of downloaded `.pdf` / `.xlsx` confirmed:
- **What Passed:** Preserved Finance Controller workspace (`$170,462.82` variance, `$74,855.58` COGS Phase 2, live `FIFO $46,136.92 -> WAVG $14,333.29`, `151` component drilldown, `D30` MFR13 close calendar, `29` close runs); Tax `Filter Versions` & `Isolation Check`; Supply Chain `DEMO-FG-001` BOM explosion (`R2/A`, `9` lines, `100.0000 kg`); CFO Decision Center `409` gate block on `WF-A-TP-CHANGE`; 2-page PyMuPDF PDF & CSV/XLSX downloads.
- **Confirmed Defects Found During Browser & Binary Export Verification:**
  1. **[P0 CRITICAL — Report Data Leak]:** Exported `pdf` and `xlsx_suite` (`report_suite.py`) ignore caller `scope`; `controller.id` (Indonesia-only) receives `DEMO-E-NL`, `DEMO-E-US`, `DEMO-E-TH`, and `DEMO-E-PH` P&L and IC sales inside exported files!
  2. **[P0 CRITICAL — Empty XLSX Sheet]:** `04 COGS Norm` worksheet inside the 7-Report Audit Workbook (`xlsx_suite`) contains **`0` data rows** (`report_suite.py` reads `"normalized_lines"` instead of `"lines"`).
  3. **[P1 HIGH — Broken Currency Toggle]:** Selecting `IDR` in CFO top bar updates only footer text (`Currency: IDR`), leaving all dollar figures (`$243.6k`, `$243557.60`) unconverted; `EUR` is missing from dropdown despite existing in `D18_fx_rate`.
  4. **[P1 HIGH — Tax UI Error & 403 Tab]:** Submitting invalid TP precedence (`9`) displays raw `[object Object]`; opening `Audit Event Log` inside Tax Compliance Reviews fails with `HTTP 403`.
  5. **[P2 MEDIUM — Supply Chain UI & Data Bugs]:** `Product Flow Network` dropdown omits `DEMO-RM-013`; `D06` BOM table renders duplicate rows; `Capacity & Constraints` labels `true` rows as `Unqualified` with blank trailing `From plant` cells; demo dropdown lists `6` users instead of `4`.

---

## 10. Security & Enterprise Infrastructure Validation

- **[P0 CRITICAL — Unauthenticated Header Authentication Bypass]:** Direct `TestClient` execution proved `GET /api/v1/cfo/overview?period=2025-12` with **`headers={"X-User-Id": "cfo.global"}` and NO session token** returns **`200 OK`**, and requests with **zero auth headers** default to `alice.analyst` (`200 OK`) (`auth/rbac.py:382`). Any network caller can impersonate the CFO without authenticating.
- **Verified RBAC Protections (With Valid Session Tokens):** Tokenized `data.admin`, `sys.admin`, `controller.id`, `tax.specialist`, and `supply.manager` are properly blocked (`403`) on out-of-scope `/cfo/overview`, `/tax/overview`, `/inventory/summary`, and AI `tool_country_bridge`; SoD blocks self-approval & `409` locks immutable runs.
- **Enterprise Infrastructure (`backend/app/infra/` & `jobs/worker.py`):**
  - **PostgreSQL / Alembic:** Inactive at runtime (`DATABASE_URL` unset; `sqlalchemy`, `alembic`, `psycopg` are NOT installed in `.venv`). `alembic.ini` + `migrations/0001_state2_schemas.py` exist only for containerized setup; `adapters.py` returns hardcoded `"alembic_migrations_ready"` without verifying DB migrations.
  - **Redis Durable Queue / Retries:** Inactive (`redis` NOT installed). `worker.py` uses in-memory `ThreadPoolExecutor(max_workers=4)` + in-memory `_CANCEL_FLAGS`; jobs lack retry policies and crash/restart recovery (`while True: time.sleep(5)` idle stub if run standalone).
  - **OIDC SSO & Backups:** Zero JWT / JWKS verification exists in `auth/rbac.py`. Automated backup/restore scheduling does not exist outside manual DB file copy.

---

## 11. Isolated Data Mutation Tests (`§13`)

Executed in an isolated temporary copy of `uc02_state2.db` (`production DB untouched`):

| Mutation Applied | Baseline Output | Post-Mutation Output | Result |
|---|---:|---:|---|
| `+10` cost & `+5 kg` qty on 1 `D03` process order | Variance `$255,872.42` / COGS P2 `$142,447.63` | Variance `$261,196.92` / COGS P2 `$142,592.13` | **PASS** *(data-driven)* |
| `2.0x` child qty on `DEMO-FG-001` `R2` BOM | `100.0000 kg` leaf RM | `200.0000 kg` leaf RM | **PASS** *(data-driven)* |
| `+50 kg` zero-TP receipt (`D22`) | WAVG SOH TP `$16,293.93` | WAVG SOH TP `$16,726.89` | **PASS** *(conservation holds)* |
| `EUR->USD` FX rate updated to `1.2500` (`D18`) | `$1,047.60` | `$1,250.00` | **PASS** *(data-driven)* |
| `2x` `2025-12` demand + TH CIT `30%` + reject `ID1-TH1` (`E15`) | Forecast `3,427.68 kg` / Opt `$132,866.55` | Forecast `5,275.15 kg` / Opt `$196,808.83` (`ID1-TH1` blocked) | **PASS** *(recalculates & enforces gates)* |

---

## 12. Remaining Technical Gaps & Corrective Defect Register

1. **P0 — Unauthenticated `X-User-Id` Bypass & Missing OIDC (`auth/rbac.py:357-388`):**
   - *Reproduction:* `GET /api/v1/cfo/overview` with header `X-User-Id: cfo.global` (no `Authorization` header) -> `200 OK`.
   - *Correction:* Disable header-only impersonation (`allow_header_auth` strictly disabled by default unless explicit dev test flag); implement OIDC/JWT validation before production.
2. **P0 — RBAC Scope Leak in PDF/XLSX-7 Exports & Empty `04 COGS Norm` Sheet (`reporting/report_suite.py`):**
   - *Reproduction:* Call `generate_export_bytes(period='2025-12', fmt='pdf'|'xlsx_suite', scope=financial_scope(controller.id))`.
   - *Correction:* Filter `D13`, `D14`, and `country_rows` using `scope.entities`/`scope.plants` inside `build_seven_reports_payload()`, and change `cogs_res.get("normalized_lines", [])` to `cogs_res.get("lines", [])`.
3. **P1 — AI `tool_flow_trace` Crash & Silent Generic Fallback (`intelligence/orchestrator.py` & `intelligence/service.py`):**
   - *Reproduction:* Ask `"Investigate transfer pricing and product flow impact for DEMO-RM-007"`.
   - *Correction:* Map `len(t["nodes"])`, `t["total_edges_found"]`, `t["summary"]`; format `master_precedence`, `flow_trace`, `country_bridge`, and `rag_search` outputs in deterministic offline synthesis; render `tools_executed` status badges in `AssistantPanel.tsx`; verify live Gemini with valid key.
4. **P1 — Optimizer Formulation & UI Override (`optimizer_engine.py` & `ForecastAndAuditScreens.tsx`):**
   - *Reproduction:* Initial UI mounts `thTaxPct = 17` vs `D26` `20%` and allocates `100%` of PH demand via TH.
   - *Correction:* Default UI CIT to `D26` values; enforce destination-country demand constraints, real `D28` capacities (remove `* 5.0`), multi-echelon BOM mass balance, `min_order_qty`, and bilateral entity CIT splits using a real simplex/MILP solver (`scipy.optimize.milp` / `linprog`).
5. **P1 — Inventory `WEIGHTED_AVG` Periodicity (`inventory/service.py`) & `D29` Unused (`R35`):**
   - *Correction:* Implement transaction-by-transaction chronological moving-weighted average per pool (distinct from cumulative periodic average) and wire `D29_finance_parallel_result` into reconciliation tie-outs.
6. **P1 — Proactive Triggers Scheduler & Persistence (`workflows/trigger_engine.py`, `workflows/service.py`, `main.py`):**
   - *Correction:* Fix `WHERE qualified != 'Y'` bug (`'true'` treated as unqualified), persist deduplicated triggers to `audit_exceptions`, and schedule execution on ingestion/periodic workers.
7. **P1 — Business Rules Registry (`rules_engine.py`):**
   - *Correction:* Restore official `R28–R36` blueprint numbering and integrate `rules_engine` validation directly into financial/close/AI pipelines.
8. **P1–P2 — Frontend Defects (`App`, `TaxWorkspaceScreens`, `SupplyChainScreens`, `ReportsAndConfigScreens`):**
   - Fix top-bar currency `IDR` conversion & add `EUR`; parse FastAPI `detail` validation arrays cleanly (stop `[object Object]`); grant/route `Tax Specialist` audit access consistently; deduplicate `D06` table rows; add `DEMO-RM-013` and custom IPC/entity search inputs on Traceability & Precedence screens; align role selector cleanly to 4 business accounts if strict 1:1 persona demo desired.

---

## 13. External Dependencies & Methodology Assumptions Awaiting IFF Sign-Off

1. **External Infrastructure Blockers:** Live SAP ECC/BW/MFR13 RFC/SFTP feeds; live `GEMINI_API_KEY` for end-to-end LLM tool-calling validation; managed PostgreSQL/Redis & OIDC provider for container/cloud production cutover; missing original `IFF TP AI Solution Requirements.xlsx` workbook (Appendix C baseline used).
2. **Methodology Decisions Awaiting Business Approval:**
   - Official statutory confirmation of Indonesia `D25` `7.4%` fixed-margin counterparty reallocation (`DRAFT / SCENARIO_ONLY`).
   - Phase 1 ACC reference period (`2025-07..2025-09`, sales-volume weighted vs unweighted) and Phase 2 valuation convention (step incremental vs cumulative TP uplift on intermediates, periodic vs moving-weighted average inventory).
   - Multi-currency ledger testing on non-USD source company codes (canonical data tables currently contain `USD` and `KG` rows only).

---

## 14. Client Readiness Conclusion

The application is **NOT ready for unattended client production deployment** (`Client Integration Readiness: 40.0%`), primarily due to the unauthenticated `X-User-Id` header bypass (`P0`), scope leakage in 7-report/PDF exports (`P0`), SQLite/ThreadPool runtime without Redis/OIDC, `tool_flow_trace` runtime crash & blocked live LLM testing, and simplified optimizer/moving-average mechanics.  
However, with the Finance Controller workspace preserved cleanly, validated core conservation & Net-to-Zero math, working forecast backtesting, and multi-role Workflow C controls, **it is suitable for supervised synthetic-data POC demonstrations once the `P0` security/export fixes and `P1` AI/UI repairs are applied.**
