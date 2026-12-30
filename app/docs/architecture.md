# System Architecture — IFF UC02 State 2 Platform

## 1. Logical & Modular Monolith Architecture

```mermaid
flowchart TB
    CSV["Synthetic CSVs (55 tables) / Future SAP-BW-SFTP"] --> C1["C1: Ingestion & DQ Engine\n(Checksum, Schema, Quarantine, Snapshot)"]
    C1 --> RAW["raw schema / Snapshot Manifest"]
    RAW --> CAN["canonical schema (D/E/X tables)"]
    CAN --> C2["C2: Dynamic IC Master\n(Effective Dates, Precedence, Draft/Approve)"]
    CAN --> C3["C3: NetworkX MultiDiGraph Engine\n(BOM DAG, Chronological Flow, Lineage Persistence)"]
    C2 --> CALC
    C3 --> CALC
    subgraph CALC["Deterministic Python Decimal Finance Engines"]
      C4["C4: Mfg Variance & GL 4010000 Tie"]
      C5["C5: Two-Phase COGS + Phase Switch + Shadow BOM"]
      C6["C6: Inventory Layers (FIFO/WAvg/LIFO) + GIT"]
      C7["C7: Country Profitability & Elimination"]
    end
    CALC --> C8["C8: Close Orchestrator, RBAC Reviews & Audit"]
    C8 --> API["FastAPI /api/v1/* REST Layer + Explainability"]
    API --> UI["12-Screen React + TypeScript Enterprise Workspace"]
```

## 2. Deployment Topologies

1. **Docker / Production Profile (`docker-compose.yml`):**
   - `postgres:16-alpine` (schemas `raw`, `canonical`, `semantic`, `finance`, `planning`, `audit` managed via Alembic)
   - `redis:7-alpine` + Python background worker (`app/jobs/worker.py`)
   - `api` (FastAPI + Uvicorn + SQLAlchemy 2 + Decimal engines)
   - `frontend` (React 18 + TypeScript + Vite)
2. **Local Standalone Pilot Mode:**
   - Runs directly on Windows/Linux using SQLite (`data/uc02_state2.db`) with in-process worker execution (`BackgroundJobRunner`), preserving identical domain math, RBAC, governance, and `/api/v1/*` JSON contracts without requiring external PostgreSQL or Redis installations.

## 3. Non-Negotiable Guarantees

- All financial calculations execute deterministically on the backend in `Python Decimal`; zero business logic in frontend.
- `E04_normalization_ledger` and `D29_finance_parallel_result` are used strictly as validation/reconciliation oracles—never echoed as independently computed application output.
- Every financial output exposes `amount` (Decimal string), `currency`, `quantity`, `uom`, `calculation_method`, `period`, `source_references`, `run_id`, `policy_version`, `correlation_id`, and an interactive **"Show calculation & evidence"** breakdown.
- Role-based access control prevents self-approval and blocks mutation of approved close runs.
