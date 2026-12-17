"""Read API aggregate / DTO tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from trading_bot.dashboard.api import create_app
from trading_bot.dashboard.auth import DashboardAuthConfig
from trading_bot.dashboard.secrets import assert_no_secrets
from trading_bot.dashboard.state import DashboardBackends


def test_system_status_shape(client: TestClient, auth_headers: dict) -> None:
    r = client.get("/api/v1/system", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["mode"] == "PAPER"
    assert body["enable_live_orders"] is False
    assert body["live_order_lock"] == "LOCKED"
    assert body["kill_switch"]["verified"] is True
    assert body["overall"] in ("OK", "DEGRADED", "EMERGENCY_STOP", "STATE_UNVERIFIED")
    assert_no_secrets(body)


def test_all_read_endpoints(client: TestClient, auth_headers: dict) -> None:
    for path in (
        "/api/v1/health",
        "/api/v1/capital",
        "/api/v1/risk",
        "/api/v1/positions",
        "/api/v1/orders",
        "/api/v1/signals",
        "/api/v1/market",
        "/api/v1/charts",
        "/api/v1/audit",
        "/api/v1/snapshot",
        "/api/v1/control/resume-policy",
        "/api/v1/events/status",
    ):
        r = client.get(path, headers=auth_headers)
        assert r.status_code == 200, path
        assert_no_secrets(r.json())


def test_signals_include_rejects(client: TestClient, auth_headers: dict) -> None:
    r = client.get("/api/v1/signals", headers=auth_headers)
    body = r.json()
    assert body["verified"] is True
    statuses = {s["status"] for s in body["signals"]}
    assert "REJECTED" in statuses
    rejects = [s for s in body["signals"] if s["rejected"]]
    assert rejects
    assert rejects[0]["reason"]


def test_market_no_fabrication(client: TestClient, auth_headers: dict) -> None:
    r = client.get("/api/v1/market", headers=auth_headers)
    body = r.json()
    assert body["pairs"][0]["symbol"] == "BTCINR"
    assert body["pairs"][0]["stale"] is False


def test_unavailable_deps_unverified() -> None:
    app = create_app(
        backends=DashboardBackends(
            settings=None,
            fsm=None,
            risk_engine=None,
            db_ok=None,
            risk_engine_ok=False,
            paper_broker_ok=False,
            reconciliation_ok=False,
        ),
        auth_config=DashboardAuthConfig(auth_token="t", control_token="c"),
        mount_static=False,
    )
    c = TestClient(app)
    h = {"Authorization": "Bearer t"}
    body = c.get("/api/v1/system", headers=h).json()
    assert body["overall"] == "STATE_UNVERIFIED" or body["verified"] is False
    assert body["kill_switch"]["verified"] is False
    assert body["kill_switch"]["display"] == "UNKNOWN"
    codes = {a["code"] for a in body["alerts"]}
    assert "RISK_ENGINE_FAILURE" in codes
    assert "DATABASE_FAILURE" not in codes or body["db"]["ok"] is None
    # DB none → not claimed healthy
    assert body["db"]["ok"] is None


def test_malformed_auth_header(client: TestClient) -> None:
    r = client.get("/api/v1/system", headers={"Authorization": "Token nope"})
    assert r.status_code == 401


def test_risk_not_mutable_flag(client: TestClient, auth_headers: dict) -> None:
    body = client.get("/api/v1/risk", headers=auth_headers).json()
    assert body["mutable_via_api"] is False
