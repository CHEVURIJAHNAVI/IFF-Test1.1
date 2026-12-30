# SME Original Workbook vs. Solution Blueprint (Appendix C) — Difference Analysis

**Source Baseline 1 (Primary):** `IFF_TP_AI_Solution_Requirements(1).xlsx` (9 sheets: `Overview`, `AI Steps`, `Data Sets`, `Rules`, `Semantic - Entities`, `Semantic - Relationships`, `Semantic - Terms`, `Semantic - Requirements`, `UC x Data Matrix`).  
**Source Baseline 2 (Secondary Summary):** `IFF_UC02_State_2_Solution_Blueprint.docx` (Appendix C & Section 2 Technical Architecture).  
**Target Platform:** `D:\UC-02\uc02-product-flow-explorer`

---

## 1. Structural & Taxonomy Differences

| Dimension | Srividya Original SME Workbook (`IFF_TP_AI_Solution_Requirements.xlsx`) | Solution Blueprint (`Appendix C`) | Prior Codebase Gap & Resolution |
|---|---|---|---|
| **Use Cases & AI Steps** | `8` Use Cases (`UC1–UC8`), `40` explicit AI Steps organized by Wave (`Wave 1`, `Wave 1 (quick win)`, `Wave 2`, `Wave 3`) and Technique Class (`Deterministic rules`, `ML / statistical`, `Graph analytics`, `LLM / language`, `Agent / automation`, `Optimization`, `Human review`, `Data engineering`). | Summarized under `C1–C8` components and `P01–P10` capability statements; step-level AI technique taxonomy partially merged across components. | Prior 95% (38/40) claim measured Blueprint summaries rather than every workbook step. Added missing `UC1/2` ML classifier, `UC1/3` R07 price-step detector, `UC4/5` stock exception detector, `UC6/4` country historical/peer anomaly detector, `UC7/2` flow-through timing curve. |
| **Datasets (`D01–D31`)** | `31` explicit datasets (`D01` through `D31`), distinguishing *Exists*, *Missing - to be built* (`D13`, `D14`), *Exists - structure to be profiled* (`D11` ZGTPACC), *To be derived* (`D19`), and *Generated* (`D31`). | Referenced `D01–D31` plus added `E01–E15` and `X_*` auxiliary/genealogy canonical tables in data foundation. | All `31` (`D01–D31`) tables exist and are populated in SQLite `uc02_state2.db`. `D11` (`D11_tp_accounting_raw`) uses synthetic JSON payload explicitly flagged as `SYNTHETIC-V1` pending live ZGTPACC Wave 0 profiling. `E06_review_exception` was previously `0` rows; now actively populated by `R36` confidence gate & `R19` SOH review. |
| **Rules (`R01–R36`)** | Authoritative canonical numbering: `R01` GL reconciliation .. `R23` Trace coverage check .. `R27` Component tie-out .. `R35` Parallel run (`N` consecutive closes) .. `R36` AI confidence thresholds. | **Renumbered rules significantly:** Blueprint `R01` = Legal Entity Ownership, `R03` = Price vs Qty Variance, `R26` = Net-to-Zero, `R27` = Cross-Stage Non-Summation Safeguard. | `rules_engine.py` previously stored Blueprint numbering, causing mismatch with SME `R01–R36`. **Fixed:** `BUSINESS_RULES` now holds exact workbook `R01–R36` with `blueprint_ref` crosswalk, while preserving `GUARD-NON-SUMMATION` (`R27` safeguard alias) for API backward compatibility. |
| **Semantic Entities** | `25` schema-independent business entities (`Legal entity` through `Approval`) in `Semantic - Entities`. | `40` physical-table concepts (`SE-01..SE-40`) tied 1:1 to database tables (`semantic_model.py`). | Kept `SE-01..SE-40` crosswalk (`total_entities: 40`) AND added exact `CANONICAL_BUSINESS_ENTITIES` (`25` schema-independent SME entities per `SL-05`). |
| **Semantic Relationships** | `32` explicit lineage graph relationships with cardinalities (`N:1`, `N:M`, `1:N`) in `Semantic - Relationships`. | Built physical `MultiDiGraph` / KG edges without exposing the `32` formal semantic relationship catalog. | Added `CANONICAL_RELATIONSHIPS` (`32` SME relationships) to `get_semantic_model_catalog()`. |
| **Semantic Terms & Metrics** | `23` governed business terms/KPIs in `Semantic - Terms` (`tp_markup` through `after_tax_profit_etr_landed_cost`). | Only `7` governed metrics registered in `GOVERNED_METRICS`; SQLite `semantic_terms` table had `0` rows. | **Fixed:** Seeded all `23` SME terms into SQLite `semantic_terms` and registered executable metric resolvers for all 23 terms + `as_of_date` (`SL-10`). `analyst_hours_per_close` honestly returns `AWAITING_WAVE0_BASELINE`. |
| **Semantic Capabilities (`SL-01..SL-23`)** | `23` explicit requirements (`Must` / `Should`), including `SL-06` (NL -> governed query, no free SQL), `SL-09` (reconcile completeness / coverage %), `SL-10` (as-of temporal queries), `SL-16` (confidence routing). | `SL-06` had no dedicated deterministic NL->governed query translator endpoint; `SL-09` lacked `R23` trace coverage % & unexplained remainder; `SL-16` lacked unified `E06` routing. | **Fixed:** Added `SL-06` `/api/v1/context/nl-query`, `R23` `/api/v1/lineage/coverage`, `SL-16` `E06_review_exception` integration, and `SEMANTIC_CAPABILITY_REQUIREMENTS` runtime map. |

