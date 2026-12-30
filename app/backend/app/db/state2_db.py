"""SQLite persistence and CSV ingestion layer for IFF_UC02_State2_Synthetic_Data."""

from __future__ import annotations

import csv
import json
import os
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE_ROOT = PROJECT_ROOT.parent

DEFAULT_STATE2_ROOT = Path(
    os.environ.get("UC02_STATE2_DATA_ROOT")
    or os.environ.get("STATE2_DATA_ROOT")
    or str(WORKSPACE_ROOT / "IFF_UC02_State2_Synthetic_Data")
).resolve()

DEFAULT_DB_PATH = Path(
    os.environ.get(
        "UC02_STATE2_DB_PATH",
        str(PROJECT_ROOT / "data" / "uc02_state2.db"),
    )
).resolve()

# Hot indexes created after bulk CSV load for fast multi-period / multi-entity queries
TABLE_INDEXES: Dict[str, List[List[str]]] = {
    "D01_manufacturing_variance": [["period"], ["plant_id"], ["ipc"], ["variance_type"], ["order_id"]],
    "D02_gl_variance": [["period"], ["company_code"]],
    "D03_process_order_component": [["order_id"], ["plant_id"], ["output_ipc"], ["component_ipc"]],
    "D04_purchase_price_history": [["ipc"], ["buyer_plant"], ["po_id"]],
    "D06_bom_edge": [["parent_ipc"], ["child_ipc"], ["plant_id"]],
    "D08_stock_on_hand": [["period"], ["plant_id"], ["ipc"], ["batch_id"]],
    "D09_goods_in_transit": [["period"], ["from_plant"], ["to_plant"], ["ipc"]],
    "D12_tp_markup_version": [["ipc"], ["seller_entity"], ["buyer_entity"], ["markup_version_id"]],
    "D13_intercompany_bill_line": [["period"], ["seller_entity"], ["buyer_entity"], ["ipc"]],
    "D14_product_flow_evidence": [["period"], ["root_rm_ipc"], ["semi_ipc"], ["fg_ipc"], ["origin_plant"], ["production_plant"]],
    "D15_material_plant_master": [["ipc"], ["plant_id"], ["material_type"]],
    "D16_organization_master": [["entity_id"], ["plant_id"], ["country"]],
    "D17_partner_master": [["entity_id"], ["partner_id"]],
    "D19_baseline_price": [["ipc"], ["seller_entity"], ["buyer_entity"]],
    "D20_sales_billing_line": [["period"], ["entity_id"], ["fg_ipc"]],
    "D22_inventory_movement": [["period"], ["plant_id"], ["ipc"], ["batch_id"]],
    "D23_financial_reporting": [["period"], ["entity_id"], ["line_code"]],
    "D26_tax_tariff_assumption": [["jurisdiction"], ["tax_type"], ["lane_id"]],
    "D27_demand_plan": [["period"], ["destination_country"], ["fg_ipc"]],
    "D28_supply_constraint": [["period"], ["from_plant"], ["to_plant"], ["ipc"]],
    "D29_finance_parallel_result": [["period"], ["entity_id"], ["component"]],
    "D30_close_calendar": [["period"], ["entity_id"], ["milestone"]],
    "D31_audit_event": [["run_id"]],
    "E03_run_manifest": [["period"], ["run_id"]],
    "E04_normalization_ledger": [["period"], ["entity_id"], ["component"], ["ipc"], ["revision_id"]],
    "E05_lineage_evidence": [["result_id"], ["lineage_id"]],
    "E07_phase_decision": [["entity_id"], ["scope_ipc"], ["month"]],
    "X_batch_master": [["batch_id"], ["ipc"], ["plant_id"]],
    "X_batch_tp_cost_slice": [["batch_id"], ["markup_version_id"]],
    "X_group_consolidation": [["period"]],
    "X_inventory_aging": [["period"], ["plant_id"], ["ipc"]],
}


