# AI Capability & Proactive Trigger Report — IFF UC02 (Post-Remediation)

## 1. Remediated Multi-Specialist Orchestrator (`intelligence/orchestrator.py` & `intelligence/service.py`)
- **Fixed Runtime Crash (`REM-09`):** Replaced `t["metrics"]` (`KeyError`) inside `tool_flow_trace` with `t["summary"]` (`total_nodes`, `total_edges`, `max_manufacturing_depth`, `affected_plants`, `affected_countries`, `trace_granularity`).
- **Multi-Turn Entity/Material Resolution & Routing:** Extracts material (`DEMO-RM-*`, `DEMO-SEMI-*`, `DEMO-FG-*`) and plant IDs via regex from current queries and `history` turns (`ContextualAskRequest.history`).
- **Targeted Offline Tool Formatters:** Dedicated deterministic summaries across all 12 tools (`tool_flow_trace`, `tool_country_bridge`, `tool_master_precedence`, `tool_dynamic_ic_changes`, `tool_ck13n_cost_drilldown`, `tool_policy_rag_search`, plus variance/cogs/inventory/forecast/optimizer), removing generic P&L boilerplate fallbacks.
- **R36 Confidence Metadata:** Computes response `confidence_score` and `r36_review_required` gate (`< 0.70`).
- **Verified in Chromium:** `"Trace DEMO-RM-013 downstream"` returned `11 nodes / 473 edges` via `Supply Chain NetworkX Flow Specialist`; `"Explain the 7.4% fixed margin..."` returned distinct `Country Profitability & Bearing Specialist` output.

## 2. Honest Hybrid RAG Architecture (`context/hybrid_rag.py`)
- Combines **3 distinct mathematical signals + graph boost**:
  1. `bm25_lexical`: Okapi BM25 whole-token scoring.
  2. `tfidf_lexical_cosine`: Sparse TF-IDF lexical cosine similarity.
  3. `dense_char_ngram_cosine`: Local L2-normalized **128-dimensional dense character trigram vector** cosine similarity (orthogonal to exact token matching).
  4. `graph_boost`: Domain/entity-pair alias expansion.
- Explicitly labeled `retrieval_mode: "HYBRID_LEXICAL_BM25_DENSE_CHAR_HASH_GRAPH"` (`LOCAL_DENSE_CHAR_TRIGRAM_128D_HASH`), without mislabeling lexical scoring as external neural embeddings.

## 3. Proactive Trigger Automation & Deduplication (`workflows/trigger_engine.py`, `REM-10`)
- Normalized `D28` `'true'`/`'y'`/`'yes'`/`'1'` qualification checks (`workflows/service.py`).
- Added idempotent SQLite persistence (`trigger_events`) + deduplicated `audit_exceptions` creation (`run_proactive_trigger_sweep`).
- Wired automated trigger sweeps into `ingest_dataset_snapshot` (`INGESTION_EVENT`) and background lifespan scheduler (`main.py`).

## 4. Explicit External Blocker
- **Live Gemini LLM Calls (`GEMINI_API_KEY`):** Live Google Gemini natural-language synthesis could not run in this environment because `GEMINI_API_KEY` is unset; offline deterministic tool orchestration runs reliably (`DETERMINISTIC_TOOL_ORCHESTRATED`).
