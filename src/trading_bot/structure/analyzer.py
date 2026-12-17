"""Structure analyzer - orchestrates pivots → labels → BOS/CHoCH → S/R → range.

No look-ahead for confirmed events. No trading decisions.
"""

from __future__ import annotations

import math
from typing import Sequence

from trading_bot.data.candles import Candle
from trading_bot.data.validation import CandleValidationError, validate_candle_schema
from trading_bot.indicators.atr import atr as compute_atr
from trading_bot.indicators.types import InsufficientData
from trading_bot.structure.bos import detect_bos, infer_bias_from_labels
from trading_bot.structure.choch import detect_choch
from trading_bot.structure.liquidity import detect_liquidity_pools
from trading_bot.structure.pivots import (
    DEFAULT_PIVOT_LEFT,
    DEFAULT_PIVOT_RIGHT,
    confirmed_pivots_only,
    detect_pivots,
)
from trading_bot.structure.range import (
    DEFAULT_RANGE_LOOKBACK,
    analyze_range,
)
from trading_bot.structure.support_resistance import cluster_zones
from trading_bot.structure.swing_labels import label_swings
from trading_bot.structure.types import (
    BreakKind,
    ConfirmationState,
    StructuralClass,
    StructureBias,
    StructureEventType,
    StructureState,
    empty_state,
)


def _validate_series(candles: Sequence[Candle]) -> tuple[str, str, str]:
    if not candles:
        raise CandleValidationError("structure: empty candle sequence")

    pair = candles[0].pair
    timeframe = candles[0].timeframe
    source = candles[0].source
    seen_times: set[int] = set()
    prev_ts: int | None = None

    for i, c in enumerate(candles):
        if c.pair != pair:
            raise CandleValidationError(
                f"structure: mixed pairs at index {i}: {c.pair!r} vs {pair!r}"
            )
        if c.timeframe != timeframe:
            raise CandleValidationError(
                f"structure: mixed timeframes at index {i}: {c.timeframe!r} vs {timeframe!r}"
            )
        if c.source != source:
            raise CandleValidationError(
                f"structure: mixed source provenance at index {i}: "
                f"{c.source!r} vs {source!r}"
            )
        raw = {
            "open_time": c.open_time,
            "open": c.open,
            "high": c.high,
            "low": c.low,
            "close": c.close,
            "volume": c.volume,
        }
        validate_candle_schema(raw)
        for name, val in (
            ("open", c.open),
            ("high", c.high),
            ("low", c.low),
            ("close", c.close),
            ("volume", c.volume),
        ):
            if not math.isfinite(float(val)):
                raise CandleValidationError(
                    f"structure: non-finite {name} at index {i}"
                )
        ts = int(c.open_time)
        if ts in seen_times:
            raise CandleValidationError(
                f"structure: duplicate open_time {ts} at index {i}"
            )
        seen_times.add(ts)
        if prev_ts is not None and ts <= prev_ts:
            raise CandleValidationError(
                f"structure: non-increasing open_time at index {i}: {ts} <= {prev_ts}"
            )
        prev_ts = ts

    return pair, timeframe, source  # type: ignore[return-value]


