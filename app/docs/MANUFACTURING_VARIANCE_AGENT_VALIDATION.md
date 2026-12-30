# Manufacturing Variance Intelligence — Agent, Trigger & Security Validation Report

**Test Suite:** `backend/tests/test_mv_agents_api_and_security.py` (all cases **PASSED**).

---

## 1. Five Logical Manufacturing Variance Agents Verified

Executed inside `backend/app/domains/intelligence/orchestrator.py` and `backend/app/domains/finance/variance_investigation_service.py`:
1. **Manufacturing Variance Orchestrator** — plans tool calls and synthesizes executive conclusion (`GEMINI_TOOL_CALLING` when `GEMINI_API_KEY` is present and online, or deterministic offline grounded synthesis).
2. **Variance Investigation Agent** (`tool_mv_run_investigation`, `tool_mv_anomaly_scan`) — scans `D03` process orders, `D04` receipts, and Median+MAD outliers (`15` flagged in `2025-12`, top: `DEMO-ORD-0001798`, `robust z = 10.99`, `P100`).
3. **Product Traceability Agent** (`tool_mv_product_impact`, `tool_flow_trace`, `tool_ck13n_cost_drilldown`) — constructs bounded NetworkX `MultiDiGraph` from `D12` -> `D04` -> `D03` -> `FG` -> `D01` -> `GL 4010000`. Fixed `D3` so `tool_flow_trace` reads `max_mfg_stages` and `transfer_edge_count` accurately.
4. **TP Attribution Agent** (`tool_mv_attribution_breakdown`, `tool_master_precedence`, `tool_policy_rag_search`) — decomposes TP markup vs underlying cost and searches approved rules via Hybrid RAG (BM25 + TF-IDF + char-trigram + graph boost; no external embedding API dependency).
5. **Financial Validation Agent** (`tool_variance_investigation`) — enforces `TP + Non-TP + Unexplained = Total`, multi-level non-double-counting, official convention governance, and GL `4010000` tie-out.

## 2. Multi-Turn Context & Honesty Guarantees Verified
- **Multi-turn context:** Turn 1 (`"Investigate manufacturing variance for DEMO-FG-019"`) followed by Turn 2 (`"Separate markup vs supplier cost for that variance"`) preserved `DEMO-FG-019` and produced exact attribution figures (`$19,305.15` total, `$16,982.25` / `88.0%` TP markup, `$2,168.10` supplier cost, `$124.80` consumption).
- **Incomplete evidence handling:** Deleting `D04` purchase history and `X_batch_tp_cost_slice` in an isolated temporary DB copy shifted the unsupported balance strictly into `unexplained_variance` and set investigation status to `REVIEW_REQUIRED` / `PARTIAL` rather than inventing cost or TP figures.

## 3. Proactive Triggers, Deduplication & Stale Invalidation
- `dispatch_mv_event(event_type="TP_RULE_UPDATED", period="2025-12")` marked prior investigations `stale_flag = 1`, evaluated `MV_T01_ROBUST_SPIKE` / `MV_T02_UNEXPLAINED_VARIANCE`, persisted deduplicated rows into `trigger_events` and `mv_anomaly_alerts`, and auto-queued a fresh investigation.
- Repeated trigger dispatch incremented `occurrence_count` in place (`deduplicated_updates >= 1`) without duplicate alert spam.

## 4. RBAC & Horizontal Isolation Verified
- `controller.id` (Indonesia scoped):
  - `/api/v1/manufacturing-variance/summary?country=TH` -> **`403 Forbidden`**.
  - Unfiltered `/summary` strictly returns Indonesia plant/order scope (`$170,462.82`, `0` cross-country leaks).
  - Accessing a Thailand investigation via `get_mv_investigation(...)` raises `PermissionError` (mapped to HTTP `403`).
  - Defect `D4` fixed on `/api/v1/lineage/coverage` and `/api/v1/master/ic-changes` (`scope_filtered = True`).