---

## 2. Specific Rule-by-Rule Renumbering Discrepancies (`Rules` Sheet vs. Prior Codebase)

| Rule ID | Authoritative SME Workbook Definition | Prior Blueprint / Codebase Definition | Impact of Difference |
|---|---|---|---|
| `R01` | Variance: GL reconciliation (`D01 == D02`) | Master: Legal Entity & Plant Ownership | GL reconciliation had moved to `R23` in Blueprint |
| `R02` | Variance: RM vs work-centre split (`D01`) | Master: IC vs External Partner Segregation | Work-centre exclusion moved from `R08` back to `R02` |
| `R03` | Variance: Root-cause drill (`D05, D06` to RM) | Variance: Price vs Quantity identity | Multi-level root-cause drill is `R03` in SME workbook |
| `R05` | Identification: TP-relevant (`05/06/08` US `013`, `05/06` NL `0373`) | Tax: TP rule precedence L1>L2>L3 | Added explicit US/NL pricing-group/sales-org classification in `classify_tp_relevant_materials` |
| `R06` / `R07` | New IPC detection / Markup & price-step anomaly detection | New IC material trigger / No self-approval SoD | Separated `R06` (new IPC) and `R07` (`>=10%` IC price-step alert without master record) |
| `R23` | Traceability: Trace coverage % vs target + unexplained remainder | Variance: GL 4010000 tie-out | Implemented missing `compute_trace_coverage_and_value_propagation()` (`R23`) |
| `R24` / `R25` | Country: Net to zero globally / Extra duties exclusion | Customs duty non-eliminability / Extra TP duty tracking | Semantics preserved and rule IDs aligned |
| `R26` | Country: Reconcile to reporting (`D23, D29`) | Country: Group Net-to-Zero IC Elimination | Realigned `R24` & `R26` |
| `R27` | Country: Component tie-out (`Country TP = var + COGS + inv`) | COGS: Cross-Stage Non-Summation Safeguard | Preserved non-summation safeguard under `GUARD-NON-SUMMATION` (`blueprint_alias: R27`) while registering canonical `R27` Component Tie-Out |
| `R35` | Governance: Parallel run (`N` consecutive closes within tolerance) | Reconciliation: Parallel run single-period compare | Added `evaluate_consecutive_parallel_closes()` tracking N-close cutover streak |
| `R36` | Governance: AI confidence thresholds -> review queue (`E06`) | AI zero fabricated numbers | Added active `E06_review_exception` persistence for low-confidence UC1/UC4 outputs |

---

## 3. Open Items & Methodology Decisions Requiring Stakeholder Confirmation

All threshold/policy items marked in the SME workbook (`Overview` row 18 & `Rules` column `Parameter / tolerance`) remain configurable via `config_policies` / API query params and are **never claimed as approved IFF policy**:
1. Exact **GL reconciliation materiality tolerance** (`R01`, `R26`) and **Wave 1 exit tolerance / N consecutive closes** (`R35`, currently configurable default `N=3`, `1%` / `$1.00` synthetic).
2. **`D11` (`SAP ZGTPACC`) production schema profiling** in Wave 0 (current DB uses synthetic JSON payload).
3. **Trace coverage % target** (`R23`, configurable default `95%`) and **cost vs. quantity value-propagation basis** (`R21`).
4. **Costing convention per plant** (`R18`: FIFO vs. Moving Weighted Average) and **Indonesia 7.4% fixed-margin bearing reallocation** (`R22`: held separate in `HISTORICAL_FIXED_MARGIN` / `PROPOSED_FIXED_MARGIN_SCENARIO` modes vs. `OFFICIAL`).
5. **Phase 1 reference window (`R10`)**, **Phase 1->2 switch thresholds (`R13`)**, **price-step % threshold (`R07`)**, and **per-model AI confidence thresholds (`R36`)**.
6. **`Analyst hours per close` Wave 0 baseline** (`Semantic - Terms` #21 — requires manual Finance time logs; not present in synthetic ERP tables).
