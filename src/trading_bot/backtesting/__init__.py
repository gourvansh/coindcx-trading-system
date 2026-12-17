"""Phase 8 backtesting - event-driven replay, costs, walk-forward, metrics.

Does NOT place live orders. Does NOT start Phase 9 paper orchestration.
"""

from trading_bot.backtesting.costs import (
    DEFAULT_BACKTEST_COST_MODEL,
    BacktestCostModel,
)
from trading_bot.backtesting.engine import BacktestEngine, run_cost_sensitivity
from trading_bot.backtesting.execution import (
    DEFAULT_AMBIGUITY_RULE,
    AmbiguityResolution,
    check_stop_target,
)
from trading_bot.backtesting.metrics import (
    compute_metrics,
    cost_sensitivity_summary,
    regime_attribution,
    strategy_attribution,
)
from trading_bot.backtesting.models import (
    ENGINE_VERSION,
    AttributionBucket,
    BacktestConfig,
    BacktestRun,
    CostBreakdown,
    ExitReason,
    MetricsReport,
    RejectedCandidateRecord,
    TradeRecord,
)
from trading_bot.backtesting.portfolio import OpenBacktestPosition, PortfolioBook
from trading_bot.backtesting.walk_forward import (
    WalkForwardFoldResult,
    WalkForwardRunner,
    WalkForwardWindow,
    build_walk_forward_windows,
)

__all__ = [
    "ENGINE_VERSION",
    "AmbiguityResolution",
    "AttributionBucket",
    "BacktestConfig",
    "BacktestCostModel",
    "BacktestEngine",
    "BacktestRun",
    "CostBreakdown",
    "DEFAULT_AMBIGUITY_RULE",
    "DEFAULT_BACKTEST_COST_MODEL",
    "ExitReason",
    "MetricsReport",
    "OpenBacktestPosition",
    "PortfolioBook",
    "RejectedCandidateRecord",
    "TradeRecord",
    "WalkForwardFoldResult",
    "WalkForwardRunner",
    "WalkForwardWindow",
    "build_walk_forward_windows",
    "check_stop_target",
    "compute_metrics",
    "cost_sensitivity_summary",
    "regime_attribution",
    "run_cost_sensitivity",
    "strategy_attribution",
]
