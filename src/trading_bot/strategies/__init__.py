"""strategies package - Phase 6 regime / strategies / scorer.

Decision plane only. No orders, sizing, risk approval, or live locks.
"""

from trading_bot.strategies.base import (
    STRATEGY_IDS,
    STRATEGY_VERSION,
    SignalCandidate,
    SignalClassification,
    SignalDirection,
    SignalStatus,
    Strategy,
    StrategyContext,
    no_signal,
)
from trading_bot.strategies.evaluate import evaluate_strategies
from trading_bot.strategies.mtf import (
    MTF_HIERARCHY,
    MTFAlignment,
    compute_mtf_alignment,
)
from trading_bot.strategies.regime_manager import (
    REGIME_ALLOWED_STRATEGIES,
    RegimeLabel,
    RegimeState,
    StructurePhase,
    TrendFacet,
    VolState,
    classify_regime,
)
from trading_bot.strategies.scorer import (
    OPTIONAL_THRESHOLD,
    STRONG_THRESHOLD,
    ScoreBreakdown,
    score_signal,
)

__all__ = [
    "MTF_HIERARCHY",
    "MTFAlignment",
    "OPTIONAL_THRESHOLD",
    "REGIME_ALLOWED_STRATEGIES",
    "STRATEGY_IDS",
    "STRATEGY_VERSION",
    "STRONG_THRESHOLD",
    "RegimeLabel",
    "RegimeState",
    "ScoreBreakdown",
    "SignalCandidate",
    "SignalClassification",
    "SignalDirection",
    "SignalStatus",
    "Strategy",
    "StrategyContext",
    "StructurePhase",
    "TrendFacet",
    "VolState",
    "classify_regime",
    "compute_mtf_alignment",
    "evaluate_strategies",
    "no_signal",
    "score_signal",
]
