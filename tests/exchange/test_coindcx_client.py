"""CoinDCXClient mocked unit/integration tests - no live CoinDCX network."""

from __future__ import annotations

import json
import re

import httpx
import pytest

from trading_bot.exchange.auth import serialize_body, sign_payload
from trading_bot.exchange.coindcx_client import (
    CoinDCXAPIError,
    CoinDCXAuthError,
    CoinDCXClient,
    FORBIDDEN_ORDER_PATH_FRAGMENTS,
)
from trading_bot.execution.validator import LiveTradingDisabledError
from trading_bot.exchange import orders as orders_mod
from trading_bot.exchange import market_data as md
from trading_bot.exchange import account as account_mod
from trading_bot.exchange import portfolio as portfolio_mod

FAKE_KEY = "fake_api_key_ABCDEF123456"
FAKE_SECRET = "fake_api_secret_DO_NOT_LEAK_xyz789"


TICKER_SAMPLE = [
    {
        "market": "BTCINR",
        "change_24_hour": "1.2",
        "high": "5000000",
        "low": "4800000",
        "volume": "10.5",
        "last_price": "4900000",
        "bid": "4899000",
        "ask": "4901000",
        "timestamp": 1600000000000,
    },
    {
        "market": "ETHINR",
        "last_price": "250000",
        "timestamp": 1600000000000,
    },
]

BALANCES_SAMPLE = [
    {"currency": "INR", "balance": 512.3456, "locked_balance": 10.0},
    {"currency": "BTC", "balance": 0.0, "locked_balance": 0.0},
    {"currency": "USDT", "balance": 1.5, "locked_balance": 0.0},
]


def _make_handler(routes: dict):
    """routes: (method, path) -> (status, json_body) or callable(request)->Response.

    Matches longest path prefix first so /markets does not steal /markets_details.
    """

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        method = request.method.upper()
        candidates = [
            (prefix, value)
            for (m, prefix), value in routes.items()
            if method == m and path.startswith(prefix)
        ]
        if not candidates:
            return httpx.Response(404, json={"error": f"unhandled {method} {path}"})
        prefix, value = max(candidates, key=lambda x: len(x[0]))
        if callable(value):
            return value(request)
        status, body = value
        return httpx.Response(status, json=body)

    return handler


def _client(routes: dict, **kwargs) -> CoinDCXClient:
    transport = httpx.MockTransport(_make_handler(routes))
    http = httpx.Client(
        base_url="https://api.coindcx.com",
        transport=transport,
        headers={"User-Agent": "test-agent"},
    )
    return CoinDCXClient(
        base_url="https://api.coindcx.com",
        api_key=kwargs.pop("api_key", FAKE_KEY),
        api_secret=kwargs.pop("api_secret", FAKE_SECRET),
        client=http,
        max_retries=0,
        **kwargs,
    )


def test_public_ticker_parse() -> None:
    client = _client({("GET", "/exchange/ticker"): (200, TICKER_SAMPLE)})
    try:
        data = client.get_ticker()
        assert isinstance(data, list)
        assert data[0]["market"] == "BTCINR"
        assert data[0]["last_price"] == "4900000"
        wrapped = md.get_ticker(client=client)
        assert len(wrapped) == 2
    finally:
        client.close()


def test_get_markets_and_details() -> None:
    client = _client(
        {
            ("GET", "/exchange/v1/markets"): (200, ["BTCINR", "ETHINR"]),
            ("GET", "/exchange/v1/markets_details"): (
                200,
                [{"coindcx_name": "BTCINR", "pair": "I-BTC_INR", "status": "active"}],
            ),
        }
    )
    try:
        assert client.get_markets() == ["BTCINR", "ETHINR"]
        details = client.get_markets_details()
        assert details[0]["pair"] == "I-BTC_INR"
    finally:
        client.close()


def test_get_candles_and_orderbook() -> None:
    candles = [{"open": 1, "high": 2, "low": 0.5, "close": 1.5, "volume": 10, "time": 1}]
    book = {"timestamp": 1, "bids": {"100": "1"}, "asks": {"101": "2"}}

    def candles_handler(request: httpx.Request) -> httpx.Response:
        assert "pair=B-BTC_USDT" in str(request.url) or request.url.params.get("pair") == "B-BTC_USDT"
        return httpx.Response(200, json=candles)

    client = _client(
        {
            ("GET", "/market_data/candles"): candles_handler,
            ("GET", "/market_data/orderbook"): (200, book),
        }
    )
    try:
        assert client.get_candles("B-BTC_USDT", "1m")[0]["close"] == 1.5
        assert "bids" in client.get_orderbook("B-BTC_USDT")
    finally:
        client.close()


