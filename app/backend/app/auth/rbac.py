"""Server-enforced Granular RBAC, DB Session Resolution, Data-Scope Isolation & SoD Enforcement."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple
import uuid

from fastapi import Header, HTTPException

from app.core.decimal_utils import D, ZERO
from app.db.state2_db import DEFAULT_DB_PATH, get_db_connection

_TOKEN_SECRET = os.getenv("UC02_TOKEN_SECRET", "uc02-dev-signing-key-change-in-prod").encode("utf-8")


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64u_decode(data: str) -> bytes:
    pad = "=" * ((4 - len(data) % 4) % 4)
    return base64.urlsafe_b64decode(data + pad)


def _sign_session_id(jti: str, user_id: str, exp_epoch: int, role_id: str = "") -> str:
    payload_b64 = _b64u_encode(json.dumps({"jti": jti, "sub": user_id, "exp": exp_epoch, "rid": role_id}, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(_TOKEN_SECRET, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"s1.{payload_b64}.{sig}"


def _verify_signed_session_token(token: str) -> Optional[Dict[str, Any]]:
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "s1":
        return None
    payload_b64, sig = parts[1], parts[2]
    expected_sig = hmac.new(_TOKEN_SECRET, payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        claims = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
        if int(claims.get("exp", 0)) < int(datetime.now(timezone.utc).timestamp()):
            raise HTTPException(status_code=401, detail="Session token has expired.")
        return claims
    except HTTPException:
        raise
    except Exception:
        return None


def _verify_oidc_jwt(token: str) -> Dict[str, Any]:
    """Fail-closed OIDC HS256 JWT validation verifying signature, exp, iss, and aud."""
    oidc_issuer = os.getenv("OIDC_ISSUER", "").strip()
    oidc_audience = os.getenv("OIDC_AUDIENCE", "").strip()
    oidc_secret = os.getenv("OIDC_JWT_SECRET", "").strip()
    if not oidc_issuer or not oidc_secret:
        raise HTTPException(status_code=401, detail="Invalid authentication token or OIDC provider unconfigured.")
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=401, detail="Malformed bearer JWT.")
    hdr_b64, pay_b64, sig_b64 = parts
    try:
        header = json.loads(_b64u_decode(hdr_b64).decode("utf-8"))
        claims = json.loads(_b64u_decode(pay_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=401, detail="Unreadable JWT payload.") from exc
    if header.get("alg") != "HS256":
        raise HTTPException(status_code=401, detail="Unsupported JWT signing algorithm; HS256 required.")
    signing_input = f"{hdr_b64}.{pay_b64}".encode("ascii")
    expected_sig = _b64u_encode(hmac.new(oidc_secret.encode("utf-8"), signing_input, hashlib.sha256).digest())
    if not hmac.compare_digest(sig_b64, expected_sig):
        raise HTTPException(status_code=401, detail="Invalid JWT signature.")
    now_ts = int(datetime.now(timezone.utc).timestamp())
    if int(claims.get("exp", 0)) < now_ts:
        raise HTTPException(status_code=401, detail="OIDC token has expired.")
    if claims.get("iss") != oidc_issuer:
        raise HTTPException(status_code=401, detail="OIDC issuer mismatch.")
    if oidc_audience:
        aud = claims.get("aud")
        aud_ok = (aud == oidc_audience) or (isinstance(aud, list) and oidc_audience in aud)
        if not aud_ok:
            raise HTTPException(status_code=401, detail="OIDC audience mismatch.")
    if not claims.get("sub"):
        raise HTTPException(status_code=401, detail="OIDC token missing subject claim.")
    return claims

VALID_ROLES = (
    "Chief Financial Officer",
    "Chief Financial Officer (CFO)",
    "Regional Finance Director",
    "Finance Controller",
    "Transfer Pricing & Tax Specialist",
    "Transfer Pricing / Tax Specialist",
    "Supply Chain Manager",
    "Plant / Manufacturing Controller",
    "Data Administrator",
    "Auditor / Compliance Reviewer",
    "System Administrator",
    # Backward-compatible test roles
    "Data Steward",
    "Finance Analyst",
    "Finance Approver",
    "Tax Approver",
    "Supply Chain Planner",
    "Auditor",
    "Administrator",
)

# Navigation configuration driven strictly by server-side permissions
INTENT_NAV_CATALOG: List[Dict[str, Any]] = [
    {
        "group": "Overview",
        "page_id": "overview",
        "label_by_persona": {
            "cfo": "Executive Overview",
            "regional_director": "Regional Overview",
            "finance_controller": "Finance Workspace",
            "tax_specialist": "TP & Tax Overview",
            "supply_chain": "Supply Chain Overview",
            "plant_controller": "Plant Overview",
            "data_admin": "Data Operations",
            "auditor": "Audit Overview",
            "sys_admin": "User Management",
        },
        "any_perms": ["executive.overview.read", "data.dataset.read", "admin.users.manage", "audit.history.read"],
    },
    {
        "group": "Understand",
        "page_id": "country",
        "label": "Country Performance",
        "label_by_persona": {"finance_controller": "Country Profit Bridge"},
        "any_perms": ["financial.country_performance.read"],
    },
    {
        "group": "Understand",
        "page_id": "impact",
        "label": "Transfer Pricing Impact Explorer",
        "label_by_persona": {
            "tax_specialist": "Intercompany Impact Explorer",
            "supply_chain": "Global Product Network",
            "plant_controller": "BOM Explorer",
            "auditor": "Data Lineage",
        },
        "any_perms": ["traceability.graph.explore"],
    },
    {
        "group": "Understand",
        "page_id": "policies",
        "label": "Transfer Pricing Policies",
        "any_perms": ["tax.policy.read"],
    },
    {
        "group": "Investigate",
        "page_id": "variance",
        "label": "Manufacturing Variance",
        "label_by_persona": {"plant_controller": "Production Variance"},
        "any_perms": ["manufacturing.variance.read"],
    },
    {
        "group": "Investigate",
        "page_id": "cogs",
        "label": "Standard COGS Normalization",
        "any_perms": ["financial.normalization.read"],
        "exclude_personas": ["cfo", "supply_chain", "auditor", "data_admin", "sys_admin"],
    },
    {
        "group": "Investigate",
        "page_id": "inventory",
        "label": "Inventory & GIT",
        "label_by_persona": {
            "supply_chain": "Inventory Exposure",
            "plant_controller": "Inventory Impact",
        },
        "any_perms": ["financial.normalization.read"],
        "exclude_personas": ["cfo", "tax_specialist", "auditor", "data_admin", "sys_admin"],
    },
    {
        "group": "Investigate",
        "page_id": "reconciliation",
        "label": "GL Reconciliation",
        "label_by_persona": {"auditor": "Reconciliation History", "cfo": "Financial Controls"},
        "any_perms": ["financial.reconciliation.read"],
    },
    {
        "group": "Plan & Optimize",
        "page_id": "forecast",
        "label": "Forecast & Scenarios",
        "label_by_persona": {"supply_chain": "Demand & Impact Forecasts"},
        "any_perms": ["optimization.scenario.compare", "optimization.scenario.create", "tax.scenario.evaluate"],
    },
    {
        "group": "Plan & Optimize",
        "page_id": "optimization",
        "label": "Global Flow Optimization",
        "label_by_persona": {"supply_chain": "Route Optimization", "tax_specialist": "Tax & Customs Exposure"},
        "any_perms": ["optimization.scenario.compare", "optimization.recommendation.review", "tax.scenario.evaluate"],
    },
    {
        "group": "Review & Approve",
        "page_id": "exceptions",
        "label": "Exceptions & Reviews",
        "label_by_persona": {
            "regional_director": "Review & Approvals",
            "tax_specialist": "Compliance Reviews",
            "auditor": "Compliance Exceptions",
        },
        "any_perms": ["financial.exception.assign", "financial.exception.resolve", "tax.policy.approve", "audit.financial_evidence.read"],
    },
    {
        "group": "Review & Approve",
        "page_id": "close",
        "label": "Financial Close",
        "any_perms": ["financial.normalization.calculate", "financial.normalization.submit", "financial.normalization.approve"],
        "exclude_personas": ["cfo"],
    },
    {
        "group": "Review & Approve",
        "page_id": "reports",
        "label": "Reports",
        "label_by_persona": {
            "cfo": "Executive Reports",
            "auditor": "Audit Reports",
        },
        "any_perms": ["financial.adjustment.export", "audit.report.export"],
    },
    {
        "group": "Review & Approve",
        "page_id": "audit_evidence",
        "label": "Financial Evidence & Approvals",
        "any_perms": ["audit.financial_evidence.read"],
        "only_personas": ["auditor"],
    },
    {
        "group": "Manage",
        "page_id": "data_quality",
        "label": "Data Quality & Sources",
        "any_perms": ["data.dataset.read", "data.quality.manage"],
    },
    {
        "group": "Manage",
        "page_id": "graph_diag",
        "label": "Pipeline & Graph Diagnostics",
        "any_perms": ["data.graph.diagnostics", "data.pipeline.execute"],
    },
    {
        "group": "Manage",
        "page_id": "admin_iam",
        "label": "Users, Roles & Scopes",
        "any_perms": ["admin.users.manage", "admin.roles.manage", "admin.scopes.manage"],
    },
    {
        "group": "Manage",
        "page_id": "admin_security",
        "label": "Security, Settings & Audit Logs",
        "any_perms": ["admin.security.read", "admin.settings.manage", "data.integration.configure"],
    },
]


@dataclass(frozen=True)
class ActorContext:
    user_id: str
    display_name: str
    role: str
    role_id: str
    persona_key: str
    permissions: FrozenSet[str]
    allowed_regions: Tuple[str, ...]
    allowed_countries: Tuple[str, ...]
    allowed_entities: Tuple[str, ...]
    allowed_plants: Tuple[str, ...]
    allowed_business_units: Tuple[str, ...]
    period_from: str
    period_to: str
    max_sensitivity: str
    approval_limit_usd: Decimal
    acting_mode: str
    authorized_roles: Tuple[str, ...]
    correlation_id: str

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions

    def is_global_countries(self) -> bool:
        return "*" in self.allowed_countries

    def is_global_entities(self) -> bool:
        return "*" in self.allowed_entities

    def is_global_plants(self) -> bool:
        return "*" in self.allowed_plants

    def is_country_allowed(self, country: str) -> bool:
        if self.is_global_countries():
            return True
        return country.upper() in {c.upper() for c in self.allowed_countries}

    def is_entity_allowed(self, entity_id: str) -> bool:
        if self.is_global_entities():
            return True
        return entity_id.upper() in {e.upper() for e in self.allowed_entities}

    def is_plant_allowed(self, plant_id: str) -> bool:
        if self.is_global_plants():
            return True
        return plant_id.upper() in {p.upper() for p in self.allowed_plants}


def _load_actor_from_db(
    *,
    user_id: str,
    requested_role_name: Optional[str],
    acting_mode: str,
    correlation_id: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> ActorContext:
    conn = get_db_connection(db_path)
    try:
        user_row = conn.execute(
            "SELECT user_id, display_name, is_active FROM auth_users WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if not user_row:
            raise HTTPException(status_code=403, detail=f"Unknown or unprovisioned user '{user_id}'.")
        if int(user_row["is_active"]) != 1:
            raise HTTPException(status_code=403, detail=f"User account '{user_id}' is deactivated.")

        assigned_roles = conn.execute(
            """
            SELECT r.role_id, r.role_name, r.persona_key, r.approval_limit_usd
            FROM auth_user_roles ur
            JOIN auth_roles r ON r.role_id = ur.role_id
            WHERE ur.user_id = ?
            ORDER BY r.role_id
            """,
            (user_id,),
        ).fetchall()
        if not assigned_roles:
            raise HTTPException(status_code=403, detail=f"User '{user_id}' has no assigned roles.")

        assigned_names = tuple(r["role_name"] for r in assigned_roles)
        chosen = assigned_roles[0]
        if requested_role_name:
            matches = [r for r in assigned_roles if r["role_name"] == requested_role_name]
            if not matches:
                raise HTTPException(
                    status_code=403,
                    detail=f"Security check failed: user '{user_id}' is not authorized for role '{requested_role_name}'.",
                )
            chosen = matches[0]

        perms_rows = conn.execute(
            "SELECT permission_key FROM auth_role_permissions WHERE role_id = ?",
            (chosen["role_id"],),
        ).fetchall()
        perms = frozenset(r["permission_key"] for r in perms_rows)

        scope_row = conn.execute(
            "SELECT * FROM auth_user_scopes WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if scope_row:
            regions = tuple(json.loads(scope_row["regions_json"]))
            countries = tuple(json.loads(scope_row["countries_json"]))
            entities = tuple(json.loads(scope_row["entity_ids_json"]))
            plants = tuple(json.loads(scope_row["plant_ids_json"]))
            bus = tuple(json.loads(scope_row["business_units_json"]))
            p_from = scope_row["period_from"]
            p_to = scope_row["period_to"]
            sens = scope_row["max_sensitivity"]
            limit_usd = min(D(scope_row["approval_limit_usd"]), D(chosen["approval_limit_usd"])) if D(chosen["approval_limit_usd"]) > ZERO else D(scope_row["approval_limit_usd"])
        else:
            regions, countries, entities, plants, bus = ("GLOBAL",), ("*",), ("*",), ("*",), ("Greater Asia Taste",)
            p_from, p_to, sens = "2023-01", "2026-12", "STANDARD"
            limit_usd = D(chosen["approval_limit_usd"])

        return ActorContext(
            user_id=user_row["user_id"],
            display_name=user_row["display_name"],
            role=chosen["role_name"],
            role_id=chosen["role_id"],
            persona_key=chosen["persona_key"],
            permissions=perms,
            allowed_regions=regions,
            allowed_countries=countries,
            allowed_entities=entities,
            allowed_plants=plants,
            allowed_business_units=bus,
            period_from=p_from,
            period_to=p_to,
            max_sensitivity=sens,
            approval_limit_usd=limit_usd,
            acting_mode=acting_mode,
            authorized_roles=assigned_names,
            correlation_id=correlation_id,
        )
    finally:
        conn.close()


_REVOKED_TOKENS: set[str] = set()


def _portable_demo_sessions() -> bool:
    """Vercel instances do not share SQLite, so demo sessions must be restorable from the signed token."""
    return (
        bool(os.getenv("VERCEL"))
        and bool(os.getenv("UC02_TOKEN_SECRET"))
        and os.getenv("UC02_ENV", "development").strip().lower() != "production"
        and os.getenv("UC02_ENABLE_DEMO_SWITCHER", "true").strip().lower() not in {"0", "false", "no"}
    )


def _restore_demo_session(conn: Any, session_token: str, claims: Dict[str, Any]) -> None:
    """Recreate a session issued by another instance. Logout is only enforced on the instance that handled it."""
    if session_token in _REVOKED_TOKENS:
        return
    conn.execute(
        """
        INSERT OR IGNORE INTO auth_sessions (session_token, user_id, active_role_id, acting_mode, created_at, expires_at)
        SELECT ?, u.user_id, ur.role_id, 'DEMO_PERSONA', ?, ?
        FROM auth_users u
        JOIN auth_user_roles ur ON ur.user_id = u.user_id
        WHERE u.user_id = ? AND ur.role_id = ? AND u.is_active = 1
        """,
        (
            session_token,
            datetime.now(timezone.utc).isoformat(),
            datetime.fromtimestamp(int(claims["exp"]), timezone.utc).isoformat(),
            claims.get("sub"),
            claims.get("rid"),
        ),
    )
    conn.commit()


def resolve_actor_from_token(session_token: str, correlation_id: str = "corr-local", db_path: Path = DEFAULT_DB_PATH) -> ActorContext:
    # 1. Signed UC02 Session Token (s1.<b64>.<sig>)
    if session_token.startswith("s1."):
        claims = _verify_signed_session_token(session_token)
        if not claims:
            raise HTTPException(status_code=401, detail="Invalid or tampered session token signature.")
    elif session_token.count(".") == 2:
        # 2. OIDC JWT Bearer Token (verified against OIDC_ISSUER / OIDC_AUDIENCE / OIDC_JWT_SECRET)
        claims = _verify_oidc_jwt(session_token)
        return _load_actor_from_db(
            user_id=str(claims["sub"]),
            requested_role_name=claims.get("role"),
            acting_mode="OIDC_JWT",
            correlation_id=correlation_id,
            db_path=db_path,
        )
    else:
        raise HTTPException(status_code=401, detail="Invalid or unsigned session token.")

    session_sql = """
        SELECT s.user_id, s.acting_mode, s.expires_at, r.role_name
        FROM auth_sessions s
        JOIN auth_roles r ON r.role_id = s.active_role_id
        WHERE s.session_token = ?
    """
    conn = get_db_connection(db_path)
    try:
        sess = conn.execute(session_sql, (session_token,)).fetchone()
        if not sess and _portable_demo_sessions():
            _restore_demo_session(conn, session_token, claims)
            sess = conn.execute(session_sql, (session_token,)).fetchone()
    finally:
        conn.close()
    if not sess:
        raise HTTPException(status_code=401, detail="Invalid, revoked, or expired session token.")
    if datetime.fromisoformat(sess["expires_at"]) < datetime.now(timezone.utc):
        raise HTTPException(status_code=401, detail="Session token has expired.")
    return _load_actor_from_db(
        user_id=sess["user_id"],
        requested_role_name=sess["role_name"],
        acting_mode=sess["acting_mode"],
        correlation_id=correlation_id,
        db_path=db_path,
    )


def get_actor_context(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    x_user_id: Optional[str] = Header(default=None, alias="X-User-Id"),
    x_user_role: Optional[str] = Header(default=None, alias="X-User-Role"),
    x_correlation_id: str = Header(default="", alias="X-Correlation-Id"),
) -> ActorContext:
    """Fail-closed server-side authentication. Unauthenticated requests and raw X-User-Id headers are rejected with 401."""
    corr = (x_correlation_id if isinstance(x_correlation_id, str) else "").strip() or "corr-local"

    token = ""
    if isinstance(authorization, str) and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif isinstance(x_session_token, str) and x_session_token.strip():
        token = x_session_token.strip()

    if not token:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Provide a valid Bearer session token or OIDC JWT; client X-User-Id headers are not accepted.",
        )

    actor = resolve_actor_from_token(token, correlation_id=corr)
    # Never allow escalating active role via client X-User-Role header
    req_role = (x_user_role if isinstance(x_user_role, str) else "").strip()
    if req_role and req_role != actor.role:
        raise HTTPException(status_code=403, detail=f"Privilege escalation denied: token active role is '{actor.role}', cannot spoof '{req_role}'.")
    req_uid = (x_user_id if isinstance(x_user_id, str) else "").strip()
    if req_uid and req_uid != actor.user_id:
        raise HTTPException(status_code=403, detail="Identity spoofing denied: X-User-Id does not match authenticated token.")
    return actor


def create_demo_session(
    *,
    user_id: str,
    role_id: Optional[str] = None,
    acting_mode: str = "DEMO_PERSONA",
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Create a real DB-backed, cryptographically signed session token for an explicitly enabled demo environment."""
    env_mode = os.getenv("UC02_ENV", "development").strip().lower()
    demo_enabled = os.getenv("UC02_ENABLE_DEMO_SWITCHER", "true").strip().lower() not in {"0", "false", "no"}
    if env_mode == "production" or not demo_enabled:
        raise HTTPException(status_code=403, detail="Demo authentication is disabled in production mode. Use OIDC SSO.")

    conn = get_db_connection(db_path)
    try:
        u = conn.execute("SELECT user_id, display_name, is_active, is_demo_account FROM auth_users WHERE user_id = ?", (user_id,)).fetchone()
        if not u or int(u["is_active"]) != 1:
            raise HTTPException(status_code=403, detail=f"Demo account '{user_id}' unavailable.")
        roles = conn.execute(
            "SELECT r.role_id, r.role_name FROM auth_user_roles ur JOIN auth_roles r ON r.role_id = ur.role_id WHERE ur.user_id = ?",
            (user_id,),
        ).fetchall()
        if not roles:
            raise HTTPException(status_code=403, detail=f"No roles assigned to '{user_id}'.")
        chosen_id = roles[0]["role_id"]
        if role_id:
            if role_id not in {r["role_id"] for r in roles}:
                raise HTTPException(status_code=403, detail=f"Role '{role_id}' is not assigned to user '{user_id}'.")
            chosen_id = role_id
        now = datetime.now(timezone.utc)
        exp = now + timedelta(hours=12)
        jti = uuid.uuid4().hex
        token = _sign_session_id(jti, user_id, int(exp.timestamp()), chosen_id)
        conn.execute(
            "INSERT INTO auth_sessions (session_token, user_id, active_role_id, acting_mode, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
            (token, user_id, chosen_id, acting_mode, now.isoformat(), exp.isoformat()),
        )
        conn.commit()
        return {"session_token": token, "expires_at": exp.isoformat(), "user_id": user_id, "active_role_id": chosen_id}
    finally:
        conn.close()


