"""Shared indicator types and array validation (Phase 4).

Pure data containers - no trading decisions, orders, or credentials.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from trading_bot.data.candles import Candle


class InsufficientData(ValueError):
    """Raised when the input series is shorter than the indicator lookback.

    Callers must not invent candles or fabricate prices to bypass this.
    """

    def __init__(self, name: str, have: int, need: int, *, detail: str = "") -> None:
        self.name = name
        self.have = int(have)
        self.need = int(need)
        msg = f"{name}: insufficient data (have={have}, need>={need})"
        if detail:
            msg = f"{msg}; {detail}"
        super().__init__(msg)


@dataclass(frozen=True, slots=True)
class IndicatorResult:
    """Aligned indicator output: ``values`` length equals input length.

    Leading warm-up entries are ``numpy.nan``. Multi-series indicators put
    additional named arrays in ``series`` (same length, same warm-up rules).
    """

    name: str
    values: np.ndarray
    series: Mapping[str, np.ndarray] = field(default_factory=dict)
    lookback: int = 0
    first_valid_index: int | None = None
    meta: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # frozen dataclass: validate shape consistency
        n = len(self.values)
        for key, arr in self.series.items():
            if len(arr) != n:
                raise ValueError(
                    f"IndicatorResult.series[{key!r}] length {len(arr)} != values length {n}"
                )


def as_float_array(
    data: Sequence[float] | np.ndarray,
    *,
    name: str = "series",
) -> np.ndarray:
    """Copy to float64 ndarray; reject empty, NaN, Inf."""
    arr = np.asarray(data, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be 1-D, got shape {arr.shape}")
    if arr.size == 0:
        raise InsufficientData(name, 0, 1, detail="empty series")
    if not np.isfinite(arr).all():
        raise ValueError(f"{name} contains NaN or Inf; refusing calculation")
    return arr.copy()


def closes_from_candles(candles: Sequence[Candle]) -> np.ndarray:
    return as_float_array([c.close for c in candles], name="close")


def highs_from_candles(candles: Sequence[Candle]) -> np.ndarray:
    return as_float_array([c.high for c in candles], name="high")


def lows_from_candles(candles: Sequence[Candle]) -> np.ndarray:
    return as_float_array([c.low for c in candles], name="low")


def volumes_from_candles(candles: Sequence[Candle]) -> np.ndarray:
    return as_float_array([c.volume for c in candles], name="volume")


def ohlcv_from_candles(
    candles: Sequence[Candle],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (open, high, low, close, volume) float64 arrays."""
    if not candles:
        raise InsufficientData("ohlcv", 0, 1, detail="empty candle sequence")
    o = as_float_array([c.open for c in candles], name="open")
    h = as_float_array([c.high for c in candles], name="high")
    l = as_float_array([c.low for c in candles], name="low")
    c = as_float_array([c.close for c in candles], name="close")
    v = as_float_array([c.volume for c in candles], name="volume")
    return o, h, l, c, v


def first_finite_index(arr: np.ndarray) -> int | None:
    finite = np.isfinite(arr)
    if not finite.any():
        return None
    return int(np.argmax(finite))


def make_result(
    name: str,
    values: np.ndarray,
    *,
    lookback: int,
    series: Mapping[str, np.ndarray] | None = None,
    meta: Mapping[str, Any] | None = None,
) -> IndicatorResult:
    return IndicatorResult(
        name=name,
        values=np.asarray(values, dtype=np.float64),
        series=dict(series or {}),
        lookback=int(lookback),
        first_valid_index=first_finite_index(np.asarray(values, dtype=np.float64)),
        meta=dict(meta or {}),
    )


__all__ = [
    "InsufficientData",
    "IndicatorResult",
    "as_float_array",
    "closes_from_candles",
    "highs_from_candles",
    "lows_from_candles",
    "volumes_from_candles",
    "ohlcv_from_candles",
    "first_finite_index",
    "make_result",
]
