"""On-Balance Volume (OBV) - pure calculation.

OBV[0] = volume[0]
For i >= 1:
  close[i] > close[i-1] → OBV[i] = OBV[i-1] + volume[i]
  close[i] < close[i-1] → OBV[i] = OBV[i-1] - volume[i]
  close[i] == close[i-1] → OBV[i] = OBV[i-1]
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


def obv(
    close: Sequence[float] | np.ndarray,
    volume: Sequence[float] | np.ndarray,
) -> IndicatorResult:
    c = as_float_array(close, name="obv.close")
    v = as_float_array(volume, name="obv.volume")
    if len(c) != len(v):
        raise ValueError("obv: close/volume length mismatch")
    n = len(c)
    if n < 1:
        raise InsufficientData("obv", n, 1)

    out = np.empty(n, dtype=np.float64)
    out[0] = float(v[0])
    for i in range(1, n):
        if c[i] > c[i - 1]:
            out[i] = out[i - 1] + float(v[i])
        elif c[i] < c[i - 1]:
            out[i] = out[i - 1] - float(v[i])
        else:
            out[i] = out[i - 1]

    return make_result("obv", out, lookback=1, meta={})


__all__ = ["obv"]
