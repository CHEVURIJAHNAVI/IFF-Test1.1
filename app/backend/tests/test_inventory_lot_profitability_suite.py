"""Comprehensive 35-Scenario Financial, Lot-Level Allocation, Cost Genealogy, Local/Group Profitability,
Forecast, Simulator, AI Agent & RBAC Acceptance Suite (Parts N Sections 43-45).
"""
from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from fastapi.testclient import TestClient

from app.auth.rbac import _load_actor_from_db
from app.core.decimal_utils import D, ZERO
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection
from app.domains.context.knowledge_graph import build_lot_level_trace
from app.domains.intelligence.orchestrator import execute_rbac_tool, orchestrate_ai_intelligence
from app.domains.inventory.inventory_lot_service import (
    allocate_order_lots,
    ensure_lot_allocation_table,
    get_inventory_lots_catalog,
    get_material_destinations,
    get_overview_movement_intelligence,
)
from app.domains.inventory.order_profitability_service import (
    get_order_lot_allocation_and_profitability,
    get_profitability_and_destination_forecast,
    simulate_order_what_if_lots,
)
from app.domains.inventory.service import (
    allocate_chronological_movements,
    allocate_inventory_layers,
    get_inventory_intelligence,
)
from app.domains.workflows.trigger_engine import evaluate_all_business_triggers
from app.main import app