def revoke_session_token(session_token: str, db_path: Path = DEFAULT_DB_PATH) -> bool:
    """Revoke/delete a session token on logout."""
    if _portable_demo_sessions():
        _REVOKED_TOKENS.add(session_token)
    conn = get_db_connection(db_path)
    try:
        cur = conn.execute("DELETE FROM auth_sessions WHERE session_token = ?", (session_token,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def switch_session_workspace(
    *,
    session_token: str,
    target_role_name: str,
    db_path: Path = DEFAULT_DB_PATH,
) -> Dict[str, Any]:
    """Switch active role inside the same authenticated session ONLY if user is authorized for that role."""
    conn = get_db_connection(db_path)
    try:
        sess = conn.execute("SELECT user_id FROM auth_sessions WHERE session_token = ?", (session_token,)).fetchone()
        if not sess:
            raise HTTPException(status_code=401, detail="Active session required to switch workspace.")
        match = conn.execute(
            """
            SELECT r.role_id, r.role_name
            FROM auth_user_roles ur
            JOIN auth_roles r ON r.role_id = ur.role_id
            WHERE ur.user_id = ? AND (r.role_name = ? OR r.role_id = ?)
            """,
            (sess["user_id"], target_role_name, target_role_name),
        ).fetchone()
        if not match:
            raise HTTPException(
                status_code=403,
                detail=f"Workspace switch denied: user '{sess['user_id']}' lacks role '{target_role_name}'.",
            )
        if _portable_demo_sessions():
            # Reissue the token so the new role is visible to every instance.
            issued = create_demo_session(user_id=sess["user_id"], role_id=match["role_id"], db_path=db_path)
            return {"session_token": issued["session_token"], "active_role_id": match["role_id"], "active_role": match["role_name"]}
        conn.execute(
            "UPDATE auth_sessions SET active_role_id = ? WHERE session_token = ?",
            (match["role_id"], session_token),
        )
        conn.commit()
        return {"session_token": session_token, "active_role_id": match["role_id"], "active_role": match["role_name"]}
    finally:
        conn.close()


def require_permission(actor: ActorContext, permission: str) -> None:
    if not actor.has_permission(permission):
        raise HTTPException(
            status_code=403,
            detail=f"Access denied: role '{actor.role}' lacks permission '{permission}'.",
        )


def require_any_permission(actor: ActorContext, *permissions: str) -> None:
    if not any(actor.has_permission(p) for p in permissions):
        raise HTTPException(
            status_code=403,
            detail=f"Access denied: role '{actor.role}' requires one of {list(permissions)}.",
        )


def enforce_country_scope(actor: ActorContext, country: Optional[str]) -> None:
    if country and country.upper() != "ALL" and not actor.is_country_allowed(country):
        raise HTTPException(
            status_code=403,
            detail=f"Data scope violation: user '{actor.user_id}' cannot access country '{country}'. Authorized countries: {list(actor.allowed_countries)}.",
        )


def enforce_entity_scope(actor: ActorContext, entity_id: Optional[str]) -> None:
    if entity_id and entity_id.upper() != "ALL" and not actor.is_entity_allowed(entity_id):
        raise HTTPException(
            status_code=403,
            detail=f"Data scope violation: user '{actor.user_id}' cannot access entity '{entity_id}'. Authorized entities: {list(actor.allowed_entities)}.",
        )


def enforce_plant_scope(actor: ActorContext, plant_id: Optional[str]) -> None:
    if plant_id and plant_id.upper() != "ALL" and not actor.is_plant_allowed(plant_id):
        raise HTTPException(
            status_code=403,
            detail=f"Data scope violation: user '{actor.user_id}' cannot access plant '{plant_id}'. Authorized plants: {list(actor.allowed_plants)}.",
        )


def filter_scoped_rows(actor: ActorContext, rows: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Server-side row-level data scope filter across country / entity / plant fields."""
    if actor.is_global_countries() and actor.is_global_entities() and actor.is_global_plants():
        return list(rows)
    out: List[Dict[str, Any]] = []
    for r in rows:
        cty = r.get("country")
        ent = r.get("entity_id") or r.get("buyer_entity") or r.get("seller_entity")
        plt = r.get("plant_id") or r.get("buyer_plant") or r.get("seller_plant")
        if cty and not actor.is_country_allowed(str(cty)):
            continue
        if ent and not actor.is_entity_allowed(str(ent)):
            # For bilateral IC lanes, allow if either seller or buyer entity is inside scope!
            seller = r.get("seller_entity")
            buyer = r.get("buyer_entity")
            if not ((seller and actor.is_entity_allowed(str(seller))) or (buyer and actor.is_entity_allowed(str(buyer)))):
                continue
        if plt and not actor.is_plant_allowed(str(plt)):
            seller_p = r.get("seller_plant")
            buyer_p = r.get("buyer_plant")
            if not ((seller_p and actor.is_plant_allowed(str(seller_p))) or (buyer_p and actor.is_plant_allowed(str(buyer_p)))):
                continue
        out.append(r)
    return out


ROLE_NAV_CATALOG: Dict[str, List[Dict[str, Any]]] = {
    "finance_controller": [
        {"group": "Overview", "page_id": "overview", "label": "Finance Workspace", "any_perms": ["executive.overview.read"]},
        {"group": "Understand", "page_id": "country", "label": "Country Profit Bridge", "any_perms": ["financial.country_performance.read"]},
        {"group": "Understand", "page_id": "impact", "label": "Transfer Pricing Impact Explorer", "any_perms": ["traceability.graph.explore"]},
        {"group": "Understand", "page_id": "policies", "label": "Transfer Pricing Policies", "any_perms": ["tax.policy.read"]},
        {"group": "Investigate", "page_id": "variance", "label": "Manufacturing Variance", "any_perms": ["manufacturing.variance.read"]},
        {"group": "Investigate", "page_id": "cogs", "label": "Standard COGS Normalization", "any_perms": ["financial.normalization.read"]},
        {"group": "Investigate", "page_id": "inventory", "label": "Inventory & GIT", "any_perms": ["financial.normalization.read"]},
        {"group": "Investigate", "page_id": "reconciliation", "label": "GL Reconciliation", "any_perms": ["financial.reconciliation.read"]},
        {"group": "Review & Close", "page_id": "exceptions", "label": "Exceptions & Reviews", "any_perms": ["financial.exception.assign", "financial.exception.resolve"]},
        {"group": "Review & Close", "page_id": "close", "label": "Financial Close", "any_perms": ["financial.normalization.calculate", "financial.normalization.submit", "financial.normalization.approve"]},
        {"group": "Review & Close", "page_id": "reports", "label": "Reports", "any_perms": ["financial.adjustment.export"]},
    ],
    "tax_specialist": [
        {"group": "Overview", "page_id": "overview", "label": "Tax & Pricing Workspace", "any_perms": ["executive.overview.read"]},
        {"group": "Govern", "page_id": "policies", "label": "Transfer Pricing Policies", "any_perms": ["tax.policy.read"]},
        {"group": "Govern", "page_id": "pricing_master", "label": "Pricing Master & Markups", "any_perms": ["tax.policy.read", "methodology.policy.govern"]},
        {"group": "Investigate", "page_id": "tp_exposure", "label": "Transfer Pricing Exposure", "any_perms": ["traceability.graph.explore"]},
        {"group": "Investigate", "page_id": "tax_customs", "label": "Tax & Customs Impact", "any_perms": ["tax.scenario.evaluate", "financial.country_performance.read"]},
        {"group": "Investigate", "page_id": "methodology", "label": "Normalization Methodology", "any_perms": ["methodology.policy.govern", "tax.policy.read"]},
        {"group": "Plan", "page_id": "forecast", "label": "Forecast & Scenarios", "any_perms": ["tax.scenario.evaluate", "optimization.scenario.compare"]},
        {"group": "Plan", "page_id": "optimization", "label": "Tax-Efficient Product Flows", "any_perms": ["tax.scenario.evaluate", "optimization.scenario.compare"]},
        {"group": "Review & Approve", "page_id": "exceptions", "label": "Compliance & Approvals", "any_perms": ["tax.policy.approve", "workflow.handoff.submit"]},
        {"group": "Review & Approve", "page_id": "reports", "label": "Tax & Audit Reports", "any_perms": ["financial.adjustment.export", "audit.report.export"]},
    ],
    "supply_chain": [
        {"group": "Overview", "page_id": "overview", "label": "Supply Chain Workspace", "any_perms": ["executive.overview.read"]},
        {"group": "Understand", "page_id": "impact", "label": "Product Flow Network", "any_perms": ["traceability.graph.explore"]},
        {"group": "Understand", "page_id": "bom_traceability", "label": "Material & BOM Traceability", "any_perms": ["traceability.graph.explore", "manufacturing.variance.read"]},
        {"group": "Investigate", "page_id": "inventory", "label": "Inventory & Consumption", "any_perms": ["financial.normalization.read", "traceability.graph.explore"]},
        {"group": "Investigate", "page_id": "capacity", "label": "Capacity & Constraints", "any_perms": ["optimization.scenario.compare", "manufacturing.variance.read"]},
        {"group": "Investigate", "page_id": "landed_cost", "label": "Logistics & Landed Cost", "any_perms": ["optimization.scenario.compare", "traceability.graph.explore"]},
        {"group": "Optimize", "page_id": "forecast", "label": "Supply & Cost Forecasts", "any_perms": ["optimization.scenario.compare", "optimization.scenario.create"]},
        {"group": "Optimize", "page_id": "optimization", "label": "Alternative Flow Optimization", "any_perms": ["optimization.scenario.compare", "optimization.recommendation.review"]},
        {"group": "Review & Approve", "page_id": "exceptions", "label": "Operational Reviews", "any_perms": ["financial.exception.resolve", "workflow.handoff.submit"]},
        {"group": "Review & Approve", "page_id": "reports", "label": "Supply Chain Reports", "any_perms": ["financial.adjustment.export"]},
    ],
    "cfo": [
        {"group": "Overview", "page_id": "overview", "label": "Executive Command Center", "any_perms": ["executive.overview.read"]},
        {"group": "Understand", "page_id": "country", "label": "Country Performance", "any_perms": ["financial.country_performance.read"]},
        {"group": "Understand", "page_id": "tp_exposure", "label": "Transfer Pricing Impact", "any_perms": ["traceability.graph.explore"]},
        {"group": "Look Ahead", "page_id": "forecast", "label": "Forecast & Scenarios", "any_perms": ["optimization.scenario.compare"]},
        {"group": "Look Ahead", "page_id": "optimization", "label": "Strategic Opportunities", "any_perms": ["optimization.recommendation.review", "optimization.scenario.compare"]},
        {"group": "Decide", "page_id": "decisions", "label": "Decision Center", "any_perms": ["decision.executive.act", "financial.normalization.approve"]},
        {"group": "Decide", "page_id": "reports", "label": "Executive Reports", "any_perms": ["financial.adjustment.export"]},
    ],
}


def build_navigation_for_actor(actor: ActorContext) -> List[Dict[str, Any]]:
    """Compute permitted employee-intent navigation items strictly from DB permissions."""
    role_items = ROLE_NAV_CATALOG.get(actor.persona_key)
    if role_items and actor.role_id in ("ROLE-PREP", "ROLE-REVIEW"):
        role_items = role_items + [
            {"group": "Plan", "page_id": "forecast", "label": "Forecast & scenarios", "any_perms": ["financial.normalization.read"]},
            {"group": "Plan", "page_id": "optimization", "label": "Flow optimization", "any_perms": ["executive.overview.read"]},
        ]
    if role_items is not None:
        return [
            {
                "group": item["group"],
                "page_id": item["page_id"],
                "label": item["label"],
            }
            for item in role_items
            if any(actor.has_permission(p) for p in item["any_perms"])
        ]

    nav: List[Dict[str, Any]] = []
    for item in INTENT_NAV_CATALOG:
        excl = item.get("exclude_personas", [])
        if actor.persona_key in excl:
            continue
        only = item.get("only_personas")
        if only and actor.persona_key not in only:
            continue
        if not any(actor.has_permission(p) for p in item["any_perms"]):
            continue
        label = item.get("label_by_persona", {}).get(actor.persona_key, item.get("label", item["page_id"]))
        nav.append({
            "group": item["group"],
            "page_id": item["page_id"],
            "label": label,
        })
    return nav


def enforce_no_self_approval(submitted_by: str, approver_id: str, action: str = "approval") -> None:
    if submitted_by.strip().lower() == approver_id.strip().lower():
        raise HTTPException(
            status_code=403,
            detail=f"Segregation-of-duties violation: '{approver_id}' cannot perform {action} on their own submission.",
        )
