# Semantic Layer, Rules (`R01–R36`) & Knowledge Graph Report — IFF UC02 (Post-Remediation)

## 1. Shared Context Foundation (`backend/app/domains/context/`)
| Component | Module | Remediated Capabilities |
|---|---|---|
| **Semantic Catalog (40 Entities)** | `semantic_model.py` | `SE-01..SE-40` mapped to live SQLite tables with RBAC sensitivity tiers; `execute_governed_semantic_query` + `D18` FX & `E02` UoM conversions. |
| **Complete Blueprint Rules (`R01–R36`, `REM-06`)** | `rules_engine.py` | Restored all 36 rules (`R01–R36`) matching `IFF_UC02_State_2_Solution_Blueprint.docx` (`R28` MFR13 Trigger .. `R36` AI Confidence), `evaluate_rule_compliance_summary()`, and `enforce_non_summation_guard()` (`R27`). |
| **Knowledge Graph & Traceability (`REM-07`)** | `knowledge_graph.py`, `lineage/service.py` | `D14`, `E05`, `X_recognition_link`, `X_movement_cost_basis`, `D05` CK13N & `D12` policies; added `GET /api/v1/master/materials` (`110` materials including `DEMO-RM-013`) & deduplicated `D06` BOM table w/ `Rev / Alt` column. |
| **Hybrid RAG Engine (`REM-09`)** | `hybrid_rag.py` | Okapi BM25 lexical + TF-IDF lexical cosine + local **128-dim dense char trigram vector cosine** + graph alias expansion, with strict `access_scope` & `approval_status` RBAC filtering. |
| **Ingestion & SAP Contracts** | `ingestion_adapters.py` | Native CSV & OOXML `.xlsx` parser quarantining invalid rows (`I01–I12`) and triggering automated proactive trigger sweeps on import. |

## 2. Verification Evidence
- `tests/test_stage4_remediation_rules_context.py` + `tests/test_stage3_context_foundation.py`: **Verified passing** (`R01..R36` exact 36-rule catalog, `DEMO-RM-013` catalog & trace, deduplicated `D06` BOM rows, `R27` non-summation guard).
- **Live Browser Verified:** Supply Chain `Material & BOM Traceability` shows clean `Rev / Alt` (`R2 / A` vs `R1 / A`), `Product Flow Network` dropdown lists `110` materials including `DEMO-RM-013` (`11 nodes / 473 edges` traced), and `D28` displays `100 / 100 Qualified · APPROVED`.