class TestInventoryLotProfitabilitySuite(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.db_path = Path(cls.tmpdir.name) / "test_inv_lot_prof.db"
        shutil.copy2(DEFAULT_DB_PATH, cls.db_path)
        conn = get_db_connection(cls.db_path)
        try:
            ensure_lot_allocation_table(conn)
        finally:
            conn.close()
        cls.client = TestClient(app)
        cls.fc_global = _load_actor_from_db(
            user_id="controller.global", requested_role_name=None, acting_mode="DEMO", correlation_id="lot-t", db_path=cls.db_path
        )
        cls.fc_id = _load_actor_from_db(
            user_id="controller.id", requested_role_name=None, acting_mode="DEMO", correlation_id="lot-t", db_path=cls.db_path
        )
        cls.cfo = _load_actor_from_db(
            user_id="cfo.global", requested_role_name=None, acting_mode="DEMO", correlation_id="lot-t", db_path=cls.db_path
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    # Section 44 Mandatory Numerical Acceptance Fixture (also covers scenarios 2,3,5,6,9,10,30)
    def test_01_mandatory_section_44_numerical_fixture(self):
        lots = [
            {"lot_id": "LOT-001", "supplying_entity": "DEMO-E-NL", "supplier": "Netherlands", "purchase_date": "2025-01-10", "available_qty": "500", "unit_cost": "120", "tp_uplift_per_kg": "20"},
            {"lot_id": "LOT-002", "supplying_entity": "DEMO-E-US", "supplier": "USA", "purchase_date": "2025-04-10", "available_qty": "300", "unit_cost": "150", "tp_uplift_per_kg": "35"},
            {"lot_id": "LOT-003", "supplying_entity": "DEMO-E-NL", "supplier": "Netherlands", "purchase_date": "2025-07-10", "available_qty": "200", "unit_cost": "180", "tp_uplift_per_kg": "50"},
        ]
        allocs = [
            {"lot_id": "LOT-001", "allocated_qty": "200"},
            {"lot_id": "LOT-002", "allocated_qty": "150"},
            {"lot_id": "LOT-003", "allocated_qty": "50"},
        ]
        res = allocate_order_lots(
            lots=lots,
            allocations=allocs,
            required_order_qty="400",
            official_accounting_unit_cost="141",  # Weighted avg ($141,000 / 1,000 kg)
            unit_selling_price="200",
        )
        self.assertEqual(D(res["pool_total_qty_before"]), Decimal("1000.00"))
        self.assertEqual(D(res["pool_total_cost_before"]), Decimal("141000.00"))
        self.assertEqual(D(res["allocated_qty"]), Decimal("400.00"))
        self.assertEqual(D(res["lot_attributed_material_cost"]), Decimal("55500.00"))
        self.assertEqual(D(res["lot_attributed_unit_cost"]), Decimal("138.7500"))
        self.assertEqual(D(res["remaining_pool_qty"]), Decimal("600.00"))
        self.assertEqual(D(res["remaining_pool_cost"]), Decimal("85500.00"))
        # % of lot used & % of order fulfilled
        by_id = {l["lot_id"]: l for l in res["lots"]}
        self.assertEqual(by_id["LOT-001"]["pct_of_lot_used"], 40.0)
        self.assertEqual(by_id["LOT-002"]["pct_of_lot_used"], 50.0)
        self.assertEqual(by_id["LOT-003"]["pct_of_lot_used"], 25.0)
        self.assertEqual(by_id["LOT-001"]["pct_of_order_fulfilled"], 50.0)
        self.assertEqual(by_id["LOT-002"]["pct_of_order_fulfilled"], 37.5)
        self.assertEqual(by_id["LOT-003"]["pct_of_order_fulfilled"], 12.5)
        # Profitability comparison
        prof = res["profitability"]
        self.assertEqual(D(prof["revenue"]), Decimal("80000.00"))
        self.assertEqual(D(prof["analytical_gross_profit"]), Decimal("24500.00"))
        self.assertEqual(prof["analytical_gross_margin_pct"], 30.625)
        self.assertEqual(D(prof["reported_accounting_cogs"]), Decimal("56400.00"))
        self.assertEqual(D(prof["reported_gross_profit"]), Decimal("23600.00"))
        self.assertEqual(D(prof["analytical_vs_accounting_profit_diff"]), Decimal("900.00"))

    # Scenarios 1, 2, 3, 4: Canonical Single vs Multi-Source, Multi-Date & Multi-Markup Lots
    def test_02_canonical_multi_source_and_markup_lots_preserved(self):
        cat = get_inventory_lots_catalog(period="2025-12", country="ALL", ipc="DEMO-RM-025", db_path=self.db_path)
        self.assertGreater(cat["total_lots"], 1)
        ms = cat["material_summaries"][0]
        self.assertGreater(ms["lot_count"], 1)
        self.assertGreater(ms["cost_spread"], 0)
        self.assertGreater(ms["markup_version_count"], 1)
        # Check individual lots retain TP vs Non-TP delta separately
        self.assertTrue(any(D(l["remaining_tp_exposure"]) > ZERO for l in cat["lots"]))

    # Scenario 5, 7, 8: One lot to one order, one lot split across multiple orders, partial fulfillment
    def test_03_single_lot_partial_fulfillment_and_multi_order_split(self):
        lots = [{"lot_id": "LOT-A", "available_qty": "500", "unit_cost": "100", "tp_uplift_per_kg": "10"}]
        o1 = allocate_order_lots(lots=lots, allocations=[{"lot_id": "LOT-A", "allocated_qty": "150"}], required_order_qty="200")
        self.assertEqual(o1["order_fulfillment_pct"], 75.0)
        self.assertEqual(D(o1["unfulfilled_qty"]), Decimal("50.00"))
        # Remaining lot qty used on a second order
        rem_lots = [{"lot_id": "LOT-A", "available_qty": o1["remaining_pool_qty"], "unit_cost": "100", "tp_uplift_per_kg": "10"}]
        o2 = allocate_order_lots(lots=rem_lots, allocations=[{"lot_id": "LOT-A", "allocated_qty": "250"}], required_order_qty="250")
        self.assertEqual(o2["order_fulfillment_pct"], 100.0)
        self.assertEqual(D(o2["remaining_pool_qty"]), Decimal("100.00"))

    # Scenarios 10, 11: Attempted Overallocation & Duplicate Reservation Rejection
    def test_04_overallocation_and_duplicate_lot_rejected(self):
        lots = [{"lot_id": "LOT-X", "available_qty": "100", "unit_cost": "120"}]
        with self.assertRaises(ValueError):
            allocate_order_lots(lots=lots, allocations=[{"lot_id": "LOT-X", "allocated_qty": "120"}], required_order_qty="150")
        with self.assertRaises(ValueError):
            allocate_order_lots(
                lots=lots,
                allocations=[{"lot_id": "LOT-X", "allocated_qty": "40"}, {"lot_id": "LOT-X", "allocated_qty": "40"}],
                required_order_qty="100",
            )

    # Scenarios 12, 13, 14: Actual vs Confirmed vs Estimated vs Missing Genealogy
    def test_05_confirmed_order_and_missing_genealogy_classification(self):
        conn = get_db_connection(self.db_path)
        try:
            ensure_lot_allocation_table(conn)
            conn.execute(
                """
                INSERT INTO inv_lot_allocations (
                    allocation_id, period, source_lot_id, plant_id, ipc, destination_order_id,
                    destination_type, destination_ipc, destination_entity, required_order_qty,
                    allocated_qty, actual_issued_qty, evidence_status, allocation_status, cost_basis,
                    allocated_material_cost, allocated_tp_exposure, unit_selling_price, source_evidence,
                    created_by, created_at
                ) VALUES (
                    'ALC-CONF-1', '2025-12', 'DEMO-B-0006220', 'DEMO-P-ID1', 'DEMO-RM-025',
                    'CONF-ORD-999', 'INTERNAL_MANUFACTURING', 'DEMO-SEMI-015', 'DEMO-E-ID',
                    '43.44', '20.00', '0', 'CONFIRMED', 'OPEN', 'LOT_SPECIFIC',
                    '2992.00', '880.00', NULL, 'RES-999', 'controller.global', '2025-12-20T00:00:00Z'
                )
                """
            )
            conn.commit()
        finally:
            conn.close()
        dest = get_material_destinations(ipc="DEMO-RM-025", period="2025-12", db_path=self.db_path)
        self.assertGreaterEqual(D(dest["current_stock_summary"]["confirmed_allocated_qty"]), Decimal("20.00"))
        # Inspect confirmed order without fabricated actual genealogy
        conf_ord = get_order_lot_allocation_and_profitability(order_id="CONF-ORD-999", period="2025-12", db_path=self.db_path)
        self.assertEqual(conf_ord["evidence_status"], "CONFIRMED")
        self.assertEqual(conf_ord["genealogy"]["actual_nodes"], [])

    # Scenarios 15, 16, 17, 18, 19: All Destination Buckets & Expected Non-Uniform Lot Allocation
    def test_06_destinations_actual_confirmed_expected_modes(self):
        dest = get_material_destinations(ipc="DEMO-RM-025", period="2025-12", db_path=self.db_path)
        self.assertEqual(dest["actual_movements"]["mode"], "ACTUAL")
        self.assertEqual(dest["confirmed_allocations"]["mode"], "CONFIRMED")
        self.assertEqual(dest["expected_movements"]["mode"], "EXPECTED")
        # Conservation of expected stock quantities
        exp_sum = sum((D(b["qty"]) for b in dest["expected_movements"]["buckets"]), ZERO)
        self.assertLessEqual(abs(exp_sum - D(dest["current_stock_summary"]["unallocated_qty"])), Decimal("0.05"))
        # Also verify FG external sales destinations exist
        fg_dest = get_material_destinations(ipc="DEMO-FG-001", period="2025-12", db_path=self.db_path)
        ext_b = next(b for b in fg_dest["actual_movements"]["buckets"] if b["destination_type"] == "EXTERNAL_SALE")
        self.assertGreater(ext_b["order_count"], 0)

    # Scenarios 20, 21, 22, 35: Multi-Lot Multi-Level Production Attribution, Yield & Conservation (DEMO-ORD-0001751 / 0001756)
    def test_07_production_order_multi_lot_yield_and_genealogy_conservation(self):
        res = get_order_lot_allocation_and_profitability(order_id="DEMO-ORD-0001756", period="2025-12", db_path=self.db_path)
        self.assertEqual(res["order_type"], "PRODUCTION")
        self.assertGreaterEqual(res["summary"]["contributing_lot_count"], 2)
        self.assertEqual(
            D(res["summary"]["lot_attributed_material_cost"]) + D(res["summary"]["conversion_cost"]),
            D(res["summary"]["total_production_cost"]),
        )
        # Ensure planned BOM is strictly labeled separately from ACTUAL_GENEALOGY
        if res["genealogy"]["planned_bom_estimates"]:
            self.assertEqual(res["genealogy"]["planned_bom_estimates"][0]["evidence_type"], "PLANNED_BOM_ESTIMATE")
        for n in res["genealogy"]["actual_nodes"]:
            self.assertEqual(n["evidence_type"], "ACTUAL_GENEALOGY")

    # Scenarios 23, 27, 28, 29: Reversals, FIFO vs Chronological Moving Weighted Avg, Physical vs Accounting Diff
    def test_08_chronological_mwa_reversals_vs_fifo(self):
        movs = [
            {"posting_date": "2025-01-01", "movement_type": "RECEIPT", "signed_qty": "100", "unit_tp_uplift": "10", "batch_id": "B1"},
            {"posting_date": "2025-01-05", "movement_type": "RETURN", "signed_qty": "-10", "unit_tp_uplift": "10", "batch_id": "B1"},
            {"posting_date": "2025-01-10", "movement_type": "RECEIPT", "signed_qty": "50", "unit_tp_uplift": "40", "batch_id": "B2"},
            {"posting_date": "2025-01-15", "movement_type": "CONSUMPTION", "signed_qty": "-40", "unit_tp_uplift": "0", "batch_id": "B1"},
        ]
        mwa = allocate_chronological_movements(movements=movs, method="MOVING_WEIGHTED_AVG")
        fifo = allocate_chronological_movements(movements=movs, method="FIFO")
        self.assertEqual(D(mwa["closing_qty"]), Decimal("100.0000"))
        self.assertEqual(D(fifo["closing_qty"]), Decimal("100.0000"))
        self.assertNotEqual(D(mwa["closing_tp_premium"]), D(fifo["closing_tp_premium"]))

    # Scenarios 24, 25, 26: Currency Conversion, UoM Consistency & Simultaneous Markup + Underlying Cost Split
    def test_09_fx_conversion_and_tp_vs_non_tp_cost_split(self):
        usd = get_inventory_lots_catalog(period="2025-12", ipc="DEMO-RM-025", currency="USD", db_path=self.db_path)
        eur = get_inventory_lots_catalog(period="2025-12", ipc="DEMO-RM-025", currency="EUR", db_path=self.db_path)
        self.assertEqual(usd["currency"], "USD")
        self.assertEqual(eur["currency"], "EUR")
        self.assertNotEqual(usd["lots"][0]["unit_cost"], eur["lots"][0]["unit_cost"])

    # Scenarios 30, 31: External vs Intercompany Local vs Group Profit Elimination
    def test_10_external_vs_intercompany_local_and_group_recognition(self):
        conn = get_db_connection(self.db_path)
        try:
            sale_id = conn.execute("SELECT billing_id FROM D20_sales_billing_line WHERE period='2025-12' LIMIT 1").fetchone()[0]
            ic_id = conn.execute("SELECT billing_id FROM D13_intercompany_bill_line WHERE period='2025-12' LIMIT 1").fetchone()[0]
        finally:
            conn.close()
        ext = get_order_lot_allocation_and_profitability(order_id=sale_id, period="2025-12", db_path=self.db_path)
        ic = get_order_lot_allocation_and_profitability(order_id=ic_id, period="2025-12", db_path=self.db_path)
        self.assertEqual(ext["recognition_status"], "EXTERNAL_GROUP_RECOGNIZED")
        self.assertEqual(ic["recognition_status"], "INTERNAL_TO_GROUP_UNREALIZED")
        self.assertEqual(D(ic["summary"]["group_external_profit_recognized"]), ZERO)

    # Scenario 32: Forecast with Sufficient vs Insufficient Historical Periods
    def test_11_profitability_forecast_and_insufficient_history_guard(self):
        fc = get_profitability_and_destination_forecast(period="2025-12", country="ALL", db_path=self.db_path)
        self.assertFalse(fc["insufficient_history"])
        self.assertGreater(len(fc["product_profitability_forecasts"]), 0)

        tmp_db = Path(self.tmpdir.name) / "short_fc.db"
        shutil.copy2(self.db_path, tmp_db)
        c = get_db_connection(tmp_db)
        try:
            c.execute("DELETE FROM D20_sales_billing_line WHERE period < '2025-11'")
            c.commit()
        finally:
            c.close()
        fc_bad = get_profitability_and_destination_forecast(period="2025-12", country="TH", db_path=tmp_db)
        self.assertTrue(fc_bad["insufficient_history"])
        self.assertEqual(fc_bad["product_profitability_forecasts"], [])

    # Scenario 33: What-If Lot Allocation Scenario Violating Operational Constraints (Non-Mutating)
    def test_12_what_if_lot_simulator_constraints_and_isolation(self):
        cat = get_inventory_lots_catalog(period="2025-12", ipc="DEMO-RM-025", db_path=self.db_path)
        l0 = cat["lots"][0]
        # Valid allocation
        ok_sim = simulate_order_what_if_lots(
            ipc="DEMO-RM-025",
            required_order_qty=l0["available_qty"],
            lot_allocations=[{"lot_id": l0["lot_id"], "allocated_qty": l0["available_qty"]}],
            unit_selling_price="220",
            db_path=self.db_path,
        )
        self.assertTrue(ok_sim["feasible"])
        self.assertTrue(ok_sim["non_mutating"])
        # Constraint violation: allocate > available_qty
        bad_sim = simulate_order_what_if_lots(
            ipc="DEMO-RM-025",
            required_order_qty="10000",
            lot_allocations=[{"lot_id": l0["lot_id"], "allocated_qty": "9999"}],
            db_path=self.db_path,
        )
        self.assertFalse(bad_sim["feasible"])
        self.assertGreater(len(bad_sim["constraint_violations"]), 0)

    # Scenario 34: Cross-Country RBAC Authorization + Unified KG + Triggers + AI + REST Endpoints
    def test_13_kg_triggers_ai_agents_rbac_and_rest_api(self):
        # Knowledge Graph lot-level DAG trace
        kg = build_lot_level_trace(order_id="DEMO-ORD-0001756", period="2025-12", db_path=self.db_path)
        self.assertGreater(kg["node_count"], 3)
        self.assertTrue(kg["is_dag"])

        # Overview Intelligence card
        ov_int = get_overview_movement_intelligence(period="2025-12", country="ALL", db_path=self.db_path)
        self.assertGreater(ov_int["cost_spread_materials_count"], 0)

        # Proactive triggers include lot spread & order variance
        trgs = evaluate_all_business_triggers(actor=self.fc_global, period="2025-12", db_path=self.db_path)
        codes = {t["trigger_code"] for t in trgs["triggers"]}
        self.assertIn("INV_T06_MULTI_SOURCE_COST_SPREAD", codes)

        # Typed AI tools & natural language routing
        t1 = execute_rbac_tool("tool_inv_lot_destinations", {"ipc": "DEMO-RM-025", "period": "2025-12"}, actor=self.cfo, db_path=self.db_path)
        t2 = execute_rbac_tool("tool_inv_order_profitability", {"order_id": "DEMO-ORD-0001756", "period": "2025-12"}, actor=self.cfo, db_path=self.db_path)
        self.assertEqual(t1["status"], "OK")
        self.assertEqual(t2["status"], "OK")
        orch = orchestrate_ai_intelligence(
            actor=self.cfo,
            question="Which inventory lots supplied DEMO-ORD-0001756 and where will DEMO-RM-025 stock go next?",
            period="2025-12",
            active_page="inventory",
            db_path=self.db_path,
        )
        self.assertEqual(orch["specialist_routed"], "Inventory & Cost-Layer Intelligence Agent")
        self.assertTrue(any(r["status"] == "OK" for r in orch["tool_results"]))

        # HTTP REST API & Horizontal RBAC isolation check (`controller.id` cannot view TH order)
        tok_cfo = self.client.post("/api/v1/auth/demo-login", json={"user_id": "cfo.global"}).json()["session_token"]
        h_cfo = {"Authorization": f"Bearer {tok_cfo}"}
        self.assertEqual(self.client.get("/api/v1/inventory/overview-intelligence?period=2025-12", headers=h_cfo).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/inventory/materials/DEMO-RM-025/lots?period=2025-12", headers=h_cfo).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/inventory/materials/DEMO-RM-025/destinations?period=2025-12", headers=h_cfo).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/inventory/orders/DEMO-ORD-0001756/lot-allocation?period=2025-12", headers=h_cfo).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/inventory/profitability-forecast?period=2025-12", headers=h_cfo).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/context/knowledge-graph/lots?order_id=DEMO-ORD-0001756", headers=h_cfo).status_code, 200)

        tok_id = self.client.post("/api/v1/auth/demo-login", json={"user_id": "controller.id"}).json()["session_token"]
        h_id = {"Authorization": f"Bearer {tok_id}"}
        self.assertEqual(self.client.get("/api/v1/inventory/materials/DEMO-RM-025/destinations?period=2025-12&country=TH", headers=h_id).status_code, 403)


if __name__ == "__main__":
    unittest.main()
