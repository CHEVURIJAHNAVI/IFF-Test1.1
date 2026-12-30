"""Environment-Driven Infrastructure Readiness Adapters (SQLite local fallback + PostgreSQL/Redis/OIDC config contracts)."""
from __future__ import annotations

import os
from typing import Any, Dict


def get_infrastructure_readiness() -> Dict[str, Any]:
    """Report runtime storage, background queue, authentication mode, and AI gateway configuration cleanly."""
    from app.infra.postgres_store import get_database_backend_status
    from app.jobs.worker import get_redis_status

    db_url = os.environ.get("DATABASE_URL", "").strip()
    redis_url = os.environ.get("REDIS_URL", "").strip()
    oidc_issuer = os.environ.get("OIDC_ISSUER", "").strip()
    gemini_set = bool(os.environ.get("GEMINI_API_KEY", "").strip())
    db_stat = get_database_backend_status()
    redis_stat = get_redis_status()

    return {
        "database_backend": {
            **db_stat,
            "configured_url_set": bool(db_url),
        },
        "job_queue_backend": {
            **redis_stat,
            "configured_url_set": bool(redis_url),
        },
        "auth_mode": {
            "active_mode": "OIDC_JWT_ENFORCED" if oidc_issuer else "SIGNED_LOCAL_RBAC_AND_SESSION_HMAC",
            "oidc_issuer_configured": bool(oidc_issuer),
            "sod_and_role_matrix": "ENFORCED",
        },
        "ai_gateway": {
            "gemini_api_configured": gemini_set,
            "fallback_mode": "DETERMINISTIC_TOOL_ORCHESTRATED",
        },
    }
