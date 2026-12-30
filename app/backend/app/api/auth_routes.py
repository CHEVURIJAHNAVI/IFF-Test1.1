"""Authentication, Demo Persona Sessions, Workspace Switcher & System Admin IAM Routes."""
from __future__ import annotations

import os
from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel

from app.auth.rbac import (
    ActorContext,
    build_navigation_for_actor,
    create_demo_session,
    get_actor_context,
    require_permission,
    resolve_actor_from_token,
    revoke_session_token,
    switch_session_workspace,
)
from app.db.state2_db import get_db_connection
from app.domains.orchestration.service import log_audit_event

auth_router = APIRouter(prefix="/api/v1", tags=["rbac-iam"])


class DemoLoginRequest(BaseModel):
    user_id: str
    role_id: Optional[str] = None


class SwitchWorkspaceRequest(BaseModel):
    target_role: str


class CreateUserRequest(BaseModel):
    user_id: str
    display_name: str
    email: str
    title: str
    department: str
    role_id: str
    countries: List[str] = ["*"]
    entities: List[str] = ["*"]
    plants: List[str] = ["*"]
    approval_limit_usd: str = "0.00"


class UpdateUserRolesRequest(BaseModel):
    role_ids: List[str]


class UpdateUserScopeRequest(BaseModel):
    countries: List[str]
    entities: List[str]
    plants: List[str]
    regions: List[str] = ["CUSTOM"]
    period_from: str = "2023-01"
    period_to: str = "2026-12"
    max_sensitivity: str = "CONFIDENTIAL"
    approval_limit_usd: str = "0.00"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _actor_payload(actor: ActorContext) -> Dict[str, Any]:
    return {
        "user_id": actor.user_id,
        "display_name": actor.display_name,
        "active_role": actor.role,
        "active_role_id": actor.role_id,
        "persona_key": actor.persona_key,
        "authorized_roles": list(actor.authorized_roles),
        "permissions": sorted(actor.permissions),
        "navigation": build_navigation_for_actor(actor),
        "scope": {
            "regions": list(actor.allowed_regions),
            "countries": list(actor.allowed_countries),
            "entities": list(actor.allowed_entities),
            "plants": list(actor.allowed_plants),
            "business_units": list(actor.allowed_business_units),
            "period_from": actor.period_from,
            "period_to": actor.period_to,
            "max_sensitivity": actor.max_sensitivity,
            "approval_limit_usd": str(actor.approval_limit_usd),
        },
        "acting_mode": actor.acting_mode,
        "proposed_persona_notice": "Proposed solution-design persona for synthetic-data demonstration; not a verified IFF organizational title.",
    }


