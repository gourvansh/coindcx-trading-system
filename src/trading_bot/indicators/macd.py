"""MACD (Moving Average Convergence Divergence) - pure calculation.

Convention:
- Fast EMA period 12, slow EMA 26, signal EMA 9 (defaults)
- macd_line = EMA_fast(close) - EMA_slow(close)
- signal = EMA of macd_line with SMA seed over signal_period valid macd points
- histogram = macd_line - signal
- EMAs use the same SMA-seed convention as ema.py
- First macd at index slow-1; first signal after signal_period valid macd values
"""

from __future__ import annotations

from typing import Sequence

import numpy as np

from trading_bot.indicators.ema import ema
from trading_bot.indicators.types import (
    IndicatorResult,
    InsufficientData,
    as_float_array,
    make_result,
)

DEFAULT_FAST = 12
DEFAULT_SLOW = 26
DEFAULT_SIGNAL = 9


def macd(
    closes: Sequence[float] | np.ndarray,
    *,
    fast: int = DEFAULT_FAST,
    slow: int = DEFAULT_SLOW,
    signal: int = DEFAULT_SIGNAL,
) -> IndicatorResult:
    if fast < 1 or slow < 1 or signal < 1:
        raise ValueError("macd periods must be >= 1")
    if fast >= slow:
        raise ValueError(f"macd fast ({fast}) must be < slow ({slow})")

    arr = as_float_array(closes, name="macd.close")
    n = len(arr)
    # Need slow for first macd, then signal more points for first signal.
    need = slow + signal - 1
    if n < need:
        raise InsufficientData("macd", n, need)

    fast_ema = ema(arr, fast).values
    slow_ema = ema(arr, slow).values
    macd_line = np.full(n, np.nan, dtype=np.float64)
    valid_macd_start = slow - 1
    for i in range(valid_macd_start, n):
        macd_line[i] = float(fast_ema[i]) - float(slow_ema[i])

    signal_line = np.full(n, np.nan, dtype=np.float64)
    hist = np.full(n, np.nan, dtype=np.float64)

    # Seed signal with SMA of first ``signal`` macd values (indices valid_macd_start ..)
    first_signal_idx = valid_macd_start + signal - 1
    seed = float(np.mean(macd_line[valid_macd_start : first_signal_idx + 1]))
    alpha = 2.0 / (signal + 1)
    signal_line[first_signal_idx] = seed
    hist[first_signal_idx] = macd_line[first_signal_idx] - seed
    prev = seed
    for i in range(first_signal_idx + 1, n):
        prev = alpha * float(macd_line[i]) + (1.0 - alpha) * prev
        signal_line[i] = prev
        hist[i] = float(macd_line[i]) - prev

    return make_result(
        "macd",
        macd_line,
        lookback=need,
        series={"signal": signal_line, "histogram": hist},
        meta={"fast": fast, "slow": slow, "signal": signal},
    )


__all__ = ["DEFAULT_FAST", "DEFAULT_SLOW", "DEFAULT_SIGNAL", "macd"]
