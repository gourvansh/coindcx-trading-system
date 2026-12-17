"""Simple moving average (SMA) - pure calculation.

Convention: mean of the last ``period`` closes.
Warm-up: indices ``0 .. period-2`` are NaN.
Value at index i uses only closes[i-period+1 .. i].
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

DEFAULT_SMA_PERIODS: tuple[int, ...] = (20, 50, 100, 200)


def sma(closes: Sequence[float] | np.ndarray, period: int) -> IndicatorResult:
    if period < 1:
        raise ValueError(f"sma period must be >= 1, got {period}")
    arr = as_float_array(closes, name="sma.close")
    n = len(arr)
    if n < period:
        raise InsufficientData("sma", n, period)

    out = np.full(n, np.nan, dtype=np.float64)
    # Cumulative sum for O(n) rolling mean
    csum = np.cumsum(arr, dtype=np.float64)
    out[period - 1] = csum[period - 1] / period
    for i in range(period, n):
        out[i] = (csum[i] - csum[i - period]) / period

    return make_result(
        "sma",
        out,
        lookback=period,
        meta={"period": period},
    )


def sma_20(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return sma(closes, 20)


def sma_50(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return sma(closes, 50)


def sma_100(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return sma(closes, 100)


def sma_200(closes: Sequence[float] | np.ndarray) -> IndicatorResult:
    return sma(closes, 200)


__all__ = [
    "DEFAULT_SMA_PERIODS",
    "sma",
    "sma_20",
    "sma_50",
    "sma_100",
    "sma_200",
]
