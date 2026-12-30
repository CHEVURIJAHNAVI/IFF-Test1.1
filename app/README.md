# Transfer Pricing Intelligence – Product Flow Explorer (UC02 · P02)

A full-stack Proof of Concept (POC) for **UC02 – Intercompany Transfer Pricing Intelligence**, implementing **P02 (End-to-End Product-Flow Visibility)** and supporting **P04 (Data Preparation & Validation)** for a multinational ingredients and flavor manufacturing organization inspired by IFF's Greater Asia Taste business.

> **Disclaimer:** All datasets, entities, plants, materials, prices, and transactions in this application are synthetic and must not be represented as actual IFF operational or financial data.

---

## 1. Business Problem & POC Scope

Multinational ingredient manufacturers source raw materials in one country, transform them into intermediates in another, and produce finished goods in regional hubs. P02 answers:
- Where does a material originate and where is it available?
- Which legal entities and plants supply, transfer, manufacture, and receive it?
- Which intermediate and finished products depend on a raw material or transfer-price change?
- What recorded transactions, process orders, or planned BOMs support each relationship?

### Included in P02 POC
- Read-only ingestion & validation of all 23 synthetic CSV datasets (`demo` and `extended` modes).
- NetworkX directed multigraph (`MultiDiGraph`) keyed by composite node identity `(material_id, entity_id, plant_id)`.
- Forward, backward, and bidirectional cycle-safe tracing with period, location, relationship-view (`actual`, `planned`, `combined`), and depth filters.
- Chronological transfer-price dependency impact identification (`effective_date` filtering, batch lineage detection, exclusion of pre-change production and unrelated branches).
- Source-record verification modal (`IC*` transactions, `PO*` process orders, `BOM*` definitions).
- Server-side Anthropic Claude tool-calling assistant with explicit deterministic fallback when `ANTHROPIC_API_KEY` is unavailable.

### Future Phases (Reserved Navigation Only)
- **P05** – Multi-Level BOM and Manufacturing Cost Attribution
- **P03** – Country-Level Financial Attribution
- **P01** – Intercompany Product-Flow Optimization

---

## 2. Architecture

```mermaid
flowchart LR
    CSV["Synthetic Datasets\nuc02-data-foundation/data/{demo,extended}"] --> Loader["DataLoader\n(Read-Only Pandas)"]
    Loader --> Validator["DataValidator\n(PK, FK, Acyclic, Balances)"]
    Validator --> Graph["GraphBuilder\n(NetworkX MultiDiGraph)"]
    Graph --> Tracer["TracingEngine\n(Forward / Backward / Both)"]
    Graph --> Impact["ImpactAnalyzer\n(Chronological TP Impact)"]
    Validator --> API["FastAPI REST Backend\n(/api/* + Swagger)"]
    Tracer --> API
    Impact --> API
    Claude["ClaudeService\n(Tool Calling + Fallback)"] --> Tracer
    Claude --> Impact
    Claude --> API
    API --> UI["React + TypeScript + Tailwind\nProduct Flow Explorer UI"]
```

### Why Graph-Based Relationship Analysis?
Intercompany product flows form multi-tier **DAGs with branching and merging** across countries (`US`, `NL` → `ID` → `SG`, `TH`), where the **same Material ID** (`IM001`, `RM001`) exists simultaneously at multiple legal entities and plants. Modeling each node as `(material_id, entity_id, plant_id)` with typed directed edges (`intercompany_transfer`, `manufacturing`, `planned_bom`) enables cycle-safe upstream/downstream traversal, strict separation of co-inputs from downstream dependents, and chronological impact scoping without flattening multi-country hops into fragile SQL self-joins.

---

## 3. Technology Stack
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Lucide icons (`frontend/`)
- **Backend:** Python 3.14, FastAPI, Pydantic v2, Pandas, NetworkX, Uvicorn, Anthropic SDK (`backend/`)
- **Testing:** Pytest + FastAPI TestClient (`backend/tests/`), Vitest (`frontend/src/`), End-to-End browser verification

---

## 4. Local Setup & Execution

### Prerequisites
- Python 3.11+ (verified on Python 3.14.7)
- Node.js 20+ and npm (verified on Node v24.21.0 / npm 11.19.0)

### 1) Configure Environment
Copy `.env.example` to `.env` in `uc02-product-flow-explorer/` (optional if defaults suffice):
```powershell
Copy-Item .env.example .env
```
To enable live Claude prose generation, set `ANTHROPIC_API_KEY` in `.env` (never commit `.env`). Without an API key, all deterministic tracing features and the labeled deterministic assistant fallback remain fully functional.

### 2) Install Dependencies
```powershell
.\scripts\setup.ps1
```
Or manually:
```powershell
python -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm install
```

### 3) Start Backend & Frontend
```powershell
.\scripts\start.ps1
```
Or in two terminals:
```powershell
# Terminal 1 – Backend (http://127.0.0.1:8000)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 – Frontend (http://127.0.0.1:5173)
cd frontend
npm run dev
```

- **Frontend UI:** `http://127.0.0.1:5173`
- **Swagger / OpenAPI Docs:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/health`

### 4) Run Automated Tests
```powershell
.\scripts\validate.ps1
```
Or individually:
```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -v
cd frontend; npm test; npm run build
```

---

## 5. Documentation Index
- [Implementation Plan](docs/implementation_plan.md)
- [Architecture](docs/architecture.md)
- [API Documentation](docs/api_documentation.md)
- [Data Dictionary](docs/data_dictionary.md)
- [Assumptions & Limitations](docs/assumptions_and_limitations.md)
- [Stakeholder Demo Guide](docs/demo_guide.md)
- [Testing Report](docs/testing_report.md)
