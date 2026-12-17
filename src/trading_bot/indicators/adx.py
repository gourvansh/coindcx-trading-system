"""Average Directional Index (ADX) - Wilder 14.

Pipeline (0-based indices):
1. For i >= 1: +DM, -DM, TR from high/low/close vs previous bar
2. First Wilder-smoothed TR/+DM/-DM at index ``period`` = sum of values at
   indices 1..period (``period`` bars). Subsequent Wilder:
   smooth[i] = smooth[i-1] - smooth[i-1]/period + value[i]
3. +DI = 100 * smooth_+DM / smooth_TR; -DI similarly
4. DX = 100 * |+DI - -DI| / (+DI + -DI); if sum DI == 0 → DX = 0
5. First ADX at index ``2*period - 1`` = mean of first ``period`` DX values
   (DX at period .. 2*period-1). Then Wilder-smooth DX.

Lookback need = 2 * period (indices 0 .. 2*period-1 inclusive → length 2*period).
Value at i uses only bars[0..i].
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

from trading_bot.indicators.atr import true_range
from trading_bot.indicators.types import (
    IndicatorResult,
    InsufficientData,
    as_float_array,
    make_result,
)

DEFAULT_ADX_PERIOD = 14


def adx(
    high: Sequence[float] | np.ndarray,
    low: Sequence[float] | np.ndarray,
    close: Sequence[float] | np.ndarray,
    period: int = DEFAULT_ADX_PERIOD,
) -> IndicatorResult:
    if period < 1:
        raise ValueError(f"adx period must be >= 1, got {period}")
    h = as_float_array(high, name="adx.high")
    l = as_float_array(low, name="adx.low")
    c = as_float_array(close, name="adx.close")
    if not (len(h) == len(l) == len(c)):
        raise ValueError("adx: high/low/close length mismatch")
    n = len(h)
    need = 2 * period
    if n < need:
        raise InsufficientData("adx", n, need)

    tr = true_range(h, l, c)
    plus_dm = np.zeros(n, dtype=np.float64)
    minus_dm = np.zeros(n, dtype=np.float64)
    for i in range(1, n):
        up = float(h[i]) - float(h[i - 1])
        down = float(l[i - 1]) - float(l[i])
        plus_dm[i] = up if (up > down and up > 0.0) else 0.0
        minus_dm[i] = down if (down > up and down > 0.0) else 0.0

    # Wilder smooth starting at index ``period`` using bars 1..period
    str_ = np.full(n, np.nan, dtype=np.float64)
    s_plus = np.full(n, np.nan, dtype=np.float64)
    s_minus = np.full(n, np.nan, dtype=np.float64)

    str_[period] = float(np.sum(tr[1 : period + 1]))
    s_plus[period] = float(np.sum(plus_dm[1 : period + 1]))
    s_minus[period] = float(np.sum(minus_dm[1 : period + 1]))

    for i in range(period + 1, n):
        str_[i] = str_[i - 1] - (str_[i - 1] / period) + float(tr[i])
        s_plus[i] = s_plus[i - 1] - (s_plus[i - 1] / period) + float(plus_dm[i])
        s_minus[i] = s_minus[i - 1] - (s_minus[i - 1] / period) + float(minus_dm[i])

    plus_di = np.full(n, np.nan, dtype=np.float64)
    minus_di = np.full(n, np.nan, dtype=np.float64)
    dx = np.full(n, np.nan, dtype=np.float64)

    for i in range(period, n):
        if str_[i] == 0.0:
            plus_di[i] = 0.0
            minus_di[i] = 0.0
            dx[i] = 0.0
            continue
        plus_di[i] = 100.0 * float(s_plus[i]) / float(str_[i])
        minus_di[i] = 100.0 * float(s_minus[i]) / float(str_[i])
        di_sum = plus_di[i] + minus_di[i]
        if di_sum == 0.0:
            dx[i] = 0.0
        else:
            dx[i] = 100.0 * abs(plus_di[i] - minus_di[i]) / di_sum

    adx_out = np.full(n, np.nan, dtype=np.float64)
    first_adx = 2 * period - 1
    adx_out[first_adx] = float(np.mean(dx[period : first_adx + 1]))
    prev = adx_out[first_adx]
    for i in range(first_adx + 1, n):
        prev = (prev * (period - 1) + float(dx[i])) / period
        adx_out[i] = prev

    return make_result(
        "adx",
        adx_out,
        lookback=need,
        series={"+di": plus_di, "-di": minus_di, "dx": dx},
        meta={"period": period, "smoothing": "wilder"},
    )


__all__ = ["DEFAULT_ADX_PERIOD", "adx"]
