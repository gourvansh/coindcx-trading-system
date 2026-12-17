"""Dashboard auth / authz tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from trading_bot.dashboard.api import create_app
from trading_bot.dashboard.auth import DashboardAuthConfig
from trading_bot.dashboard.state import DashboardBackends


def test_unauthenticated_rejected(client: TestClient) -> None:
    r = client.get("/api/v1/system")
    assert r.status_code == 401


def test_bad_token_rejected(client: TestClient) -> None:
    r = client.get("/api/v1/system", headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401


def test_auth_token_allows_read(client: TestClient, auth_headers: dict) -> None:
    r = client.get("/api/v1/system", headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["mode"] == "PAPER"


def test_emergency_requires_elevated(client: TestClient, auth_headers: dict) -> None:
    r = client.post("/api/v1/control/emergency-stop/prepare", headers=auth_headers)
    assert r.status_code == 403


def test_empty_auth_token_fail_closed() -> None:
    app = create_app(
        backends=DashboardBackends(),
        auth_config=DashboardAuthConfig(auth_token="", control_token=""),
        mount_static=False,
    )
    c = TestClient(app)
    r = c.get("/api/v1/system", headers={"Authorization": "Bearer x"})
    assert r.status_code == 503
    assert r.json()["detail"]["error"] == "AUTH_NOT_CONFIGURED"
