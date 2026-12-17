"""Duplicate formula implementations for cross-checking production indicators.

These deliberately re-express the documented conventions in a second code path
so tests do not use production functions to generate their own expected values.
"""

from __future__ import annotations

import math
from typing import Sequence


def ref_sma(closes: Sequence[float], period: int) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n < period:
        return out
    for i in range(period - 1, n):
        window = closes[i - period + 1 : i + 1]
        out[i] = sum(window) / period
    return out


def ref_ema(closes: Sequence[float], period: int) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n < period:
        return out
    alpha = 2.0 / (period + 1)
    seed = sum(closes[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        prev = alpha * closes[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def ref_rsi(closes: Sequence[float], period: int = 14) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    if n < period + 1:
        return out
    gains = []
    losses = []
    for i in range(1, n):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    avg_g = sum(gains[:period]) / period
    avg_l = sum(losses[:period]) / period
    out[period] = _rsi(avg_g, avg_l)
    for i in range(period, len(gains)):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
        out[i + 1] = _rsi(avg_g, avg_l)
    return out


def _rsi(avg_g: float, avg_l: float) -> float:
    if avg_g == 0.0 and avg_l == 0.0:
        return 50.0
    if avg_l == 0.0:
        return 100.0
    if avg_g == 0.0:
        return 0.0
    rs = avg_g / avg_l
    return 100.0 - (100.0 / (1.0 + rs))


def ref_roc(closes: Sequence[float], period: int = 12) -> list[float | None]:
    n = len(closes)
    out: list[float | None] = [None] * n
    for i in range(period, n):
        base = closes[i - period]
        if base == 0.0:
            out[i] = None
        else:
            out[i] = (closes[i] - base) / base * 100.0
    return out


def ref_tr(high: Sequence[float], low: Sequence[float], close: Sequence[float]) -> list[float]:
    n = len(high)
    tr = [high[0] - low[0]]
    for i in range(1, n):
        tr.append(
            max(
                high[i] - low[i],
                abs(high[i] - close[i - 1]),
                abs(low[i] - close[i - 1]),
            )
        )
    return tr


def ref_atr(
    high: Sequence[float],
    low: Sequence[float],
    close: Sequence[float],
    period: int = 14,
) -> list[float | None]:
    n = len(high)
    out: list[float | None] = [None] * n
    if n < period:
        return out
    tr = ref_tr(high, low, close)
    out[period - 1] = sum(tr[:period]) / period
    prev = out[period - 1]
    assert prev is not None
    for i in range(period, n):
        prev = (prev * (period - 1) + tr[i]) / period
        out[i] = prev
    return out


def ref_bollinger(
    closes: Sequence[float], period: int = 20, num_std: float = 2.0, ddof: int = 0
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    n = len(closes)
    mid: list[float | None] = [None] * n
    up: list[float | None] = [None] * n
    lo: list[float | None] = [None] * n
    if n < period:
        return mid, up, lo
    for i in range(period - 1, n):
        window = closes[i - period + 1 : i + 1]
        m = sum(window) / period
        if ddof == 0:
            var = sum((x - m) ** 2 for x in window) / period
        else:
            var = sum((x - m) ** 2 for x in window) / (period - 1)
        sd = math.sqrt(var)
        mid[i] = m
        up[i] = m + num_std * sd
        lo[i] = m - num_std * sd
    return mid, up, lo


def ref_vwap(
    high: Sequence[float],
    low: Sequence[float],
    close: Sequence[float],
    volume: Sequence[float],
) -> list[float | None]:
    n = len(high)
    out: list[float | None] = [None] * n
    cum_pv = 0.0
    cum_v = 0.0
    for i in range(n):
        typical = (high[i] + low[i] + close[i]) / 3.0
        cum_pv += typical * volume[i]
        cum_v += volume[i]
        out[i] = None if cum_v == 0.0 else cum_pv / cum_v
    return out


def ref_obv(close: Sequence[float], volume: Sequence[float]) -> list[float]:
    out = [volume[0]]
    for i in range(1, len(close)):
        if close[i] > close[i - 1]:
            out.append(out[-1] + volume[i])
        elif close[i] < close[i - 1]:
            out.append(out[-1] - volume[i])
        else:
            out.append(out[-1])
    return out


def ref_macd(
    closes: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> tuple[list[float | None], list[float | None], list[float | None]]:
    n = len(closes)
    macd_line: list[float | None] = [None] * n
    signal_line: list[float | None] = [None] * n
    hist: list[float | None] = [None] * n
    fe = ref_ema(closes, fast)
    se = ref_ema(closes, slow)
    start = slow - 1
    for i in range(start, n):
        if fe[i] is not None and se[i] is not None:
            macd_line[i] = fe[i] - se[i]  # type: ignore[operator]
    first_sig = start + signal - 1
    if n <= first_sig:
        return macd_line, signal_line, hist
    seed_vals = [macd_line[i] for i in range(start, first_sig + 1)]
    assert all(v is not None for v in seed_vals)
    seed = sum(seed_vals) / signal  # type: ignore[arg-type]
    alpha = 2.0 / (signal + 1)
    signal_line[first_sig] = seed
    hist[first_sig] = macd_line[first_sig] - seed  # type: ignore[operator]
    prev = seed
    for i in range(first_sig + 1, n):
        prev = alpha * macd_line[i] + (1.0 - alpha) * prev  # type: ignore[operator]
        signal_line[i] = prev
        hist[i] = macd_line[i] - prev  # type: ignore[operator]
    return macd_line, signal_line, hist
