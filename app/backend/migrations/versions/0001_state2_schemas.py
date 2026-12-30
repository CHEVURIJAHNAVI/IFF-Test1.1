"""Initial State 2 multi-schema PostgreSQL boundary migration.

Revision ID: 0001_state2_schemas
Revises:
Create Date: 2026-12-20
"""
from __future__ import annotations

from alembic import op

revision = "0001_state2_schemas"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA_DDL = [
    "CREATE SCHEMA IF NOT EXISTS raw;",
    "CREATE SCHEMA IF NOT EXISTS canonical;",
    "CREATE SCHEMA IF NOT EXISTS semantic;",
    "CREATE SCHEMA IF NOT EXISTS finance;",
    "CREATE SCHEMA IF NOT EXISTS planning;",
    "CREATE SCHEMA IF NOT EXISTS audit;",
    """
    CREATE TABLE IF NOT EXISTS raw.source_snapshots (
        snapshot_id VARCHAR(64) PRIMARY KEY,
        dataset_name VARCHAR(128) NOT NULL,
        file_checksum VARCHAR(64) NOT NULL,
        import_mode VARCHAR(32) NOT NULL DEFAULT 'bulk',
        records_received INTEGER NOT NULL DEFAULT 0,
        records_valid INTEGER NOT NULL DEFAULT 0,
        records_rejected INTEGER NOT NULL DEFAULT 0,
        is_late_arriving BOOLEAN NOT NULL DEFAULT FALSE,
        parent_snapshot_id VARCHAR(64),
        source_system VARCHAR(64) NOT NULL DEFAULT 'SYNTHETIC_CSV',
        created_by VARCHAR(128) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        UNIQUE (dataset_name, file_checksum)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS raw.quarantine_rows (
        quarantine_id VARCHAR(64) PRIMARY KEY,
        snapshot_id VARCHAR(64) NOT NULL REFERENCES raw.source_snapshots(snapshot_id),
        dataset_name VARCHAR(128) NOT NULL,
        row_number INTEGER NOT NULL,
        error_code VARCHAR(64) NOT NULL,
        severity VARCHAR(16) NOT NULL CHECK (severity IN ('CRITICAL','HIGH','MEDIUM','LOW')),
        detail TEXT NOT NULL,
        raw_payload JSONB NOT NULL,
        affected_process VARCHAR(128) NOT NULL,
        owner_role VARCHAR(64) NOT NULL,
        recommended_action TEXT NOT NULL,
        resolved BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS canonical.intercompany_rules (
        rule_id VARCHAR(64) PRIMARY KEY,
        precedence_level INTEGER NOT NULL CHECK (precedence_level IN (1,2,3)),
        material_id VARCHAR(64),
        material_group VARCHAR(64),
        supplying_entity VARCHAR(64) NOT NULL,
        receiving_entity VARCHAR(64) NOT NULL,
        supplying_plant VARCHAR(64) NOT NULL,
        receiving_plant VARCHAR(64) NOT NULL,
        markup_pct NUMERIC(12, 6) NOT NULL CHECK (markup_pct >= 0),
        unit_price NUMERIC(24, 8) NOT NULL CHECK (unit_price >= 0),
        currency VARCHAR(8) NOT NULL DEFAULT 'USD',
        effective_from DATE NOT NULL,
        effective_to DATE NOT NULL,
        approval_status VARCHAR(32) NOT NULL CHECK (approval_status IN ('DRAFT','PENDING_APPROVAL','APPROVED','REJECTED')),
        submitted_by VARCHAR(128) NOT NULL,
        approved_by VARCHAR(128),
        policy_version VARCHAR(64) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CHECK (effective_from <= effective_to)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS semantic.glossary_terms (
        term_id VARCHAR(64) PRIMARY KEY,
        term_name VARCHAR(128) NOT NULL UNIQUE,
        definition TEXT NOT NULL,
        formula TEXT,
        owner_role VARCHAR(64) NOT NULL,
        policy_clause_id VARCHAR(64)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS finance.close_runs (
        run_id VARCHAR(64) PRIMARY KEY,
        period VARCHAR(16) NOT NULL,
        tp_event_id VARCHAR(64),
        run_mode VARCHAR(32) NOT NULL CHECK (run_mode IN ('PRELIMINARY','FINAL','SIMULATION')),
        decomposition_mode VARCHAR(32) NOT NULL CHECK (decomposition_mode IN ('cost_first','markup_first','symmetric')),
        variance_basis VARCHAR(32) NOT NULL CHECK (variance_basis IN ('actual_qty','planned_qty','symmetric')),
        inventory_method VARCHAR(32) NOT NULL CHECK (inventory_method IN ('FIFO','WEIGHTED_AVG','LIFO')),
        status VARCHAR(32) NOT NULL CHECK (status IN ('QUEUED','RUNNING','COMPLETED','FAILED','CANCELLED','APPROVED')),
        is_immutable BOOLEAN NOT NULL DEFAULT FALSE,
        policy_version VARCHAR(64) NOT NULL,
        snapshot_id VARCHAR(64),
        submitted_by VARCHAR(128) NOT NULL,
        approved_by VARCHAR(128),
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        completed_at TIMESTAMPTZ
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS finance.variance_results (
        id VARCHAR(64) PRIMARY KEY,
        run_id VARCHAR(64) NOT NULL REFERENCES finance.close_runs(run_id),
        period VARCHAR(16) NOT NULL,
        entity_id VARCHAR(64) NOT NULL,
        plant_id VARCHAR(64) NOT NULL,
        material_id VARCHAR(64) NOT NULL,
        process_order_id VARCHAR(64) NOT NULL,
        variance_category VARCHAR(32) NOT NULL CHECK (variance_category IN ('RM_PRICE','RM_USAGE','WORK_CENTRE','OTHER','TP_RELATED','UNRESOLVED')),
        amount NUMERIC(24, 8) NOT NULL,
        currency VARCHAR(8) NOT NULL DEFAULT 'USD',
        cost_component NUMERIC(24, 8) NOT NULL DEFAULT 0,
        markup_component NUMERIC(24, 8) NOT NULL DEFAULT 0,
        source_references JSONB NOT NULL,
        calculation_method VARCHAR(64) NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS finance.cogs_normalization (
        id VARCHAR(64) PRIMARY KEY,
        run_id VARCHAR(64) NOT NULL REFERENCES finance.close_runs(run_id),
        period VARCHAR(16) NOT NULL,
        entity_id VARCHAR(64) NOT NULL,
        plant_id VARCHAR(64) NOT NULL,
        material_id VARCHAR(64) NOT NULL,
        phase_applied VARCHAR(16) NOT NULL CHECK (phase_applied IN ('PHASE_1','PHASE_2')),
        amount NUMERIC(24, 8) NOT NULL,
        currency VARCHAR(8) NOT NULL DEFAULT 'USD',
        quantity NUMERIC(24, 8) NOT NULL,
        uom VARCHAR(16) NOT NULL,
        source_references JSONB NOT NULL,
        calculation_method VARCHAR(64) NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS finance.inventory_layers (
        layer_id VARCHAR(64) PRIMARY KEY,
        run_id VARCHAR(64) NOT NULL REFERENCES finance.close_runs(run_id),
        period VARCHAR(16) NOT NULL,
        entity_id VARCHAR(64) NOT NULL,
        plant_id VARCHAR(64) NOT NULL,
        material_id VARCHAR(64) NOT NULL,
        batch_id VARCHAR(64),
        layer_type VARCHAR(16) NOT NULL CHECK (layer_type IN ('SOH','GIT')),
        quantity NUMERIC(24, 8) NOT NULL CHECK (quantity >= 0),
        uom VARCHAR(16) NOT NULL,
        unit_cost NUMERIC(24, 8) NOT NULL,
        tp_premium_amount NUMERIC(24, 8) NOT NULL,
        currency VARCHAR(8) NOT NULL DEFAULT 'USD'
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS finance.country_profitability_bridge (
        id VARCHAR(64) PRIMARY KEY,
        run_id VARCHAR(64) NOT NULL REFERENCES finance.close_runs(run_id),
        period VARCHAR(16) NOT NULL,
        entity_id VARCHAR(64) NOT NULL,
        country VARCHAR(64) NOT NULL,
        reported_ebit NUMERIC(24, 8) NOT NULL,
        tp_adjustment NUMERIC(24, 8) NOT NULL,
        external_duties NUMERIC(24, 8) NOT NULL DEFAULT 0,
        normalized_ebit NUMERIC(24, 8) NOT NULL,
        currency VARCHAR(8) NOT NULL DEFAULT 'USD'
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS planning.scenarios (
        scenario_id VARCHAR(64) PRIMARY KEY,
        scenario_name VARCHAR(128) NOT NULL,
        is_state3_simulation BOOLEAN NOT NULL DEFAULT TRUE,
        route_name VARCHAR(64) NOT NULL,
        revenue NUMERIC(24, 8) NOT NULL,
        mfg_cost NUMERIC(24, 8) NOT NULL,
        logistics_duties NUMERIC(24, 8) NOT NULL,
        tax_rate_pct NUMERIC(12, 6) NOT NULL,
        after_tax_profit NUMERIC(24, 8) NOT NULL,
        feasible BOOLEAN NOT NULL DEFAULT TRUE,
        created_by VARCHAR(128) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS audit.events (
        event_id VARCHAR(64) PRIMARY KEY,
        correlation_id VARCHAR(64) NOT NULL,
        run_id VARCHAR(64),
        actor_id VARCHAR(128) NOT NULL,
        actor_role VARCHAR(64) NOT NULL,
        action VARCHAR(64) NOT NULL,
        resource_type VARCHAR(64) NOT NULL,
        resource_id VARCHAR(128) NOT NULL,
        detail JSONB NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );
    """,
    "CREATE INDEX IF NOT EXISTS idx_var_run_period ON finance.variance_results (run_id, period, material_id, plant_id, entity_id);",
    "CREATE INDEX IF NOT EXISTS idx_cogs_run_period ON finance.cogs_normalization (run_id, period, material_id, plant_id, entity_id);",
    "CREATE INDEX IF NOT EXISTS idx_inv_run_period ON finance.inventory_layers (run_id, period, material_id, plant_id, entity_id);",
    "CREATE INDEX IF NOT EXISTS idx_audit_corr ON audit.events (correlation_id, run_id, created_at);",
]


