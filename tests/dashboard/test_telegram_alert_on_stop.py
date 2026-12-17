"""Emergency-stop keeps kill engaged even if Telegram alert fails."""

from __future__ import annotations

import httpx
from fastapi.testclient import TestClient

from trading_bot.alerts.telegram import TelegramAlerter, make_emergency_stop_notifier
from trading_bot.dashboard.control import ControlService
from trading_bot.execution.validator import live_orders_allowed
from trading_bot.orchestrator.states import SystemState


def _prepare(client: TestClient, headers: dict) -> str:
    r = client.post("/api/v1/control/emergency-stop/prepare", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["confirm_token"]


def test_alert_success_on_emergency_stop(
    client: TestClient,
    elevated_headers: dict,
    control: ControlService,
    risk_engine,
    audit,
    settings,
) -> None:
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})
    )
    alerter = TelegramAlerter(
        bot_token="1:fake", chat_id="1", client=httpx.Client(transport=transport)
    )
    control.alert_notifier = make_emergency_stop_notifier(alerter, mode="PAPER")

    token = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": token, "reason": "tg ok", "acknowledged": True},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["verified"] is True
    assert body["kill_switch"]["engaged"] is True
    assert risk_engine.kill_switch.is_engaged is True
    assert body.get("telegram_alert", {}).get("ok") is True
    assert body["telegram_alert"].get("message_id") == 7
    assert live_orders_allowed(settings) is False
    types = [e.event_type for e in audit.events]
    assert "EMERGENCY_STOP" in types
    assert "TELEGRAM_ALERT_SENT" in types


def test_alert_failure_does_not_undo_kill(
    client: TestClient,
    elevated_headers: dict,
    control: ControlService,
    risk_engine,
    fsm,
    audit,
    settings,
) -> None:
    def fail(req: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"ok": False, "description": "Forbidden"})

    alerter = TelegramAlerter(
        bot_token="1:fake", chat_id="1", client=httpx.Client(transport=httpx.MockTransport(fail))
    )
    control.alert_notifier = make_emergency_stop_notifier(alerter)

    token = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": token, "reason": "tg fail", "acknowledged": True},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    # Kill remains authoritative success
    assert body["ok"] is True
    assert body["verified"] is True
    assert body["kill_switch"]["engaged"] is True
    assert risk_engine.kill_switch.is_engaged is True
    assert fsm.state == SystemState.EMERGENCY_STOP
    assert live_orders_allowed(settings, emergency_stop=True) is False
    assert body.get("telegram_alert", {}).get("ok") is False
    types = [e.event_type for e in audit.events]
    assert "EMERGENCY_STOP" in types
    assert "TELEGRAM_ALERT_FAILED" in types


def test_no_notifier_still_stops(
    client: TestClient, elevated_headers: dict, control: ControlService, risk_engine
) -> None:
    control.alert_notifier = None
    token = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": token, "reason": "no tg", "acknowledged": True},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert risk_engine.kill_switch.is_engaged is True
    assert r.json().get("telegram_alert") is None


def test_notifier_exception_audited_kill_remains(
    client: TestClient,
    elevated_headers: dict,
    control: ControlService,
    risk_engine,
    audit,
) -> None:
    def boom(event, payload):
        raise RuntimeError("network down")

    control.alert_notifier = boom
    token = _prepare(client, elevated_headers)
    r = client.post(
        "/api/v1/control/emergency-stop",
        headers=elevated_headers,
        json={"confirm_token": token, "reason": "boom", "acknowledged": True},
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True
    assert risk_engine.kill_switch.is_engaged is True
    assert r.json()["telegram_alert"]["ok"] is False
    assert "TELEGRAM_ALERT_FAILED" in [e.event_type for e in audit.events]
