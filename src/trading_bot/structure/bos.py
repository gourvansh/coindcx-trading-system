"""Break of Structure (BOS) detection - continuation labels only."""

from __future__ import annotations

from typing import Sequence

from trading_bot.data.candles import Candle
from trading_bot.structure.types import (
    BreakDirection,
    BreakKind,
    ConfirmationState,
    Pivot,
    PivotKind,
    StructuralClass,
    StructureBias,
    StructureEvent,
    StructureEventType,
    SwingLabel,
)


def _last_confirmed(
    pivots: Sequence[Pivot], kind: PivotKind, before_index: int
) -> Pivot | None:
    found: Pivot | None = None
    for p in pivots:
        if p.confirmation_state != ConfirmationState.CONFIRMED:
            continue
        if p.kind != kind:
            continue
        if p.confirmation_index > before_index:
            continue
        if p.index >= before_index:
            continue
        found = p
    return found


def infer_bias_from_labels(pivots: Sequence[Pivot]) -> StructureBias:
    """Infer bias from the most recent meaningful swing labels."""
    last_high_label: SwingLabel | None = None
    last_low_label: SwingLabel | None = None
    for p in pivots:
        if p.confirmation_state != ConfirmationState.CONFIRMED:
            continue
        if p.kind == PivotKind.SWING_HIGH and p.label in (
            SwingLabel.HH, SwingLabel.LH, SwingLabel.EQH,
        ):
            last_high_label = p.label
        if p.kind == PivotKind.SWING_LOW and p.label in (
            SwingLabel.HL, SwingLabel.LL, SwingLabel.EQL,
        ):
            last_low_label = p.label

    bullish = last_high_label == SwingLabel.HH and last_low_label in (
        SwingLabel.HL, SwingLabel.EQL, None,
    )
    bearish = last_high_label in (SwingLabel.LH, SwingLabel.EQH, None) and (
        last_low_label == SwingLabel.LL
    )
    # Stronger: both sides agree
    if last_high_label == SwingLabel.HH and last_low_label == SwingLabel.HL:
        return StructureBias.BULLISH
    if last_high_label == SwingLabel.LH and last_low_label == SwingLabel.LL:
        return StructureBias.BEARISH
    if bullish and not bearish and last_high_label == SwingLabel.HH:
        return StructureBias.BULLISH
    if bearish and not bullish and last_low_label == SwingLabel.LL:
        return StructureBias.BEARISH
    return StructureBias.UNKNOWN


