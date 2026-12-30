"""Granular RBAC catalog, 9 proposed solution-design personas, and synthetic demo accounts."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import sqlite3
from typing import Any, Dict, List, Tuple

ALL_PERMISSIONS: List[Tuple[str, str, str]] = [
    ("executive.overview.read", "Executive", "Read consolidated/regional executive overview"),
    ("financial.country_performance.read", "Finance", "Read country profitability & reported-vs-normalized bridges"),
    ("financial.normalization.read", "Finance", "Read COGS, variance & inventory normalization results"),
    ("financial.normalization.calculate", "Finance", "Execute normalization, close & variance calculations"),
    ("financial.normalization.submit", "Finance", "Submit financial close runs for approval"),
    ("financial.normalization.approve", "Finance", "Approve financial close runs & adjustments within limit"),
    ("financial.reconciliation.read", "Finance", "Inspect GL 4010000 & group elimination reconciliations"),
    ("financial.reconciliation.execute", "Finance", "Run automated GL tie-out & close reconciliation checks"),
    ("financial.exception.assign", "Governance", "Create or assign financial exceptions for investigation"),
    ("financial.exception.resolve", "Governance", "Resolve financial exceptions with audit notes"),
    ("financial.adjustment.export", "Finance", "Export watermarked financial packs (CSV/XLSX)"),
    ("traceability.material.read", "Supply Chain", "Search materials and inspect locations/BOM metadata"),
    ("traceability.graph.explore", "Supply Chain", "Run NetworkX product-flow traces & BOM explosions"),
    ("traceability.evidence.read", "Supply Chain", "Inspect underlying IC shipments, process orders & batch evidence"),
    ("manufacturing.variance.read", "Plant", "Inspect plant-level planned vs actual usage & cost variances"),
    ("manufacturing.evidence.submit", "Plant", "Submit plant operational explanations & supporting evidence"),
    ("tax.policy.read", "Tax & TP", "Read historical & effective-dated TP markup policies & duties"),
    ("tax.policy.propose", "Tax & TP", "Propose new effective-dated TP markup rule revisions"),
    ("tax.policy.approve", "Tax & TP", "Approve or reject proposed TP markup policies (SoD enforced)"),
    ("tax.policy.modify", "Tax & TP", "Modify approved TP policy parameters"),
    ("tax.scenario.evaluate", "Tax & TP", "Evaluate country tax/customs exposure & compliance constraints"),
    ("optimization.scenario.create", "Planning", "Create segregated predictive & supply-route scenarios"),
    ("optimization.scenario.compare", "Planning", "Compare route profitability, logistics & constraints"),
    ("optimization.recommendation.review", "Planning", "Review executive strategic route recommendations"),
    ("optimization.recommendation.approve", "Planning", "Approve strategic flow optimization proposals"),
    ("data.dataset.read", "Data Ops", "Read 55-table ingestion metadata & snapshots"),
    ("data.dataset.upload", "Data Ops", "Upload/import new synthetic or SAP dataset snapshots"),
    ("data.pipeline.execute", "Data Ops", "Run data quality checks, I01-I12 gates & graph rebuilds"),
    ("data.quality.manage", "Data Ops", "Manage quarantine rows & master-data consistency issues"),
    ("data.integration.configure", "Data Ops", "Manage semantic terms & integration connector settings"),
    ("data.graph.diagnostics", "Data Ops", "Inspect NetworkX MultiDiGraph structural diagnostics"),
    ("audit.financial_evidence.read", "Audit", "Read-only access to formulas, operands & financial evidence"),
    ("audit.history.read", "Audit", "Read-only inspection of close run history & audit events"),
    ("audit.report.export", "Audit", "Export immutable audit evidence & compliance packs"),
    ("methodology.policy.govern", "Tax & TP", "Govern normalization methodology parameters & phase criteria"),
    ("decision.executive.act", "Executive", "Approve, reject, defer or return validated executive decisions"),
    ("workflow.handoff.submit", "Collaboration", "Submit cross-role validations, clarifications or review requests"),
    ("admin.users.manage", "Admin", "Create, activate/deactivate and manage platform users"),
    ("admin.roles.manage", "Admin", "Inspect role definitions and permission matrices"),
    ("admin.scopes.manage", "Admin", "Assign & update user country/entity/plant scopes & approval limits"),
    ("admin.security.read", "Admin", "Inspect permission change history & security events"),
    ("admin.settings.manage", "Admin", "Manage platform policy threshold settings"),
    ("ai.assistant.use", "AI", "Query the RBAC-scoped contextual financial AI assistant"),
]

# Role definitions: (role_id, role_name, persona_key, description, approval_limit_usd, is_proposed_persona)
ROLES_DEF: List[Tuple[str, str, str, str, str, int]] = [
    # Four retained business-facing roles (is_proposed_persona = 1)
    ("ROLE-FC", "Finance Controller", "finance_controller", "Identify, calculate, normalize, reconcile and report the financial impact of intercompany transfer pricing changes", "0.00", 1),
    ("ROLE-TAX", "Transfer Pricing & Tax Specialist", "tax_specialist", "Govern transfer pricing policies, validate methodologies, evaluate tax impacts and ensure regulatory compliance", "0.00", 1),
    ("ROLE-SC", "Supply Chain Manager", "supply_chain", "Understand material movements, validate operational relationships and evaluate feasible product-flow alternatives", "0.00", 1),
    ("ROLE-CFO", "Chief Financial Officer", "cfo", "Understand enterprise-wide financial performance, evaluate strategic opportunities and make informed business decisions", "50000000.00", 1),
    # Retired standalone roles preserved in DB for historical attribution & restricted platform controls (is_proposed_persona = 0)
    ("ROLE-RFD", "Regional Finance Director", "regional_director", "Retired standalone business role — regional responsibilities consolidated via Finance geographical scopes", "2000000.00", 0),
    ("ROLE-PLANT", "Plant / Manufacturing Controller", "plant_controller", "Retired standalone business role — analytical duties shared between Finance & Supply Chain", "0.00", 0),
    ("ROLE-DATA", "Data Administrator", "data_admin", "Restricted platform technical capability (dataset ingestion, quality checks & graph diagnostics)", "0.00", 0),
    ("ROLE-AUDIT", "Auditor / Compliance Reviewer", "auditor", "Restricted independent verification capability (read-only evidence & audit trail)", "0.00", 0),
    ("ROLE-ADMIN", "System Administrator", "sys_admin", "Restricted platform IAM & security management capability", "0.00", 0),
    # Backward-compatible test roles (used by legacy pytest automated suite)
    ("ROLE-LEGACY-ANALYST", "Finance Analyst", "finance_controller", "Legacy test persona mapped to Finance Controller capabilities", "0.00", 0),
    ("ROLE-LEGACY-APPROVER", "Finance Approver", "regional_director", "Legacy test persona mapped to Finance Approval capabilities", "10000000.00", 0),
    ("ROLE-LEGACY-TAX", "Tax Approver", "tax_specialist", "Legacy test persona mapped to TP & Tax Approval capabilities", "10000000.00", 0),
    ("ROLE-LEGACY-STEWARD", "Data Steward", "data_admin", "Legacy test persona mapped to Data Administrator capabilities", "0.00", 0),
    ("ROLE-LEGACY-PLANNER", "Supply Chain Planner", "supply_chain", "Legacy test persona mapped to Supply Chain capabilities", "0.00", 0),
    ("ROLE-LEGACY-AUDITOR", "Auditor", "auditor", "Legacy test persona mapped to Auditor capabilities", "0.00", 0),
    ("ROLE-LEGACY-ROOT", "Administrator", "sys_admin", "Legacy test super-persona for legacy admin API tests", "50000000.00", 0),
]

ROLE_PERMISSIONS_MAP: Dict[str, List[str]] = {
    "ROLE-CFO": [
        "executive.overview.read",
        "financial.country_performance.read",
        "financial.normalization.read",
        "financial.normalization.approve",
        "financial.reconciliation.read",
        "financial.exception.assign",
        "financial.exception.resolve",
        "financial.adjustment.export",
        "traceability.material.read",
        "traceability.graph.explore",
        "traceability.evidence.read",
        "tax.policy.read",
        "tax.scenario.evaluate",
        "optimization.scenario.compare",
        "optimization.recommendation.review",
        "optimization.recommendation.approve",
        "decision.executive.act",
        "workflow.handoff.submit",
        "audit.history.read",
        "ai.assistant.use",
    ],
    "ROLE-RFD": [
        "executive.overview.read",
        "financial.country_performance.read",
        "financial.normalization.read",
        "financial.normalization.approve",
        "financial.reconciliation.read",
        "financial.exception.assign",
        "financial.exception.resolve",
        "financial.adjustment.export",
        "traceability.material.read",
        "traceability.graph.explore",
        "traceability.evidence.read",
        "tax.policy.read",
        "optimization.scenario.compare",
        "optimization.recommendation.review",
        "audit.history.read",
        "ai.assistant.use",
    ],
    "ROLE-FC": [
        "executive.overview.read",
        "financial.country_performance.read",
        "financial.normalization.read",
        "financial.normalization.calculate",
        "financial.normalization.submit",
        "financial.reconciliation.read",
        "financial.reconciliation.execute",
        "financial.exception.assign",
        "financial.adjustment.export",
        "traceability.material.read",
        "traceability.graph.explore",
        "traceability.evidence.read",
        "manufacturing.variance.read",
        "tax.policy.read",
        "workflow.handoff.submit",
        "data.dataset.read",
        "audit.financial_evidence.read",
        "audit.history.read",
        "ai.assistant.use",
    ],
    "ROLE-TAX": [
        "executive.overview.read",
        "financial.country_performance.read",
        "financial.normalization.read",
        "tax.policy.read",
        "tax.policy.propose",
        "tax.policy.approve",
        "tax.scenario.evaluate",
        "methodology.policy.govern",
        "traceability.material.read",
        "traceability.graph.explore",
        "traceability.evidence.read",
        "optimization.scenario.compare",
        "optimization.recommendation.review",
        "workflow.handoff.submit",
        "data.dataset.read",
        "audit.financial_evidence.read",
        "financial.adjustment.export",
        "ai.assistant.use",
    ],
    "ROLE-SC": [
        "executive.overview.read",
        "financial.normalization.read",
        "traceability.material.read",
        "traceability.graph.explore",
        "traceability.evidence.read",
        "manufacturing.variance.read",
        "optimization.scenario.create",
        "optimization.scenario.compare",
        "optimization.recommendation.review",
        "financial.exception.assign",
        "workflow.handoff.submit",
        "data.dataset.read",
        "financial.adjustment.export",
        "ai.assistant.use",
    ],
    "ROLE-PLANT": [
        "executive.overview.read",
        "manufacturing.variance.read",
        "manufacturing.evidence.submit",
        "financial.normalization.read",
        "financial.exception.assign",
        "traceability.material.read",
        "traceability.graph.explore",
        "traceability.evidence.read",
        "ai.assistant.use",
    ],
    # STRICT SEPARATION: Data Admin cannot read confidential country P&L or approve financial close!
    "ROLE-DATA": [
        "data.dataset.read",
        "data.dataset.upload",
        "data.pipeline.execute",
        "data.quality.manage",
        "data.integration.configure",
        "data.graph.diagnostics",
        "traceability.material.read",
        "traceability.graph.explore",
        "audit.history.read",
    ],
    # STRICT READ-ONLY: Auditor cannot calculate, upload, resolve, propose, or approve
    "ROLE-AUDIT": [
        "executive.overview.read",
        "financial.country_performance.read",
        "financial.normalization.read",
        "financial.reconciliation.read",
        "traceability.material.read",
        "traceability.graph.explore",
        "traceability.evidence.read",
        "manufacturing.variance.read",
        "tax.policy.read",
        "audit.financial_evidence.read",
        "audit.history.read",
        "audit.report.export",
        "financial.adjustment.export",
    ],
    # STRICT IAM ISOLATION: System Admin cannot read confidential financial P&L or approve financial adjustments!
    "ROLE-ADMIN": [
        "admin.users.manage",
        "admin.roles.manage",
        "admin.scopes.manage",
        "admin.security.read",
        "admin.settings.manage",
        "audit.history.read",
    ],
}

# Map legacy roles cleanly so all 65 existing tests pass seamlessly
ROLE_PERMISSIONS_MAP["ROLE-LEGACY-ANALYST"] = ROLE_PERMISSIONS_MAP["ROLE-FC"] + [
    "tax.policy.propose",
    "optimization.scenario.create",
    "optimization.scenario.compare",
    "data.dataset.read",
]
ROLE_PERMISSIONS_MAP["ROLE-LEGACY-APPROVER"] = ROLE_PERMISSIONS_MAP["ROLE-RFD"]
ROLE_PERMISSIONS_MAP["ROLE-LEGACY-TAX"] = ROLE_PERMISSIONS_MAP["ROLE-TAX"] + [
    "financial.normalization.approve",
]
ROLE_PERMISSIONS_MAP["ROLE-LEGACY-STEWARD"] = ROLE_PERMISSIONS_MAP["ROLE-DATA"] + [
    "tax.policy.propose",
]
ROLE_PERMISSIONS_MAP["ROLE-LEGACY-PLANNER"] = ROLE_PERMISSIONS_MAP["ROLE-SC"]
ROLE_PERMISSIONS_MAP["ROLE-LEGACY-AUDITOR"] = ROLE_PERMISSIONS_MAP["ROLE-AUDIT"]
ROLE_PERMISSIONS_MAP["ROLE-LEGACY-ROOT"] = [p[0] for p in ALL_PERMISSIONS]

# Demo Users: (user_id, display_name, email, title, department, role_ids, countries, entities, plants, regions, approval_limit_usd)
DEMO_USERS: List[Dict[str, Any]] = [
    {
        "user_id": "cfo.global",
        "display_name": "Elena Vance",
        "email": "elena.vance@demo-iff.local",
        "title": "Chief Financial Officer (Proposed Persona)",
        "department": "Executive Finance",
        "role_ids": ["ROLE-CFO"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "50000000.00",
    },
    {
        "user_id": "director.apac",
        "display_name": "Marcus Tan",
        "email": "marcus.tan@demo-iff.local",
        "title": "Regional Finance Director — ASEAN (Proposed Persona)",
        "department": "Greater Asia Taste Finance",
        "role_ids": ["ROLE-RFD"],
        "countries": ["ID", "TH", "PH"],
        "entities": ["DEMO-E-ID", "DEMO-E-TH", "DEMO-E-PH"],
        "plants": ["DEMO-P-ID1", "DEMO-P-ID2", "DEMO-P-TH1", "DEMO-P-TH2", "DEMO-P-PH1"],
        "regions": ["ASEAN"],
        "approval_limit_usd": "2000000.00",
    },
    {
        "user_id": "controller.global",
        "display_name": "Alice Chen",
        "email": "alice.chen@demo-iff.local",
        "title": "Group Finance Controller (Proposed Persona)",
        "department": "Financial Controllership",
        "role_ids": ["ROLE-FC"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "controller.id",
        "display_name": "Budi Santoso",
        "email": "budi.santoso@demo-iff.local",
        "title": "Indonesia Finance Controller (Country-Scoped)",
        "department": "Indonesia Controlling",
        "role_ids": ["ROLE-FC"],
        "countries": ["ID"],
        "entities": ["DEMO-E-ID"],
        "plants": ["DEMO-P-ID1", "DEMO-P-ID2"],
        "regions": ["ID"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "tax.specialist",
        "display_name": "Priya Nair",
        "email": "priya.nair@demo-iff.local",
        "title": "Transfer Pricing & Tax Specialist (Proposed Persona)",
        "department": "Global Tax & Transfer Pricing",
        "role_ids": ["ROLE-TAX"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "supply.manager",
        "display_name": "Liam O'Connor",
        "email": "liam.oconnor@demo-iff.local",
        "title": "Supply Chain Manager (Proposed Persona)",
        "department": "Greater Asia Supply Chain",
        "role_ids": ["ROLE-SC"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "plant.id1",
        "display_name": "Siti Rahayu",
        "email": "siti.rahayu@demo-iff.local",
        "title": "Plant Manufacturing Controller — Indonesia (Plant-Scoped)",
        "department": "Indonesia Manufacturing",
        "role_ids": ["ROLE-PLANT"],
        "countries": ["ID"],
        "entities": ["DEMO-E-ID"],
        "plants": ["DEMO-P-ID1", "DEMO-P-ID2"],
        "regions": ["ID"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "data.admin",
        "display_name": "Rajesh Kumar",
        "email": "rajesh.kumar@demo-iff.local",
        "title": "Data Administrator / Engineer (Proposed Persona)",
        "department": "Enterprise Data Platform",
        "role_ids": ["ROLE-DATA"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["PLATFORM"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "auditor.compliance",
        "display_name": "David Miller",
        "email": "david.miller@demo-iff.local",
        "title": "Auditor / Compliance Reviewer (Proposed Persona)",
        "department": "Internal Audit & SOX Compliance",
        "role_ids": ["ROLE-AUDIT"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "sys.admin",
        "display_name": "Nadia Al-Mansoor",
        "email": "nadia.mansoor@demo-iff.local",
        "title": "System Administrator (Proposed Persona)",
        "department": "Identity & Platform Security",
        "role_ids": ["ROLE-ADMIN"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["PLATFORM"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "multi.leader",
        "display_name": "Vikram Mehta",
        "email": "vikram.mehta@demo-iff.local",
        "title": "APAC Finance & Tax Dual-Role Executive",
        "department": "Executive Governance",
        "role_ids": ["ROLE-RFD", "ROLE-TAX"],
        "countries": ["ID", "TH", "PH", "NL"],
        "entities": ["DEMO-E-ID", "DEMO-E-TH", "DEMO-E-PH", "DEMO-E-NL"],
        "plants": ["DEMO-P-ID1", "DEMO-P-ID2", "DEMO-P-TH1", "DEMO-P-TH2", "DEMO-P-PH1", "DEMO-P-NL1", "DEMO-P-NL2"],
        "regions": ["ASEAN+NL"],
        "approval_limit_usd": "2000000.00",
    },
    # Legacy automated test accounts preserved with exact backwards compatibility
    {
        "user_id": "alice.analyst",
        "display_name": "Alice Analyst (Test)",
        "email": "alice.analyst@demo-iff.local",
        "title": "Test Finance Analyst",
        "department": "Test",
        "role_ids": ["ROLE-LEGACY-ANALYST", "ROLE-LEGACY-TAX"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "diana.approver",
        "display_name": "Diana Approver (Test)",
        "email": "diana.approver@demo-iff.local",
        "title": "Test Finance Approver",
        "department": "Test",
        "role_ids": ["ROLE-LEGACY-APPROVER"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "10000000.00",
    },
    {
        "user_id": "bob.tax",
        "display_name": "Bob Tax (Test)",
        "email": "bob.tax@demo-iff.local",
        "title": "Test Tax Approver",
        "department": "Test",
        "role_ids": ["ROLE-LEGACY-TAX"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "10000000.00",
    },
    {
        "user_id": "carl.auditor",
        "display_name": "Carl Auditor (Test)",
        "email": "carl.auditor@demo-iff.local",
        "title": "Test Auditor",
        "department": "Test",
        "role_ids": ["ROLE-LEGACY-AUDITOR"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "sam.steward",
        "display_name": "Sam Steward (Test)",
        "email": "sam.steward@demo-iff.local",
        "title": "Test Data Steward",
        "department": "Test",
        "role_ids": ["ROLE-LEGACY-STEWARD"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["PLATFORM"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "pat.planner",
        "display_name": "Pat Planner (Test)",
        "email": "pat.planner@demo-iff.local",
        "title": "Test Supply Chain Planner",
        "department": "Test",
        "role_ids": ["ROLE-LEGACY-PLANNER"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "0.00",
    },
    {
        "user_id": "admin.root",
        "display_name": "Admin Root (Test)",
        "email": "admin.root@demo-iff.local",
        "title": "Test Administrator",
        "department": "Test",
        "role_ids": ["ROLE-LEGACY-ROOT"],
        "countries": ["*"],
        "entities": ["*"],
        "plants": ["*"],
        "regions": ["GLOBAL"],
        "approval_limit_usd": "50000000.00",
    },
]


# Dedicated demonstration accounts keep preparation separate from sign-off.
for key, label, source, account, name in [
    ("ROLE-PREP", "Finance Analyst • Preparation", "ROLE-FC", "analyst.finance", "Maya Rao"),
    ("ROLE-REVIEW", "Finance Controller • Review", "ROLE-RFD", "review.finance", "Daniel Tan"),
]:
    ROLES_DEF.append((key, label, "finance_controller", label, "0.00", 1))
    ROLE_PERMISSIONS_MAP[key] = list(ROLE_PERMISSIONS_MAP[source])
    DEMO_USERS.append(dict(user_id=account, display_name=name, email=account+"@demo-iff.local",
                           title=label, department="Finance", role_ids=[key], countries=["*"],
                           entities=["*"], plants=["*"], regions=["GLOBAL"], approval_limit_usd="0.00"))


def seed_rbac_tables(conn: sqlite3.Connection) -> None:
    """Idempotently populate auth_permissions, auth_roles, auth_role_permissions, auth_users, and auth_user_scopes."""
    now = datetime.now(timezone.utc).isoformat()

    for perm_key, domain, desc in ALL_PERMISSIONS:
        conn.execute(
            """
            INSERT INTO auth_permissions (permission_key, domain, description)
            VALUES (?, ?, ?)
            ON CONFLICT(permission_key) DO UPDATE SET
                domain = excluded.domain,
                description = excluded.description
            """,
            (perm_key, domain, desc),
        )

    for role_id, role_name, persona_key, desc, limit_usd, is_prop in ROLES_DEF:
        conn.execute(
            """
            INSERT INTO auth_roles (role_id, role_name, persona_key, description, approval_limit_usd, is_proposed_persona)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(role_id) DO UPDATE SET
                role_name = excluded.role_name,
                persona_key = excluded.persona_key,
                description = excluded.description,
                approval_limit_usd = excluded.approval_limit_usd,
                is_proposed_persona = excluded.is_proposed_persona
            """,
            (role_id, role_name, persona_key, desc, limit_usd, is_prop),
        )

    conn.execute("DELETE FROM auth_role_permissions")
    for role_id, perms in ROLE_PERMISSIONS_MAP.items():
        for perm_key in perms:
            conn.execute(
                "INSERT OR IGNORE INTO auth_role_permissions (role_id, permission_key) VALUES (?, ?)",
                (role_id, perm_key),
            )

    for u in DEMO_USERS:
        exists = conn.execute("SELECT 1 FROM auth_users WHERE user_id = ?", (u["user_id"],)).fetchone()
        if not exists:
            conn.execute(
                """
                INSERT INTO auth_users (user_id, display_name, email, title, department, is_active, is_demo_account, created_at)
                VALUES (?, ?, ?, ?, ?, 1, 1, ?)
                """,
                (u["user_id"], u["display_name"], u["email"], u["title"], u["department"], now),
            )
            for rid in u["role_ids"]:
                conn.execute(
                    "INSERT OR IGNORE INTO auth_user_roles (user_id, role_id, assigned_by, assigned_at) VALUES (?, ?, 'system.seed', ?)",
                    (u["user_id"], rid, now),
                )
            conn.execute(
                """
                INSERT OR IGNORE INTO auth_user_scopes (
                    scope_id, user_id, regions_json, countries_json, entity_ids_json,
                    plant_ids_json, business_units_json, period_from, period_to,
                    max_sensitivity, approval_limit_usd, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, '2023-01', '2026-12', 'CONFIDENTIAL', ?, ?)
                """,
                (
                    f"SCP-{u['user_id']}",
                    u["user_id"],
                    json.dumps(u["regions"]),
                    json.dumps(u["countries"]),
                    json.dumps(u["entities"]),
                    json.dumps(u["plants"]),
                    json.dumps(["Greater Asia Taste"]),
                    u["approval_limit_usd"],
                    now,
                ),
            )

