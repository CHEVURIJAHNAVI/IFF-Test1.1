"""Stage 1 P0 Security Remediation Tests: Fail-Closed Auth, Signed Sessions, OIDC JWT, Revocation & Scope Enforcement."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_hs256_jwt(payload: dict, secret: str) -> str:
    hdr = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    pay = _b64u(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = _b64u(hmac.new(secret.encode("utf-8"), f"{hdr}.{pay}".encode("ascii"), hashlib.sha256).digest())
    return f"{hdr}.{pay}.{sig}"


def test_fail_closed_unauthenticated_and_raw_headers_rejected_with_401() -> None:
    # 1. Completely unauthenticated request -> 401
    r0 = client.get("/api/v1/country/bridge?period=2025-12")
    assert r0.status_code == 401

    # 2. Raw X-User-Id header impersonation without Bearer session -> 401
    r1 = client.get("/api/v1/cfo/overview?period=2025-12", headers={"X-User-Id": "cfo.global"})
    assert r1.status_code == 401

    # 3. Raw legacy unsigned token -> 401
    r2 = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer sess-unsigned-fake-123"})
    assert r2.status_code == 401


def test_signed_session_signature_tamper_and_logout_revocation() -> None:
    login = client.post("/api/v1/auth/demo-login", json={"user_id": "controller.id"})
    assert login.status_code == 200
    token = login.json()["session_token"]
    assert token.startswith("s1.")

    # Tampering signature or payload returns 401
    parts = token.split(".")
    tampered_sig = f"{parts[0]}.{parts[1]}.{'0' * 64}"
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered_sig}"}).status_code == 401

    tampered_pay = _b64u(json.dumps({"jti": "fake", "sub": "cfo.global", "exp": 9999999999}).encode("utf-8"))
    tampered_tok = f"{parts[0]}.{tampered_pay}.{parts[2]}"
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tampered_tok}"}).status_code == 401

    # Valid token succeeds
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200

    # Identity / Role header mismatch against signed token returns 403
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}", "X-User-Id": "cfo.global"},
    ).status_code == 403
    assert client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}", "X-User-Role": "Chief Financial Officer"},
    ).status_code == 403

    # Logout revokes session -> subsequent reuse returns 401
    out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"})
    assert out.status_code == 200
    assert out.json()["revoked"] is True
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_oidc_hs256_validation_and_expiration(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "test-oidc-hmac-secret-256"
    monkeypatch.setenv("OIDC_ISSUER", "https://idp.iff.example.com")
    monkeypatch.setenv("OIDC_AUDIENCE", "uc02-api")
    monkeypatch.setenv("OIDC_JWT_SECRET", secret)

    now = int(datetime.now(timezone.utc).timestamp())
    valid_jwt = _make_hs256_jwt(
        {"sub": "tax.specialist", "iss": "https://idp.iff.example.com", "aud": "uc02-api", "exp": now + 600},
        secret,
    )
    r_ok = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {valid_jwt}"})
    assert r_ok.status_code == 200
    assert r_ok.json()["user_id"] == "tax.specialist"
    assert r_ok.json()["acting_mode"] == "OIDC_JWT"

    # Wrong secret -> 401
    bad_sig = _make_hs256_jwt(
        {"sub": "tax.specialist", "iss": "https://idp.iff.example.com", "aud": "uc02-api", "exp": now + 600},
        "wrong-secret",
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_sig}"}).status_code == 401

    # Expired -> 401
    expired = _make_hs256_jwt(
        {"sub": "tax.specialist", "iss": "https://idp.iff.example.com", "aud": "uc02-api", "exp": now - 60},
        secret,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # Wrong issuer / audience -> 401
    bad_iss = _make_hs256_jwt(
        {"sub": "tax.specialist", "iss": "https://evil.example.com", "aud": "uc02-api", "exp": now + 600},
        secret,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_iss}"}).status_code == 401
    bad_aud = _make_hs256_jwt(
        {"sub": "tax.specialist", "iss": "https://idp.iff.example.com", "aud": "other-app", "exp": now + 600},
        secret,
    )
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {bad_aud}"}).status_code == 401


def test_production_mode_disables_demo_switcher(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("UC02_ENV", "production")
    dp = client.get("/api/v1/auth/demo-personas")
    assert dp.status_code == 200
    assert dp.json()["demo_switcher_enabled"] is False
    assert dp.json()["personas"] == []

    dl = client.post("/api/v1/auth/demo-login", json={"user_id": "cfo.global"})
    assert dl.status_code == 403


def test_horizontal_data_scope_enforcement_across_graph_lineage_and_bilateral() -> None:
    # controller.id is restricted strictly to ID / DEMO-E-ID / DEMO-P-ID1
    tok = client.post("/api/v1/auth/demo-login", json={"user_id": "controller.id"}).json()["session_token"]
    h = {"Authorization": f"Bearer {tok}"}

    # Direct plant/country violations return 403
    assert client.post(
        "/api/v1/lineage/trace",
        headers=h,
        json={"material_id": "DEMO-RM-001", "plant_id": "DEMO-P-TH1", "direction": "forward"},
    ).status_code == 403
    assert client.post(
        "/api/v1/lineage/bom-explode",
        headers=h,
        json={"parent_ipc": "DEMO-FG-001", "plant_id": "DEMO-P-TH1"},
    ).status_code == 403
    assert client.post(
        "/api/v1/country/bilateral-check",
        headers=h,
        json={
            "supplying_entity": "DEMO-E-US",
            "receiving_entity": "DEMO-E-TH",
            "supplying_reported_profit": "100",
            "receiving_reported_profit": "100",
            "tp_shift_amount": "10",
        },
    ).status_code == 403
    assert client.post(
        "/api/v1/context/ck13n-drilldown",
        headers=h,
        json={"parent_ipc": "DEMO-FG-001", "plant_id": "DEMO-P-TH1", "period": "2025-12"},
    ).status_code == 403
