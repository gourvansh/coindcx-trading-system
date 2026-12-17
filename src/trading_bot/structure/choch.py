"""Change of Character (CHoCH) detection - reversal labels only."""

from __future__ import annotations

from typing import Sequence

from trading_bot.data.candles import Candle
from trading_bot.structure.bos import infer_bias_from_labels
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


def detect_choch(
    candles: Sequence[Candle],
    pivots: Sequence[Pivot],
    *,
    initial_bias: StructureBias | None = None,
    prefer_close: bool = True,
) -> tuple[list[StructureEvent], StructureBias]:
    """Detect CHoCH events and return final bias after processing.

    Bearish CHoCH: bullish bias + close below last swing low.
    Bullish CHoCH: bearish bias + close above last swing high.
    """
    n = len(candles)
    events: list[StructureEvent] = []
    bias = initial_bias if initial_bias is not None else StructureBias.UNKNOWN
    last_choch_ref: int | None = None

    for t in range(n):
        usable = [
            p for p in pivots
            if p.confirmation_state == ConfirmationState.CONFIRMED
            and p.confirmation_index <= t
            and p.index < t
        ]
        if bias == StructureBias.UNKNOWN:
            bias = infer_bias_from_labels(usable)

        c = candles[t]
        if bias == StructureBias.BULLISH:
            sl = _last_confirmed(usable, PivotKind.SWING_LOW, t)
            if sl is None or sl.index == last_choch_ref:
                continue
            close_break = float(c.close) < sl.price
            wick_break = float(c.low) < sl.price
            if close_break and prefer_close:
                events.append(
                    StructureEvent(
                        event_type=StructureEventType.CHOCH,
                        direction=BreakDirection.DOWN,
                        break_kind=BreakKind.CLOSE,
                        confirmation_state=ConfirmationState.CONFIRMED,
                        structural_class=StructuralClass.REVERSAL,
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
                bias = StructureBias.BEARISH
                last_choch_ref = sl.index
            elif wick_break:
                events.append(
                    StructureEvent(
                        event_type=StructureEventType.CHOCH,
                        direction=BreakDirection.DOWN,
                        break_kind=BreakKind.WICK,
                        confirmation_state=ConfirmationState.WICK_ONLY,
                        structural_class=StructuralClass.REVERSAL,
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
        elif bias == StructureBias.BEARISH:
            sh = _last_confirmed(usable, PivotKind.SWING_HIGH, t)
            if sh is None or sh.index == last_choch_ref:
                continue
            close_break = float(c.close) > sh.price
            wick_break = float(c.high) > sh.price
            if close_break and prefer_close:
                events.append(
                    StructureEvent(
                        event_type=StructureEventType.CHOCH,
                        direction=BreakDirection.UP,
                        break_kind=BreakKind.CLOSE,
                        confirmation_state=ConfirmationState.CONFIRMED,
                        structural_class=StructuralClass.REVERSAL,
                        level=sh.price,
                        index=t,
                        timestamp=int(c.open_time),
                        confirmation_index=t,
                        confirmation_time=int(c.open_time),
                        symbol=c.pair,
                        timeframe=c.timeframe,
                        source=c.source,
                        confidence=1.0,
                        ref_pivot_index=sh.index,
                    )
                )
                bias = StructureBias.BULLISH
                last_choch_ref = sh.index
            elif wick_break:
                events.append(
                    StructureEvent(
                        event_type=StructureEventType.CHOCH,
                        direction=BreakDirection.UP,
                        break_kind=BreakKind.WICK,
                        confirmation_state=ConfirmationState.WICK_ONLY,
                        structural_class=StructuralClass.REVERSAL,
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

    return events, bias


__all__ = ["detect_choch"]
