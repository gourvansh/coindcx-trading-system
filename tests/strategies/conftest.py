"""Fixtures for Phase 6 strategy tests. No network."""

from __future__ import annotations

from dataclasses import replace

import pytest

from trading_bot.data.candles import Candle, TIMEFRAME_SECONDS


def make_ohlc(
    rows: list[tuple[float, float, float, float, float]],
    *,
    pair: str = "BTCINR",
    timeframe: str = "15m",
    source: str = "native",
    start: int = 1_700_000_000,
) -> list[Candle]:
    step = TIMEFRAME_SECONDS[timeframe]
    out: list[Candle] = []
    for i, (o, h, l, c, v) in enumerate(rows):
        out.append(
            Candle(
                pair=pair,
                timeframe=timeframe,
                open_time=start + i * step,
                open=float(o),
                high=float(h),
                low=float(l),
                close=float(c),
                volume=float(v),
                source=source,  # type: ignore[arg-type]
            )
        )
    return out


def trending_up(
    n: int = 80,
    *,
    start_price: float = 100.0,
    step: float = 0.8,
    vol: float = 200.0,
    timeframe: str = "15m",
    source: str = "native",
    start: int = 1_700_000_000,
) -> list[Candle]:
    rows = []
    p = start_price
    for i in range(n):
        o = p
        c = p + step
        h = max(o, c) + 0.3
        l = min(o, c) - 0.2
        rows.append((o, h, l, c, vol + (i % 5) * 10))
        p = c
    return make_ohlc(rows, timeframe=timeframe, source=source, start=start)


def trending_down(
    n: int = 80,
    *,
    start_price: float = 200.0,
    step: float = 0.8,
    vol: float = 200.0,
    timeframe: str = "15m",
) -> list[Candle]:
    rows = []
    p = start_price
    for i in range(n):
        o = p
        c = p - step
        h = max(o, c) + 0.2
        l = min(o, c) - 0.3
        rows.append((o, h, l, c, vol))
        p = c
    return make_ohlc(rows, timeframe=timeframe)


def ranging(
    n: int = 80,
    *,
    low: float = 100.0,
    high: float = 105.0,
    vol: float = 150.0,
    timeframe: str = "15m",
) -> list[Candle]:
    rows = []
    mid = (low + high) / 2
    for i in range(n):
        if i % 4 == 0:
            o, c = mid, high - 0.2
        elif i % 4 == 1:
            o, c = high - 0.2, mid
        elif i % 4 == 2:
            o, c = mid, low + 0.2
        else:
            o, c = low + 0.2, mid
        h = max(o, c, high - 0.05)
        l = min(o, c, low + 0.05)
        rows.append((o, h, l, c, vol))
    return make_ohlc(rows, timeframe=timeframe)


def vol_expansion_series(n: int = 80, timeframe: str = "15m") -> list[Candle]:
    """Quiet then sudden wide bars + volume surge."""
    rows = []
    p = 100.0
    for i in range(n):
        if i < n - 5:
            o = p
            c = p + 0.05
            h = c + 0.05
            l = o - 0.05
            v = 100.0
            p = c
        else:
            o = p
            c = p + 3.0
            h = c + 1.5
            l = o - 0.5
            v = 500.0
            p = c
        rows.append((o, h, l, c, v))
    return make_ohlc(rows, timeframe=timeframe)


@pytest.fixture
def bullish_indicators_bearish_structure():
    """Uptrend prices (bullish indicators) but we will overlay bearish structure notes
    via a downtrend tail that creates conflict - used as raw candles for conflict tests.
    """
    # Strong up then sharp breakdown to create bearish structure vs residual bull EMAs
    up = trending_up(60, step=1.0, vol=200)
    # append sharp drop
    last = up[-1]
    step = TIMEFRAME_SECONDS[last.timeframe]
    extra = []
    p = last.close
    for i in range(20):
        o = p
        c = p - 2.5
        extra.append(
            Candle(
                pair=last.pair,
                timeframe=last.timeframe,
                open_time=last.open_time + (i + 1) * step,
                open=o,
                high=o + 0.2,
                low=c - 0.3,
                close=c,
                volume=400.0,
                source=last.source,
            )
        )
        p = c
    return up + extra


@pytest.fixture
def bullish_structure_weak_momentum():
    """Gentle uptrend - structure may be bullish but momentum weak/flat."""
    return trending_up(70, step=0.15, vol=120.0)


@pytest.fixture
def breakout_without_volume():
    """Range then break high with *low* volume."""
    rows = []
    for i in range(50):
        # range 100-104
        if i % 2 == 0:
            rows.append((102, 104, 101.5, 103.5, 80.0))
        else:
            rows.append((103.5, 103.8, 100.5, 101.0, 80.0))
    # breakout bar low volume
    rows.append((103.5, 108.0, 103.0, 107.5, 40.0))
    return make_ohlc(rows)


@pytest.fixture
def clear_ranging_market():
    return ranging(80)


@pytest.fixture
def sudden_vol_expansion():
    return vol_expansion_series(80)


@pytest.fixture
def insufficient_liquidity_series():
    """Very thin volume throughout."""
    return trending_up(60, step=0.5, vol=1.0)


@pytest.fixture
def htf_ltf_pair():
    """15m primary + 1h HTF that can be mutated for look-ahead tests."""
    ltf = trending_up(80, timeframe="15m", start=1_700_000_000)
    # Build 1h from every 4th 15m-ish synthetic path - independent series
    htf_rows = []
    p = 100.0
    for i in range(25):
        o = p
        c = p + 2.0  # bullish HTF
        htf_rows.append((o, c + 0.5, o - 0.3, c, 800.0))
        p = c
    htf = make_ohlc(htf_rows, timeframe="1h", start=1_700_000_000)
    return {"15m": ltf, "1h": htf}
