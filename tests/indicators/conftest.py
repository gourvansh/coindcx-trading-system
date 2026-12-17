"""Shared fixtures for indicator tests. No network."""

from __future__ import annotations

import math

import numpy as np
import pytest

from trading_bot.data.candles import Candle

ABS_TOL = 1e-9


def assert_allclose_nan(
    actual: np.ndarray,
    expected: list[float | None] | np.ndarray,
    *,
    atol: float = ABS_TOL,
    rtol: float = 1e-9,
) -> None:
    """Compare arrays treating None/NaN as matching NaN."""
    act = np.asarray(actual, dtype=np.float64)
    if isinstance(expected, list):
        exp = np.array(
            [np.nan if (v is None or (isinstance(v, float) and math.isnan(v))) else v for v in expected],
            dtype=np.float64,
        )
    else:
        exp = np.asarray(expected, dtype=np.float64)
    assert len(act) == len(exp)
    for i, (a, e) in enumerate(zip(act, exp)):
        a_nan = not np.isfinite(a)
        e_nan = not np.isfinite(e)
        if a_nan and e_nan:
            continue
        if a_nan or e_nan:
            raise AssertionError(f"index {i}: actual={a} expected={e}")
        assert a == pytest.approx(e, abs=atol, rel=rtol), f"index {i}: {a} != {e}"


def make_candles(
    closes: list[float],
    *,
    pair: str = "BTCINR",
    timeframe: str = "1m",
    source: str = "native",
    volume: float | list[float] = 100.0,
    start: int = 1_700_000_000,
    step: int = 60,
) -> list[Candle]:
    """Build flat OHLC candles from closes (high=low=open=close for simplicity)."""
    out: list[Candle] = []
    for i, c in enumerate(closes):
        vol = volume[i] if isinstance(volume, list) else float(volume)
        # Slight wick so high>=close>=low holds for non-flat series tests that pass H/L separately
        out.append(
            Candle(
                pair=pair,
                timeframe=timeframe,
                open_time=start + i * step,
                open=float(c),
                high=float(c),
                low=float(c),
                close=float(c),
                volume=float(vol),
                source=source,  # type: ignore[arg-type]
            )
        )
    return out


def make_ohlc_candles(
    rows: list[tuple[float, float, float, float, float]],
    *,
    pair: str = "BTCINR",
    timeframe: str = "1m",
    source: str = "native",
    start: int = 1_700_000_000,
    step: int = 60,
) -> list[Candle]:
    """rows: (open, high, low, close, volume)."""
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
