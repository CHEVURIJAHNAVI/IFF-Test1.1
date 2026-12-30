# Stakeholder Demonstration Guide — UC02 P02 Product Flow Explorer

All 5 scenarios below use verified records from the supplied `uc02-data-foundation/data/demo` synthetic dataset (and `extended` where noted).

---

## Scenario 1 – Cross-Country Forward Trace
- **Business Question:** *"Where does RM001 (Citrus Oil 1) originate, how does it move across countries, and which finished products depend on it?"*
- **Selected Material / Node:** `RM001` at `E01 / P01` (`USA`, `Fictional Site 1`)
- **Input Parameters:** `direction = "forward"`, `relationship_view = "combined"`, `reporting_period = "all"`, `max_depth = 6`
- **Expected Result:**
  - `RM001 (US · P01)` → IC transfer (`IC000001` etc.) → `RM001 (ID · P03)` → Manufacturing (`PO000001` / `BOM000001`) → `IM001 (ID · P03)`
  - Branches via IC transfer to `IM001 (SG · P04)` (`IC000003`) and `IM001 (TH · P05)` (`IC000004`)
  - Singapore branch manufactures `IM002 (SG · P04)` (`PO000002` / `BOM000002`) → `FG001 (SG · P04)` (`PO000003` / `BOM000003`)
  - Thailand branch manufactures `FG002 (TH · P05)` (`PO000004` / `BOM000004`)
  - Unrelated co-inputs (`RM002..RM005`) and unrelated `FG003` (`MY · P07`) are **excluded**.
- **Actual Verified Result:** Summary strip displays `4 Countries | 4 Entities | 4 Plants | 1 Raw materials | 2 Intermediates | 2 Finished products | 5 Mfg. levels`, `8 nodes`, `11 relationships` (IC transfers, Manufacturing, Planned BOM).
- **Business Value:** Gives Transfer Pricing and Supply Chain teams immediate cross-border visibility into multi-tier product dependencies from a single raw material origin.
- **Relevant Limitations:** Aggregate edges summarize multi-cycle transactions; individual cycle dates and batch IDs are inspected via the Relationship Evidence drawer or Source Record modal.

---

## Scenario 2 – Backward Product Trace
- **Business Question:** *"Which upstream raw materials, intermediates, countries, and plants contribute to FG001 (Orange Beverage Flavor 1) in Singapore?"*
- **Selected Material / Node:** `FG001` at `E04 / P04` (`Singapore`, `Fictional Site 4`)
- **Input Parameters:** `direction = "backward"`, `relationship_view = "actual"`, `reporting_period = "all"`
- **Expected Result:** Upstream contributors include `IM002 (SG · P04)`, `RM004 (SG · P04)`, `IM001 (SG · P04)`, `RM003 (SG · P04)`, `IM001 (ID · P03)`, `RM001 (ID · P03)`, `RM002 (ID · P03)`, `RM001 (US · P01)`, and `RM002 (NL · P02)`. Excludes `FG002`, `FG003`, `RM005`, `RM006`.
- **Actual Verified Result:** Backward trace returns `4 Countries (US, NL, ID, SG) | 4 Entities | 4 Plants | 4 Raw materials | 2 Intermediates | 1 Finished product`.
- **Business Value:** Enables rapid root-cause and cost-origin auditing when assessing finished-good sourcing across multiple regions.
- **Relevant Limitations:** Co-inputs at each plant are visible in backward trace; forward trace intentionally omits co-inputs.

---

## Scenario 3 – Transfer-Price Dependency Impact
- **Business Question:** *"Which downstream products, plants, and countries are potentially affected by the April 2026 transfer-price increase on RM001 (100.00 → 120.00 USD/kg)?"*
- **Selected Event:** `TP000002` (`RM001`, `E01 -> E03`, `P01 -> P03`, effective `2026-04-01`)
- **Input Parameters:** `transfer_price_id = "TP000002"`, `reporting_period = "all"`, `relationship_view = "combined"`
- **Expected Result:**
  - Only transactions and downstream manufacturing on or after `2026-04-01` are included (`Q1 2026` Jan–Mar records excluded).
  - Potentially affected downstream products: `IM001 (ID · P03)`, `IM001 (SG · P04)`, `IM001 (TH · P05)`, `IM002 (SG · P04)`, `FG001 (SG · P04)`, `FG002 (TH · P05)`.
  - `FG003` (`MY · P07`) is unaffected and excluded.
- **Actual Verified Result:** Summary bar shows `2 Finished products | 2 Intermediate products | 4 Connected countries`; all recorded supporting records have `date >= 2026-04-01`, with `Batch-linked` evidence confirmed via `destination_batch_id` → `inventory_batch_id` → `output_batch_id`.
- **Business Value:** Scopes the exact downstream product footprint of a TP revision before running financial normalization (P05/P03).
- **Relevant Limitations:** Does not compute dollar cost or profit delta; downstream `IM001` transfer prices remain fixed at `108.00 USD/kg` in the synthetic dataset. Switching to `TP000003` (`2026-07-01`) in `demo` shows `Planned BOM only` exposure (0 post-July transactions in 6-month demo), while `extended` (12 months) shows `Batch-linked` exposure.

---

## Scenario 4 – Source Record Verification
- **Business Question:** *"Which authoritative records prove the link between RM001 in USA and IM001 in Indonesia?"*
- **Selected Relationship:** `IC transfer` edge `RM001 (USA · P01) → RM001 (Indonesia · P03)` and `Manufacturing` edge `RM001 (Indonesia · P03) → IM001 (Indonesia · P03)`
- **Expected Result:** Clicking the IC edge opens the Relationship Evidence drawer displaying `IC000001` (`100 kg`, `100.00 USD/kg`, `intercompany_transactions.csv`); clicking `IC000001` opens the Source Record Modal showing `source_batch_id = B000001`, `destination_batch_id = B000002`, linked `TP000001`, and `LC000001` logistics cost (`100 USD`). Clicking `PO000001` shows `MC000001` (`RM001`), `MC000002` (`RM002`), and `OUT000001` (`IM001`, `B000005`).
- **Actual Verified Result:** Verified live via `/api/transactions/IC000001` and `/api/process-orders/PO000001`.
- **Business Value:** Provides audit-ready traceability from visual graph edges directly to underlying transaction and process-order rows.
- **Relevant Limitations:** Batch IDs represent synthetic single-cycle batches.

---

## Scenario 5 – Claude-Assisted Exploration
- **Business Question:** *"Which finished products depend on RM001?"*
- **Input Parameters:** Submitted in the **Claude Assistant** drawer with `reporting_period = "all"`, `dataset_mode = "demo"`.
- **Expected Result:** The backend executes `trace_forward(material_id="RM001")`, returns grounded answer citing `FG001` and `FG002`, countries (`USA`, `Indonesia`, `Singapore`, `Thailand`), clickable source record badges (`IC000001`, `PO000001`, etc.), and a **View in graph** action that navigates to Product Flow Explorer and highlights the returned subgraph.
- **Actual Verified Result:** Verified in both automated tests (`test_assistant_fallback_when_unconfigured` and `test_assistant_mocked_claude_tool_calling`) and live browser execution.
- **Business Value:** Enables Finance and Transfer Pricing stakeholders to query complex cross-border supply networks in plain English without losing deterministic accuracy.
- **Relevant Limitations:** When `ANTHROPIC_API_KEY` is not set, the assistant explicitly labels responses as **Deterministic Tool-Backed Fallback** rather than live Claude prose.
