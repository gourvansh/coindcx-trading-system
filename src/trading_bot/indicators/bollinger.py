"""Bollinger Bands - pure calculation.

Convention (docs/INDICATORS.md):
- Middle = SMA(close, period) with default period=20
- Stdev = population standard deviation over the same window (ddof=0)
- Upper = middle + num_std * stdev
- Lower = middle - num_std * stdev
- Default num_std = 2.0
- Warm-up: indices 0 .. period-2 are NaN
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

from trading_bot.indicators.sma import sma
from trading_bot.indicators.types import (
    IndicatorResult,
    InsufficientData,
    as_float_array,
    make_result,
)

DEFAULT_BB_PERIOD = 20
DEFAULT_BB_STD = 2.0
# Population stdev (ddof=0) - typical TA convention; documented in INDICATORS.md
BB_DDOF = 0


def bollinger(
    closes: Sequence[float] | np.ndarray,
    period: int = DEFAULT_BB_PERIOD,
    num_std: float = DEFAULT_BB_STD,
) -> IndicatorResult:
    if period < 2:
        raise ValueError(f"bollinger period must be >= 2, got {period}")
    if num_std < 0:
        raise ValueError(f"bollinger num_std must be >= 0, got {num_std}")

    arr = as_float_array(closes, name="bollinger.close")
    n = len(arr)
    if n < period:
        raise InsufficientData("bollinger", n, period)

    mid = sma(arr, period).values
    upper = np.full(n, np.nan, dtype=np.float64)
    lower = np.full(n, np.nan, dtype=np.float64)
    stdev = np.full(n, np.nan, dtype=np.float64)

    for i in range(period - 1, n):
        window = arr[i - period + 1 : i + 1]
        sd = float(np.std(window, ddof=BB_DDOF))
        stdev[i] = sd
        upper[i] = float(mid[i]) + num_std * sd
        lower[i] = float(mid[i]) - num_std * sd

    return make_result(
        "bollinger",
        mid,
        lookback=period,
        series={"upper": upper, "lower": lower, "stdev": stdev},
        meta={"period": period, "num_std": num_std, "ddof": BB_DDOF},
    )


__all__ = ["DEFAULT_BB_PERIOD", "DEFAULT_BB_STD", "BB_DDOF", "bollinger"]
