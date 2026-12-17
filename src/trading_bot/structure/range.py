"""Consolidation, expansion/contraction, breakout / fake-breakout / retest."""

from __future__ import annotations

from typing import Sequence

from trading_bot.data.candles import Candle
from trading_bot.structure.types import (
    BreakDirection,
    BreakKind,
    ConfirmationState,
    RangeSnapshot,
    StructuralClass,
    StructureEvent,
    StructureEventType,
    VolatilityRegimeLabel,
)

DEFAULT_RANGE_LOOKBACK = 20
DEFAULT_CONSOLIDATION_ATR_MULT = 2.5
DEFAULT_EXPANSION_RATIO = 1.25
DEFAULT_CONTRACTION_RATIO = 0.75
DEFAULT_FAKEOUT_RECLAIM_BARS = 3
DEFAULT_RETEST_TOLERANCE_PCT = 0.002


def _envelope(candles: Sequence[Candle], end: int, lookback: int) -> tuple[float, float, float]:
    start = max(0, end - lookback + 1)
    window = candles[start : end + 1]
    hi = max(float(c.high) for c in window)
    lo = min(float(c.low) for c in window)
    return lo, hi, hi - lo


def classify_volatility(
    current: float,
    mean_prior: float,
    *,
    expansion_ratio: float = DEFAULT_EXPANSION_RATIO,
    contraction_ratio: float = DEFAULT_CONTRACTION_RATIO,
) -> VolatilityRegimeLabel:
    if mean_prior <= 0 or current != current:
        return VolatilityRegimeLabel.UNKNOWN
    ratio = current / mean_prior
    if ratio >= expansion_ratio:
        return VolatilityRegimeLabel.EXPANSION
    if ratio <= contraction_ratio:
        return VolatilityRegimeLabel.CONTRACTION
    return VolatilityRegimeLabel.NEUTRAL


