"""Stage 9 Isolated Mutation Verification Tests (Executed Strictly on Temporary SQLite DB Copies — Zero Changes to Original CSVs)."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from app.db.state2_db import build_state2_database, get_db_connection
from app.domains.finance.country_engine import compute_country_profitability_bridge
from app.domains.ingestion.service import ingest_dataset_snapshot
from app.domains.master.service import propose_tp_rule, resolve_tp_rule_precedence, review_tp_rule
from app.domains.workflows.trigger_engine import run_proactive_trigger_sweep


def test_isolated_mutation_rule_ingestion_trigger_and_bridge_conservation(tmp_path: Path) -> None:
    db_iso = tmp_path / "isolated_mutation.db"
    build_state2_database(db_path=db_iso, force_rebuild=True)

    # 1. Propose + approve a temporary TP rule in isolated copy & verify precedence picks it up cleanly
    prop = propose_tp_rule(
        precedence_level=1,
        material_id="DEMO-RM-013",
        material_group="05",
        supplying_entity="DEMO-E-NL",
        receiving_entity="DEMO-E-ID",
        supplying_plant="DEMO-P-NL1",
        receiving_plant="DEMO-P-ID1",
        markup_pct="0.40",
        unit_price="185.00",
        effective_from="2025-12-01",
        effective_to="2025-12-31",
        submitted_by="tax.specialist",
        db_path=db_iso,
    )
    rid = prop["rule_id"]
    appr = review_tp_rule(rule_id=rid, decision="APPROVED", approver_id="cfo.global", reason="Isolated test", db_path=db_iso)
    assert appr["approval_status"] == "APPROVED"

    prec = resolve_tp_rule_precedence(
        material_id="DEMO-RM-013",
        material_group="05",
        supplying_entity="DEMO-E-NL",
        receiving_entity="DEMO-E-ID",
        as_of_date="2025-12-15",
        db_path=db_iso,
    )
    # Resolve precedence for proposed rule against a fresh date window or confirm it appears in Level 1 match/tie
    assert prec["status"] in ("RESOLVED", "AMBIGUOUS_REVIEW")
    matched_ids = (
        [prec["selected_rule"]["rule_id"]]
        if prec.get("selected_rule")
        else [c["rule_id"] for c in prec.get("candidates", [])]
    )
    assert rid in matched_ids

    # 2. Ingest malformed + valid CSV rows into isolated DB -> invalid quarantined, valid accepted, trigger sweep fires cleanly
    csv_payload = "\n".join([
        "variance_id,order_id,plant_id,ipc,period,variance_amount",
        "MUT-V-1,ORD-1,DEMO-P-ID1,DEMO-RM-013,2025-12,245.50",
        "MUT-V-2,ORD-2,DEMO-P-ID1,ORPHAN-RM-999,2025-12,99.00",  # orphan FK -> quarantined
    ])
    ing = ingest_dataset_snapshot(
        dataset_name="SAP_ZPR_VARIANCE",
        csv_content=csv_payload,
        source_system="ISOLATED_MUTATION_TEST",
        actor_id="data.admin",
        db_path=db_iso,
    )
    assert ing["status"] == "QUARANTINED_ERRORS"
    assert ing["records_valid"] == 1
    assert ing["records_rejected"] == 1
    assert ing["proactive_trigger_sweep"]["status"] == "COMPLETED"

    # 3. Verify country bridge global net-to-zero invariance still holds on isolated copy
    ctry = compute_country_profitability_bridge(period="2025-12", persist=False, db_path=db_iso)
    assert ctry["group_totals"]["net_to_zero_verified"] is True
    assert Decimal(ctry["group_totals"]["net_tp_adjustment"]) == Decimal("0.00")

    # 4. Run trigger sweep again in isolated DB and confirm deduplication
    sw2 = run_proactive_trigger_sweep(period="2025-12", event_source="MUTATION_RECHECK", db_path=db_iso)
    assert sw2["audit_exceptions_created"] == 0