def _infer_sqlite_type(col_name: str, sample_values: List[str]) -> str:
    """Infer REAL / INTEGER / TEXT safely while preserving code/ID strings."""
    lower = col_name.lower()
    if any(
        tok in lower
        for tok in (
            "_id",
            "ipc",
            "period",
            "date",
            "code",
            "org",
            "currency",
            "uom",
            "status",
            "country",
            "entity",
            "plant",
            "hash",
            "version",
            "line_no",
        )
    ) and lower not in ("lead_days", "row_count", "canonical_row_number"):
        return "TEXT"

    non_empty = [v.strip() for v in sample_values if v is not None and v.strip() != ""]
    if not non_empty:
        return "TEXT"

    if lower in ("lead_days", "row_count", "canonical_row_number"):
        try:
            for v in non_empty[:50]:
                int(v)
            return "INTEGER"
        except ValueError:
            return "TEXT"

    numeric_hints = (
        "qty",
        "quantity",
        "amount",
        "cost",
        "price",
        "rate",
        "markup",
        "fraction",
        "profit",
        "revenue",
        "debit",
        "credit",
        "value",
        "share",
        "days",
        "confidence",
        "factor",
        "uplift",
        "cogs",
        "duty",
        "freight",
        "difference",
        "elimination",
        "per_base",
        "per_kg",
        "per_unit",
        "margin",
    )
    if any(h in lower for h in numeric_hints):
        try:
            for v in non_empty[:50]:
                float(v)
            return "REAL"
        except ValueError:
            return "TEXT"
    return "TEXT"


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _ensure_session_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS _meta_tables (
            table_name TEXT PRIMARY KEY,
            table_id TEXT,
            logical_name TEXT,
            csv_filename TEXT,
            row_count INTEGER,
            sha256 TEXT,
            dataset_category TEXT
        );

        CREATE TABLE IF NOT EXISTS _meta_validation (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            check_name TEXT,
            status TEXT,
            detail TEXT
        );

        CREATE TABLE IF NOT EXISTS _meta_manifest (
            key TEXT PRIMARY KEY,
            value TEXT
        );

        CREATE TABLE IF NOT EXISTS _ui_runs (
            run_id TEXT PRIMARY KEY,
            period TEXT,
            org TEXT,
            status TEXT,
            remark TEXT,
            created_at TEXT
        );

        CREATE TABLE IF NOT EXISTS _ui_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period TEXT,
            author TEXT,
            role TEXT,
            created_at TEXT,
            comment_text TEXT
        );

        CREATE TABLE IF NOT EXISTS _ui_audit_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period TEXT,
            created_at TEXT,
            message TEXT
        );

        CREATE TABLE IF NOT EXISTS _ui_revision_overrides (
            markup_version_id TEXT PRIMARY KEY,
            approval_status TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS _ui_exception_state (
            period TEXT PRIMARY KEY,
            resolved INTEGER DEFAULT 0,
            report_approved INTEGER DEFAULT 0,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS _bg_jobs (
            job_id TEXT PRIMARY KEY,
            job_type TEXT NOT NULL,
            status TEXT NOT NULL,
            progress_pct INTEGER DEFAULT 0,
            current_step TEXT,
            payload_json TEXT,
            result_json TEXT,
            error_text TEXT,
            submitted_by TEXT,
            created_at TEXT,
            updated_at TEXT
        );

        CREATE TABLE IF NOT EXISTS raw_snapshots (
            snapshot_id TEXT PRIMARY KEY,
            dataset_name TEXT NOT NULL,
            file_checksum TEXT NOT NULL,
            import_mode TEXT NOT NULL DEFAULT 'bulk',
            records_received INTEGER NOT NULL DEFAULT 0,
            records_valid INTEGER NOT NULL DEFAULT 0,
            records_rejected INTEGER NOT NULL DEFAULT 0,
            is_late_arriving INTEGER NOT NULL DEFAULT 0,
            parent_snapshot_id TEXT,
            source_system TEXT NOT NULL DEFAULT 'SYNTHETIC_CSV',
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE (dataset_name, file_checksum)
        );

        CREATE TABLE IF NOT EXISTS raw_quarantine (
            quarantine_id TEXT PRIMARY KEY,
            snapshot_id TEXT NOT NULL,
            dataset_name TEXT NOT NULL,
            row_number INTEGER NOT NULL,
            error_code TEXT NOT NULL,
            severity TEXT NOT NULL,
            detail TEXT NOT NULL,
            raw_payload_json TEXT NOT NULL,
            affected_process TEXT NOT NULL,
            owner_role TEXT NOT NULL,
            recommended_action TEXT NOT NULL,
            resolved INTEGER NOT NULL DEFAULT 0,
            resolved_by TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS canonical_tp_rules (
            rule_id TEXT PRIMARY KEY,
            precedence_level INTEGER NOT NULL,
            material_id TEXT,
            material_group TEXT,
            supplying_entity TEXT NOT NULL,
            receiving_entity TEXT NOT NULL,
            supplying_plant TEXT NOT NULL,
            receiving_plant TEXT NOT NULL,
            markup_pct TEXT NOT NULL,
            unit_price TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            effective_from TEXT NOT NULL,
            effective_to TEXT NOT NULL,
            approval_status TEXT NOT NULL,
            submitted_by TEXT NOT NULL,
            approved_by TEXT,
            rejection_reason TEXT,
            policy_version TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS semantic_terms (
            term_id TEXT PRIMARY KEY,
            term_name TEXT NOT NULL UNIQUE,
            definition TEXT NOT NULL,
            formula TEXT,
            owner_role TEXT NOT NULL,
            policy_clause_id TEXT
        );

        CREATE TABLE IF NOT EXISTS lineage_traces (
            trace_id TEXT PRIMARY KEY,
            direction TEXT NOT NULL,
            root_material_id TEXT NOT NULL,
            root_plant_id TEXT,
            period TEXT,
            node_count INTEGER NOT NULL,
            edge_count INTEGER NOT NULL,
            incomplete INTEGER NOT NULL DEFAULT 0,
            granularity TEXT NOT NULL,
            result_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS finance_runs (
            run_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            tp_event_id TEXT,
            run_mode TEXT NOT NULL,
            decomposition_mode TEXT NOT NULL,
            variance_basis TEXT NOT NULL,
            inventory_method TEXT NOT NULL,
            status TEXT NOT NULL,
            is_immutable INTEGER NOT NULL DEFAULT 0,
            policy_version TEXT NOT NULL,
            snapshot_id TEXT,
            submitted_by TEXT NOT NULL,
            approved_by TEXT,
            manifest_json TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        );

        CREATE TABLE IF NOT EXISTS finance_variance_results (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            period TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            plant_id TEXT NOT NULL,
            material_id TEXT NOT NULL,
            process_order_id TEXT NOT NULL,
            variance_category TEXT NOT NULL,
            amount TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            cost_component TEXT NOT NULL DEFAULT '0.00',
            markup_component TEXT NOT NULL DEFAULT '0.00',
            source_references_json TEXT NOT NULL,
            calculation_method TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS finance_cogs_results (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            period TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            plant_id TEXT NOT NULL,
            material_id TEXT NOT NULL,
            phase_applied TEXT NOT NULL,
            amount TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            quantity TEXT NOT NULL,
            uom TEXT NOT NULL,
            source_references_json TEXT NOT NULL,
            calculation_method TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS finance_inventory_layers (
            layer_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            period TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            plant_id TEXT NOT NULL,
            material_id TEXT NOT NULL,
            batch_id TEXT,
            layer_type TEXT NOT NULL,
            quantity TEXT NOT NULL,
            uom TEXT NOT NULL,
            unit_cost TEXT NOT NULL,
            tp_premium_amount TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD'
        );

        CREATE TABLE IF NOT EXISTS finance_country_bridge (
            id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            period TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            country TEXT NOT NULL,
            reported_ebit TEXT NOT NULL,
            tp_adjustment TEXT NOT NULL,
            external_duties TEXT NOT NULL DEFAULT '0.00',
            normalized_ebit TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD'
        );

        CREATE TABLE IF NOT EXISTS planning_scenarios (
            scenario_id TEXT PRIMARY KEY,
            scenario_name TEXT NOT NULL,
            is_state3_simulation INTEGER NOT NULL DEFAULT 1,
            route_name TEXT NOT NULL,
            revenue TEXT NOT NULL,
            mfg_cost TEXT NOT NULL,
            logistics_duties TEXT NOT NULL,
            tax_rate_pct TEXT NOT NULL,
            after_tax_profit TEXT NOT NULL,
            feasible INTEGER NOT NULL DEFAULT 1,
            constraint_notes TEXT,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_exceptions (
            exception_id TEXT PRIMARY KEY,
            run_id TEXT,
            period TEXT NOT NULL,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            title TEXT NOT NULL,
            detail TEXT NOT NULL,
            owner_role TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            resolution_note TEXT,
            resolved_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS audit_events (
            event_id TEXT PRIMARY KEY,
            correlation_id TEXT NOT NULL,
            run_id TEXT,
            actor_id TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            action TEXT NOT NULL,
            resource_type TEXT NOT NULL,
            resource_id TEXT NOT NULL,
            detail_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS config_policies (
            policy_key TEXT PRIMARY KEY,
            policy_value TEXT NOT NULL,
            description TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            updated_by TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS auth_users (
            user_id TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            email TEXT NOT NULL,
            title TEXT NOT NULL,
            department TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1,
            is_demo_account INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS auth_roles (
            role_id TEXT PRIMARY KEY,
            role_name TEXT NOT NULL UNIQUE,
            persona_key TEXT NOT NULL,
            description TEXT NOT NULL,
            approval_limit_usd TEXT NOT NULL DEFAULT '0.00',
            is_proposed_persona INTEGER NOT NULL DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS auth_permissions (
            permission_key TEXT PRIMARY KEY,
            domain TEXT NOT NULL,
            description TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS auth_role_permissions (
            role_id TEXT NOT NULL,
            permission_key TEXT NOT NULL,
            PRIMARY KEY (role_id, permission_key)
        );

        CREATE TABLE IF NOT EXISTS auth_user_roles (
            user_id TEXT NOT NULL,
            role_id TEXT NOT NULL,
            assigned_by TEXT NOT NULL,
            assigned_at TEXT NOT NULL,
            PRIMARY KEY (user_id, role_id)
        );

        CREATE TABLE IF NOT EXISTS auth_user_scopes (
            scope_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL UNIQUE,
            regions_json TEXT NOT NULL DEFAULT '["*"]',
            countries_json TEXT NOT NULL DEFAULT '["*"]',
            entity_ids_json TEXT NOT NULL DEFAULT '["*"]',
            plant_ids_json TEXT NOT NULL DEFAULT '["*"]',
            business_units_json TEXT NOT NULL DEFAULT '["*"]',
            period_from TEXT NOT NULL DEFAULT '2023-01',
            period_to TEXT NOT NULL DEFAULT '2026-12',
            max_sensitivity TEXT NOT NULL DEFAULT 'STANDARD',
            approval_limit_usd TEXT NOT NULL DEFAULT '0.00',
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS auth_sessions (
            session_token TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            active_role_id TEXT NOT NULL,
            acting_mode TEXT NOT NULL DEFAULT 'DEMO_PERSONA',
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS auth_access_requests (
            request_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            requested_role_id TEXT NOT NULL,
            requested_scope_json TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING',
            reviewed_by TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS auth_permission_changes (
            change_id TEXT PRIMARY KEY,
            actor_id TEXT NOT NULL,
            target_user_id TEXT NOT NULL,
            action TEXT NOT NULL,
            detail_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cross_role_workflows (
            workflow_id TEXT PRIMARY KEY,
            workflow_type TEXT NOT NULL,
            title TEXT NOT NULL,
            period TEXT NOT NULL,
            country TEXT,
            material_id TEXT,
            trigger_id TEXT,
            summary TEXT NOT NULL,
            quantified_impact_usd TEXT NOT NULL DEFAULT '0.00',
            status TEXT NOT NULL DEFAULT 'IN_REVIEW',
            current_owner_role TEXT NOT NULL,
            tax_validated INTEGER NOT NULL DEFAULT 0,
            tax_validated_by TEXT,
            tax_validated_at TEXT,
            finance_validated INTEGER NOT NULL DEFAULT 0,
            finance_validated_by TEXT,
            finance_validated_at TEXT,
            supply_chain_validated INTEGER NOT NULL DEFAULT 0,
            supply_chain_validated_by TEXT,
            supply_chain_validated_at TEXT,
            executive_decision TEXT,
            executive_decided_by TEXT,
            executive_decided_at TEXT,
            submitted_by TEXT NOT NULL,
            evidence_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cross_role_comments (
            comment_id TEXT PRIMARY KEY,
            workflow_id TEXT NOT NULL,
            actor_id TEXT NOT NULL,
            actor_name TEXT NOT NULL,
            actor_role TEXT NOT NULL,
            action TEXT NOT NULL,
            comment_text TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS mv_investigations (
            investigation_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            trigger_id TEXT,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            country TEXT NOT NULL DEFAULT 'ALL',
            entity_id TEXT NOT NULL DEFAULT 'ALL',
            plant_id TEXT NOT NULL DEFAULT 'ALL',
            status TEXT NOT NULL,
            confidence_level TEXT NOT NULL,
            summary_json TEXT NOT NULL,
            trace_graph_json TEXT NOT NULL,
            order_evidence_json TEXT NOT NULL,
            attribution_json TEXT NOT NULL,
            pricing_evidence_json TEXT NOT NULL,
            validation_json TEXT NOT NULL,
            recommended_actions_json TEXT NOT NULL,
            agent_trace_json TEXT NOT NULL,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            stale_flag INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS mv_anomaly_alerts (
            alert_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            order_id TEXT NOT NULL,
            component_ipc TEXT NOT NULL,
            output_ipc TEXT NOT NULL,
            plant_id TEXT NOT NULL,
            country TEXT NOT NULL,
            amount_usd TEXT NOT NULL,
            tp_amount_usd TEXT NOT NULL,
            non_tp_amount_usd TEXT NOT NULL,
            unexplained_usd TEXT NOT NULL,
            robust_z REAL NOT NULL,
            percentile_rank REAL NOT NULL,
            severity TEXT NOT NULL,
            drivers_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            investigation_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS mv_review_decisions (
            decision_id TEXT PRIMARY KEY,
            investigation_id TEXT NOT NULL,
            period TEXT NOT NULL,
            decision_type TEXT NOT NULL,
            comment TEXT NOT NULL,
            decided_by TEXT NOT NULL,
            decided_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cogs_country_phase_policies (
            policy_id TEXT PRIMARY KEY,
            country TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            active_phase TEXT NOT NULL,
            methodology_code TEXT NOT NULL,
            effective_from TEXT NOT NULL,
            effective_to TEXT NOT NULL DEFAULT '2027-12-31',
            tp_implementation_date TEXT NOT NULL,
            reference_period_start TEXT,
            reference_period_end TEXT,
            include_sold_intermediates INTEGER NOT NULL DEFAULT 0,
            old_stock_threshold_pct TEXT NOT NULL DEFAULT '0.15',
            stabilization_days INTEGER NOT NULL DEFAULT 30,
            policy_version TEXT NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'APPROVED',
            approved_by TEXT NOT NULL,
            approved_at TEXT NOT NULL,
            reason TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS cogs_normalization_runs (
            run_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            country TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            active_phase TEXT NOT NULL,
            methodology_code TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            status TEXT NOT NULL,
            progress_pct INTEGER NOT NULL DEFAULT 0,
            current_step TEXT NOT NULL DEFAULT 'Queued',
            stage_log_json TEXT NOT NULL DEFAULT '[]',
            reported_cogs TEXT,
            documented_adjustment TEXT,
            proposed_adjustment TEXT,
            normalized_cogs TEXT,
            unresolved_difference TEXT,
            eligibility_json TEXT NOT NULL DEFAULT '{}',
            readiness_json TEXT NOT NULL DEFAULT '{}',
            products_json TEXT NOT NULL DEFAULT '[]',
            materials_json TEXT NOT NULL DEFAULT '[]',
            exceptions_json TEXT NOT NULL DEFAULT '[]',
            reconciliation_json TEXT NOT NULL DEFAULT '{}',
            ai_findings_json TEXT NOT NULL DEFAULT '[]',
            source_data_timestamp TEXT NOT NULL,
            created_by TEXT NOT NULL,
            submitted_by TEXT,
            approved_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            stale_flag INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS cogs_phase_transition_requests (
            request_id TEXT PRIMARY KEY,
            country TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            current_phase TEXT NOT NULL,
            recommended_phase TEXT NOT NULL,
            proposed_effective_period TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'PENDING_APPROVAL',
            evidence_json TEXT NOT NULL DEFAULT '{}',
            reason TEXT NOT NULL,
            submitted_by TEXT NOT NULL,
            submitted_at TEXT NOT NULL,
            reviewed_by TEXT,
            reviewed_at TEXT,
            review_comment TEXT
        );

        CREATE TABLE IF NOT EXISTS inv_policy_config (
            policy_id TEXT PRIMARY KEY,
            country TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            approved_method TEXT NOT NULL DEFAULT 'FIFO',
            documented_method TEXT NOT NULL DEFAULT 'HISTORICAL_PRICE_PCT_DIFF',
            git_recognition_policy TEXT NOT NULL DEFAULT 'INCOTERM_OWNERSHIP_REQUIRED',
            slow_turnover_threshold_days INTEGER NOT NULL DEFAULT 90,
            effective_from TEXT NOT NULL,
            effective_to TEXT NOT NULL DEFAULT '2027-12-31',
            policy_version TEXT NOT NULL,
            approval_status TEXT NOT NULL DEFAULT 'APPROVED',
            approved_by TEXT NOT NULL,
            approved_at TEXT NOT NULL,
            reason TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS inv_normalization_runs (
            run_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            country TEXT NOT NULL,
            currency TEXT NOT NULL DEFAULT 'USD',
            approved_method TEXT NOT NULL DEFAULT 'FIFO',
            policy_version TEXT NOT NULL,
            status TEXT NOT NULL,
            progress_pct INTEGER NOT NULL DEFAULT 0,
            current_step TEXT NOT NULL DEFAULT 'Queued',
            stage_log_json TEXT NOT NULL DEFAULT '[]',
            soh_closing_value TEXT,
            git_closing_value TEXT,
            documented_tp_adjustment TEXT,
            cost_layer_tp_adjustment TEXT,
            soh_tp_reserve TEXT,
            git_tp_reserve TEXT,
            opening_tp_reserve TEXT,
            new_tp_additions TEXT,
            cogs_released_tp TEXT,
            transfer_price_impact_adjustment TEXT,
            unresolved_difference TEXT,
            categories_json TEXT NOT NULL DEFAULT '{}',
            roll_forward_json TEXT NOT NULL DEFAULT '{}',
            readiness_json TEXT NOT NULL DEFAULT '{}',
            soh_items_json TEXT NOT NULL DEFAULT '[]',
            git_items_json TEXT NOT NULL DEFAULT '[]',
            exceptions_json TEXT NOT NULL DEFAULT '[]',
            reconciliation_json TEXT NOT NULL DEFAULT '{}',
            ai_findings_json TEXT NOT NULL DEFAULT '[]',
            source_data_timestamp TEXT NOT NULL,
            created_by TEXT NOT NULL,
            submitted_by TEXT,
            approved_by TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            stale_flag INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS inv_exceptions_review (
            exception_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            country TEXT NOT NULL DEFAULT 'ALL',
            item_key TEXT NOT NULL,
            category TEXT NOT NULL,
            severity TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'OPEN',
            assigned_to TEXT,
            comment TEXT,
            updated_by TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS inv_lot_allocations (
            allocation_id TEXT PRIMARY KEY,
            period TEXT NOT NULL,
            source_lot_id TEXT NOT NULL,
            plant_id TEXT NOT NULL,
            ipc TEXT NOT NULL,
            destination_order_id TEXT NOT NULL,
            destination_type TEXT NOT NULL,
            destination_ipc TEXT,
            destination_entity TEXT,
            required_order_qty TEXT NOT NULL,
            allocated_qty TEXT NOT NULL,
            actual_issued_qty TEXT DEFAULT '0',
            evidence_status TEXT NOT NULL DEFAULT 'CONFIRMED',
            allocation_status TEXT NOT NULL DEFAULT 'OPEN',
            cost_basis TEXT NOT NULL DEFAULT 'LOT_SPECIFIC',
            allocated_material_cost TEXT NOT NULL,
            allocated_tp_exposure TEXT NOT NULL DEFAULT '0',
            unit_selling_price TEXT,
            source_evidence TEXT,
            created_by TEXT NOT NULL,
            created_at TEXT NOT NULL,
            UNIQUE(source_lot_id, destination_order_id, evidence_status)
        );
        """
    )
    from app.auth.seed import seed_rbac_tables

    seed_rbac_tables(conn)


def build_state2_database(
    state2_root: Path = DEFAULT_STATE2_ROOT,
    db_path: Path = DEFAULT_DB_PATH,
    force_rebuild: bool = False,
) -> Dict[str, Any]:
    """Ingest all 55 CSV tables, manifest, and validation report into SQLite."""
    csv_dir = state2_root / "data" / "csv"
    if not csv_dir.is_dir():
        raise FileNotFoundError(f"State 2 CSV directory not found: {csv_dir}")

    manifest_path = state2_root / "data" / "manifest.json"
    validation_v2_path = state2_root / "data" / "validation_v2_report.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}

    if db_path.exists() and not force_rebuild:
        try:
            with sqlite3.connect(str(db_path)) as check_conn:
                cnt = check_conn.execute("SELECT COUNT(*) FROM _meta_tables").fetchone()[0]
                if cnt >= 55:
                    # Auto-detect updated manifest/CSV checksums in folder
                    stored_shas = {
                        r[0]: r[1]
                        for r in check_conn.execute("SELECT csv_filename, sha256 FROM _meta_tables").fetchall()
                    }
                    manifest_tables = manifest.get("tables", [])
                    matches_manifest = (
                        bool(manifest_tables)
                        and len(manifest_tables) == len(stored_shas)
                        and all(stored_shas.get(t.get("csv")) == t.get("sha256") for t in manifest_tables)
                    )
                    if matches_manifest or not manifest_tables:
                        _ensure_session_tables(check_conn)
                        check_conn.commit()
                        return {"status": "existing", "db_path": str(db_path), "tables_loaded": cnt}
        except sqlite3.Error:
            pass

    db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = db_path.with_suffix(".db.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    validation_v2 = (
        json.loads(validation_v2_path.read_text(encoding="utf-8"))
        if validation_v2_path.exists()
        else {}
    )
    manifest_by_csv = {t["csv"]: t for t in manifest.get("tables", [])}

    conn = sqlite3.connect(str(tmp_path))
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = OFF;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        _ensure_session_tables(conn)

        csv_files = sorted(csv_dir.glob("*.csv"))
        total_rows = 0

        for csv_file in csv_files:
            table_name = csv_file.stem
            with csv_file.open("r", newline="", encoding="utf-8") as fh:
                reader = csv.reader(fh)
                headers = next(reader, [])
                if not headers:
                    continue
                sample_rows: List[List[str]] = []
                all_rows_iter = list(reader)
                sample_rows = all_rows_iter[:100]

            col_types: List[Tuple[str, str]] = []
            for idx, col in enumerate(headers):
                samples = [r[idx] for r in sample_rows if idx < len(r)]
                col_types.append((col, _infer_sqlite_type(col, samples)))

            cols_ddl = ", ".join(f"{_quote_ident(c)} {t}" for c, t in col_types)
            conn.execute(f"DROP TABLE IF EXISTS {_quote_ident(table_name)};")
            conn.execute(f"CREATE TABLE {_quote_ident(table_name)} ({cols_ddl});")

            placeholders = ", ".join("?" for _ in col_types)
            insert_sql = f"INSERT INTO {_quote_ident(table_name)} VALUES ({placeholders});"

            converted_batch: List[Tuple[Any, ...]] = []
            for raw_row in all_rows_iter:
                parsed: List[Any] = []
                for idx, (_, ctype) in enumerate(col_types):
                    val = raw_row[idx] if idx < len(raw_row) else ""
                    if ctype == "REAL":
                        parsed.append(float(val) if val != "" else None)
                    elif ctype == "INTEGER":
                        parsed.append(int(float(val)) if val != "" else None)
                    else:
                        parsed.append(val)
                converted_batch.append(tuple(parsed))
                if len(converted_batch) >= 5000:
                    conn.executemany(insert_sql, converted_batch)
                    converted_batch.clear()
            if converted_batch:
                conn.executemany(insert_sql, converted_batch)

            row_count = len(all_rows_iter)
            total_rows += row_count

            meta = manifest_by_csv.get(csv_file.name, {})
            prefix = table_name.split("_")[0]
            cat = "D-Series" if prefix.startswith("D") else "E-Series" if prefix.startswith("E") else "X-Series"
            conn.execute(
                """
                INSERT OR REPLACE INTO _meta_tables
                (table_name, table_id, logical_name, csv_filename, row_count, sha256, dataset_category)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    table_name,
                    meta.get("id", prefix),
                    meta.get("name", table_name),
                    csv_file.name,
                    row_count,
                    meta.get("sha256", ""),
                    cat,
                ),
            )

            # Create performance indexes
            for cols in TABLE_INDEXES.get(table_name, []):
                if all(c in headers for c in cols):
                    idx_name = f"idx_{table_name}_{'_'.join(cols)}"
                    cols_sql = ", ".join(_quote_ident(c) for c in cols)
                    conn.execute(
                        f"CREATE INDEX IF NOT EXISTS {_quote_ident(idx_name)} ON {_quote_ident(table_name)} ({cols_sql});"
                    )

        # Store validation checks
        conn.execute("DELETE FROM _meta_validation;")
        for chk in validation_v2.get("checks", []):
            conn.execute(
                "INSERT INTO _meta_validation (check_name, status, detail) VALUES (?, ?, ?);",
                (str(chk.get("check", "")), str(chk.get("status", "PASS")), str(chk.get("detail", ""))),
            )

        # Store manifest summary metadata
        conn.execute(
            "INSERT OR REPLACE INTO _meta_manifest (key, value) VALUES (?, ?);",
            ("manifest_json", json.dumps(manifest)),
        )
        conn.execute(
            "INSERT OR REPLACE INTO _meta_manifest (key, value) VALUES (?, ?);",
            ("validation_v2_summary", json.dumps({"passed": validation_v2.get("passed", 0), "failed": validation_v2.get("failed", 0)})),
        )

        conn.commit()
    finally:
        conn.close()

    if db_path.exists():
        db_path.unlink()
    tmp_path.replace(db_path)

    return {
        "status": "built",
        "db_path": str(db_path),
        "tables_loaded": len(csv_files),
        "total_rows": total_rows,
    }


_SCHEMA_ENSURED_PATHS: set[str] = set()


def get_db_connection(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Return a read/write SQLite connection configured with Row factory."""
    if not db_path.exists():
        build_state2_database(DEFAULT_STATE2_ROOT, db_path, force_rebuild=False)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    key = str(db_path.resolve())
    if key not in _SCHEMA_ENSURED_PATHS:
        _ensure_session_tables(conn)
        conn.commit()
        _SCHEMA_ENSURED_PATHS.add(key)
    return conn
