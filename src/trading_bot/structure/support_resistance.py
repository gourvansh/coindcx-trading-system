"""Support / resistance zone clustering from confirmed pivots."""

from __future__ import annotations

from typing import Sequence

from trading_bot.structure.pivots import equal_level
from trading_bot.structure.types import (
    ConfirmationState,
    Pivot,
    PivotKind,
    Zone,
    ZoneKind,
)

DEFAULT_SR_MIN_TOUCHES = 2
DEFAULT_SR_CLUSTER_TOLERANCE_PCT = 0.002
DEFAULT_ZONE_HALF_WIDTH_PCT = 0.001


def _cluster_tol(price: float, atr: float | None, pct: float) -> float:
    base = abs(price) * pct
    if atr is not None and atr > 0:
        return max(base, 0.25 * atr)
    return base


def cluster_zones(
    pivots: Sequence[Pivot],
    *,
    min_touches: int = DEFAULT_SR_MIN_TOUCHES,
    cluster_tolerance_pct: float = DEFAULT_SR_CLUSTER_TOLERANCE_PCT,
    zone_half_width_pct: float = DEFAULT_ZONE_HALF_WIDTH_PCT,
    atr_at_end: float | None = None,
    symbol: str = "",
    timeframe: str = "",
    source: str = "native",
) -> list[Zone]:
    """Cluster confirmed swing highs/lows into S/R zones."""
    confirmed = [
        p for p in pivots if p.confirmation_state == ConfirmationState.CONFIRMED
    ]
    if not confirmed:
        return []

    # Greedy cluster by price
    items: list[tuple[float, PivotKind, int, int]] = [
        (p.price, p.kind, p.index, p.timestamp) for p in confirmed
    ]
    items.sort(key=lambda x: x[0])

    clusters: list[list[tuple[float, PivotKind, int, int]]] = []
    for item in items:
        placed = False
        for cluster in clusters:
            mid = sum(x[0] for x in cluster) / len(cluster)
            tol = _cluster_tol(mid, atr_at_end, cluster_tolerance_pct)
            if abs(item[0] - mid) <= tol or equal_level(
                item[0], mid, tolerance_pct=cluster_tolerance_pct
            ):
                cluster.append(item)
                placed = True
                break
        if not placed:
            clusters.append([item])

    zones: list[Zone] = []
    for cluster in clusters:
        if len(cluster) < min_touches:
            continue
        prices = [x[0] for x in cluster]
        mid = sum(prices) / len(prices)
        kinds = {x[1] for x in cluster}
        if kinds == {PivotKind.SWING_HIGH}:
            kind = ZoneKind.RESISTANCE
        elif kinds == {PivotKind.SWING_LOW}:
            kind = ZoneKind.SUPPORT
        else:
            kind = ZoneKind.BOTH
        tol = _cluster_tol(mid, atr_at_end, cluster_tolerance_pct)
        half = max(mid * zone_half_width_pct, tol / 2.0)
        indices = tuple(sorted(x[2] for x in cluster))
        last_ts = max(x[3] for x in cluster)
        zones.append(
            Zone(
                kind=kind,
                mid=float(mid),
                low=float(mid - half),
                high=float(mid + half),
                touches=len(cluster),
                pivot_indices=indices,
                symbol=symbol or (confirmed[0].symbol if confirmed else ""),
                timeframe=timeframe or (confirmed[0].timeframe if confirmed else ""),
                source=source,  # type: ignore[arg-type]
                confidence=min(1.0, 0.5 + 0.1 * len(cluster)),
                timestamp=int(last_ts),
            )
        )

    zones.sort(key=lambda z: z.mid)
    return zones


__all__ = [
    "DEFAULT_SR_MIN_TOUCHES",
    "DEFAULT_SR_CLUSTER_TOLERANCE_PCT",
    "DEFAULT_ZONE_HALF_WIDTH_PCT",
    "cluster_zones",
]
