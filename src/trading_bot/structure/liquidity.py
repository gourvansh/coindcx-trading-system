"""Liquidity pool / equal high-low zone detection (descriptive only)."""

from __future__ import annotations

from typing import Sequence

from trading_bot.structure.pivots import equal_level
from trading_bot.structure.types import (
    ConfirmationState,
    LiquidityPool,
    LiquiditySide,
    Pivot,
    PivotKind,
    StructureEvent,
    StructureEventType,
    BreakDirection,
    BreakKind,
    StructuralClass,
)

DEFAULT_LIQUIDITY_MIN_EQUALS = 2
DEFAULT_EQUAL_TOLERANCE_PCT = 0.0015


def detect_liquidity_pools(
    pivots: Sequence[Pivot],
    *,
    min_equals: int = DEFAULT_LIQUIDITY_MIN_EQUALS,
    tolerance_pct: float = DEFAULT_EQUAL_TOLERANCE_PCT,
    tolerance_abs: float = 0.0,
    symbol: str = "",
    timeframe: str = "",
    source: str = "native",
) -> tuple[list[LiquidityPool], list[StructureEvent]]:
    """Cluster equal confirmed highs/lows into liquidity pools."""
    confirmed = [
        p for p in pivots if p.confirmation_state == ConfirmationState.CONFIRMED
    ]
    highs = [p for p in confirmed if p.kind == PivotKind.SWING_HIGH]
    lows = [p for p in confirmed if p.kind == PivotKind.SWING_LOW]

    pools: list[LiquidityPool] = []
    events: list[StructureEvent] = []

    def _cluster(group: list[Pivot], side: LiquiditySide) -> None:
        used: set[int] = set()
        for i, a in enumerate(group):
            if i in used:
                continue
            cluster = [a]
            used.add(i)
            for j in range(i + 1, len(group)):
                if j in used:
                    continue
                if equal_level(
                    a.price, group[j].price,
                    tolerance_pct=tolerance_pct, tolerance_abs=tolerance_abs,
                ):
                    cluster.append(group[j])
                    used.add(j)
            if len(cluster) < min_equals:
                continue
            prices = [p.price for p in cluster]
            mid = sum(prices) / len(prices)
            spread = max(prices) - min(prices)
            half = max(spread / 2.0, mid * tolerance_pct)
            indices = tuple(sorted(p.index for p in cluster))
            last_ts = max(p.timestamp for p in cluster)
            pools.append(
                LiquidityPool(
                    side=side,
                    mid=float(mid),
                    low=float(mid - half),
                    high=float(mid + half),
                    touches=len(cluster),
                    pivot_indices=indices,
                    symbol=symbol or a.symbol,
                    timeframe=timeframe or a.timeframe,
                    source=source,  # type: ignore[arg-type]
                    confidence=min(1.0, 0.5 + 0.15 * len(cluster)),
                    timestamp=int(last_ts),
                )
            )
            # Emit equal high/low events for the later pivot in each pair-ish cluster
            evt_type = (
                StructureEventType.EQUAL_HIGH
                if side == LiquiditySide.ABOVE
                else StructureEventType.EQUAL_LOW
            )
            last = max(cluster, key=lambda p: p.index)
            events.append(
                StructureEvent(
                    event_type=evt_type,
                    direction=(
                        BreakDirection.UP
                        if side == LiquiditySide.ABOVE
                        else BreakDirection.DOWN
                    ),
                    break_kind=BreakKind.CLOSE,
                    confirmation_state=ConfirmationState.CONFIRMED,
                    structural_class=StructuralClass.RANGE,
                    level=float(mid),
                    index=last.index,
                    timestamp=last.timestamp,
                    confirmation_index=last.confirmation_index,
                    confirmation_time=last.confirmation_time,
                    symbol=last.symbol,
                    timeframe=last.timeframe,
                    source=last.source,
                    confidence=min(1.0, 0.5 + 0.15 * len(cluster)),
                    meta={"touches": len(cluster)},
                )
            )

    _cluster(highs, LiquiditySide.ABOVE)
    _cluster(lows, LiquiditySide.BELOW)
    pools.sort(key=lambda p: p.mid)
    return pools, events


__all__ = [
    "DEFAULT_LIQUIDITY_MIN_EQUALS",
    "DEFAULT_EQUAL_TOLERANCE_PCT",
    "detect_liquidity_pools",
]
