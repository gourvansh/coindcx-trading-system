"""Simulated OHLC execution for Phase 8 backtests.

Assumptions (see docs/BACKTESTING.md):
- Signals are evaluated on a *closed* bar at time T.
- Market-style entries fill at the *next* bar's open (± adverse slippage).
  Latency: 1 bar (configurable via BacktestConfig.entry_latency_bars).
- Stop / target management uses subsequent bars' OHLC.
- Ambiguous bar (stop AND target both touched): CONSERVATIVE rule -
  assume STOP is hit first (worse outcome). Never pick the profitable path.
- Close price is NEVER used as a silent fill for entries. End-of-data
  liquidation uses the final bar's close explicitly and is labeled END_OF_DATA.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Literal

from trading_bot.data.candles import Candle


class AmbiguityResolution(str, Enum):
    """Documented deterministic rule when stop and target share a bar."""

    STOP_FIRST = "STOP_FIRST"  # conservative / worse outcome


DEFAULT_AMBIGUITY_RULE = AmbiguityResolution.STOP_FIRST


@dataclass(frozen=True, slots=True)
class IntrabarHit:
    """Result of checking stop/target against one OHLC bar."""

    hit_stop: bool
    hit_target: bool
    ambiguous: bool
    resolved: Literal["STOP", "TARGET", "NONE"]
    raw_exit_price: float | None
    rule: AmbiguityResolution = DEFAULT_AMBIGUITY_RULE


def check_stop_target(
    candle: Candle,
    *,
    is_long: bool,
    stop: float,
    target: float,
    ambiguity: AmbiguityResolution = DEFAULT_AMBIGUITY_RULE,
) -> IntrabarHit:
    """Evaluate stop/target against one closed OHLC bar.

    Long: stop if low <= stop; target if high >= target.
    Short: stop if high >= stop; target if low <= target.
    If both: STOP_FIRST (conservative).
    """
    stop_f = float(stop)
    target_f = float(target)
    high = float(candle.high)
    low = float(candle.low)

    if is_long:
        hit_stop = low <= stop_f
        hit_target = high >= target_f
    else:
        hit_stop = high >= stop_f
        hit_target = low <= target_f

    ambiguous = hit_stop and hit_target
    if ambiguous:
        if ambiguity is not AmbiguityResolution.STOP_FIRST:
            # Only one rule is supported; refuse silent alternatives.
            raise ValueError(f"unsupported ambiguity rule: {ambiguity!r}")
        return IntrabarHit(
            hit_stop=True,
            hit_target=True,
            ambiguous=True,
            resolved="STOP",
            raw_exit_price=stop_f,
            rule=ambiguity,
        )
    if hit_stop:
        return IntrabarHit(
            hit_stop=True,
            hit_target=False,
            ambiguous=False,
            resolved="STOP",
            raw_exit_price=stop_f,
            rule=ambiguity,
        )
    if hit_target:
        return IntrabarHit(
            hit_stop=False,
            hit_target=True,
            ambiguous=False,
            resolved="TARGET",
            raw_exit_price=target_f,
            rule=ambiguity,
        )
    return IntrabarHit(
        hit_stop=False,
        hit_target=False,
        ambiguous=False,
        resolved="NONE",
        raw_exit_price=None,
        rule=ambiguity,
    )


def entry_raw_price(candle: Candle) -> float:
    """Market-style entry reference: bar open (not close)."""
    return float(candle.open)


def eod_exit_raw_price(candle: Candle) -> float:
    """Explicit end-of-data liquidation price (documented close convention)."""
    return float(candle.close)


__all__ = [
    "AmbiguityResolution",
    "DEFAULT_AMBIGUITY_RULE",
    "IntrabarHit",
    "check_stop_target",
    "entry_raw_price",
    "eod_exit_raw_price",
]
