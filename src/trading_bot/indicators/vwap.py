"""Volume Weighted Average Price (VWAP) - pure calculation.

Session VWAP from the start of the provided series (tests use full-series session):
  typical_price = (high + low + close) / 3
  VWAP[i] = cumsum(typical * volume)[i] / cumsum(volume)[i]
If cumulative volume at i is 0 → VWAP[i] = NaN (no invented price).
No warm-up beyond index 0 when volume[0] > 0.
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


def vwap(
    high: Sequence[float] | np.ndarray,
    low: Sequence[float] | np.ndarray,
    close: Sequence[float] | np.ndarray,
    volume: Sequence[float] | np.ndarray,
) -> IndicatorResult:
    h = as_float_array(high, name="vwap.high")
    l = as_float_array(low, name="vwap.low")
    c = as_float_array(close, name="vwap.close")
    v = as_float_array(volume, name="vwap.volume")
    if not (len(h) == len(l) == len(c) == len(v)):
        raise ValueError("vwap: length mismatch among high/low/close/volume")
    n = len(h)
    if n < 1:
        raise InsufficientData("vwap", n, 1)

    typical = (h + l + c) / 3.0
    pv = typical * v
    cum_pv = np.cumsum(pv)
    cum_v = np.cumsum(v)
    out = np.full(n, np.nan, dtype=np.float64)
    nonzero = cum_v > 0.0
    out[nonzero] = cum_pv[nonzero] / cum_v[nonzero]

    return make_result(
        "vwap",
        out,
        lookback=1,
        series={"typical": typical},
        meta={"session": "full_series"},
    )


__all__ = ["vwap"]
