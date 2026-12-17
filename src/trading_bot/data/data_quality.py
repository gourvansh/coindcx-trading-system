"""Data-quality gate helpers - stale/missing → NO_NEW_TRADE (fail-closed)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Sequence

from trading_bot.data.freshness import (
    FreshnessPolicy,
    MarketDataHealth,
    market_data_healthy,
)

if TYPE_CHECKING:
    from trading_bot.data.candles import Candle, CandleStore
    from trading_bot.risk.gate import RiskGate

NO_NEW_TRADE = "NO_NEW_TRADE"
MARKET_DATA_UNHEALTHY = "market_data_unhealthy"


def evaluate_market_data_health(
    *,
    now: float | int,
    watched: Sequence[tuple[str, str]],
    store: "CandleStore | None" = None,
    latest_candles: dict[tuple[str, str], "Candle"] | None = None,
    policy: FreshnessPolicy | None = None,
) -> MarketDataHealth:
    """Fail-closed health check over watched (pair, timeframe) keys."""
    return market_data_healthy(
        latest_candles,
        now=now,
        policy=policy,
        watched=watched,
        store=store,
    )


def apply_health_to_gate(
    gate: "RiskGate",
    health: MarketDataHealth,
    *,
    stale_blocks_entries: bool | None = None,
) -> bool:
    """Update RiskGate market-data flags from a health result.

    Returns whether new entries are blocked by data quality.
    """
    gate.market_data_healthy = bool(health.healthy)
    if stale_blocks_entries is not None:
        gate.market_data_stale_blocks_entries = bool(stale_blocks_entries)
    blocked = (
        gate.market_data_stale_blocks_entries and not gate.market_data_healthy
    )
    return blocked


def sync_gate_from_store(
    gate: "RiskGate",
    store: "CandleStore",
    *,
    watched: Sequence[tuple[str, str]],
    now: float | int,
    policy: FreshnessPolicy | None = None,
    stale_blocks_entries: bool | None = None,
) -> MarketDataHealth:
    """Evaluate store freshness and push result onto RiskGate."""
    health = evaluate_market_data_health(
        now=now,
        watched=watched,
        store=store,
        policy=policy,
    )
    apply_health_to_gate(
        gate, health, stale_blocks_entries=stale_blocks_entries
    )
    return health


__all__ = [
    "NO_NEW_TRADE",
    "MARKET_DATA_UNHEALTHY",
    "evaluate_market_data_health",
    "apply_health_to_gate",
    "sync_gate_from_store",
]
