"""Rate of Change (ROC) - pure calculation.

ROC[i] = (close[i] - close[i - period]) / close[i - period] * 100
Warm-up: indices 0 .. period-1 are NaN.
If close[i - period] == 0 → NaN at i (no division by zero fabrication).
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

DEFAULT_ROC_PERIOD = 12


def roc(
    closes: Sequence[float] | np.ndarray,
    period: int = DEFAULT_ROC_PERIOD,
) -> IndicatorResult:
    if period < 1:
        raise ValueError(f"roc period must be >= 1, got {period}")
    arr = as_float_array(closes, name="roc.close")
    n = len(arr)
    need = period + 1
    if n < need:
        raise InsufficientData("roc", n, need)

    out = np.full(n, np.nan, dtype=np.float64)
    for i in range(period, n):
        base = float(arr[i - period])
        if base == 0.0:
            out[i] = np.nan
        else:
            out[i] = (float(arr[i]) - base) / base * 100.0

    return make_result(
        "roc",
        out,
        lookback=need,
        meta={"period": period},
    )


__all__ = ["DEFAULT_ROC_PERIOD", "roc"]
