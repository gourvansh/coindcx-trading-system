"""HH / HL / LH / LL / EQH / EQL classification over confirmed pivots."""

from __future__ import annotations

from typing import Sequence

from trading_bot.structure.pivots import equal_level
from trading_bot.structure.types import (
    ConfirmationState,
    Pivot,
    PivotKind,
    SwingLabel,
)


def label_swings(
    pivots: Sequence[Pivot],
    *,
    tolerance_pct: float = 0.0015,
    tolerance_abs: float = 0.0,
) -> list[Pivot]:
    """Return new Pivot objects with swing labels. Confirmed pivots only labeled
    relative to prior confirmed same-kind pivots; provisional keep UNKNOWN.
    """
    last_high: Pivot | None = None
    last_low: Pivot | None = None
    out: list[Pivot] = []

    for p in sorted(pivots, key=lambda x: (x.index, 0 if x.kind == PivotKind.SWING_HIGH else 1)):
        if p.confirmation_state != ConfirmationState.CONFIRMED:
            out.append(p)
            continue

        label = SwingLabel.UNKNOWN
        if p.kind == PivotKind.SWING_HIGH:
            if last_high is None:
                label = SwingLabel.UNKNOWN
            elif equal_level(
                p.price, last_high.price,
                tolerance_pct=tolerance_pct, tolerance_abs=tolerance_abs,
            ):
                label = SwingLabel.EQH
            elif p.price > last_high.price:
                label = SwingLabel.HH
            else:
                label = SwingLabel.LH
            labeled = Pivot(
                kind=p.kind,
                index=p.index,
                price=p.price,
                timestamp=p.timestamp,
                confirmation_index=p.confirmation_index,
                confirmation_time=p.confirmation_time,
                confirmation_state=p.confirmation_state,
                strength=p.strength,
                strength_score=p.strength_score,
                label=label,
                symbol=p.symbol,
                timeframe=p.timeframe,
                source=p.source,
                confidence=p.confidence,
            )
            last_high = labeled
            out.append(labeled)
        else:
            if last_low is None:
                label = SwingLabel.UNKNOWN
            elif equal_level(
                p.price, last_low.price,
                tolerance_pct=tolerance_pct, tolerance_abs=tolerance_abs,
            ):
                label = SwingLabel.EQL
            elif p.price > last_low.price:
                label = SwingLabel.HL
            else:
                label = SwingLabel.LL
            labeled = Pivot(
                kind=p.kind,
                index=p.index,
                price=p.price,
                timestamp=p.timestamp,
                confirmation_index=p.confirmation_index,
                confirmation_time=p.confirmation_time,
                confirmation_state=p.confirmation_state,
                strength=p.strength,
                strength_score=p.strength_score,
                label=label,
                symbol=p.symbol,
                timeframe=p.timeframe,
                source=p.source,
                confidence=p.confidence,
            )
            last_low = labeled
            out.append(labeled)

    return out


__all__ = ["label_swings"]