def detect_bos(
    candles: Sequence[Candle],
    pivots: Sequence[Pivot],
    *,
    bias: StructureBias | None = None,
    prefer_close: bool = True,
) -> list[StructureEvent]:
    """Emit BOS events. Default confirmation = close break."""
    n = len(candles)
    if n == 0:
        return []
    current_bias = bias if bias is not None else infer_bias_from_labels(pivots)
    events: list[StructureEvent] = []
    # Track last broken level index to avoid duplicate spam on same pivot
    last_bull_level_idx: int | None = None
    last_bear_level_idx: int | None = None

    for t in range(n):
        c = candles[t]
        # Only use pivots confirmed by time t
        usable = [
            p for p in pivots
            if p.confirmation_state == ConfirmationState.CONFIRMED
            and p.confirmation_index <= t
            and p.index < t
        ]
        # Recompute rolling bias from labels available at t
        rolling_bias = infer_bias_from_labels(usable) if bias is None else current_bias
        if rolling_bias == StructureBias.UNKNOWN:
            # Seed from first HH/HL or LH/LL pair when possible
            rolling_bias = infer_bias_from_labels(usable)

        if rolling_bias == StructureBias.BULLISH:
            sh = _last_confirmed(usable, PivotKind.SWING_HIGH, t)
            if sh is None or sh.index == last_bull_level_idx:
                pass
            else:
                close_break = float(c.close) > sh.price
                wick_break = float(c.high) > sh.price
                if close_break:
                    events.append(
                        StructureEvent(
                            event_type=StructureEventType.BOS,
                            direction=BreakDirection.UP,
                            break_kind=BreakKind.CLOSE,
                            confirmation_state=ConfirmationState.CONFIRMED,
                            structural_class=StructuralClass.CONTINUATION,
                            level=sh.price,
                            index=t,
                            timestamp=int(c.open_time),
                            confirmation_index=t,
                            confirmation_time=int(c.open_time),
                            symbol=c.pair,
                            timeframe=c.timeframe,
                            source=c.source,
                            confidence=1.0 if prefer_close else 0.9,
                            ref_pivot_index=sh.index,
                        )
                    )
                    last_bull_level_idx = sh.index
                elif wick_break and not prefer_close:
                    events.append(
                        StructureEvent(
                            event_type=StructureEventType.BOS,
                            direction=BreakDirection.UP,
                            break_kind=BreakKind.WICK,
                            confirmation_state=ConfirmationState.WICK_ONLY,
                            structural_class=StructuralClass.CONTINUATION,
                            level=sh.price,
                            index=t,
                            timestamp=int(c.open_time),
                            confirmation_index=t,
                            confirmation_time=int(c.open_time),
                            symbol=c.pair,
                            timeframe=c.timeframe,
                            source=c.source,
                            confidence=0.4,
                            ref_pivot_index=sh.index,
                        )
                    )
                elif wick_break:
                    events.append(
                        StructureEvent(
                            event_type=StructureEventType.BOS,
                            direction=BreakDirection.UP,
                            break_kind=BreakKind.WICK,
                            confirmation_state=ConfirmationState.WICK_ONLY,
                            structural_class=StructuralClass.CONTINUATION,
                            level=sh.price,
                            index=t,
                            timestamp=int(c.open_time),
                            confirmation_index=t,
                            confirmation_time=int(c.open_time),
                            symbol=c.pair,
                            timeframe=c.timeframe,
                            source=c.source,
                            confidence=0.4,
                            ref_pivot_index=sh.index,
                            meta={"note": "wick_only_not_confirming"},
                        )
                    )

        elif rolling_bias == StructureBias.BEARISH:
            sl = _last_confirmed(usable, PivotKind.SWING_LOW, t)
            if sl is None or sl.index == last_bear_level_idx:
                pass
            else:
                close_break = float(c.close) < sl.price
                wick_break = float(c.low) < sl.price
                if close_break:
                    events.append(
                        StructureEvent(
                            event_type=StructureEventType.BOS,
                            direction=BreakDirection.DOWN,
                            break_kind=BreakKind.CLOSE,
                            confirmation_state=ConfirmationState.CONFIRMED,
                            structural_class=StructuralClass.CONTINUATION,
                            level=sl.price,
                            index=t,
                            timestamp=int(c.open_time),
                            confirmation_index=t,
                            confirmation_time=int(c.open_time),
                            symbol=c.pair,
                            timeframe=c.timeframe,
                            source=c.source,
                            confidence=1.0,
                            ref_pivot_index=sl.index,
                        )
                    )
                    last_bear_level_idx = sl.index
                elif wick_break:
                    events.append(
                        StructureEvent(
                            event_type=StructureEventType.BOS,
                            direction=BreakDirection.DOWN,
                            break_kind=BreakKind.WICK,
                            confirmation_state=ConfirmationState.WICK_ONLY,
                            structural_class=StructuralClass.CONTINUATION,
                            level=sl.price,
                            index=t,
                            timestamp=int(c.open_time),
                            confirmation_index=t,
                            confirmation_time=int(c.open_time),
                            symbol=c.pair,
                            timeframe=c.timeframe,
                            source=c.source,
                            confidence=0.4,
                            ref_pivot_index=sl.index,
                            meta={"note": "wick_only_not_confirming"},
                        )
                    )

    return events


__all__ = ["detect_bos", "infer_bias_from_labels"]
