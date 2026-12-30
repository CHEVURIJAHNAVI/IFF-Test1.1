"""Stage 6 Remediation Tests: AI Orchestrator Multi-Turn Tool Tracing, Hybrid RAG Honesty, & Proactive Trigger Deduplication."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.db.state2_db import get_db_connection
from app.domains.context.hybrid_rag import hybrid_retrieve_context
from app.domains.workflows.trigger_engine import run_proactive_trigger_sweep
from app.main import app

client = TestClient(app)


def _auth_hdr(user_id: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": user_id})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_ai_tool_flow_trace_fixed_and_unfamiliar_multi_turn_responses_distinct() -> None:
    cfo_h = _auth_hdr("cfo.global")

    # 1. Explicit unfamiliar material trace query -> tool_flow_trace succeeds without KeyError('metrics')
    r1 = client.post(
        "/api/v1/intelligence/ask",
        headers=cfo_h,
        json={"question": "Trace DEMO-RM-013 downstream", "period": "2025-12", "active_page": "overview"},
    )
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["resolved_material_id"] == "DEMO-RM-013"
    assert any(t["tool"] == "tool_flow_trace" and t["status"] == "OK" for t in d1["tools_executed"])
    assert "DEMO-RM-013" in d1["plain_text"]

    # 2. Follow-up multi-turn question inheriting DEMO-RM-013 from conversation history
    r2 = client.post(
        "/api/v1/intelligence/ask",
        headers=cfo_h,
        json={
            "question": "Which plants and countries are affected by it?",
            "period": "2025-12",
            "active_page": "overview",
            "history": [{"role": "user", "content": "Trace DEMO-RM-013 downstream"}],
        },
    )
    assert r2.status_code == 200
    assert r2.json()["resolved_material_id"] == "DEMO-RM-013"

    # 3. 7.4% Fixed Margin query -> distinct Country Bridge response (not generic Data Readiness fallback!)
    r3 = client.post(
        "/api/v1/intelligence/ask",
        headers=cfo_h,
        json={"question": "Explain the 7.4% fixed margin bearing arrangement for Indonesia", "period": "2025-12", "active_page": "country"},
    )
    assert r3.status_code == 200
    d3 = r3.json()
    assert any(t["tool"] == "tool_country_bridge" and t["status"] == "OK" for t in d3["tools_executed"])
    assert "7.4" in d3["plain_text"] or "HISTORICAL_FIXED_MARGIN" in d3["plain_text"]
    assert d1["plain_text"] != d3["plain_text"]


def test_hybrid_rag_separates_lexical_bm25_tfidf_and_dense_char_ngram_vectors() -> None:
    res = hybrid_retrieve_context(query="Indonesia fixed margin bearing allocation", top_k=4, persona_key="tax_specialist")
    assert "LOCAL_DENSE_CHAR_TRIGRAM" in res["embedding_engine"]
    assert len(res["results"]) > 0
    scores = res["results"][0]["scores"]
    assert {"bm25_lexical", "tfidf_lexical_cosine", "dense_char_ngram_cosine", "graph_boost", "hybrid"} == set(scores.keys())


def test_proactive_trigger_persistence_and_idempotent_deduplication() -> None:
    s1 = run_proactive_trigger_sweep(period="2025-12", event_source="TEST_SWEEP_1")
    assert s1["status"] == "COMPLETED"
    assert s1["trigger_count"] > 0

    conn = get_db_connection()
    try:
        cnt_before = conn.execute("SELECT COUNT(*) FROM audit_exceptions WHERE period = '2025-12' AND status = 'OPEN'").fetchone()[0]
    finally:
        conn.close()

    # Running again must deduplicate rather than flooding duplicate exceptions
    s2 = run_proactive_trigger_sweep(period="2025-12", event_source="TEST_SWEEP_2")
    assert s2["status"] == "COMPLETED"
    assert s2["audit_exceptions_created"] == 0
    assert s2["deduplicated_updates"] >= s1["trigger_count"]

    conn = get_db_connection()
    try:
        cnt_after = conn.execute("SELECT COUNT(*) FROM audit_exceptions WHERE period = '2025-12' AND status = 'OPEN'").fetchone()[0]
    finally:
        conn.close()
    assert cnt_before == cnt_after
