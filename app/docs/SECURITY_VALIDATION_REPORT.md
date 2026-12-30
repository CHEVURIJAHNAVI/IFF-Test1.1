# Security & RBAC Validation Report — IFF UC02 (Post-Remediation)

## 1. Consolidated 4-Role Governance Model
Only four business-facing role types appear in the workspace switcher:
- **Finance Controller (`ROLE-FC`)** — Budi Santoso (`controller.id`, ID scoped) & Alice Chen (`controller.global`, Global)
- **Transfer Pricing & Tax Specialist (`ROLE-TAX`)** — Priya Nair (`tax.specialist`) & Vikram Mehta
- **Supply Chain Manager (`ROLE-SC`)** — Liam O'Connor (`supply.manager`)
- **Chief Financial Officer (`ROLE-CFO`)** — Elena Vance (`cfo.global`)

## 2. P0 Authentication & Data-Scope Remediation Verified
| Control / Vulnerability | Audit Defect Baseline | Remediated Behavior (Verified in `pytest` & Chromium) |
|---|---|---|
| **Fail-Closed Auth (`auth/rbac.py`)** | Raw `X-User-Id: cfo.global` spoof & anonymous `alice.analyst` fallback returned `200 OK` | Unauthenticated requests & raw `X-User-Id` headers without valid `Bearer` token fail closed with **`401 Unauthorized`**; identity/role header mismatches fail with **`403 Forbidden`** |
| **Session Signing & Revocation** | Unsigned plaintext session IDs with no logout invalidation | Cryptographically signed HMAC-SHA256 session tokens (`s1.<b64>.<sig>`); `POST /api/v1/auth/logout` deletes DB session so subsequent reuse returns **`401`** |
| **OIDC JWT Validation** | Unverified bearer JWT path | `_verify_oidc_jwt()` validates HS256 signature (`OIDC_JWT_SECRET`), `exp`, `iss` (`OIDC_ISSUER`), `aud` (`OIDC_AUDIENCE`), and `sub` |
| **Production Demo Gate** | Always enabled demo persona login | `UC02_ENV=production` or `UC02_ENABLE_DEMO_SWITCHER=false` disables `/api/v1/auth/demo-personas` (`personas: []`) and blocks `/api/v1/auth/demo-login` (`403`) |
| **Horizontal Graph/Lineage Scope (`v1_routes.py`)** | Unrestricted graph/bilateral/CK13N/batch routes | `/lineage/trace`, `/lineage/bom-explode`, `/lineage/batch/{id}`, `/country/bilateral-check`, `/context/lineage/{id}`, and `/context/ck13n-drilldown` enforce caller `FinanceScope` (`403` / redaction on out-of-scope records) |
| **PDF & 7-Sheet XLSX Exports (`report_suite.py`)** | Ignored caller `FinanceScope`, leaking global entities to `controller.id` | All 7 sheets + 3-page PyMuPDF PDF strictly scoped by caller `entity_id`/`plant_id`/`country`; binary parse verified `DEMO-E-ID` only for `controller.id` |
| **Tax Audit Events (`v1_routes.py`)** | Returned `403` to `tax.specialist` in UI `Audit Event Log` | Permits `tax.policy.read` / `financial.exception.resolve` on domain events (`200 OK`, verified `101` rows in Chromium) while stripping `ADMIN_*` / `IAM_*` logs |

## 3. Verification Evidence
- `tests/test_stage1_remediation_security.py` + `tests/test_rbac_and_intelligence.py` + `tests/test_stage2_remediation_reporting.py`: **All passing inside full `128 / 128` backend `pytest` suite.**