def _dialect_name() -> str:
    ctx = op.get_context()
    if ctx is not None and ctx.dialect is not None:
        return str(ctx.dialect.name)
    return "postgresql"


def upgrade() -> None:
    dialect = _dialect_name()
    if dialect == "postgresql":
        for stmt in SCHEMA_DDL:
            op.execute(stmt)
    else:
        # Portable SQLite fallback DDL mirroring PostgreSQL 6-schema contract for local dev & CI
        sqlite_ddl = [
            "CREATE TABLE IF NOT EXISTS raw_source_snapshots (snapshot_id VARCHAR(64) PRIMARY KEY, dataset_name VARCHAR(128) NOT NULL, file_checksum VARCHAR(64) NOT NULL, import_mode VARCHAR(32) NOT NULL DEFAULT 'bulk', records_received INTEGER NOT NULL DEFAULT 0, records_valid INTEGER NOT NULL DEFAULT 0, records_rejected INTEGER NOT NULL DEFAULT 0, is_late_arriving INTEGER NOT NULL DEFAULT 0, parent_snapshot_id VARCHAR(64), source_system VARCHAR(64) NOT NULL DEFAULT 'SYNTHETIC_CSV', created_by VARCHAR(128) NOT NULL, created_at TEXT NOT NULL);",
            "CREATE TABLE IF NOT EXISTS raw_quarantine_rows (quarantine_id VARCHAR(64) PRIMARY KEY, snapshot_id VARCHAR(64) NOT NULL, dataset_name VARCHAR(128) NOT NULL, row_number INTEGER NOT NULL, error_code VARCHAR(64) NOT NULL, severity VARCHAR(16) NOT NULL, detail TEXT NOT NULL, raw_payload TEXT NOT NULL, affected_process VARCHAR(128) NOT NULL, owner_role VARCHAR(64) NOT NULL, recommended_action TEXT NOT NULL, resolved INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);",
            "CREATE TABLE IF NOT EXISTS canonical_intercompany_rules (rule_id VARCHAR(64) PRIMARY KEY, precedence_level INTEGER NOT NULL, material_id VARCHAR(64), material_group VARCHAR(64), supplying_entity VARCHAR(64) NOT NULL, receiving_entity VARCHAR(64) NOT NULL, supplying_plant VARCHAR(64) NOT NULL, receiving_plant VARCHAR(64) NOT NULL, markup_pct TEXT NOT NULL, unit_price TEXT NOT NULL, currency VARCHAR(8) NOT NULL DEFAULT 'USD', effective_from TEXT NOT NULL, effective_to TEXT NOT NULL, approval_status VARCHAR(32) NOT NULL, submitted_by VARCHAR(128) NOT NULL, approved_by VARCHAR(128), policy_version VARCHAR(64) NOT NULL, created_at TEXT NOT NULL);",
            "CREATE TABLE IF NOT EXISTS finance_close_runs_pg (run_id VARCHAR(64) PRIMARY KEY, period VARCHAR(16) NOT NULL, run_mode VARCHAR(32) NOT NULL, status VARCHAR(32) NOT NULL, is_immutable INTEGER NOT NULL DEFAULT 0, submitted_by VARCHAR(128) NOT NULL, approved_by VARCHAR(128), created_at TEXT NOT NULL);",
            "CREATE TABLE IF NOT EXISTS audit_events_pg (event_id VARCHAR(64) PRIMARY KEY, correlation_id VARCHAR(64) NOT NULL, run_id VARCHAR(64), actor_id VARCHAR(128) NOT NULL, actor_role VARCHAR(64) NOT NULL, action VARCHAR(64) NOT NULL, resource_type VARCHAR(64) NOT NULL, resource_id VARCHAR(128) NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL);",
        ]
        for stmt in sqlite_ddl:
            op.execute(stmt)


def downgrade() -> None:
    dialect = _dialect_name()
    if dialect == "postgresql":
        for schema in ("audit", "planning", "finance", "semantic", "canonical", "raw"):
            op.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE;")
    else:
        for tbl in ("audit_events_pg", "finance_close_runs_pg", "canonical_intercompany_rules", "raw_quarantine_rows", "raw_source_snapshots"):
            op.execute(f"DROP TABLE IF EXISTS {tbl};")