def test_balances_read_mocked_200() -> None:
    seen: dict[str, str] = {}

    def balances_handler(request: httpx.Request) -> httpx.Response:
        seen["signature"] = request.headers.get("X-AUTH-SIGNATURE", "")
        seen["apikey"] = request.headers.get("X-AUTH-APIKEY", "")
        body = json.loads(request.content.decode())
        assert "timestamp" in body
        # Recompute signature must match
        expected = sign_payload(body, FAKE_SECRET)
        assert seen["signature"] == expected
        assert seen["apikey"] == FAKE_KEY
        return httpx.Response(200, json=BALANCES_SAMPLE)

    client = _client({("POST", "/exchange/v1/users/balances"): balances_handler})
    try:
        rows = client.get_balances()
        assert rows[0]["currency"] == "INR"
        assert account_mod.get_balances(client=client)[0]["balance"] == 512.3456
        summary = portfolio_mod.summarize_balances(rows)
        assert summary["non_zero_count"] == 2
        assert portfolio_mod.inr_free(rows) == pytest.approx(512.3456)
    finally:
        client.close()


def test_active_orders_and_status_mocked() -> None:
    def active(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert body["market"] == "BTCINR"
        return httpx.Response(200, json={"orders": []})

    def status(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert body.get("id") == 12345
        return httpx.Response(
            200,
            json={"id": "12345", "status": "open", "market": "BTCINR"},
        )

    client = _client(
        {
            ("POST", "/exchange/v1/orders/active_orders"): active,
            ("POST", "/exchange/v1/orders/status"): status,
        }
    )
    try:
        assert client.get_active_orders("BTCINR")["orders"] == []
        assert client.get_order_status(order_id=12345)["status"] == "open"
        assert orders_mod.get_order_status(order_id=12345, client=client)["id"] == "12345"
    finally:
        client.close()


def test_create_order_raises_live_disabled() -> None:
    client = _client({})
    try:
        with pytest.raises(LiveTradingDisabledError):
            client.create_order(market="BTCINR")
        with pytest.raises(LiveTradingDisabledError):
            client.place_order()
        with pytest.raises(LiveTradingDisabledError):
            client.cancel_order()
        with pytest.raises(LiveTradingDisabledError):
            orders_mod.create_order(symbol="BTCINR")
        with pytest.raises(LiveTradingDisabledError):
            orders_mod.cancel_order(order_id=1)
    finally:
        client.close()


def test_client_refuses_forbidden_order_paths() -> None:
    """Even if someone tries to POST create/cancel URLs, client blocks before network."""
    hit = {"n": 0}

    def any_handler(request: httpx.Request) -> httpx.Response:
        hit["n"] += 1
        return httpx.Response(200, json={"ok": True})

    # Register a catch-all create path - must never be reached.
    client = _client({("POST", "/exchange/v1/orders/create"): any_handler})
    try:
        with pytest.raises(LiveTradingDisabledError):
            client._private_post("/exchange/v1/orders/create", {"market": "BTCINR"})
        with pytest.raises(LiveTradingDisabledError):
            client._request("POST", "/exchange/v1/orders/cancel")
        with pytest.raises(LiveTradingDisabledError):
            client._request("POST", "/exchange/v1/orders/cancel_all")
        assert hit["n"] == 0
        for frag in FORBIDDEN_ORDER_PATH_FRAGMENTS:
            assert frag.startswith("/")
    finally:
        client.close()


def test_auth_failure_no_secret_leakage() -> None:
    client = _client(
        {("POST", "/exchange/v1/users/balances"): (401, {"message": "unauthorized"})}
    )
    try:
        with pytest.raises(CoinDCXAuthError) as ei:
            client.get_balances()
        msg = str(ei.value)
        assert FAKE_SECRET not in msg
        assert FAKE_KEY not in msg
        assert "X-AUTH-SIGNATURE" not in msg
        # status only
        assert "401" in msg
    finally:
        client.close()


def test_error_body_redacts_secret_echo() -> None:
    # Server echoes secret in body - client must redact in exception message.
    leaky = {"error": f"bad sig for {FAKE_SECRET} key={FAKE_KEY}"}
    client = _client(
        {("GET", "/exchange/ticker"): (500, leaky)}
    )
    try:
        with pytest.raises(CoinDCXAPIError) as ei:
            client.get_ticker()
        msg = str(ei.value)
        assert FAKE_SECRET not in msg
        assert FAKE_KEY not in msg
        assert "***REDACTED***" in msg
    finally:
        client.close()


def test_private_without_credentials() -> None:
    client = _client({}, api_key="", api_secret="")
    try:
        with pytest.raises(CoinDCXAuthError):
            client.get_balances()
    finally:
        client.close()
