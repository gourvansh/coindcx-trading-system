"""Test helpers for Phase 7 risk engine."""

from __future__ import annotations

from trading_bot.strategies.base import (
    SignalCandidate,
    SignalDirection,
    SignalStatus,
    STRATEGY_VERSION,
)


def make_candidate(
    *,
    symbol: str = "BTCINR",
    entry: float = 100.0,
    stop: float = 99.0,
    target: float = 103.0,
    status: SignalStatus = SignalStatus.SIGNAL,
    direction: SignalDirection = SignalDirection.LONG,
) -> SignalCandidate:
    """Default: stop_dist=1, target_dist=3 → gross RR=3; with low costs clears gates."""
    return SignalCandidate(
        symbol=symbol,
        timeframe="5m",
        timestamp=1_700_000_000_000,
        strategy_name="trend_following",
        strategy_version=STRATEGY_VERSION,
        regime="TREND",
        direction=direction,
        status=status,
        entry_ref=entry if status is SignalStatus.SIGNAL else None,
        invalidation_ref=stop if status is SignalStatus.SIGNAL else None,
        target_ref=target if status is SignalStatus.SIGNAL else None,
        rationale="test",
    )
