"""Strategy contract and SignalCandidate (Phase 6).

Strategies emit machine-readable signal *candidates* only.
They must NOT size positions, approve risk ₹, place orders, or set
execution flags. Risk (Phase 7+) remains authoritative downstream.
High score ≠ execute.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Any, Literal, Mapping, Sequence

from trading_bot.data.candles import Candle
from trading_bot.indicators.pipeline import IndicatorBundle
from trading_bot.structure.types import StructureState

CandleSource = Literal["native", "synthetic"]


class SignalDirection(str, Enum):
    """Candidate side - not an order."""

    LONG = "LONG"
    SHORT = "SHORT"
    FLAT = "FLAT"


class SignalStatus(str, Enum):
    SIGNAL = "SIGNAL"
    NO_SIGNAL = "NO_SIGNAL"


class SignalClassification(str, Enum):
    """Score classification only - never bypasses risk."""

    STRONG = "STRONG"
    OPTIONAL = "OPTIONAL"
    NO_TRADE = "NO_TRADE"
    UNSCORED = "UNSCORED"


# Stable strategy ids (architecture §11 order).
STRATEGY_IDS: tuple[str, ...] = (
    "trend_following",
    "breakout",
    "breakout_retest",
    "mean_reversion",
    "momentum",
    "vwap_reversion",
    "range_trading",
    "vol_expansion",
    "sr_rejection",
    "mtf_continuation",
)

STRATEGY_VERSION = "1.0.0"


@dataclass(frozen=True, slots=True)
class SignalCandidate:
    """Machine-readable strategy output. No size / risk ₹ / execution flags."""

    symbol: str
    timeframe: str
    timestamp: int
    strategy_name: str
    strategy_version: str
    regime: str
    direction: SignalDirection
    status: SignalStatus
    entry_ref: float | None = None
    invalidation_ref: float | None = None
    target_ref: float | None = None
    structure_context: Mapping[str, Any] = field(default_factory=dict)
    indicator_context: Mapping[str, Any] = field(default_factory=dict)
    mtf_alignment: Mapping[str, Any] = field(default_factory=dict)
    score_components: Mapping[str, float] | None = None
    total_score: float | None = None
    classification: SignalClassification = SignalClassification.UNSCORED
    signal_expiry: int | None = None
    data_provenance: CandleSource = "native"
    rationale: str = ""
    evidence: Mapping[str, Any] = field(default_factory=dict)

    @property
    def is_signal(self) -> bool:
        return self.status is SignalStatus.SIGNAL

    def with_score(
        self,
        *,
        components: Mapping[str, float],
        total: float,
        classification: SignalClassification,
    ) -> SignalCandidate:
        return replace(
            self,
            score_components=dict(components),
            total_score=float(total),
            classification=classification,
        )


def no_signal(
    *,
    symbol: str,
    timeframe: str,
    timestamp: int,
    strategy_name: str,
    regime: str,
    rationale: str,
    data_provenance: CandleSource = "native",
    strategy_version: str = STRATEGY_VERSION,
    structure_context: Mapping[str, Any] | None = None,
    indicator_context: Mapping[str, Any] | None = None,
    mtf_alignment: Mapping[str, Any] | None = None,
    evidence: Mapping[str, Any] | None = None,
) -> SignalCandidate:
    """Factory for NO_SIGNAL outcomes (prerequisites failed / neutral)."""
    return SignalCandidate(
        symbol=symbol,
        timeframe=timeframe,
        timestamp=timestamp,
        strategy_name=strategy_name,
        strategy_version=strategy_version,
        regime=regime,
        direction=SignalDirection.FLAT,
        status=SignalStatus.NO_SIGNAL,
        classification=SignalClassification.NO_TRADE,
        data_provenance=data_provenance,
        rationale=rationale,
        structure_context=dict(structure_context or {}),
        indicator_context=dict(indicator_context or {}),
        mtf_alignment=dict(mtf_alignment or {}),
        evidence=dict(evidence or {}),
        total_score=0.0,
        score_components=None,
    )


@dataclass(frozen=True, slots=True)
class StrategyContext:
    """Pure inputs for one evaluation at a primary timeframe bar."""

    symbol: str
    timeframe: str
    timestamp: int
    candles: Sequence[Candle]
    indicators: IndicatorBundle
    structure: StructureState
    regime_label: str
    regime_allowed: frozenset[str]
    regime_evidence: Mapping[str, Any]
    snapshot: Mapping[str, Any]
    mtf_alignment: Mapping[str, Any]
    candles_by_tf: Mapping[str, Sequence[Candle]] = field(default_factory=dict)
    data_provenance: CandleSource = "native"
    index: int = -1  # bar index in primary series (-1 = last)


class Strategy(ABC):
    """Strategy protocol / ABC. Subclasses return SignalCandidate or NO_SIGNAL."""

    name: str = "unnamed"
    version: str = STRATEGY_VERSION

    @abstractmethod
    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        """Return a candidate or NO_SIGNAL. Never invent signals."""


__all__ = [
    "STRATEGY_IDS",
    "STRATEGY_VERSION",
    "CandleSource",
    "SignalCandidate",
    "SignalClassification",
    "SignalDirection",
    "SignalStatus",
    "Strategy",
    "StrategyContext",
    "no_signal",
]