def analyze_range(
    candles: Sequence[Candle],
    *,
    atr_values: Sequence[float] | None = None,
    lookback: int = DEFAULT_RANGE_LOOKBACK,
    consolidation_atr_mult: float = DEFAULT_CONSOLIDATION_ATR_MULT,
    expansion_ratio: float = DEFAULT_EXPANSION_RATIO,
    contraction_ratio: float = DEFAULT_CONTRACTION_RATIO,
    fakeout_reclaim_bars: int = DEFAULT_FAKEOUT_RECLAIM_BARS,
    retest_tolerance_pct: float = DEFAULT_RETEST_TOLERANCE_PCT,
) -> tuple[RangeSnapshot | None, list[StructureEvent]]:
    """Detect consolidation envelope and breakout-related structure events."""
    n = len(candles)
    if n < lookback:
        return None, []

    events: list[StructureEvent] = []
    # Build width series for fallback contraction detection
    widths: list[float] = []
    for t in range(n):
        if t + 1 < lookback:
            widths.append(float("nan"))
            continue
        _lo, _hi, w = _envelope(candles, t, lookback)
        widths.append(w)

    t = n - 1
    env_lo, env_hi, env_w = _envelope(candles, t, lookback)
    atr_t: float | None = None
    if atr_values is not None and t < len(atr_values):
        v = float(atr_values[t])
        atr_t = v if v == v else None

    consolidating = False
    prior = [w for w in widths[max(0, t - lookback) : t] if w == w]
    med = sorted(prior)[len(prior) // 2] if prior else None
    if atr_t is not None and atr_t > 0:
        consolidating = env_w <= consolidation_atr_mult * atr_t
    if not consolidating and med is not None and med > 0:
        # Stable envelope vs recent median also counts as consolidation
        consolidating = env_w <= med * 1.10

    # Volatility label from ATR or width
    vol = VolatilityRegimeLabel.UNKNOWN
    if atr_values is not None:
        atr_hist = [
            float(atr_values[i])
            for i in range(max(0, t - lookback), t)
            if i < len(atr_values) and float(atr_values[i]) == float(atr_values[i])
        ]
        if atr_t is not None and atr_hist:
            mean_a = sum(atr_hist) / len(atr_hist)
            vol = classify_volatility(
                atr_t, mean_a,
                expansion_ratio=expansion_ratio,
                contraction_ratio=contraction_ratio,
            )
    else:
        prior_w = [w for w in widths[max(0, t - lookback) : t] if w == w]
        if prior_w:
            mean_w = sum(prior_w) / len(prior_w)
            vol = classify_volatility(
                env_w, mean_w,
                expansion_ratio=expansion_ratio,
                contraction_ratio=contraction_ratio,
            )

    c_end = candles[t]
    snapshot = RangeSnapshot(
        is_consolidating=consolidating,
        envelope_low=float(env_lo),
        envelope_high=float(env_hi),
        envelope_width=float(env_w),
        lookback=lookback,
        index=t,
        timestamp=int(c_end.open_time),
        volatility=vol,
        symbol=c_end.pair,
        timeframe=c_end.timeframe,
        source=c_end.source,
        confidence=1.0 if atr_t is not None else 0.7,
    )

    # Walk bars to find breakout / fakeout / retest using rolling envelopes
    # that freeze at the bar before the break (no look-ahead into post-break).
    active_range: tuple[float, float] | None = None
    breakout_info: dict | None = None

    for t in range(lookback - 1, n):
        # Determine consolidation at t-1 for freeze, or at t if no active break
        lo, hi, w = _envelope(candles, t, lookback)
        atr_here = None
        if atr_values is not None and t < len(atr_values):
            vv = float(atr_values[t])
            atr_here = vv if vv == vv else None
        is_cons = False
        prior_w = [widths[i] for i in range(max(0, t - lookback), t) if widths[i] == widths[i]]
        med_w = sorted(prior_w)[len(prior_w) // 2] if prior_w else None
        if atr_here is not None and atr_here > 0:
            is_cons = w <= consolidation_atr_mult * atr_here
        if not is_cons and med_w is not None and med_w > 0:
            is_cons = w <= med_w * 1.10

        c = candles[t]

        if breakout_info is not None:
            blo, bhi = breakout_info["lo"], breakout_info["hi"]
            direction = breakout_info["direction"]
            age = t - breakout_info["index"]
            # Fake-breakout: reclaim inside within window
            if age <= fakeout_reclaim_bars and blo <= float(c.close) <= bhi:
                events.append(
                    StructureEvent(
                        event_type=StructureEventType.FAKE_BREAKOUT,
                        direction=direction,
                        break_kind=BreakKind.CLOSE,
                        confirmation_state=ConfirmationState.CONFIRMED,
                        structural_class=StructuralClass.RANGE,
                        level=bhi if direction == BreakDirection.UP else blo,
                        index=t,
                        timestamp=int(c.open_time),
                        confirmation_index=t,
                        confirmation_time=int(c.open_time),
                        symbol=c.pair,
                        timeframe=c.timeframe,
                        source=c.source,
                        confidence=0.9,
                        meta={"breakout_index": breakout_info["index"]},
                    )
                )
                breakout_info = None
                active_range = (blo, bhi)
                continue
            # Retest: return near boundary then hold breakout side
            level = bhi if direction == BreakDirection.UP else blo
            tol = abs(level) * retest_tolerance_pct
            near = abs(float(c.low if direction == BreakDirection.UP else c.high) - level) <= tol or (
                abs(float(c.close) - level) <= tol
            )
            holds = (
                float(c.close) > blo if direction == BreakDirection.UP else float(c.close) < bhi
            )
            if (
                not breakout_info.get("retested")
                and age >= 1
                and near
                and holds
                and breakout_info.get("confirmed")
            ):
                events.append(
                    StructureEvent(
                        event_type=StructureEventType.RETEST,
                        direction=direction,
                        break_kind=BreakKind.CLOSE,
                        confirmation_state=ConfirmationState.CONFIRMED,
                        structural_class=StructuralClass.CONTINUATION,
                        level=level,
                        index=t,
                        timestamp=int(c.open_time),
                        confirmation_index=t,
                        confirmation_time=int(c.open_time),
                        symbol=c.pair,
                        timeframe=c.timeframe,
                        source=c.source,
                        confidence=0.85,
                        meta={"breakout_index": breakout_info["index"]},
                    )
                )
                breakout_info["retested"] = True
            if age > fakeout_reclaim_bars * 3:
                # Age out tracking
                breakout_info = None
            continue

        if is_cons:
            active_range = (lo, hi)
        if active_range is None:
            continue

        alo, ahi = active_range
        close_up = float(c.close) > ahi
        close_dn = float(c.close) < alo
        wick_up = float(c.high) > ahi and not close_up
        wick_dn = float(c.low) < alo and not close_dn

        if close_up or close_dn:
            direction = BreakDirection.UP if close_up else BreakDirection.DOWN
            events.append(
                StructureEvent(
                    event_type=StructureEventType.BREAKOUT,
                    direction=direction,
                    break_kind=BreakKind.CLOSE,
                    confirmation_state=ConfirmationState.CONFIRMED,
                    structural_class=StructuralClass.CONTINUATION,
                    level=ahi if close_up else alo,
                    index=t,
                    timestamp=int(c.open_time),
                    confirmation_index=t,
                    confirmation_time=int(c.open_time),
                    symbol=c.pair,
                    timeframe=c.timeframe,
                    source=c.source,
                    confidence=1.0,
                )
            )
            breakout_info = {
                "lo": alo,
                "hi": ahi,
                "index": t,
                "direction": direction,
                "confirmed": True,
                "retested": False,
            }
            active_range = None
        elif wick_up or wick_dn:
            direction = BreakDirection.UP if wick_up else BreakDirection.DOWN
            events.append(
                StructureEvent(
                    event_type=StructureEventType.BREAKOUT,
                    direction=direction,
                    break_kind=BreakKind.WICK,
                    confirmation_state=ConfirmationState.WICK_ONLY,
                    structural_class=StructuralClass.CONTINUATION,
                    level=ahi if wick_up else alo,
                    index=t,
                    timestamp=int(c.open_time),
                    confirmation_index=t,
                    confirmation_time=int(c.open_time),
                    symbol=c.pair,
                    timeframe=c.timeframe,
                    source=c.source,
                    confidence=0.4,
                    meta={"note": "wick_only_not_confirming"},
                )
            )
            # Track for possible fakeout even on wick
            breakout_info = {
                "lo": alo,
                "hi": ahi,
                "index": t,
                "direction": direction,
                "confirmed": False,
                "retested": False,
            }
            active_range = None

    return snapshot, events


__all__ = [
    "DEFAULT_RANGE_LOOKBACK",
    "DEFAULT_CONSOLIDATION_ATR_MULT",
    "DEFAULT_EXPANSION_RATIO",
    "DEFAULT_CONTRACTION_RATIO",
    "DEFAULT_FAKEOUT_RECLAIM_BARS",
    "DEFAULT_RETEST_TOLERANCE_PCT",
    "analyze_range",
    "classify_volatility",
]
