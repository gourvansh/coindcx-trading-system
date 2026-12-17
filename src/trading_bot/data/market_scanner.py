"""Thin universe scanner stub - excludes pairs with missing/stale candles."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from trading_bot.data.candles import CandleStore
from trading_bot.data.freshness import FreshnessPolicy, is_fresh


@dataclass(frozen=True, slots=True)
class ScannerFilterResult:
    """Rank/filter outcome for a candidate pair list."""

    eligible: tuple[str, ...]
    excluded_missing: tuple[str, ...] = ()
    excluded_stale: tuple[str, ...] = ()

    @property
    def pairs(self) -> tuple[str, ...]:
        return self.eligible


def filter_pairs_requiring_fresh_data(
    pairs: Sequence[str],
    store: CandleStore,
    *,
    now: float | int,
    timeframe: str = "1m",
    policy: FreshnessPolicy | None = None,
) -> ScannerFilterResult:
    """Exclude pairs whose latest candle for ``timeframe`` is missing or stale.

    Minimal Phase 3 scanner: freshness is a hard prerequisite for ranking.
    """
    pol = policy or FreshnessPolicy.default()
    max_age = pol.max_age_for(timeframe)
    eligible: list[str] = []
    missing: list[str] = []
    stale: list[str] = []

    for pair in pairs:
        candle = store.get_latest(str(pair), timeframe)
        if candle is None:
            missing.append(str(pair))
            continue
        if not is_fresh(candle.open_time, now, max_age):
            stale.append(str(pair))
            continue
        eligible.append(str(pair))

    return ScannerFilterResult(
        eligible=tuple(eligible),
        excluded_missing=tuple(missing),
        excluded_stale=tuple(stale),
    )


def rank_pairs_by_recency(
    pairs: Sequence[str],
    store: CandleStore,
    *,
    timeframe: str = "1m",
) -> list[str]:
    """Order eligible pairs by newest open_time (desc). Missing pairs omitted."""
    scored: list[tuple[int, str]] = []
    for pair in pairs:
        candle = store.get_latest(str(pair), timeframe)
        if candle is None:
            continue
        scored.append((int(candle.open_time), str(pair)))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [p for _ts, p in scored]


__all__ = [
    "ScannerFilterResult",
    "filter_pairs_requiring_fresh_data",
    "rank_pairs_by_recency",
]
