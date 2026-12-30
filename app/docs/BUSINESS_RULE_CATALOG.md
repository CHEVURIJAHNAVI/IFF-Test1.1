# Business Rule Catalog — IFF UC02 State 2 (`R01–R36`)

All financial calculations execute in backend Python `Decimal` (`ROUND_HALF_UP`, quantized only at presentation/reporting boundaries) with full formula substitution and source provenance.

## 1. Manufacturing Variance & GL Reconciliation (`R01–R04`)
- **R01 — GL Account 4010000 Tie-Out:** Within each `(company_code, period, currency)`, `SUM(D01.amount_local) == D02.net_amount` (`debit - credit`) within configured `RECON_ABS_TOL` (`$0.01` default). Breaks create blocking `GL_MISMATCH` exceptions (`G09`, `I03`).
- **R02 — RM vs Work-Centre Split:** Only `RM_PRICE` (and eligible RM interaction components) enter TP variance attribution; `WORK_CENTRE` and operational conversion variances are isolated separately.
- **R03 — Root-Cause Drill:** Traverses `D05`/`D06`/`D03` edges downward from intermediates (`SEMI`) using bounded DFS/BFS until reaching `RM` nodes (`MAX_DEPTH=20`).
- **R04 — Pre vs Post TP Price Test & Conventions (`G02`, `G04`):**
  - Variance decomposition supports configurable attribution conventions:
    - `actual_qty`: `price_var = actual_qty * (actual_price - std_price)`, `usage_var = (actual_qty - planned_qty) * std_price` (`12*30 = $360`, `2*120 = $240`).
    - `planned_qty`: `price_var = planned_qty * (actual_price - std_price)`, `usage_var = (actual_qty - planned_qty) * actual_price` (`10*30 = $300`, `2*150 = $300`).
  - Simultaneous base-cost + markup change (`G02`: `$100*1.20=$120` → `$120*1.25=$150`):
    - `cost_first`: `cost_effect = (new_base - old_base)*(1 + old_markup) = $24`, `markup_effect = new_base*(new_markup - old_markup) = $6`.
    - `markup_first`: `cost_effect = (new_base - old_base)*(1 + new_markup) = $25`, `markup_effect = old_base*(new_markup - old_markup) = $5`.
    - `symmetric`: arithmetic midpoint `$24.50` + `$5.50`.

## 2. Dynamic Intercompany Master (`R05–R09`)
- **R05 — TP Relevance & Precedence:** Evaluated strictly in order: (1) Approved material-specific `D12` rule (`ipc + seller + buyer + valid_from<=date<valid_to`), (2) Approved pricing-group (`05`/`06`/`08`) & sales-org (`013`/`0373`) rule, (3) Configured fallback, else quarantined `REVIEW`. Never assumes all same-IPC transactions are affected (`C2` NL vs US vs External test).
- **R06–R08 — Change Detection & Completeness:** Detects first IC purchase of an IPC, new supplying entity, markup % changes, or missing `previous_markup`/`current_markup`/`valid_from` (`I01` rejected).
- **R09 — Approval Workflow:** Draft/affiliate changes cannot activate until reviewed by authorized `Finance Approver` / `Tax Approver` (no self-approval).

## 3. Two-Phase COGS Normalization (`R10–R14`)
- **R10 — Phase 1 Transition Proxy:** `impact = (current_acc_per_unit - baseline_acc_per_unit) * eligible_sold_qty`. Enforces identical UoM and versioned configurable baseline window (`G07`/`C5` `$180-$150 * 80 = $2,400`).
- **R11 — Phase 2 Consumption-Based:** `impact = prior_unit_price_delta * eligible_consumed_qty`. Rejects unit mismatches (`KG` vs `EA`) and guards against multiplying total variance dollars by qty.
- **R12 — Old Price Recovery:** When underlying cost base is unchanged and history is absent, `old_price = unit_price / (1 + current_markup) * (1 + previous_markup)`. Flags missing base cost explicitly (`G13`).
- **R13 — Phase Switch Recommendation:** Recommends `P1 → P2` based on `old_stock_share <= threshold`, `turnover_days`, `BOM completeness`, and `data availability`, retaining human approval gate before switching (`E07` reference check, never autonomous switch).
- **R14 — BOM-Based Shadow Override:** Independently computes BOM rolled-up TP cost impact across acyclic selected BOM alternatives and reports variance against legacy Phase 1/2 approximation.

## 4. Inventory SOH & GIT (`R15–R19`)
- **R15–R16 — UoM/FX & GIT Inclusion:** Converts stock to canonical `USD/KG` (`E02`, `D18`). Unreceived GIT = `max(0, shipped_qty - cumulative_received_qty)` (`G07`: `50 - 20 = 30 kg`). Zero overlap between `SOH` and `GIT`.
- **R17–R18 — Layered Stock Attribution (`G03`, `G06`):** Computes FIFO (oldest-first), Weighted Average, and LIFO (newest-first) cost consumption independently without overwriting accounting ledger, retaining revision slice provenance (`G06` weighted: `50@120 + 100@150 + 50@170`, `80kg` consumed → weighted avg `$147.50/kg`, extra impact `$2,200` split `$1,800` Apr + `$400` Jul).
- **R19 — Exclusions:** Flags stock with missing markup, intra-group re-transfers, or non-TP origin (`review_exception`).

## 5. Flow Tracing & Country Profitability (`R20–R27`)
- **R20–R23 — Graph Allocation & Coverage:** Converts `child_qty / parent_batch_qty / yield_fraction` across acyclic BOM paths; separates `CONFIRMED` (`ACTUAL` transactions), `POTENTIAL` (`BOM`), and `ESTIMATED` (`incomplete lineage`). Prevents double counting shared intermediates (`D14` warning).
- **R22 — Bearing Entity:** Allocates adjustment per approved `D25_entity_margin_policy` (`fixed_margin` or standard entity attribution).
- **R24–R27 — Elimination & Reconciliation:** Pure TP reallocations net to `0` globally (`G05`: `NL 20→50, ID 50→20, Group 70`); external customs duties (`D21`) and inventory timing (`G08`: `60` P&L vs `40` stock) are segregated and never summed redundantly.

## 6. Governance, Close & State 3 (`R28–R36`)
- **R28–R36:** Preliminary vs Final close gated on `MFR13` (`D10`) and unresolved critical exceptions (`G12`), immutable run manifest (`E03`), append-only audit (`D31`), RBAC without self-approval, and strictly segregated State 3 scenario simulations (`G10`, `G14`, `G15`).
