# Manufacturing Variance Intelligence — End-to-End Browser & UI Validation Report

**Target Application:** `http://127.0.0.1:8011` (Built React/Vite bundle served by FastAPI `uvicorn`)  
**Tooling:** Headless browser E2E inspection across `1440x900` desktop and `390x844` mobile viewports.

---

## 1. Runtime Integrity & Regression Checks
- **Console errors:** `0`
- **Failed HTTP responses (>= 400):** `0` across `50` initial-session requests and `31` post-fix reload requests.
- **Unchanged Teammate Screens Verified Intact:**
  - `Standard COGS Normalization` (`$142,447.63`, `0` errors)
  - `Inventory & GIT` (`$355,667.99` SOH / `$53,590.25` FIFO reserve, `0` errors)
  - `GL Reconciliation` (`GL $255,872.39` vs Recorded `$255,872.39`, diff `$0.00`, `Within tolerance · ±$1.00`, `0` errors)

## 2. End-to-End User Journeys Verified
1. **Detect & Understand (`controller.global` / Alice Chen, `2025-12`):**
   - 4 KPI Cards verified: Total `$255,872.42`, TP-Related `$223,600.22` (`87.4%`), Non-TP `$32,272.20` (`12.6%`), Unexplained `$0.00`.
   - AI Manufacturing Intelligence Brief and Proactive Alert banner (`15 outliers`, top `DEMO-ORD-0001798`, `robust z=10.99`) rendered cleanly.
   - Breakdown bars and clickable Historical Trend (`25-05` through `25-12` with `25-07` `D12 TP Markup Revision Effective` marker) rendered and pivoted periods cleanly.
2. **Product & Convention Filtering:**
   - Selecting `DEMO-FG-019` updated KPIs to **`$19,305.15`** (`$16,982.25` / `88%` TP Markup, `$2,322.90` / `12%` Non-TP, `$0.00` Unexplained), matching the `DEMO-FG-019` product table row without double-counting upstream intermediates.
   - Switching to `Markup First (Simulation)` inside `More Filters` surfaced the explicit `"Simulation Only — Non-Official Convention"` warning pill and recalculated TP/supplier cost split dynamically.
3. **Investigate & Validate (8-Section Investigation Drawer):**
   - Opened drawer on `DEMO-FG-019` (`Status: COMPLETED`, `Confidence: HIGH`).
   - Verified all 5 inner tabs (`Attribution & Agents`, `Product & SAP Graph`, `Process Orders`, `PO & TP Rules`, `Checks & Gaps`), all 5 specialist agents green, `4/4` reconciliation/governance gates verified, and recorded `Confirm Attribution` review (`POST .../review` HTTP `200`).
4. **AI Copilot Integration (`Ask Variance AI`):**
   - Query `"Separate markup vs supplier cost for DEMO-FG-019"` executed via `GEMINI_TOOL_CALLING` and cited exact DB numbers (`$19,305.15` total, `$16,982.25` TP markup, `$2,168.10` supplier cost, `$124.80` consumption, `DEMO-ORD-0001796..1799`).
5. **Horizontal RBAC Scope Lock (`controller.id` / Budi Santoso):**
   - Country selector locked to `ID`, scoped variance total rendered `$170,462.82` across `30` ID orders and `80` ID plant materials.
6. **Responsive Mobile (`390x844`) & Desktop (`1440x900`) Fixes Verified:**
   - Fixed desktop table clipping (`502.8px` clean fit inside cards with `Investigate →` always visible).
   - Fixed mobile trend bar dollar/month label wrapping overlap with card header (`y=409.6` header clearly separated from `y=488.8` chart).
