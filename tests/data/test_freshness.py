"""Freshness boundary and market_data_healthy aggregation."""

from __future__ import annotations

from trading_bot.data.candles import Candle, CandleStore
from trading_bot.data.freshness import (
    DEFAULT_MAX_AGE_SEC,
    FreshnessPolicy,
    is_fresh,
    market_data_healthy,
)


def test_default_max_ages() -> None:
    assert DEFAULT_MAX_AGE_SEC["1m"] == 120
    assert DEFAULT_MAX_AGE_SEC["5m"] == 360
    assert DEFAULT_MAX_AGE_SEC["15m"] == 900
    assert DEFAULT_MAX_AGE_SEC["1h"] == 4500


def test_is_fresh_boundary_exactly_at_max_age() -> None:
    now = 1_000_000
    max_age = 120
    assert is_fresh(now - max_age, now, max_age) is True
    assert is_fresh(now - max_age - 1, now, max_age) is False


def test_is_fresh_ms_timestamps() -> None:
    now_ms = 1_700_000_000_000
    max_age = 120
    assert is_fresh(now_ms - 120_000, now_ms, max_age) is True
    assert is_fresh(now_ms - 121_000, now_ms, max_age) is False


def test_market_data_healthy_stale_and_missing() -> None:
    now = 1_000_000
    policy = FreshnessPolicy.default()
    store = CandleStore()
    store.upsert(
        Candle(
            pair="B-BTC_INR",
            timeframe="1m",
            open_time=now - 50,
            open=1,
            high=2,
            low=0.5,
            close=1.5,
            volume=1,
        )
    )
    store.upsert(
        Candle(
            pair="B-ETH_INR",
            timeframe="1m",
            open_time=now - 500,
            open=1,
            high=2,
            low=0.5,
            close=1.5,
            volume=1,
        )
    )
    watched = [
        ("B-BTC_INR", "1m"),
        ("B-ETH_INR", "1m"),
        ("B-SOL_INR", "1m"),
    ]
    health = market_data_healthy(
        now=now, policy=policy, watched=watched, store=store
    )
    assert health.healthy is False
    assert ("B-ETH_INR", "1m") in health.stale
    assert ("B-SOL_INR", "1m") in health.missing


def test_market_data_healthy_all_fresh() -> None:
    now = 1_000_000
    store = CandleStore()
    for pair in ("B-BTC_INR", "B-ETH_INR"):
        store.upsert(
            Candle(
                pair=pair,
                timeframe="1m",
                open_time=now - 10,
                open=1,
                high=2,
                low=0.5,
                close=1.5,
                volume=1,
            )
        )
    health = market_data_healthy(
        now=now,
        watched=[("B-BTC_INR", "1m"), ("B-ETH_INR", "1m")],
        store=store,
    )
    assert health.healthy is True
    assert health.stale == ()
    assert health.missing == ()
