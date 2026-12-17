"""Exponential moving average (EMA) - pure calculation.

Convention (see docs/INDICATORS.md):
- α = 2 / (period + 1)
- Seed: SMA of the first ``period`` closes at index ``period - 1``
- Warm-up: indices ``0 .. period-2`` are NaN
- Value at index i uses only closes[0..i] (no look-ahead)
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

from trading_bot.indicators.types import (
    IndicatorResult,
    InsufficientData,
    as_float_array,
    make_result,
)

DEFAULT_EMA_PERIODS: tuple[int, ...] = (9, 21, 50, 100, 200)


def ema(closes: Sequence[float] | np.ndarray, period: int) -> IndicatorResult:
    """EMA of closes with SMA seed. Raises InsufficientData if len < period."""
    if period < 1:
        raise ValueError(f"ema period must be >= 1, got {period}")
    arr = as_float_array(closes, name="ema.close")
    n = len(arr)
    if n < period:
        raise InsufficientData("ema", n, period)

    alpha = 2.0 / (period + 1)
    out = np.full(n, np.nan, dtype=np.float64)
    seed = float(np.mean(arr[:period]))
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        prev = alpha * float(arr[i]) + (1.0 - alpha) * prev
        out[i] = prev

    return make_result(
        "ema",
        out,
        lookback=period,
        meta={"period": period, "alpha": alpha, "seed": "sma"},
    )


def ema_9(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return ema(closes, 9)


def ema_21(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return ema(closes, 21)


def ema_50(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return ema(closes, 50)


def ema_100(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return ema(closes, 100)


def ema_200(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return ema(closes, 200)


__all__ = [
    "DEFAULT_EMA_PERIODS",
    "ema",
    "ema_9",
    "ema_21",
    "ema_50",
    "ema_100",
    "ema_200",
]
