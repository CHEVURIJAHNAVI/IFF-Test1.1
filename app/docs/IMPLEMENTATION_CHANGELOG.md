# Implementation Changelog — Stages 1–8 Completion

## Stage 1 — Critical Financial & Security Fixes
- Fixed `cogs_engine.py`: Phase 1 (`D07` ACC vs configurable `2025-07..2025-09` window -> `$6,601.59`), documented Phase 2 (`$142,447.63`) separated from C4 variance (`$223,600.19`) and Sold COGS (`$73,295.35`, `$0.00` E04 buyer diff), transitive RM linkage on `E07_phase_decision`, and fail-closed `baseline=None` on missing reference.
- Fixed `lineage/service.py`: Single active effective-dated BOM revision (`R2/A` on `2025-12-31`, `9` lines / `100.0 kg` vs pre-fix `1,800 kg`).
- Fixed `variance_engine.py` & `reporting/service.py`: Transparent `computed_vs_gl_diff = $0.03` & `computed_vs_d01_diff = $0.03` alongside configurable GL tolerance.
- Fixed `v1_routes.py`: Hardened RBAC on `/inventory/summary`, `/command-centre`, `/cfo/overview`, `/tax/overview`, `/supply-chain/overview`.

## Stage 2 — Core Normalization Completion
- Fixed `master/service.py:resolve_tp_rule_precedence` for true L1 IPC > L2 Pricing Group + Sales Org consensus > L3 fallback + ambiguity review.
- Upgraded `inventory/service.py:get_inventory_intelligence` to dynamically compute `FIFO` (`$53,590.25`) vs `WEIGHTED_AVG` (`$16,293.93`) vs analytical-only `LIFO` (`$0.00`) over cumulative `D22_inventory_movement`.
- Upgraded `cogs_engine.py`: Live `D04`/`D08`/`D22` R13 purchase stabilization & turnover metrics plus `D05`-backed R14 dollar-rolled BOM shadow costs.
- Upgraded `country_engine.py`: Added `OFFICIAL`, `HISTORICAL_FIXED_MARGIN` (`$42,497.25` ID 7.4% net-sales target), and `PROPOSED_FIXED_MARGIN_SCENARIO` modes preserving Net-to-Zero (`$0.00`).

## Stage 3 — Shared Context Foundation (`backend/app/domains/context/`)
- Created `semantic_model.py` (40 semantic entities, governed query engine, `D18` FX, `E02` UoM), `rules_engine.py` (`R01–R30` + `R27` non-summation guard), `knowledge_graph.py` (`D14`/`E05`/`X_recognition_link` graph + `CK13N` drilldown), `hybrid_rag.py` (BM25 + cosine vector + graph RAG with RBAC filter), and `ingestion_adapters.py` (native `.xlsx` OOXML + `.csv` parser & SAP adapter contracts).

## Stage 4 — UC1–UC6 End-to-End Capabilities, Triggers & Reports
- Added `E01` char-ngram cosine entity resolution (`resolve_erp_identity_candidates`) and `detect_dynamic_ic_changes` in `master/service.py`.
- Added Robust-MAD multivariate statistical variance anomaly detection (`detect_variance_anomalies`) in `variance_engine.py`.
- Added 11+ proactive triggers & MFR13 close readiness (`domains/workflows/trigger_engine.py`).
- Added all 7 report generators + multi-page PyMuPDF (`pymupdf`) watermarked PDF + 7-sheet XLSX export (`domains/reporting/report_suite.py`).

## Stage 5 — Genuine Forecasting & Constrained Optimization (`backend/app/domains/planning/`)
- Built `forecast_engine.py` (Holt-Winters, Ridge Driver Regression, Seasonal Naive + 24-window leak-free backtesting + empirical 80%/95% CIs).
- Built `optimizer_engine.py` (constrained after-tax LP route allocator over `E15`/`D26`/`D27`/`D28` + explicit blocked/infeasible exclusion).
- Updated `ForecastAndAuditScreens.tsx` & `ReportsAndConfigScreens.tsx` removing hardcoded UI multipliers & Route A/B/C arrays.

## Stage 6 & 7 — AI Orchestrator, Multi-CCY/UoM Scenarios & Infra Readiness
- Built `intelligence/orchestrator.py` (12 RBAC-checked tools, specialist routing, Gemini function calling + deterministic offline orchestration).
- Added `context/scenarios.py` (EUR/IDR/THB FX, G->KG UoM, returns/reversals) & `infra/adapters.py` (PostgreSQL/Redis/OIDC readiness).
