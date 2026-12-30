# Functional audit

The read-only comparison used the supplied corrective brief, Final Finance Analyst User Journey, prior application code and synthetic SQLite schema. The original scanned documents and requirements workbook were not independently reconciled in this pass. Financial policy sign-off remains open.

| SME area | Before changes | Current evidence and gap |
| --- | --- | --- |
| UC1 Pricing | Partially implemented | Billing comparisons and earlier receipts added. Policy request routing persists. Activation and dependent recalculation remain separate. |
| UC2 Manufacturing | Partially implemented | Existing decomposition plus order entry and saved investigations. Full adjustment diff and reviewer trail remain incomplete. |
| UC3 Standard COGS | Backend implemented but not accessible through approved tabs | Phase recommendation, calculation and history now have separate entry points. Override sign-off requires confirmation. |
| UC4 Inventory | Partially implemented | Stock, transit, movement evidence and history separated. Snapshot watcher detects changes after initial observation. It does not validate an upstream SAP signature. |
| UC5 Product flow | Incorrect implementation | Batch genealogy previously occupied the exposure position. It now sits under Flow Trace. Related records are shown separately without adding overlapping amounts. |
| UC6 Profitability | Partially implemented | Country allocation and external product sales exposed. Full normalized product margins remain incomplete. |
| UC7 Forecast | Not implemented for saved simulations | Baseline, model inputs, version and output stored. Calibration against client data is externally blocked. |
| UC8 Optimization | Partially implemented | Feasibility, baseline and alternatives remain available. No automatic execution of proposed routes. |
| Review and close | Incorrect implementation | A final calculation previously doubled as a submission. Explicit submission, changes requested, rejection, approval and internal receipt now have distinct states. |
| Client integration | Externally blocked | No live SAP, approved reporting calendar, external delivery receipt or client-approved materiality thresholds. |

## Important boundaries

The desk endpoints apply to the globally scoped synthetic accounts only. They use the existing role permissions and check global entity, country and plant scope. A group close covers all entities. Do not present a selected country as the package boundary. The analyst account cannot approve. The reviewer resolves exceptions under existing permissions.

The source fingerprint covers imported D tables through the selected month and selected policies. It can invalidate a run after unrelated edits and does not track every external dependency. The demo watcher checks populated MFR13 fields and changes every minute. Reviewed historical results remain separate. Production deployment needs event deduplication across workers and retention controls.
