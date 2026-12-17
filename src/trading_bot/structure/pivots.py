"""Swing high/low fractal pivot detection (Phase 5).

Confirmed pivots require PIVOT_RIGHT bars after the pivot index.
No look-ahead: confirmation uses only bars through confirmation_index.
"""

from __future__ import annotations

from typing import Sequence

from trading_bot.data.candles import Candle
from trading_bot.structure.types import (
    ConfirmationState,
    Pivot,
    PivotKind,
    SwingLabel,
)

DEFAULT_PIVOT_LEFT = 2
DEFAULT_PIVOT_RIGHT = 2


def _tip_clearance_high(highs: Sequence[float], i: int, left: int, right: int) -> float:
    window = [highs[j] for j in range(i - left, i + right + 1) if j != i]
    if not window:
        return 0.0
    return float(highs[i]) - float(max(window))


def _tip_clearance_low(lows: Sequence[float], i: int, left: int, right: int) -> float:
    window = [lows[j] for j in range(i - left, i + right + 1) if j != i]
    if not window:
        return 0.0
    return float(min(window)) - float(lows[i])


def _strength_score(clearance: float, atr_value: float | None) -> float:
    if atr_value is None or atr_value <= 0 or clearance <= 0:
        return 0.5
    return float(min(1.0, clearance / atr_value))


def _is_swing_high(
    highs: Sequence[float], i: int, left: int, right_available: int
) -> bool:
    h = float(highs[i])
    for k in range(1, left + 1):
        if h <= float(highs[i - k]):
            return False
    for k in range(1, right_available + 1):
        if h <= float(highs[i + k]):
            return False
    return right_available >= 0


def _is_swing_low(
    lows: Sequence[float], i: int, left: int, right_available: int
) -> bool:
    lo = float(lows[i])
    for k in range(1, left + 1):
        if lo >= float(lows[i - k]):
            return False
    for k in range(1, right_available + 1):
        if lo >= float(lows[i + k]):
            return False
    return right_available >= 0


def detect_pivots(
    candles: Sequence[Candle],
    *,
    left: int = DEFAULT_PIVOT_LEFT,
    right: int = DEFAULT_PIVOT_RIGHT,
    include_provisional: bool = True,
    atr_values: Sequence[float] | None = None,
) -> list[Pivot]:
    """Detect swing highs/lows. Confirmed when right bars exist."""
    if left < 1 or right < 1:
        raise ValueError(f"pivot left/right must be >= 1, got {left}/{right}")
    n = len(candles)
    if n < left + 1:
        return []

    highs = [float(c.high) for c in candles]
    lows = [float(c.low) for c in candles]
    out: list[Pivot] = []

    # Confirmed pivots: need i+right < n
    for i in range(left, n - right):
        atr_i = None
        if atr_values is not None and i < len(atr_values):
            v = float(atr_values[i])
            atr_i = v if v == v else None  # NaN check

        if _is_swing_high(highs, i, left, right):
            clearance = _tip_clearance_high(highs, i, left, right)
            conf_i = i + right
            c = candles[i]
            conf_c = candles[conf_i]
            out.append(
                Pivot(
                    kind=PivotKind.SWING_HIGH,
                    index=i,
                    price=float(c.high),
                    timestamp=int(c.open_time),
                    confirmation_index=conf_i,
                    confirmation_time=int(conf_c.open_time),
                    confirmation_state=ConfirmationState.CONFIRMED,
                    strength=left,
                    strength_score=_strength_score(clearance, atr_i),
                    symbol=c.pair,
                    timeframe=c.timeframe,
                    source=c.source,
                    confidence=1.0,
                )
            )
        if _is_swing_low(lows, i, left, right):
            clearance = _tip_clearance_low(lows, i, left, right)
            conf_i = i + right
            c = candles[i]
            conf_c = candles[conf_i]
            out.append(
                Pivot(
                    kind=PivotKind.SWING_LOW,
                    index=i,
                    price=float(c.low),
                    timestamp=int(c.open_time),
                    confirmation_index=conf_i,
                    confirmation_time=int(conf_c.open_time),
                    confirmation_state=ConfirmationState.CONFIRMED,
                    strength=left,
                    strength_score=_strength_score(clearance, atr_i),
                    symbol=c.pair,
                    timeframe=c.timeframe,
                    source=c.source,
                    confidence=1.0,
                )
            )

    if not include_provisional:
        out.sort(key=lambda p: (p.index, 0 if p.kind == PivotKind.SWING_HIGH else 1))
        return out

    # Provisional: left satisfied, some but not all right bars, still extreme
    for i in range(max(left, n - right), n):
        if i < left:
            continue
        right_avail = n - 1 - i
        if right_avail <= 0 or right_avail >= right:
            continue
        atr_i = None
        if atr_values is not None and i < len(atr_values):
            v = float(atr_values[i])
            atr_i = v if v == v else None
        c = candles[i]
        # confirmation_index projected; state provisional
        if _is_swing_high(highs, i, left, right_avail):
            clearance = _tip_clearance_high(highs, i, left, right_avail)
            out.append(
                Pivot(
                    kind=PivotKind.SWING_HIGH,
                    index=i,
                    price=float(c.high),
                    timestamp=int(c.open_time),
                    confirmation_index=i + right,  # projected
                    confirmation_time=int(c.open_time),  # not yet confirmed
                    confirmation_state=ConfirmationState.PROVISIONAL,
                    strength=left,
                    strength_score=_strength_score(clearance, atr_i) * 0.5,
                    symbol=c.pair,
                    timeframe=c.timeframe,
                    source=c.source,
                    confidence=0.5,
                )
            )
        if _is_swing_low(lows, i, left, right_avail):
            clearance = _tip_clearance_low(lows, i, left, right_avail)
            out.append(
                Pivot(
                    kind=PivotKind.SWING_LOW,
                    index=i,
                    price=float(c.low),
                    timestamp=int(c.open_time),
                    confirmation_index=i + right,
                    confirmation_time=int(c.open_time),
                    confirmation_state=ConfirmationState.PROVISIONAL,
                    strength=left,
                    strength_score=_strength_score(clearance, atr_i) * 0.5,
                    symbol=c.pair,
                    timeframe=c.timeframe,
                    source=c.source,
                    confidence=0.5,
                )
            )

    out.sort(key=lambda p: (p.index, 0 if p.kind == PivotKind.SWING_HIGH else 1))
    return out


def confirmed_pivots_only(pivots: Sequence[Pivot]) -> list[Pivot]:
    return [p for p in pivots if p.confirmation_state == ConfirmationState.CONFIRMED]


def equal_level(
    a: float,
    b: float,
    *,
    tolerance_pct: float = 0.0015,
    tolerance_abs: float = 0.0,
) -> bool:
    tol = max(float(tolerance_abs), max(abs(a), abs(b)) * float(tolerance_pct))
    return abs(float(a) - float(b)) <= tol


__all__ = [
    "DEFAULT_PIVOT_LEFT",
    "DEFAULT_PIVOT_RIGHT",
    "detect_pivots",
    "confirmed_pivots_only",
    "equal_level",
    "SwingLabel",
]
