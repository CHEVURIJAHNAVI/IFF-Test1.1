"""Comprehensive 32+ Scenario Financial, GIT, Roll-Forward, Agent & Governance Verification Suite
for the Inventory & GIT Normalization & Intelligence Workspace.
"""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.auth.rbac import _load_actor_from_db
from app.core.decimal_utils import D, ZERO
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.intelligence.orchestrator import execute_rbac_tool, orchestrate_ai_intelligence
from app.domains.inventory.inventory_outlook_service import (
    get_inventory_exposure_outlook,
    simulate_inventory_outlook_what_if,
)
from app.domains.inventory.inventory_workspace_service import (
    _compute_inventory_payload,
    _evaluate_git_recognition,
    _reconstruct_historical_price,
    act_on_inventory_exception,
    assess_inventory_readiness,
    ensure_inventory_workspace_tables,
    export_inventory_run_csv,
    get_git_shipment_investigation,
    get_inventory_workspace_overview,
    get_material_investigation,
    resolve_inventory_policy,
    review_inventory_run,
    run_inventory_normalization,
)
from app.domains.inventory.service import (
    allocate_chronological_movements,
    allocate_inventory_layers,
    compute_git_unreceived,
    get_inventory_intelligence,
    split_pnl_vs_closing_stock,
)
from app.domains.normalization.phase_transition_service import evaluate_phase_transition_intelligence
from app.domains.workflows.trigger_engine import dispatch_inventory_event, evaluate_all_business_triggers
from app.main import app


class TestInventoryWorkspaceSuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "test_inv_workspace.db"
        shutil.copy2(DEFAULT_DB_PATH, cls.db_path)
        conn = get_db_connection(cls.db_path)
        try:
            ensure_inventory_workspace_tables(conn)
        finally:
            conn.close()
        cls.client = TestClient(app)

        cls.fc_alice = _load_actor_from_db(user_id="controller.id", requested_role_name=None, acting_mode="DEMO", correlation_id="inv-t", db_path=cls.db_path)
        cls.fc_global = _load_actor_from_db(user_id="controller.global", requested_role_name=None, acting_mode="DEMO", correlation_id="inv-t", db_path=cls.db_path)
        cls.cfo_global = _load_actor_from_db(user_id="cfo.global", requested_role_name=None, acting_mode="DEMO", correlation_id="inv-t", db_path=cls.db_path)
        cls.tax_spec = _load_actor_from_db(user_id="tax.specialist", requested_role_name=None, acting_mode="DEMO", correlation_id="inv-t", db_path=cls.db_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    # T01: Policy resolution & governance lock (FIFO approved, analytical warning)
    def test_01_policy_governance_lock(self):
        pol = resolve_inventory_policy(country="ALL", period="2025-12", db_path=self.db_path)
        self.assertTrue(pol["configured"])
        self.assertEqual(pol["approved_method"], "FIFO")
        self.assertIn("analytical", pol["governance_note"].lower())

    # T02: Live readiness gate separates BLOCKING from WARNING checks cleanly
    def test_02_readiness_checks_and_blocking_gate(self):
        rd = assess_inventory_readiness(period="2025-12", country="ALL", db_path=self.db_path)
        self.assertTrue(rd["ready_to_run"])
        self.assertEqual(rd["blocking_count"], 0)
        ids = {c["check_id"] for c in rd["checks"]}
        self.assertIn("CHK-SOH-SNAPSHOT", ids)
        self.assertIn("CHK-GIT-CUTOFF", ids)

    # T03: Negative physical stock triggers BLOCKING readiness failure
    def test_03_negative_stock_blocks_run(self):
        tmp_db = Path(self.tmpdir.name) / "neg_stock.db"
        shutil.copy2(self.db_path, tmp_db)
        conn = get_db_connection(tmp_db)
        try:
            conn.execute(
                "INSERT INTO D08_stock_on_hand (snapshot_id,plant_id,ipc,storage_location,batch_id,period,as_of,qty,uom,value_local,currency,valuation_method,valuation_price,owner_entity) "
                "VALUES ('SNAP-NEG','DEMO-P-ID1','DEMO-RM-001','SL01','B-NEG-1','2025-12','2025-12-31',-5,'KG',-500,'USD','FIFO',100,'DEMO-E-ID')"
            )
            conn.commit()
        finally:
            conn.close()
        rd = assess_inventory_readiness(period="2025-12", country="ID", db_path=tmp_db)
        self.assertFalse(rd["ready_to_run"])
        self.assertGreaterEqual(rd["blocking_count"], 1)

    # T04: Mutually exclusive category sum == total inventory TP reserve (no BOM ancestor double counting)
    def test_04_mutually_exclusive_categories_no_double_counting(self):
        ov = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        cats = ov["categories"]
        cat_tp_sum = sum(D(cats[k]["tp_reserve"]) for k in ("RAW_MATERIAL", "INTERMEDIATE", "FINISHED_GOOD", "GOODS_IN_TRANSIT"))
        residual = D(ov["summary"].get("category_rounding_residual", "0"))
        self.assertEqual(cat_tp_sum + residual, D(ov["summary"]["cost_layer_tp_adjustment"]))
        self.assertLessEqual(abs(residual), Decimal("0.01"))
        self.assertTrue(ov["summary"]["non_additive_guard"])

    # T05: E04 & D29 Stock/GIT reconciliation matches exact database reference ($53,590.25 SOH reserve, $355,667.99 closing value)
    def test_05_e04_and_d29_exact_reconciliation(self):
        ov = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        rec = ov["reconciliation"]
        self.assertEqual(D(rec["computed_soh_tp_reserve"]), Decimal("53590.25"))
        self.assertEqual(D(rec["e04_inventory_ledger"]), Decimal("53590.25"))
        self.assertTrue(rec["all_reconciled"])
        self.assertLessEqual(abs(D(rec["e04_variance"])), Decimal("0.05"))
        self.assertLessEqual(abs(D(rec["d29_stock_variance"])), Decimal("0.05"))

    # T06: Legacy `get_inventory_intelligence` compatibility preserved for existing callers
    def test_06_legacy_inventory_service_backward_compatible(self):
        leg = get_inventory_intelligence(period="2025-12", method="FIFO", persist=False, db_path=self.db_path)
        self.assertEqual(D(leg["soh_tp_premium_reserve"]), Decimal("53590.25"))
        self.assertEqual(D(leg["soh_total_value"]), Decimal("355667.99"))

    # T07: Deterministic Historical Price Reconstruction formula (`Current / (1 + curr_m) * (1 + prev_m)`)
    def test_07_historical_price_reconstruction_formula(self):
        # Test exact algebraic identity: $150 under 25% vs prior 20% => $150 / 1.25 * 1.20 = $144.00
        prev = _reconstruct_historical_price(Decimal("150.00"), Decimal("0.20"), Decimal("0.25"))
        self.assertEqual(round(prev, 2), Decimal("144.00"))
        # Zero/invalid markup safety
        self.assertIsNone(_reconstruct_historical_price(Decimal("150.00"), None, Decimal("0.25")))

    # T08: Documented historical reconstruction vs FIFO cost-layer attribution variance
    def test_08_documented_vs_cost_layer_methodology_comparison(self):
        ov = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        s = ov["summary"]
        self.assertGreater(D(s["cost_layer_tp_adjustment"]), ZERO)
        self.assertGreater(D(s["documented_tp_adjustment"]), ZERO)
        self.assertEqual(D(s["documented_tp_adjustment"]) - D(s["cost_layer_tp_adjustment"]), D(s["methodology_variance"]))

    # T09: Mixed old & new pricing layers (DEMO-RM-025 at DEMO-P-ID1)
    def test_09_mixed_old_new_layers_material_investigation(self):
        det = get_material_investigation(ipc="DEMO-RM-025", plant_id="DEMO-P-ID1", period="2025-12", db_path=self.db_path)
        mix = det["mixed_layer_summary"]
        self.assertTrue(mix["is_mixed"])
        self.assertGreater(D(mix["old_qty"]), ZERO)
        self.assertGreater(D(mix["new_qty"]), ZERO)
        self.assertEqual(D(mix["old_qty"]) + D(mix["new_qty"]), D(mix["total_qty"]))
        self.assertEqual(len(det["costing_method_comparison"]), 4)
        self.assertTrue(det["costing_method_comparison"][0]["is_official"])
        self.assertFalse(det["costing_method_comparison"][1]["is_official"])

    # T10: Analytical FIFO vs Moving Weighted Avg vs LIFO layer allocation math (G06)
    def test_10_fifo_mwa_lifo_cost_layer_math(self):
        layers = [
            {"layer_id": "L1", "date": "2025-01-10", "qty": "50", "unit_price": "120", "revision_id": "JAN"},
            {"layer_id": "L2", "date": "2025-04-10", "qty": "100", "unit_price": "150", "revision_id": "APR"},
            {"layer_id": "L3", "date": "2025-07-10", "qty": "50", "unit_price": "170", "revision_id": "JUL"},
        ]
        fifo = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="FIFO")
        wavg = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="WEIGHTED_AVG")
        lifo = allocate_inventory_layers(layers=layers, consumed_qty="80", baseline_unit_price="120", method="LIFO")
        self.assertEqual(D(fifo["additional_tp_impact"]), Decimal("900.00"))
        self.assertEqual(D(wavg["additional_tp_impact"]), Decimal("2200.00"))
        self.assertEqual(D(lifo["additional_tp_impact"]), Decimal("3400.00"))

    # T11: Chronological Moving Weighted Average with receipts, issues, returns & non-negative guard
    def test_11_chronological_mwa_and_negative_guard(self):
        movs = [
            {"posting_date": "2025-01-01", "movement_type": "RECEIPT", "signed_qty": "100", "unit_tp_uplift": "10", "batch_id": "B1"},
            {"posting_date": "2025-01-10", "movement_type": "CONSUMPTION", "signed_qty": "-40", "unit_tp_uplift": "0", "batch_id": "B1"},
            {"posting_date": "2025-01-15", "movement_type": "RECEIPT", "signed_qty": "60", "unit_tp_uplift": "20", "batch_id": "B2"},
        ]
        res = allocate_chronological_movements(movements=movs, method="MOVING_WEIGHTED_AVG", strict_non_negative=True)
        self.assertEqual(D(res["closing_qty"]), Decimal("120.0000"))
        self.assertEqual(D(res["released_tp_impact"]), Decimal("400.00"))
        self.assertEqual(D(res["closing_tp_premium"]), Decimal("1800.00"))

    # T12: Complete Financial Roll-Forward equation (`Opening + New - Released ± Other == Closing`)
    def test_12_financial_roll_forward_exact_bridge(self):
        ov = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        rf = ov["roll_forward"]
        self.assertTrue(rf["is_reconciled"])
        lhs = D(rf["opening_tp_reserve"]) + D(rf["new_tp_additions"]) - D(rf["cogs_released_tp"]) + D(rf["other_movements_fx_git"])
        self.assertLessEqual(abs(lhs - D(rf["closing_tp_reserve"])), Decimal("0.05"))

    # T13: 2025-11 Live GIT Shipments & TP Exposure Check
    def test_13_git_2025_11_live_shipments_recognized(self):
        ov = get_inventory_workspace_overview(actor=self.fc_global, period="2025-11", country="ALL", db_path=self.db_path)
        self.assertGreater(len(ov["git_shipments"]), 0)
        self.assertGreater(D(ov["summary"]["git_closing_value"]), ZERO)
        self.assertGreater(D(ov["summary"]["git_tp_reserve"]), ZERO)

    # T14: Partial GIT Receipts Deduction without SOH double-count (G07)
    def test_14_git_partial_receipt_no_double_count(self):
        res = compute_git_unreceived(shipped_qty="50", received_qty="20", unit_tp_premium="30")
        self.assertEqual(D(res["unreceived_git_qty"]), Decimal("30.0000"))
        self.assertEqual(D(res["git_tp_exposure"]), Decimal("900.00"))
        self.assertEqual(D(res["already_in_soh_qty"]), Decimal("20.0000"))

    # T15: P&L vs Closing Stock separation strict boundary (G08)
    def test_15_pnl_vs_closing_stock_split(self):
        res = split_pnl_vs_closing_stock(received_qty="100", sold_qty="60", unit_tp_premium="30")
        self.assertEqual(D(res["recognized_pnl_amount"]), Decimal("1800.00"))
        self.assertEqual(D(res["unrealized_closing_stock_amount"]), Decimal("1200.00"))

    # T16: Duplicate SOH + GIT & Ambiguous Ownership Detection triggers exceptions
    def test_16_git_duplicate_soh_and_ambiguous_ownership_flagged(self):
        tmp_db = Path(self.tmpdir.name) / "git_dup.db"
        shutil.copy2(self.db_path, tmp_db)
        conn = get_db_connection(tmp_db)
        try:
            # Mark a 2025-11 open GIT shipment as already received in November while still IN_TRANSIT
            row = conn.execute("SELECT shipment_id FROM D09_goods_in_transit WHERE period='2025-11' LIMIT 1").fetchone()
            sid = row["shipment_id"]
            conn.execute("UPDATE D09_goods_in_transit SET actual_receipt='2025-11-29' WHERE shipment_id=?", (sid,))
            # Also blank incoterm on its PO
            conn.execute("UPDATE D04_purchase_price_history SET incoterm='' WHERE shipment_id=?", (sid,))
            conn.commit()
        finally:
            conn.close()
        det = get_git_shipment_investigation(shipment_id=sid, period="2025-11", db_path=tmp_db)
        flags = det["shipment"]["cutoff_flags"]
        self.assertIn("RECEIVED_IN_PERIOD_STILL_MARKED_GIT", flags)
        self.assertIn("MISSING_INCOTERM_OWNERSHIP_AMBIGUOUS", flags)
        self.assertGreater(len(det["exceptions"]), 0)

    # T17: GIT Shipment Drawer payload verification
    def test_17_git_shipment_drawer_complete(self):
        ov = get_inventory_workspace_overview(actor=self.fc_global, period="2025-11", country="ALL", db_path=self.db_path)
        sid = ov["git_shipments"][0]["shipment_id"]
        det = get_git_shipment_investigation(shipment_id=sid, period="2025-11", db_path=self.db_path)
        self.assertEqual(det["shipment"]["shipment_id"], sid)
        self.assertGreater(len(det["events"]), 0)
        self.assertIn("ownership_guidance", det)

    # T18: Multi-Level FG BOM & Batch RM Genealogy Traceability (7 Drawer Sections)
    def test_18_fg_material_drawer_7_sections_and_genealogy(self):
        det = get_material_investigation(ipc="DEMO-FG-020", plant_id="DEMO-P-PH1", period="2025-12", db_path=self.db_path)
        self.assertEqual(set(det["sections"].keys()), {
            "1_batch_layers", "2_pricing_rules", "3_receipt_fx_reconstruction",
            "4_bom_and_genealogy", "5_movement_ledger", "6_accounting_tieout", "7_ai_explanation",
        })
        self.assertGreater(len(det["sections"]["4_bom_and_genealogy"]["rm_genealogy"]), 0)
        self.assertIn("without adding upstream", det["multi_level_traceability"]["no_double_counting_note"])

    # T19: Currency Translation via D18 FX Rate (EUR vs USD)
    def test_19_fx_translation_currency_consistency(self):
        usd = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", currency="USD", db_path=self.db_path)
        eur = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", currency="EUR", db_path=self.db_path)
        self.assertEqual(usd["currency"], "USD")
        self.assertEqual(eur["currency"], "EUR")
        self.assertNotEqual(D(usd["summary"]["soh_tp_reserve"]), D(eur["summary"]["soh_tp_reserve"]))

    # T20: 6-Stage Reconciled Product Lifecycle & Non-Additive Guard
    def test_20_exposure_outlook_lifecycle_non_additive(self):
        out = get_inventory_exposure_outlook(period="2025-12", country="ALL", db_path=self.db_path)
        self.assertEqual(len(out["lifecycle_stages"]), 6)
        self.assertIn("not additive", out["non_additive_lifecycle_note"].lower())

    # T21: Shared Turnover & Forecast Alignment with Phase Transition Engine (Section 32)
    def test_21_shared_turnover_alignment_with_phase_transition(self):
        out = get_inventory_exposure_outlook(period="2025-12", country="TH", db_path=self.db_path)
        ph = evaluate_phase_transition_intelligence(period="2025-12", country="TH", db_path=self.db_path)
        self.assertEqual(
            out["shared_phase_transition_alignment"]["estimated_phase2_window"],
            ph["summary"]["estimated_window"],
        )
        self.assertEqual(
            len(out["shared_phase_transition_alignment"]["turnover_indicators"]),
            len(ph["turnover_indicators"]),
        )

    # T22: Forecast Credibility Gate refuses false precision when <3 periods history
    def test_22_forecast_insufficient_history_refusal(self):
        tmp_db = Path(self.tmpdir.name) / "short_hist.db"
        shutil.copy2(self.db_path, tmp_db)
        conn = get_db_connection(tmp_db)
        try:
            conn.execute("DELETE FROM D22_inventory_movement WHERE period < '2025-11'")
            conn.commit()
        finally:
            conn.close()
        out = get_inventory_exposure_outlook(period="2025-12", country="ID", db_path=tmp_db)
        self.assertTrue(out["forecast_credibility"]["insufficient_history"])
        self.assertEqual(out["forecast_credibility"]["status"], "INSUFFICIENT_HISTORY")
        self.assertEqual(out["forecast_series"], [])

    # T23: Slow-Turnover Contributors Ranked Accurately
    def test_23_slow_turnover_contributors_ranked(self):
        out = get_inventory_exposure_outlook(period="2025-12", country="ALL", db_path=self.db_path)
        contribs = out["slow_turnover_contributors"]
        self.assertGreater(len(contribs), 0)
        self.assertGreaterEqual(D(contribs[0]["tp_reserve"]), D(contribs[-1]["tp_reserve"]))

    # T24: What-If Scenario Simulator accelerates/slows exposure without mutating DB
    def test_24_what_if_simulator_non_mutating(self):
        ov_before = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        sim_fast = simulate_inventory_outlook_what_if(
            period="2025-12", country="ALL", consumption_multiplier=1.5, demand_multiplier=1.2, db_path=self.db_path
        )
        sim_delay = simulate_inventory_outlook_what_if(
            period="2025-12", country="ALL", consumption_multiplier=0.7, git_arrival_delay_days=20, future_tp_markup_pct=15.0, db_path=self.db_path
        )
        ov_after = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        self.assertTrue(sim_fast["non_mutating"])
        self.assertEqual(ov_before["summary"]["soh_tp_reserve"], ov_after["summary"]["soh_tp_reserve"])
        self.assertLess(sim_fast["scenario_series"][2]["simulated_existing_exposure"], sim_delay["scenario_series"][2]["simulated_existing_exposure"])

    # T25: Controlled Run Persistence + Dual-Control Separation of Duties (SoD)
    def test_25_run_persistence_and_sod_enforcement(self):
        run = run_inventory_normalization(actor=self.fc_alice, period="2025-12", country="ID", db_path=self.db_path)
        run_id = run["run_id"]
        sub = review_inventory_run(actor=self.fc_alice, run_id=run_id, action="SUBMIT", comment="Ready for review", db_path=self.db_path)
        self.assertEqual(sub["status"], "SUBMITTED")
        # Self-approval or FC missing approve permission blocked
        with self.assertRaises((PermissionError, ValueError)):
            review_inventory_run(actor=self.fc_alice, run_id=run_id, action="APPROVE", db_path=self.db_path)
        # CFO/Approver approves cleanly
        app_res = review_inventory_run(actor=self.cfo_global, run_id=run_id, action="APPROVE", db_path=self.db_path)
        self.assertEqual(app_res["status"], "APPROVED")

    # T26: Blocking Exception Prevents Submission
    def test_26_blocking_exception_prevents_submit(self):
        run = run_inventory_normalization(actor=self.fc_global, period="2025-12", country="TH", db_path=self.db_path)
        conn = get_db_connection(self.db_path)
        try:
            conn.execute(
                "UPDATE inv_normalization_runs SET exceptions_json = ? WHERE run_id = ?",
                (json.dumps([{"exception_id": "EX-BLK", "severity": "BLOCKING", "status": "OPEN"}]), run["run_id"]),
            )
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(ValueError):
            review_inventory_run(actor=self.fc_global, run_id=run["run_id"], action="SUBMIT", db_path=self.db_path)

    # T27: Exception Action Workflow Updates DB & Syncs Active Run
    def test_27_exception_workflow_action(self):
        res = act_on_inventory_exception(
            actor=self.fc_global,
            exception_id="INV-MIX-TEST-01",
            period="2025-12",
            item_key="DEMO-RM-025@DEMO-P-ID1",
            action="VALIDATE",
            comment="Confirmed FIFO layers against D04",
            db_path=self.db_path,
        )
        self.assertEqual(res["status"], "VALIDATED")

    # T28: Scoped Horizontal Data Isolation (`controller.id` only sees ID stock)
    def test_28_rbac_country_scope_isolation(self):
        ov_id = get_inventory_workspace_overview(actor=self.fc_alice, period="2025-12", country="ID", scope=None, db_path=self.db_path)
        tok = self.client.post("/api/v1/auth/demo-login", json={"user_id": "controller.id"}).json()["session_token"]
        h = {"Authorization": f"Bearer {tok}"}
        r_ok = self.client.get("/api/v1/inventory-workspace/overview?period=2025-12&country=ID", headers=h)
        self.assertEqual(r_ok.status_code, 200)
        self.assertTrue(all(m["country"] == "ID" for m in r_ok.json()["soh_materials"]))
        r_forbid = self.client.get("/api/v1/inventory-workspace/overview?period=2025-12&country=TH", headers=h)
        self.assertEqual(r_forbid.status_code, 403)
        self.assertGreater(len(ov_id["soh_materials"]), 0)

    # T29: CSV Export Respects Scope & Metadata Headers
    def test_29_scoped_csv_export(self):
        csv_txt = export_inventory_run_csv(actor=self.fc_global, period="2025-12", country="ID", db_path=self.db_path)
        self.assertIn("IFF UC02 Inventory & GIT Normalization Export", csv_txt)
        self.assertIn("DEMO-RM-025", csv_txt)

    # T30: Proactive Event Triggers (`INV_T01` mixed pricing & stale run event dispatch)
    def test_30_proactive_triggers_and_stale_dispatch(self):
        run = run_inventory_normalization(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        disp = dispatch_inventory_event(event_type="TP_RULE_UPDATED", period="2025-12", actor=self.fc_global, db_path=self.db_path)
        self.assertGreaterEqual(disp["stale_runs_marked"], 1)
        trgs = evaluate_all_business_triggers(actor=self.fc_global, period="2025-12", db_path=self.db_path)
        codes = {t["trigger_code"] for t in trgs["triggers"]}
        self.assertIn("INV_T01_MIXED_PRICING_MATERIAL", codes)
        # GET overview remains strictly read-only and preserves stale_flag=1 without auto-running
        ov = get_inventory_workspace_overview(actor=self.fc_global, period="2025-12", country="ALL", db_path=self.db_path)
        self.assertTrue(ov["latest_run"]["stale_flag"])

    # T31: 4 Typed Inventory Agents & RBAC Tool Execution
    def test_31_inventory_ai_agents_and_tools(self):
        t1 = execute_rbac_tool("tool_inv_workspace_status", {"period": "2025-12", "country": "ALL"}, actor=self.fc_global, db_path=self.db_path)
        t2 = execute_rbac_tool("tool_inv_material_deep_dive", {"ipc": "DEMO-RM-025", "period": "2025-12"}, actor=self.fc_global, db_path=self.db_path)
        t3 = execute_rbac_tool("tool_inv_git_investigation", {"period": "2025-11"}, actor=self.fc_global, db_path=self.db_path)
        t4 = execute_rbac_tool("tool_inv_exposure_outlook", {"period": "2025-12"}, actor=self.fc_global, db_path=self.db_path)
        for t in (t1, t2, t3, t4):
            self.assertEqual(t["status"], "OK")
        orch = orchestrate_ai_intelligence(
            actor=self.fc_global,
            question="Why does mixed old and new pricing create a FIFO vs weighted average inventory spread on DEMO-RM-025, and when will it hit future COGS?",
            period="2025-12",
            active_page="inventory",
            db_path=self.db_path,
        )
        self.assertIn("Inventory & Cost-Layer Intelligence Agent", orch["specialist_routed"])
        self.assertTrue(any(r["status"] == "OK" for r in orch["tool_results"]))

    # T32: Full FastAPI REST Round-Trip for Inventory Workspace Endpoints
    def test_32_rest_api_endpoints_roundtrip(self):
        tok = self.client.post("/api/v1/auth/demo-login", json={"user_id": "cfo.global"}).json()["session_token"]
        h = {"Authorization": f"Bearer {tok}"}
        self.assertEqual(self.client.get("/api/v1/inventory-workspace/overview?period=2025-12&country=ALL", headers=h).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/inventory-workspace/materials/DEMO-RM-025/details?period=2025-12", headers=h).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/inventory-workspace/outlook?period=2025-12&country=ALL", headers=h).status_code, 200)
        w = self.client.post(
            "/api/v1/inventory-workspace/outlook/what-if",
            json={"period": "2025-12", "country": "ALL", "consumption_multiplier": 1.25},
            headers=h,
        )
        self.assertEqual(w.status_code, 200)
        self.assertTrue(w.json()["simulated"])
        exp = self.client.get("/api/v1/inventory-workspace/export?period=2025-12&country=ALL", headers=h)
        self.assertEqual(exp.status_code, 200)


if __name__ == "__main__":
    unittest.main()
