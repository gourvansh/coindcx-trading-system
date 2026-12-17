"""Relative Strength Index (RSI) - Wilder smoothing.

Convention (docs/INDICATORS.md):
- Default period = 14
- First average gain/loss = SMA of the first ``period`` deltas
- Subsequent: Wilder avg = (prev * (period - 1) + current) / period
- RSI = 100 - 100 / (1 + RS); RS = avg_gain / avg_loss
- If avg_loss == 0 and avg_gain > 0 → RSI = 100
- If avg_gain == 0 and avg_loss == 0 → RSI = neutral 50 (flat prices)
- If avg_gain == 0 and avg_loss > 0 → RSI = 0
- First valid RSI at index ``period`` (needs period+1 closes)
- Value at i uses only closes[0..i]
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

DEFAULT_RSI_PERIOD = 14


def rsi(
    closes: Sequence[float] | np.ndarray,
    period: int = DEFAULT_RSI_PERIOD,
) -> IndicatorResult:
    if period < 1:
        raise ValueError(f"rsi period must be >= 1, got {period}")
    arr = as_float_array(closes, name="rsi.close")
    n = len(arr)
    need = period + 1
    if n < need:
        raise InsufficientData("rsi", n, need)

    out = np.full(n, np.nan, dtype=np.float64)
    deltas = np.diff(arr)  # length n-1; deltas[k] = close[k+1]-close[k]

    gains = np.clip(deltas, 0.0, None)
    losses = np.clip(-deltas, 0.0, None)

    avg_gain = float(np.mean(gains[:period]))
    avg_loss = float(np.mean(losses[:period]))
    out[period] = _rsi_from_avgs(avg_gain, avg_loss)

    for i in range(period, n - 1):
        avg_gain = (avg_gain * (period - 1) + float(gains[i])) / period
        avg_loss = (avg_loss * (period - 1) + float(losses[i])) / period
        out[i + 1] = _rsi_from_avgs(avg_gain, avg_loss)

    return make_result(
        "rsi",
        out,
        lookback=need,
        meta={"period": period, "smoothing": "wilder"},
    )


def _rsi_from_avgs(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0.0 and avg_gain == 0.0:
        return 50.0
    if avg_loss == 0.0:
        return 100.0
    if avg_gain == 0.0:
        return 0.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


__all__ = ["DEFAULT_RSI_PERIOD", "rsi"]
