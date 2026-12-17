"""Pipeline metadata preservation, rejection, and live-lock regression."""

from __future__ import annotations

import httpx
import pytest

from tests.indicators.conftest import make_candles, make_ohlc_candles
from trading_bot.data.candles import Candle
from trading_bot.data.validation import CandleValidationError
from trading_bot.exchange.coindcx_client import CoinDCXClient
from trading_bot.exchange.orders import create_order
from trading_bot.execution.validator import LiveTradingDisabledError
from trading_bot.indicators.pipeline import compute_default_indicators
from trading_bot.indicators.types import InsufficientData


def test_pipeline_preserves_native_source() -> None:
    candles = make_candles([100.0 + i for i in range(80)], source="native")
    bundle = compute_default_indicators(candles)
    assert bundle.source == "native"
    assert bundle.pair == "BTCINR"
    assert bundle.timeframe == "1m"
    assert bundle.length == 80
    assert "rsi_14" in bundle.results
    assert "ema_9" in bundle.results


def test_pipeline_preserves_synthetic_source() -> None:
    candles = make_candles([100.0 + i for i in range(80)], source="synthetic")
    bundle = compute_default_indicators(candles)
    assert bundle.source == "synthetic"
    assert bundle.source != "native"


def test_pipeline_rejects_mixed_source() -> None:
    a = make_candles([100.0, 101.0], source="native")
    b = make_candles([102.0, 103.0], source="synthetic", start=a[-1].open_time + 60)
    with pytest.raises(CandleValidationError, match="mixed sources"):
        compute_default_indicators(a + b)


def test_pipeline_rejects_duplicate_timestamps() -> None:
    c = make_candles([1.0, 2.0, 3.0])
    bad = list(c)
    bad[2] = Candle(
        pair=bad[2].pair,
        timeframe=bad[2].timeframe,
        open_time=bad[1].open_time,
        open=3.0,
        high=3.0,
        low=3.0,
        close=3.0,
        volume=1.0,
        source="native",
    )
    with pytest.raises(CandleValidationError, match="duplicate"):
        compute_default_indicators(bad)


def test_pipeline_rejects_malformed_ohlc() -> None:
    rows = [(10, 9, 8, 9, 1)]  # high < open
    candles = make_ohlc_candles(rows)
    with pytest.raises(CandleValidationError):
        compute_default_indicators(candles)


def test_pipeline_empty() -> None:
    with pytest.raises(InsufficientData):
        compute_default_indicators([])


def test_pipeline_skips_insufficient_long_indicators() -> None:
    candles = make_candles([100.0 + i for i in range(10)])
    bundle = compute_default_indicators(candles)
    assert "ema_9" in bundle.results
    assert "adx_14" not in bundle.results
    assert "adx_14" in bundle.meta["skipped_insufficient"]


def test_create_order_module_still_disabled() -> None:
    with pytest.raises(LiveTradingDisabledError):
        create_order(side="buy", market="BTCINR")


def test_client_create_order_still_disabled() -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=[]))
    client = CoinDCXClient(
        api_key="fake",
        api_secret="fake",
        client=httpx.Client(transport=transport, base_url="https://example.test"),
    )
    with pytest.raises(LiveTradingDisabledError):
        client.create_order(side="buy", market="BTCINR", price_per_unit=1.0, total_quantity=1.0)
    client.close()
