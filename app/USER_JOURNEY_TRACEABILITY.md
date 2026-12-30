# Analyst goals and evidence

Paths are relative to app. Frontend components live in frontend/src and its modules. API names use the /api/v1 prefix. Test modules live in backend/tests, with verify_desk.py in backend. Tests establish the indicated portions only.

| Goal | User need | Implementation and test evidence | Qualification |
| --- | --- | --- | --- |
| G01 | Understand what requires attention today | Journey.tsx home · GET /desk and intelligence/workspace · global blockers and scoped receipt counts | Deadline and task links need client configuration |
| G02 | Identify transfer pricing changes | Journey.tsx policies · D13 billing comparisons, D12 markup and D08 carryover · verify_desk.py | Only current invoices and positive receipt increases surface in the cards |
| G03 | Understand affected materials, products, costs and countries | MasterAndFlowScreens.tsx · lineage/trace, BOM and D03/D20 links · test_graph_and_tracing.py | Whole billing lines are supporting evidence |
| G04 | Investigate root causes of financial changes | ManufacturingVarianceWorkspace.tsx · mv_investigations and process order evidence · test_mv_financial_suite.py | Independent review required |
| G05 | Trace affected product flows | MasterAndFlowScreens.tsx · lineage/trace, BOM and D03/D20 links · test_graph_and_tracing.py | Physical batch and graph records have different scopes |
| G06 | Calculate TP-related manufacturing variance | ManufacturingVarianceWorkspace.tsx · mv_investigations and process order evidence · test_mv_financial_suite.py | No manual adjustment approval added |
| G07 | Perform standard COGS normalization | StandardCogsWorkspace.tsx · cogs_normalization_runs and phase requests · test_cogs_workspace_suite.py | Eligibility depends on available ACC and sales |
| G08 | Determine phase-transition timing | StandardCogsWorkspace.tsx · cogs_normalization_runs and phase requests · test_cogs_workspace_suite.py | Client sign-off on thresholds pending |
| G09 | Perform inventory and GIT normalization | InventoryWorkspace.tsx · D08, D09, D22 and inv_normalization_runs · test_inventory_workspace_suite.py | Arrival monitoring operates on existing demo drafts |
| G10 | Understand when TP impacts will reach the P&L | ForecastAndAuditScreens.tsx · planning/forecast/run and desk_events · test_stage5_planning.py | Timing estimates need calibration |
| G11 | Determine which country ultimately bears the impact | InventoryAndCountryScreens.tsx · country/bridge and D20 sales · test_stage2_normalization.py | Product attribution across entities remains partial |
| G12 | Analyze normalized profitability | InventoryAndCountryScreens.tsx · country/bridge and D20 sales · test_stage2_normalization.py | Product view shows revenue and cost, not normalized product profit |
| G13 | Reconcile financial results | Variance.tsx and Journey.tsx · reconciliation/parallel and country/bridge · test_inventory_workspace_suite.py | Full conservation checks remain distributed |
| G14 | Resolve or escalate data and calculation exceptions | Exceptions.tsx · audit_exceptions and workflows/items · verify_desk.py handoff | No universal return to original transaction |
| G15 | Maintain accurate TP master data through authorized workflows | Journey.tsx policies · D13 billing comparisons, D12 markup and D08 carryover · verify_desk.py | Correction request does not activate a new rate |
| G16 | Validate calculations and supporting evidence | Variance.tsx and Journey.tsx · reconciliation/parallel and country/bridge · test_inventory_workspace_suite.py | Evidence depth varies by engine |
| G17 | Prepare financial reports | Journey.tsx packages · finance_runs, desk_events, reports/catalog and reports/export · verify_desk.py | External delivery unverified |
| G18 | Submit results for authorized review | Journey.tsx packages · finance_runs, desk_events, reports/catalog and reports/export · verify_desk.py | Return and resubmit tested through API |
| G19 | Anticipate future financial impacts | ForecastAndAuditScreens.tsx · planning/forecast/run and desk_events · test_stage5_planning.py | No client forecast accuracy sign-off |
| G20 | Analyze alternative business scenarios | ForecastAndAuditScreens.tsx · planning/forecast/run and desk_events · test_stage5_planning.py | Stored inputs and baseline tested |
| G21 | Complete assigned work before reporting deadlines | Journey.tsx home · GET /desk and intelligence/workspace · global blockers and scoped receipt counts | Deadline data unavailable |
| G22 | Identify feasible product flows that improve global after-tax profitability | ForecastAndAuditScreens.tsx · planning/optimizer/solve and desk_events · test_stage5_remediation_optimizer.py | Stakeholder decision and delivery incomplete |
