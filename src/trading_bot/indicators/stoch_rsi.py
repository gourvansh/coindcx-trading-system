"""Stochastic RSI - pure calculation.

Convention (docs/INDICATORS.md):
- RSI period = 14 (Wilder)
- Stoch period = 14 (rolling min/max of RSI)
- Smooth K = 3 (SMA of raw StochRSI)
- Smooth D = 3 (SMA of K)
- raw = (RSI - lowest_RSI) / (highest_RSI - lowest_RSI) over stoch window
- When highest == lowest (flat RSI window): raw = 0.5
- K/D scaled 0..100 (raw * 100)
- Value at i uses only data[0..i]
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

from trading_bot.indicators.rsi import rsi
from trading_bot.indicators.types import (
    IndicatorResult,
    InsufficientData,
    as_float_array,
    make_result,
)

DEFAULT_RSI_PERIOD = 14
DEFAULT_STOCH_PERIOD = 14
DEFAULT_SMOOTH_K = 3
DEFAULT_SMOOTH_D = 3


def stoch_rsi(
    closes: Sequence[float] | np.ndarray,
    *,
    rsi_period: int = DEFAULT_RSI_PERIOD,
    stoch_period: int = DEFAULT_STOCH_PERIOD,
    smooth_k: int = DEFAULT_SMOOTH_K,
    smooth_d: int = DEFAULT_SMOOTH_D,
) -> IndicatorResult:
    for name, p in (
        ("rsi_period", rsi_period),
        ("stoch_period", stoch_period),
        ("smooth_k", smooth_k),
        ("smooth_d", smooth_d),
    ):
        if p < 1:
            raise ValueError(f"stoch_rsi {name} must be >= 1, got {p}")

    arr = as_float_array(closes, name="stoch_rsi.close")
    n = len(arr)
    # First RSI at rsi_period; first raw stoch after stoch_period RSI values;
    # first K after smooth_k raw values; first D after smooth_d K values.
    # First RSI idx = rsi_period
    # First raw idx = rsi_period + stoch_period - 1
    # First K idx = first_raw + smooth_k - 1
    # First D idx = first_k + smooth_d - 1
    first_rsi = rsi_period
    first_raw = first_rsi + stoch_period - 1
    first_k = first_raw + smooth_k - 1
    first_d = first_k + smooth_d - 1
    need = first_d + 1
    if n < need:
        raise InsufficientData("stoch_rsi", n, need)

    rsi_vals = rsi(arr, rsi_period).values
    raw = np.full(n, np.nan, dtype=np.float64)
    for i in range(first_raw, n):
        window = rsi_vals[i - stoch_period + 1 : i + 1]
        lo = float(np.min(window))
        hi = float(np.max(window))
        if hi == lo:
            raw[i] = 0.5
        else:
            raw[i] = (float(rsi_vals[i]) - lo) / (hi - lo)

    k = np.full(n, np.nan, dtype=np.float64)
    for i in range(first_k, n):
        k[i] = float(np.mean(raw[i - smooth_k + 1 : i + 1])) * 100.0

    d = np.full(n, np.nan, dtype=np.float64)
    for i in range(first_d, n):
        d[i] = float(np.mean(k[i - smooth_d + 1 : i + 1]))

    return make_result(
        "stoch_rsi",
        k,
        lookback=need,
        series={"d": d, "raw": raw * 100.0},
        meta={
            "rsi_period": rsi_period,
            "stoch_period": stoch_period,
            "smooth_k": smooth_k,
            "smooth_d": smooth_d,
        },
    )


__all__ = [
    "DEFAULT_RSI_PERIOD",
    "DEFAULT_STOCH_PERIOD",
    "DEFAULT_SMOOTH_K",
    "DEFAULT_SMOOTH_D",
    "stoch_rsi",
]
