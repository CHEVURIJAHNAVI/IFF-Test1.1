# Analyst navigation

The specification contains 12 workspaces and 37 named tabs. The overview has no tabs. App.tsx applies the contract to the dedicated preparation and review personas, with permissions trimming the review menu. Other legacy personas retain their existing routes. AppSidebar.tsx groups the destinations. desk.test.tsx renders each selected destination and checks the totals.

| Workspace | Internal tabs | Evidence |
| --- | --- | --- |
| Analyst Workspace | No tabs | Journey.tsx home · GET /desk and intelligence/workspace · global blockers and scoped receipt counts |
| Transfer Pricing | Current Month, Previous Months, TP Master Data, Change Requests | Journey.tsx policies · D13 billing comparisons, D12 markup and D08 carryover · verify_desk.py |
| Product Flow Explorer | Flow Trace, BOM Explorer, Financial Exposure | MasterAndFlowScreens.tsx · lineage/trace, BOM and D03/D20 links · test_graph_and_tracing.py |
| Manufacturing Variance | Variance Overview, Investigations, Adjustment History | ManufacturingVarianceWorkspace.tsx · mv_investigations and process order evidence · test_mv_financial_suite.py |
| Standard COGS | Normalization, Phase Transition, History | StandardCogsWorkspace.tsx · cogs_normalization_runs and phase requests · test_cogs_workspace_suite.py |
| Inventory & GIT | Stock on Hand, Goods in Transit, Cost Layers & Consumption, Normalization History | InventoryWorkspace.tsx · D08, D09, D22 and inv_normalization_runs · test_inventory_workspace_suite.py |
| Country Profitability | Profitability Overview, Impact Allocation, Product Analysis | InventoryAndCountryScreens.tsx · country/bridge and D20 sales · test_stage2_normalization.py |
| Financial Reconciliation | Reconciliation Summary, Differences, Finance Excel Comparison, Consolidation Checks | Variance.tsx and Journey.tsx · reconciliation/parallel and country/bridge · test_inventory_workspace_suite.py |
| Exceptions | Open Issues, Awaiting Response, Resolved | Exceptions.tsx · audit_exceptions and workflows/items · verify_desk.py handoff |
| Reports & Submissions | My Reporting Checklist, Reports, Review & Submissions | Journey.tsx packages · finance_runs, desk_events, reports/catalog and reports/export · verify_desk.py |
| Forecast & Scenarios | Exposure Forecast, Scenario Simulator, Saved Scenarios | ForecastAndAuditScreens.tsx · planning/forecast/run and desk_events · test_stage5_planning.py |
| Flow Optimization | Current Flow, Optimize, Compare Alternatives, Recommendations | ForecastAndAuditScreens.tsx · planning/optimizer/solve and desk_events · test_stage5_remediation_optimizer.py |

## Reading the coverage

The tab names and navigation are implemented. The deeper experiences reuse existing tools. Normalization and inventory retain some secondary controls. The saved route view preserves model inputs and outputs. Routing a recommendation for review still requires an analyst-written summary.