def analyze_structure(
    candles: Sequence[Candle],
    *,
    pivot_left: int = DEFAULT_PIVOT_LEFT,
    pivot_right: int = DEFAULT_PIVOT_RIGHT,
    include_provisional: bool = True,
    equal_tolerance_pct: float = 0.0015,
    equal_tolerance_abs: float = 0.0,
    prefer_close_break: bool = True,
    range_lookback: int = DEFAULT_RANGE_LOOKBACK,
    atr_period: int = 14,
    use_atr: bool = True,
) -> StructureState:
    """Run a full structure pass. Confirmed events never use future bars."""
    if not candles:
        return empty_state(notes=("empty_input",))

    try:
        symbol, timeframe, source = _validate_series(candles)
    except CandleValidationError:
        raise

    min_for_pivot = pivot_left + pivot_right + 1
    if len(candles) < min_for_pivot:
        return empty_state(
            symbol=symbol,
            timeframe=timeframe,
            source=source,  # type: ignore[arg-type]
            insufficient_history=True,
            bar_count=len(candles),
            notes=(f"need_at_least_{min_for_pivot}_bars_for_pivots",),
        )

    atr_values: list[float] | None = None
    if use_atr and len(candles) >= atr_period:
        try:
            result = compute_atr(
                [c.high for c in candles],
                [c.low for c in candles],
                [c.close for c in candles],
                period=atr_period,
            )
            atr_values = [float(x) for x in result.values]
        except (InsufficientData, ValueError):
            atr_values = None

    raw_pivots = detect_pivots(
        candles,
        left=pivot_left,
        right=pivot_right,
        include_provisional=include_provisional,
        atr_values=atr_values,
    )
    labeled = label_swings(
        raw_pivots,
        tolerance_pct=equal_tolerance_pct,
        tolerance_abs=equal_tolerance_abs,
    )
    confirmed = confirmed_pivots_only(labeled)

    # CHoCH first with rolling bias, then BOS with labels; merge chronologically.
    # Combined bias tracking: start UNKNOWN, let choch/bos use label inference.
    initial_bias = infer_bias_from_labels(confirmed)
    choch_events, bias_after_choch = detect_choch(
        candles,
        labeled,
        initial_bias=initial_bias,
        prefer_close=prefer_close_break,
    )

    # For BOS: use label-inferred bias but after CHoCH the bias flips - run a
    # unified pass that respects CHoCH flips by merging timelines.
    bos_events = detect_bos(
        candles,
        labeled,
        bias=None,  # rolling from labels
        prefer_close=prefer_close_break,
    )

    # Filter wick-only BOS when prefer_close (keep them but they don't confirm)
    # Already tagged WICK_ONLY in detectors.

    # Deduplicate: if both BOS and CHoCH fire on same bar+level, prefer CHoCH
    choch_keys = {
        (e.index, round(e.level, 10), e.direction)
        for e in choch_events
        if e.confirmation_state == ConfirmationState.CONFIRMED
    }
    filtered_bos: list = []
    for e in bos_events:
        key = (e.index, round(e.level, 10), e.direction)
        if (
            e.event_type == StructureEventType.BOS
            and e.confirmation_state == ConfirmationState.CONFIRMED
            and key in choch_keys
        ):
            continue
        # Also: CHoCH against trend should not also count as BOS same bar
        filtered_bos.append(e)

    atr_end = None
    if atr_values is not None:
        v = atr_values[-1]
        atr_end = v if v == v else None

    zones = cluster_zones(
        labeled,
        atr_at_end=atr_end,
        symbol=symbol,
        timeframe=timeframe,
        source=source,
    )
    pools, liq_events = detect_liquidity_pools(
        labeled,
        tolerance_pct=equal_tolerance_pct,
        tolerance_abs=equal_tolerance_abs,
        symbol=symbol,
        timeframe=timeframe,
        source=source,
    )

    range_snap, range_events = analyze_range(
        candles,
        atr_values=atr_values,
        lookback=range_lookback,
    )

    all_events = sorted(
        list(choch_events) + filtered_bos + list(liq_events) + list(range_events),
        key=lambda e: (e.confirmation_index, e.index, e.event_type.value),
    )

    # Final bias / structural class
    confirmed_choch = [
        e for e in choch_events
        if e.confirmation_state == ConfirmationState.CONFIRMED
        and e.break_kind == BreakKind.CLOSE
    ]
    confirmed_bos = [
        e for e in filtered_bos
        if e.confirmation_state == ConfirmationState.CONFIRMED
        and e.break_kind == BreakKind.CLOSE
    ]

    if confirmed_choch:
        last = confirmed_choch[-1]
        bias = (
            StructureBias.BULLISH
            if last.direction.value == "UP"
            else StructureBias.BEARISH
        )
        structural = StructuralClass.REVERSAL
    elif bias_after_choch != StructureBias.UNKNOWN:
        bias = bias_after_choch
        structural = (
            StructuralClass.CONTINUATION if confirmed_bos else StructuralClass.UNKNOWN
        )
    else:
        bias = infer_bias_from_labels(confirmed)
        if range_snap and range_snap.is_consolidating:
            bias = StructureBias.RANGE
            structural = StructuralClass.RANGE
        elif confirmed_bos:
            structural = StructuralClass.CONTINUATION
        else:
            structural = StructuralClass.UNKNOWN

    if range_snap and range_snap.is_consolidating and not confirmed_bos and not confirmed_choch:
        bias = StructureBias.RANGE
        structural = StructuralClass.RANGE

    return StructureState(
        symbol=symbol,
        timeframe=timeframe,
        source=source,  # type: ignore[arg-type]
        bias=bias,
        structural_class=structural,
        pivots=tuple(labeled),
        confirmed_pivots=tuple(confirmed),
        events=tuple(all_events),
        zones=tuple(zones),
        liquidity_pools=tuple(pools),
        range_snapshot=range_snap,
        insufficient_history=False,
        bar_count=len(candles),
        last_timestamp=int(candles[-1].open_time),
        confidence=1.0 if confirmed else 0.5,
    )


# Alias
analyze = analyze_structure


__all__ = ["analyze_structure", "analyze"]