@auth_router.get("/auth/me")
def get_me(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    return _actor_payload(actor)


@auth_router.get("/auth/demo-personas")
def list_demo_personas() -> Dict[str, Any]:
    """List consolidated business-facing role accounts (enabled only in controlled dev/demo environments)."""
    env_mode = os.getenv("UC02_ENV", "development").strip().lower()
    demo_enabled = env_mode != "production" and os.getenv("UC02_ENABLE_DEMO_SWITCHER", "true").strip().lower() not in {"0", "false", "no"}
    if not demo_enabled:
        return {
            "is_demo_switcher": False,
            "demo_switcher_enabled": False,
            "notice": "Demo role switching is disabled in production deployment.",
            "personas": [],
        }

    conn = get_db_connection()
    try:
        rows = conn.execute(
            """
            SELECT u.user_id, u.display_name, u.email, u.title, u.department, u.is_active,
                   r.role_id, r.role_name, r.persona_key, r.description,
                   s.countries_json, s.entity_ids_json, s.plant_ids_json, s.regions_json, s.approval_limit_usd
            FROM auth_users u
            JOIN auth_user_roles ur ON ur.user_id = u.user_id
            JOIN auth_roles r ON r.role_id = ur.role_id
            LEFT JOIN auth_user_scopes s ON s.user_id = u.user_id
            WHERE u.is_demo_account = 1 AND r.is_proposed_persona = 1 AND COALESCE(u.department, '') != 'Test'
            ORDER BY CASE r.persona_key
                WHEN 'finance_controller' THEN 1
                WHEN 'tax_specialist' THEN 2
                WHEN 'supply_chain' THEN 3
                WHEN 'cfo' THEN 4
                ELSE 10 END,
                CASE u.user_id WHEN 'controller.id' THEN 1 WHEN 'controller.global' THEN 2 ELSE 3 END,
                u.user_id
            """
        ).fetchall()
        seen: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            uid = r["user_id"]
            if uid not in seen:
                seen[uid] = {
                    "user_id": uid,
                    "display_name": r["display_name"],
                    "title": r["title"],
                    "department": r["department"],
                    "is_active": bool(r["is_active"]),
                    "primary_role_id": r["role_id"],
                    "primary_role": r["role_name"],
                    "persona_key": r["persona_key"],
                    "description": r["description"],
                    "roles": [],
                    "scope_summary": {
                        "countries": json.loads(r["countries_json"] or '["*"]'),
                        "entities": json.loads(r["entity_ids_json"] or '["*"]'),
                        "plants": json.loads(r["plant_ids_json"] or '["*"]'),
                        "regions": json.loads(r["regions_json"] or '["GLOBAL"]'),
                        "approval_limit_usd": r["approval_limit_usd"] or "0.00",
                    },
                }
            if r["role_name"] not in seen[uid]["roles"]:
                seen[uid]["roles"].append(r["role_name"])
        return {
            "is_demo_switcher": True,
            "demo_switcher_enabled": True,
            "notice": "Controlled development/demo role switcher for the 4 consolidated business workspaces (Finance Controller, TP & Tax Specialist, Supply Chain Manager, CFO). Production enforces SSO.",
            "personas": list(seen.values()),
        }
    finally:
        conn.close()


@auth_router.post("/auth/demo-login")
def demo_login(req: DemoLoginRequest) -> Dict[str, Any]:
    sess = create_demo_session(user_id=req.user_id, role_id=req.role_id, acting_mode="DEMO_PERSONA")
    actor = resolve_actor_from_token(sess["session_token"])
    return {**sess, "actor": _actor_payload(actor)}


@auth_router.post("/auth/logout")
def logout_session(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_session_token:
        token = x_session_token.strip()
    revoked = revoke_session_token(token) if token else False
    conn = get_db_connection()
    try:
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="SESSION_LOGOUT",
            resource_type="auth_sessions",
            resource_id=actor.user_id,
            detail={"revoked": revoked},
        )
        conn.commit()
    finally:
        conn.close()
    return {"logged_out": True, "revoked": revoked}


@auth_router.post("/auth/switch-workspace")
def switch_workspace(
    req: SwitchWorkspaceRequest,
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    x_session_token: Optional[str] = Header(default=None, alias="X-Session-Token"),
    actor: ActorContext = Depends(get_actor_context),
) -> Dict[str, Any]:
    token = ""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif x_session_token:
        token = x_session_token.strip()
    if not token:
        raise HTTPException(
            status_code=403,
            detail="Workspace switching requires an authenticated session token and only allows switching to roles explicitly assigned to your account.",
        )
    switched = switch_session_workspace(session_token=token, target_role_name=req.target_role)
    updated_actor = resolve_actor_from_token(switched["session_token"], correlation_id=actor.correlation_id)
    return {**switched, "actor": _actor_payload(updated_actor)}


# --- Role 9: System Administrator Endpoints ---


@auth_router.get("/admin/users")
def admin_list_users(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "admin.users.manage")
    conn = get_db_connection()
    try:
        users = conn.execute("SELECT * FROM auth_users ORDER BY is_demo_account DESC, user_id").fetchall()
        out = []
        for u in users:
            roles = conn.execute(
                "SELECT r.role_id, r.role_name, r.persona_key FROM auth_user_roles ur JOIN auth_roles r ON r.role_id = ur.role_id WHERE ur.user_id = ?",
                (u["user_id"],),
            ).fetchall()
            sc = conn.execute("SELECT * FROM auth_user_scopes WHERE user_id = ?", (u["user_id"],)).fetchone()
            out.append({
                "user_id": u["user_id"],
                "display_name": u["display_name"],
                "email": u["email"],
                "title": u["title"],
                "department": u["department"],
                "is_active": bool(u["is_active"]),
                "is_demo_account": bool(u["is_demo_account"]),
                "roles": [dict(r) for r in roles],
                "scope": {
                    "countries": json.loads(sc["countries_json"]) if sc else ["*"],
                    "entities": json.loads(sc["entity_ids_json"]) if sc else ["*"],
                    "plants": json.loads(sc["plant_ids_json"]) if sc else ["*"],
                    "regions": json.loads(sc["regions_json"]) if sc else ["GLOBAL"],
                    "approval_limit_usd": sc["approval_limit_usd"] if sc else "0.00",
                },
            })
        return {"users": out}
    finally:
        conn.close()


@auth_router.post("/admin/users")
def admin_create_user(req: CreateUserRequest, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "admin.users.manage")
    conn = get_db_connection()
    now = _now_iso()
    try:
        if conn.execute("SELECT 1 FROM auth_users WHERE user_id = ?", (req.user_id,)).fetchone():
            raise HTTPException(status_code=409, detail=f"User '{req.user_id}' already exists.")
        role_row = conn.execute("SELECT role_id, role_name FROM auth_roles WHERE role_id = ?", (req.role_id,)).fetchone()
        if not role_row:
            raise HTTPException(status_code=400, detail=f"Invalid role_id '{req.role_id}'.")

        conn.execute(
            "INSERT INTO auth_users (user_id, display_name, email, title, department, is_active, is_demo_account, created_at) VALUES (?, ?, ?, ?, ?, 1, 0, ?)",
            (req.user_id, req.display_name, req.email, req.title, req.department, now),
        )
        conn.execute(
            "INSERT INTO auth_user_roles (user_id, role_id, assigned_by, assigned_at) VALUES (?, ?, ?, ?)",
            (req.user_id, req.role_id, actor.user_id, now),
        )
        conn.execute(
            """
            INSERT INTO auth_user_scopes (
                scope_id, user_id, regions_json, countries_json, entity_ids_json,
                plant_ids_json, business_units_json, period_from, period_to,
                max_sensitivity, approval_limit_usd, updated_at
            ) VALUES (?, ?, '["CUSTOM"]', ?, ?, ?, '["Greater Asia Taste"]', '2023-01', '2026-12', 'CONFIDENTIAL', ?, ?)
            """,
            (
                f"SCP-{req.user_id}",
                req.user_id,
                json.dumps(req.countries),
                json.dumps(req.entities),
                json.dumps(req.plants),
                req.approval_limit_usd,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO auth_permission_changes (change_id, actor_id, target_user_id, action, detail_json, created_at) VALUES (?, ?, ?, 'CREATE_USER', ?, ?)",
            (f"CHG-{uuid.uuid4().hex[:8].upper()}", actor.user_id, req.user_id, json.dumps(req.model_dump()), now),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="IAM_CREATE_USER",
            resource_type="auth_users",
            resource_id=req.user_id,
            detail={"role_id": req.role_id, "countries": req.countries},
        )
        conn.commit()
        return {"status": "created", "user_id": req.user_id, "role": role_row["role_name"]}
    finally:
        conn.close()


@auth_router.post("/admin/users/{user_id}/toggle-active")
def admin_toggle_user(user_id: str, actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "admin.users.manage")
    if user_id == actor.user_id:
        raise HTTPException(status_code=400, detail="Cannot deactivate your own active admin account.")
    conn = get_db_connection()
    now = _now_iso()
    try:
        u = conn.execute("SELECT is_active FROM auth_users WHERE user_id = ?", (user_id,)).fetchone()
        if not u:
            raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")
        next_state = 0 if int(u["is_active"]) == 1 else 1
        conn.execute("UPDATE auth_users SET is_active = ? WHERE user_id = ?", (next_state, user_id))
        conn.execute(
            "INSERT INTO auth_permission_changes (change_id, actor_id, target_user_id, action, detail_json, created_at) VALUES (?, ?, ?, 'TOGGLE_ACTIVE', ?, ?)",
            (f"CHG-{uuid.uuid4().hex[:8].upper()}", actor.user_id, user_id, json.dumps({"is_active": bool(next_state)}), now),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="IAM_TOGGLE_USER",
            resource_type="auth_users",
            resource_id=user_id,
            detail={"is_active": bool(next_state)},
        )
        conn.commit()
        return {"user_id": user_id, "is_active": bool(next_state)}
    finally:
        conn.close()


@auth_router.put("/admin/users/{user_id}/roles")
def admin_update_user_roles(
    user_id: str, req: UpdateUserRolesRequest, actor: ActorContext = Depends(get_actor_context)
) -> Dict[str, Any]:
    require_permission(actor, "admin.roles.manage")
    conn = get_db_connection()
    now = _now_iso()
    try:
        if not conn.execute("SELECT 1 FROM auth_users WHERE user_id = ?", (user_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")
        if not req.role_ids:
            raise HTTPException(status_code=400, detail="At least one role_id must be assigned.")
        for rid in req.role_ids:
            if not conn.execute("SELECT 1 FROM auth_roles WHERE role_id = ?", (rid,)).fetchone():
                raise HTTPException(status_code=400, detail=f"Invalid role_id '{rid}'.")
        conn.execute("DELETE FROM auth_user_roles WHERE user_id = ?", (user_id,))
        for rid in req.role_ids:
            conn.execute(
                "INSERT INTO auth_user_roles (user_id, role_id, assigned_by, assigned_at) VALUES (?, ?, ?, ?)",
                (user_id, rid, actor.user_id, now),
            )
        conn.execute(
            "INSERT INTO auth_permission_changes (change_id, actor_id, target_user_id, action, detail_json, created_at) VALUES (?, ?, ?, 'UPDATE_ROLES', ?, ?)",
            (f"CHG-{uuid.uuid4().hex[:8].upper()}", actor.user_id, user_id, json.dumps({"role_ids": req.role_ids}), now),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="IAM_UPDATE_ROLES",
            resource_type="auth_user_roles",
            resource_id=user_id,
            detail={"role_ids": req.role_ids},
        )
        conn.commit()
        return {"user_id": user_id, "role_ids": req.role_ids}
    finally:
        conn.close()


@auth_router.put("/admin/users/{user_id}/scope")
def admin_update_user_scope(
    user_id: str, req: UpdateUserScopeRequest, actor: ActorContext = Depends(get_actor_context)
) -> Dict[str, Any]:
    require_permission(actor, "admin.scopes.manage")
    conn = get_db_connection()
    now = _now_iso()
    try:
        if not conn.execute("SELECT 1 FROM auth_users WHERE user_id = ?", (user_id,)).fetchone():
            raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")
        conn.execute(
            """
            INSERT INTO auth_user_scopes (
                scope_id, user_id, regions_json, countries_json, entity_ids_json,
                plant_ids_json, business_units_json, period_from, period_to,
                max_sensitivity, approval_limit_usd, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, '["Greater Asia Taste"]', ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                regions_json = excluded.regions_json,
                countries_json = excluded.countries_json,
                entity_ids_json = excluded.entity_ids_json,
                plant_ids_json = excluded.plant_ids_json,
                period_from = excluded.period_from,
                period_to = excluded.period_to,
                max_sensitivity = excluded.max_sensitivity,
                approval_limit_usd = excluded.approval_limit_usd,
                updated_at = excluded.updated_at
            """,
            (
                f"SCP-{user_id}",
                user_id,
                json.dumps(req.regions),
                json.dumps(req.countries),
                json.dumps(req.entities),
                json.dumps(req.plants),
                req.period_from,
                req.period_to,
                req.max_sensitivity,
                req.approval_limit_usd,
                now,
            ),
        )
        conn.execute(
            "INSERT INTO auth_permission_changes (change_id, actor_id, target_user_id, action, detail_json, created_at) VALUES (?, ?, ?, 'UPDATE_SCOPE', ?, ?)",
            (f"CHG-{uuid.uuid4().hex[:8].upper()}", actor.user_id, user_id, json.dumps(req.model_dump()), now),
        )
        log_audit_event(
            conn=conn,
            correlation_id=actor.correlation_id,
            run_id=None,
            actor_id=actor.user_id,
            actor_role=actor.role,
            action="IAM_UPDATE_SCOPE",
            resource_type="auth_user_scopes",
            resource_id=user_id,
            detail=req.model_dump(),
        )
        conn.commit()
        return {"user_id": user_id, "scope": req.model_dump()}
    finally:
        conn.close()


@auth_router.get("/admin/roles")
def admin_list_roles(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "admin.roles.manage")
    conn = get_db_connection()
    try:
        roles = [dict(r) for r in conn.execute("SELECT * FROM auth_roles WHERE is_proposed_persona = 1 ORDER BY role_id").fetchall()]
        for r in roles:
            r["permissions"] = [
                p[0]
                for p in conn.execute(
                    "SELECT permission_key FROM auth_role_permissions WHERE role_id = ? ORDER BY permission_key",
                    (r["role_id"],),
                ).fetchall()
            ]
        perms = [dict(p) for p in conn.execute("SELECT * FROM auth_permissions ORDER BY domain, permission_key").fetchall()]
        return {"roles": roles, "permissions_catalog": perms}
    finally:
        conn.close()


@auth_router.get("/admin/security-events")
def admin_security_events(actor: ActorContext = Depends(get_actor_context)) -> Dict[str, Any]:
    require_permission(actor, "admin.security.read")
    conn = get_db_connection()
    try:
        changes = [
            dict(r)
            for r in conn.execute("SELECT * FROM auth_permission_changes ORDER BY created_at DESC LIMIT 100").fetchall()
        ]
        sessions = [
            dict(r)
            for r in conn.execute(
                "SELECT session_token, user_id, active_role_id, acting_mode, created_at, expires_at FROM auth_sessions ORDER BY created_at DESC LIMIT 50"
            ).fetchall()
        ]
        return {"permission_changes": changes, "active_sessions": sessions}
    finally:
        conn.close()
