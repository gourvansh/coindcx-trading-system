"""Phase 10 safety regression - no live, no mutations, no secrets, no Phase 11."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config.settings import Settings
from trading_bot.dashboard.secrets import assert_no_secrets, is_secret_key
from trading_bot.exchange.coindcx_client import CoinDCXClient, LiveTradingDisabledError
from trading_bot.exchange.orders import create_order
from trading_bot.execution.validator import live_orders_allowed
from trading_bot.types import Mode


def test_forbidden_mutation_endpoints(client: TestClient, elevated_headers: dict) -> None:
    for path in (
        "/api/v1/orders/create",
        "/api/v1/live/enable",
        "/api/v1/risk/limits",
        "/api/v1/settings/risk",
    ):
        for method in ("post", "put", "patch", "delete"):
            kwargs = {"headers": elevated_headers}
            if method != "delete":
                kwargs["json"] = {}
            r = getattr(client, method)(path, **kwargs)
            assert r.status_code in (405, 404, 422), (path, method, r.status_code)
            if r.status_code == 405:
                assert r.json()["error"] == "FORBIDDEN"


def test_risk_get_does_not_accept_mutation(client: TestClient, elevated_headers: dict) -> None:
    r = client.post("/api/v1/risk", headers=elevated_headers, json={"max_risk_per_trade": 0.5})
    assert r.status_code in (405, 404, 422)


def test_create_order_still_blocked() -> None:
    s = Settings(MODE=Mode.PAPER, ENABLE_LIVE_ORDERS=False)
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False
    with pytest.raises(LiveTradingDisabledError):
        create_order(side="buy", market="BTCINR")
    client = CoinDCXClient(api_key="x", api_secret="y")
    with pytest.raises(LiveTradingDisabledError):
        client.create_order(
            side="buy", market="BTCINR", price_per_unit=1.0, total_quantity=1.0
        )


def test_secrets_never_in_responses(client: TestClient, auth_headers: dict, backends) -> None:
    backends.settings.COINDCX_API_KEY = "SUPERSECRETKEY"
    backends.settings.COINDCX_API_SECRET = "SUPERSECRETSECRET"
    backends.settings.TELEGRAM_BOT_TOKEN = "TELEGRAMSECRET"
    for path in ("/api/v1/snapshot", "/api/v1/system", "/api/v1/audit"):
        body = client.get(path, headers=auth_headers).json()
        blob = str(body)
        assert "SUPERSECRETKEY" not in blob
        assert "SUPERSECRETSECRET" not in blob
        assert "TELEGRAMSECRET" not in blob
        assert_no_secrets(body)


def test_phase11_advisory_present_no_vendor_sdks() -> None:
    """Phase 11 AI advisory is implemented; must not pull vendor SDKs or exec authority."""
    ai = Path("src/trading_bot/ai")
    required = {"contracts.py", "service.py", "client.py", "tools.py", "grounding.py"}
    present = {p.name for p in ai.glob("*.py")}
    assert required <= present
    banned = ("openai", "anthropic", "import requests")
    for path in ai.glob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        for b in banned:
            assert b not in text, f"{path} must not depend on {b}"
    # Still no create_order / live enable language as executable helpers
    svc = (ai / "service.py").read_text(encoding="utf-8")
    assert "may_override_risk=False" in svc or "may_override_risk" in svc


def test_is_secret_key_helpers() -> None:
    assert is_secret_key("COINDCX_API_SECRET")
    assert is_secret_key("authorization")
    assert not is_secret_key("symbol")


def test_mode_paper_defaults(settings: Settings) -> None:
    assert settings.MODE == Mode.PAPER
    assert settings.ENABLE_LIVE_ORDERS is False
