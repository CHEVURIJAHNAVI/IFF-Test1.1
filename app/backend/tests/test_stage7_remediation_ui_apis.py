"""Stage 7 Backend Support Tests: Multi-Currency Country Bridge & Scoped Tax Audit Events."""
from __future__ import annotations

from decimal import Decimal
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _auth_hdr(user_id: str) -> dict[str, str]:
    r = client.post("/api/v1/auth/demo-login", json={"user_id": user_id})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['session_token']}"}


def test_country_bridge_currency_conversion_idr_and_eur() -> None:
    cfo_h = _auth_hdr("cfo.global")
    usd = client.get("/api/v1/country/bridge?period=2025-12&currency=USD", headers=cfo_h).json()
    eur = client.get("/api/v1/country/bridge?period=2025-12&currency=EUR", headers=cfo_h).json()
    idr = client.get("/api/v1/country/bridge?period=2025-12&currency=IDR", headers=cfo_h).json()
    assert eur["currency"] == "EUR"
    assert idr["currency"] == "IDR"
    assert Decimal(idr["group_totals"]["total_reported_profit"]) > Decimal(usd["group_totals"]["total_reported_profit"])
    assert Decimal(eur["group_totals"]["total_reported_profit"]) != Decimal(usd["group_totals"]["total_reported_profit"])


def test_tax_specialist_audit_events_permitted_without_iam_leak() -> None:
    tax_h = _auth_hdr("tax.specialist")
    r = client.get("/api/v1/audit/events?limit=20", headers=tax_h)
    assert r.status_code == 200
    evs = r.json()["application_audit_events"]
    assert all(not str(e.get("action", "")).startswith(("ADMIN_", "IAM_")) for e in evs)
