# IFF UC02 finance workflow review

## Try the synthetic case

Run Start-IFF.ps1 in PowerShell and open http://127.0.0.1:8020 after startup. The launcher uses the compiled frontend and the installed Python environment from the original project if no local virtual environment exists. Rebuild with npm.cmd run build inside frontend after UI edits.

Select Maya Rao (analyst.finance), December 2025 and Indonesia. Search for Sweet Orange Peel Oil and investigate batch DEMO-B-0006961. Check the 10 kg receipt on 4 December and the change from 50% to 70% markup. The 20 percentage point difference alone does not establish a monetary impact.

Follow the next-step buttons. Confirm the selected material and batch in the trace. Compare stock, manufacturing cost, COGS and country results with supporting records. Reconcile before preparing a final run. A final run covers the full period across entities, even when Indonesia is selected. Switch to Daniel Tan (review.finance) to inspect the pending run. Approval permanently locks the synthetic run.

## Coverage and limits

The redesign moves receipt investigation and pending reviews ahead of the prior financial overview. The overview remains expandable. No existing analytical screens were removed. The receipt identifier stays visible as a reference. Only pricing and trace inputs are prefilled. Later totals are broader and cannot be attributed to one batch from the header.

| Use case | Implementation and evidence |
|---|---|
| UC1 Transfer price changes | New searchable receipt queue joins inventory movements, markup versions and material names. The API returned 40 Indonesian receipts. |
| UC2 Manufacturing variance | Existing variance view linked from inventory. No independent recalculation of the selected batch. |
| UC3 Standard COGS | Existing normalization and evidence view included in the workflow. |
| UC4 Inventory | Receipt and batch shown alongside existing inventory and transit analysis. |
| UC5 Product flow | Material and batch supplied to the existing graph and genealogy tools. |
| UC6 Country profit | Existing country bridge leads to reconciliation and full-period close. |
| UC7 Forecast | Existing forecast tools linked under Plan. Forecast accuracy was not retested. |
| UC8 Optimization | Existing route comparison linked under Plan. Recommendations were not independently validated. |

## Verification

The December synthetic close completed and returned FINAL_READY. In an isolated database copy, analyst approval returned 403, reviewer approval succeeded, and repeated and preliminary approvals returned 409. The workspace database retains a pending demo run. The approval guard now applies to all roles. The new accounts are for demonstration only. Production approval authority and monetary limits need client validation.

The browser timed out reaching the local server. Visual, keyboard, responsive and full click-through tests remain open. Dedicated return-for-revision comments, historical exposure redesign and independent financial validation remain open. No SAP connection or external AI credentials were configured. Three source PDFs did not yield readable text. Coverage uses the master brief and project audit terminology and requires comparison with those originals.
