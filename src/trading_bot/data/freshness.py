"""Candle freshness policy - stale market data fails closed (no new entries)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterable, Mapping, Sequence

if TYPE_CHECKING:
    from config.settings import Settings
    from trading_bot.data.candles import Candle, CandleStore

# Defaults: slightly above bar length so a just-closed candle remains usable.
DEFAULT_MAX_AGE_SEC: dict[str, int] = {
    "1m": 120,
    "3m": 240,
    "5m": 360,
    "15m": 900,
    "30m": 1800,
    "1h": 4500,
    "4h": 18000,
    "1d": 90000,
}


def to_epoch_seconds(ts: float | int) -> float:
    """Normalize epoch ms or seconds to seconds."""
    t = float(ts)
    if t > 1e12:  # milliseconds
        return t / 1000.0
    return t


def is_fresh(
    candle_ts: float | int,
    now: float | int,
    max_age_sec: float | int,
) -> bool:
    """True when age <= max_age_sec (exactly at boundary is still fresh)."""
    age = to_epoch_seconds(now) - to_epoch_seconds(candle_ts)
    if age < 0:
        # Mild future skew (clock) - treat as fresh for age purposes.
        return True
    return age <= float(max_age_sec)


@dataclass(frozen=True, slots=True)
class FreshnessPolicy:
    """Per-timeframe max age (seconds) for candle freshness checks."""

    max_age_sec: Mapping[str, int] = field(
        default_factory=lambda: dict(DEFAULT_MAX_AGE_SEC)
    )

    def max_age_for(self, timeframe: str) -> int:
        key = str(timeframe).strip().lower()
        if key in self.max_age_sec:
            return int(self.max_age_sec[key])
        # Unknown TF: fail-closed with a tight default (2 minutes).
        return int(self.max_age_sec.get("1m", 120))

    @classmethod
    def from_settings(cls, settings: "Settings") -> "FreshnessPolicy":
        return cls(max_age_sec=settings.candle_max_age_map())

    @classmethod
    def default(cls) -> "FreshnessPolicy":
        return cls(max_age_sec=dict(DEFAULT_MAX_AGE_SEC))


@dataclass(frozen=True, slots=True)
class MarketDataHealth:
    """Aggregate freshness result for watched (pair, timeframe) keys."""

    healthy: bool
    stale: tuple[tuple[str, str], ...] = ()
    missing: tuple[tuple[str, str], ...] = ()
    reasons: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.healthy


def market_data_healthy(
    latest_candles: Mapping[tuple[str, str], "Candle"] | None = None,
    *,
    now: float | int,
    policy: FreshnessPolicy | None = None,
    watched: Sequence[tuple[str, str]] | None = None,
    store: "CandleStore | None" = None,
) -> MarketDataHealth:
    """Aggregate latest candles for watched pairs/TFs.

    Stale or missing → unhealthy (fail-closed).
    Provide either ``latest_candles`` or ``store`` + ``watched``.
    """
    pol = policy or FreshnessPolicy.default()
    if watched is not None:
        pairs_tf = [(str(p), str(tf)) for p, tf in watched]
    elif latest_candles is not None:
        pairs_tf = list(latest_candles.keys())
    else:
        return MarketDataHealth(healthy=False, reasons=("no_watched_pairs",))

    if not pairs_tf:
        return MarketDataHealth(healthy=False, reasons=("no_watched_pairs",))

    latest: dict[tuple[str, str], Any] = {}
    if latest_candles is not None:
        latest.update(latest_candles)
    if store is not None:
        for pair, tf in pairs_tf:
            if (pair, tf) not in latest:
                c = store.get_latest(pair, tf)
                if c is not None:
                    latest[(pair, tf)] = c

    stale: list[tuple[str, str]] = []
    missing: list[tuple[str, str]] = []
    reasons: list[str] = []

    for pair, tf in pairs_tf:
        candle = latest.get((pair, tf))
        if candle is None:
            missing.append((pair, tf))
            reasons.append(f"missing:{pair}:{tf}")
            continue
        max_age = pol.max_age_for(tf)
        ts = getattr(candle, "open_time", None)
        if ts is None:
            missing.append((pair, tf))
            reasons.append(f"missing_ts:{pair}:{tf}")
            continue
        if not is_fresh(ts, now, max_age):
            stale.append((pair, tf))
            reasons.append(f"stale:{pair}:{tf}")

    healthy = not stale and not missing
    return MarketDataHealth(
        healthy=healthy,
        stale=tuple(stale),
        missing=tuple(missing),
        reasons=tuple(reasons),
    )


def candles_fresh_for(
    candles: Iterable["Candle"],
    *,
    now: float | int,
    policy: FreshnessPolicy | None = None,
) -> bool:
    """True iff every candle in the iterable is fresh for its timeframe."""
    pol = policy or FreshnessPolicy.default()
    for c in candles:
        if not is_fresh(c.open_time, now, pol.max_age_for(c.timeframe)):
            return False
    return True


__all__ = [
    "DEFAULT_MAX_AGE_SEC",
    "FreshnessPolicy",
    "MarketDataHealth",
    "candles_fresh_for",
    "is_fresh",
    "market_data_healthy",
    "to_epoch_seconds",
]
