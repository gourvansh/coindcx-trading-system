"""TelegramAlerter unit tests - mock HTTP only, no network."""

from __future__ import annotations

import json

import httpx
import pytest

from trading_bot.alerts.telegram import (
    TelegramAlerter,
    alerter_from_env,
    format_emergency_stop_alert,
)


TOKEN = "123456:TEST-TOKEN-NOT-REAL"
CHAT = "999001122"


def _handler_factory(status: int, body: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        # Ensure token appears in path but never assert by printing secrets
        assert "/bot" in str(request.url)
        assert "/sendMessage" in str(request.url) or "/getMe" in str(request.url)
        return httpx.Response(status, json=body)

    return handler


def test_disabled_when_missing_config():
    a = TelegramAlerter(bot_token="", chat_id="")
    assert a.enabled is False
    r = a.send_message("hi")
    assert r.ok is False
    assert r.disabled is True
    assert r.error == "TELEGRAM_NOT_CONFIGURED"


def test_disabled_when_only_token():
    a = TelegramAlerter(bot_token=TOKEN, chat_id="")
    assert a.enabled is False
    r = a.send_message("hi")
    assert r.disabled is True


def test_send_success_mock():
    transport = httpx.MockTransport(
        _handler_factory(200, {"ok": True, "result": {"message_id": 42}})
    )
    client = httpx.Client(transport=transport)
    a = TelegramAlerter(bot_token=TOKEN, chat_id=CHAT, client=client)
    r = a.send_message("PAPER emergency-stop readiness test")
    assert r.ok is True
    assert r.status_code == 200
    assert r.message_id == 42
    assert r.error is None
    d = r.to_dict()
    blob = json.dumps(d)
    assert TOKEN not in blob
    assert CHAT not in blob


def test_send_chat_not_found():
    transport = httpx.MockTransport(
        _handler_factory(
            400, {"ok": False, "description": "Bad Request: chat not found"}
        )
    )
    a = TelegramAlerter(
        bot_token=TOKEN, chat_id=CHAT, client=httpx.Client(transport=transport)
    )
    r = a.send_message("x")
    assert r.ok is False
    assert r.error == "TELEGRAM_CHAT_NOT_FOUND"
    assert r.status_code == 400


def test_send_forbidden():
    transport = httpx.MockTransport(
        _handler_factory(403, {"ok": False, "description": "Forbidden: bot was blocked by the user"})
    )
    a = TelegramAlerter(
        bot_token=TOKEN, chat_id=CHAT, client=httpx.Client(transport=transport)
    )
    r = a.send_message("x")
    assert r.ok is False
    assert r.error == "TELEGRAM_FORBIDDEN"


def test_send_unauthorized():
    transport = httpx.MockTransport(
        _handler_factory(401, {"ok": False, "description": "Unauthorized"})
    )
    a = TelegramAlerter(
        bot_token=TOKEN, chat_id=CHAT, client=httpx.Client(transport=transport)
    )
    r = a.send_message("x")
    assert r.ok is False
    assert r.error == "TELEGRAM_UNAUTHORIZED"


def test_timeout_maps_cleanly():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    a = TelegramAlerter(
        bot_token=TOKEN, chat_id=CHAT, client=httpx.Client(transport=httpx.MockTransport(boom))
    )
    r = a.send_message("x")
    assert r.ok is False
    assert r.error == "TELEGRAM_TIMEOUT"


def test_get_me_success():
    transport = httpx.MockTransport(
        _handler_factory(200, {"ok": True, "result": {"id": 1, "username": "bot"}})
    )
    a = TelegramAlerter(
        bot_token=TOKEN, chat_id="", client=httpx.Client(transport=transport)
    )
    r = a.get_me()
    assert r.ok is True
    assert r.status_code == 200


def test_alerter_from_env(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert alerter_from_env().enabled is False
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    assert alerter_from_env().enabled is True


def test_format_alert_has_paper_banner_no_secrets():
    text = format_emergency_stop_alert(reason="drill", actor="op")
    assert "PAPER" in text
    assert "DISABLED" in text
    assert TOKEN not in text
    assert "live trading authorized" in text.lower() or "No live trading" in text
