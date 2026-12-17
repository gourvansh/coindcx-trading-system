"""Strategy modules registry (Phase 6)."""

from __future__ import annotations

from trading_bot.strategies.base import Strategy
from trading_bot.strategies.modules.breakout import BreakoutStrategy
from trading_bot.strategies.modules.breakout_retest import BreakoutRetestStrategy
from trading_bot.strategies.modules.mean_reversion import MeanReversionStrategy
from trading_bot.strategies.modules.momentum import MomentumStrategy
from trading_bot.strategies.modules.mtf_continuation import MtfContinuationStrategy
from trading_bot.strategies.modules.range_trading import RangeTradingStrategy
from trading_bot.strategies.modules.sr_rejection import SrRejectionStrategy
from trading_bot.strategies.modules.trend_following import TrendFollowingStrategy
from trading_bot.strategies.modules.vol_expansion import VolExpansionStrategy
from trading_bot.strategies.modules.vwap_reversion import VwapReversionStrategy

STRATEGY_CLASSES: tuple[type[Strategy], ...] = (
    TrendFollowingStrategy,
    BreakoutStrategy,
    BreakoutRetestStrategy,
    MeanReversionStrategy,
    MomentumStrategy,
    VwapReversionStrategy,
    RangeTradingStrategy,
    VolExpansionStrategy,
    SrRejectionStrategy,
    MtfContinuationStrategy,
)


def default_strategies() -> list[Strategy]:
    return [cls() for cls in STRATEGY_CLASSES]


__all__ = [
    "STRATEGY_CLASSES",
    "BreakoutRetestStrategy",
    "BreakoutStrategy",
    "MeanReversionStrategy",
    "MomentumStrategy",
    "MtfContinuationStrategy",
    "RangeTradingStrategy",
    "SrRejectionStrategy",
    "TrendFollowingStrategy",
    "VolExpansionStrategy",
    "VwapReversionStrategy",
    "default_strategies",
]

