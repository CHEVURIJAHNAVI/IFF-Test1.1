# API Documentation — UC02 P02 Product Flow Explorer

Base URL (local): `http://127.0.0.1:8000`
Interactive OpenAPI / Swagger UI: `http://127.0.0.1:8000/docs`

| Method | Endpoint | Purpose |
|---|---|---|
| `GET` | `/api/health` | Service status, dataset mode, Claude configuration status, graph node/edge counts |
| `GET` / `POST` | `/api/dataset/mode` | Get or switch active dataset mode (`demo` \| `extended`) |
| `GET` | `/api/periods` | Available reporting periods (`all`, `Q1 2026`..`Q4 2026`, `YYYY-MM`) |
| `GET` | `/api/countries`, `/api/entities`, `/api/plants` | Master filter metadata |
| `GET` | `/api/overview` | Network KPIs, country connectivity, material distribution, recent TP events |
| `GET` | `/api/materials` | Search/filter materials and their locations |
| `GET` | `/api/materials/{material_id}` | Full material details, locations, upstream/downstream links, transfers, manufacturing, TP history |
| `GET` | `/api/materials/{material_id}/locations` | Material-location list for a material |
| `GET` | `/api/transfer-price-changes` | Derived TP change events (`only_changes=true\|false`) |
| `POST` | `/api/trace/forward` | Forward trace from a material or composite `node_id` |
| `POST` | `/api/trace/backward` | Backward trace from a finished/intermediate material or `node_id` |
| `POST` | `/api/trace/both` | Bidirectional trace |
| `POST` | `/api/impact-analysis` | Chronological & batch-aware downstream dependency impact for a TP change event |
| `GET` | `/api/graph/nodes/{node_id}` | Detailed node metadata and connected records |
| `GET` | `/api/graph/edges/{edge_id}` | Detailed edge metadata and supporting record IDs |
| `GET` | `/api/transactions/{transaction_id}` | Full intercompany transaction, TP record, and logistics/customs record |
| `GET` | `/api/process-orders/{process_order_id}` | Process order, BOM header, material consumption, and production output |
| `GET` | `/api/data-sources` & `/api/data-quality` | Validation report across all 23 CSVs (checks, warnings, limitations) |
| `GET` | `/api/data-sources/{dataset_name}/preview` | Paginated CSV row preview + parsed data dictionary |
| `POST` | `/api/assistant/chat` | Claude tool-calling endpoint (or labeled deterministic fallback) |
