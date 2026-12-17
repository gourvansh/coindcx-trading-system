"""Average True Range (ATR) - Wilder smoothing.

TR[0] = high[0] - low[0]
TR[i] = max(high[i]-low[i], |high[i]-close[i-1]|, |low[i]-close[i-1]|)
First ATR at index period-1 = SMA of first ``period`` TRs
Subsequent: ATR[i] = (ATR[i-1] * (period-1) + TR[i]) / period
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

DEFAULT_ATR_PERIOD = 14


def true_range(
    high: Sequence[float] | np.ndarray,
    low: Sequence[float] | np.ndarray,
    close: Sequence[float] | np.ndarray,
) -> np.ndarray:
    h = as_float_array(high, name="tr.high")
    l = as_float_array(low, name="tr.low")
    c = as_float_array(close, name="tr.close")
    if not (len(h) == len(l) == len(c)):
        raise ValueError("true_range: high/low/close length mismatch")
    n = len(h)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = float(h[0]) - float(l[0])
    for i in range(1, n):
        hl = float(h[i]) - float(l[i])
        hc = abs(float(h[i]) - float(c[i - 1]))
        lc = abs(float(l[i]) - float(c[i - 1]))
        tr[i] = max(hl, hc, lc)
    return tr


def atr(
    high: Sequence[float] | np.ndarray,
    low: Sequence[float] | np.ndarray,
    close: Sequence[float] | np.ndarray,
    period: int = DEFAULT_ATR_PERIOD,
) -> IndicatorResult:
    if period < 1:
        raise ValueError(f"atr period must be >= 1, got {period}")
    h = as_float_array(high, name="atr.high")
    l = as_float_array(low, name="atr.low")
    c = as_float_array(close, name="atr.close")
    if not (len(h) == len(l) == len(c)):
        raise ValueError("atr: high/low/close length mismatch")
    n = len(h)
    if n < period:
        raise InsufficientData("atr", n, period)

    tr = true_range(h, l, c)
    out = np.full(n, np.nan, dtype=np.float64)
    out[period - 1] = float(np.mean(tr[:period]))
    prev = out[period - 1]
    for i in range(period, n):
        prev = (prev * (period - 1) + float(tr[i])) / period
        out[i] = prev

    return make_result(
        "atr",
        out,
        lookback=period,
        series={"tr": tr},
        meta={"period": period, "smoothing": "wilder"},
    )


__all__ = ["DEFAULT_ATR_PERIOD", "true_range", "atr"]
