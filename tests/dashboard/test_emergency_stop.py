"""Emergency stop confirmation / verify / audit / idempotency."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from trading_bot.dashboard.control import ControlService
from trading_bot.orchestrator.states import SystemState


def _prepare(client: TestClient, headers: dict) -> str:
    r = client.post("/api/v1/control/emergency-stop/prepare", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["confirm_token"]


def test_emergency_stop_success_persists_and_audits(
    client: TestClient,
    elevated_headers: dict,
    risk_engine,
    fsm,
    audit,
    tmp_path: Path,
) -> None:
    token = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={
            "confirm_token": token,
            "reason": "operator drill",
            "acknowledged": True,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["verified"] is True
    assert body["state"] == "EMERGENCY_STOP"
    assert body["kill_switch"]["engaged"] is True
    assert risk_engine.kill_switch.is_engaged is True
    assert fsm.state == SystemState.EMERGENCY_STOP
    # Persist
    assert Path(risk_engine.kill_switch_path).is_file()
    # Audit
    types = [e.event_type for e in audit.events]
    assert "EMERGENCY_STOP" in types
    # System reflects verified stopped
    sys = client.get("/api/v1/system", headers=elevated_headers).json()
    assert sys["kill_switch"]["display"] == "STOPPED"
    assert sys["kill_switch"]["verified"] is True


def test_emergency_requires_ack_and_confirm(
    client: TestClient, elevated_headers: dict
) -> None:
    token = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": token, "reason": "x", "acknowledged": False},
    )
    assert r.status_code == 400

    r2 = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={
            "confirm_token": "not-a-real-token-value",
            "reason": "x",
            "acknowledged": True,
        },
    )
    assert r2.status_code == 400


def test_duplicate_stop_idempotent(
    client: TestClient, elevated_headers: dict, audit
) -> None:
    t1 = _prepare(client, elevated_headers)
    client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": t1, "reason": "first", "acknowledged": True},
    )
    t2 = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": t2, "reason": "second", "acknowledged": True},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["already_active"] is True
    assert body["verified"] is True
    assert sum(1 for e in audit.events if e.event_type == "EMERGENCY_STOP") >= 2


def test_backend_down_unverified(
    control: ControlService, elevated_headers: dict, client: TestClient, app
) -> None:
    control.backend_down = True
    t = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": t, "reason": "outage", "acknowledged": True},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert body["verified"] is False
    assert body["state"] == "STATE_UNVERIFIED"


def test_resume_requires_human_ack(
    client: TestClient, elevated_headers: dict, risk_engine, fsm
) -> None:
    t = _prepare(client, elevated_headers)
    client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": t, "reason": "stop", "acknowledged": True},
    )
    prep = client.post("/api/v1/control/resume/prepare", headers=elevated_headers)
    assert prep.status_code == 200
    token = prep.json()["confirm_token"]
    bad = client.post(
        "/api/v1/control/resume",
        headers=elevated_headers,
        json={
            "confirm_token": token,
            "reason": "resume",
            "acknowledged": True,
            "human_ack": False,
        },
    )
    assert bad.status_code == 400
    # Need fresh token
    token2 = client.post(
        "/api/v1/control/resume/prepare", headers=elevated_headers
    ).json()["confirm_token"]
    ok = client.post(
        "/api/v1/control/resume",
        headers=elevated_headers,
        json={
            "confirm_token": token2,
            "reason": "operator cleared after review",
            "acknowledged": True,
            "human_ack": True,
        },
    )
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["ok"] is True
    assert body["verified"] is True
    assert risk_engine.kill_switch.is_engaged is False
    assert fsm.state == SystemState.SAFE_MODE


def test_resume_policy_text(client: TestClient, auth_headers: dict) -> None:
    r = client.get("/api/v1/control/resume-policy", headers=auth_headers)
    assert "AUTHORIZED BACKEND ACTION" in r.json()["message"]
    assert r.json()["casual_resume"] is False
