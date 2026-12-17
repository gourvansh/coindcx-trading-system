"""Volume moving average and relative volume - pure calculation.

volume_ma: SMA of volume (default period 20)
relative_volume: volume[i] / volume_ma[i]; NaN where volume_ma is NaN or 0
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

DEFAULT_VOLUME_MA_PERIOD = 20


def volume_ma(
    volume: Sequence[float] | np.ndarray,
    period: int = DEFAULT_VOLUME_MA_PERIOD,
) -> IndicatorResult:
    arr = as_float_array(volume, name="volume_ma.volume")
    # Reuse SMA on volume series
    result = sma(arr, period)
    return make_result(
        "volume_ma",
        result.values,
        lookback=period,
        meta={"period": period},
    )


def relative_volume(
    volume: Sequence[float] | np.ndarray,
    period: int = DEFAULT_VOLUME_MA_PERIOD,
) -> IndicatorResult:
    arr = as_float_array(volume, name="relative_volume.volume")
    n = len(arr)
    if n < period:
        raise InsufficientData("relative_volume", n, period)

    vma = volume_ma(arr, period).values
    out = np.full(n, np.nan, dtype=np.float64)
    for i in range(period - 1, n):
        m = float(vma[i])
        if m == 0.0 or not np.isfinite(m):
            out[i] = np.nan
        else:
            out[i] = float(arr[i]) / m

    return make_result(
        "relative_volume",
        out,
        lookback=period,
        series={"volume_ma": vma},
        meta={"period": period},
    )


__all__ = [
    "DEFAULT_VOLUME_MA_PERIOD",
    "volume_ma",
    "relative_volume",
]
