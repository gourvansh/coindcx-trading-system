"""Machine-readable market-structure types (Phase 5).

No trade-side / execution enums (no BUY/SELL/LONG/SHORT).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Literal, Sequence

CandleSource = Literal["native", "synthetic"]


class ConfirmationState(str, Enum):
    CONFIRMED = "CONFIRMED"
    PROVISIONAL = "PROVISIONAL"
    WICK_ONLY = "WICK_ONLY"


class PivotKind(str, Enum):
    SWING_HIGH = "SWING_HIGH"
    SWING_LOW = "SWING_LOW"


class SwingLabel(str, Enum):
    HH = "HH"
    HL = "HL"
    LH = "LH"
    LL = "LL"
    EQH = "EQH"
    EQL = "EQL"
    UNKNOWN = "UNKNOWN"


class BreakKind(str, Enum):
    CLOSE = "CLOSE"
    WICK = "WICK"


class StructureEventType(str, Enum):
    BOS = "BOS"
    CHOCH = "CHOCH"
    BREAKOUT = "BREAKOUT"
    FAKE_BREAKOUT = "FAKE_BREAKOUT"
    RETEST = "RETEST"
    EQUAL_HIGH = "EQUAL_HIGH"
    EQUAL_LOW = "EQUAL_LOW"


class StructureBias(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    RANGE = "RANGE"
    UNKNOWN = "UNKNOWN"


class StructuralClass(str, Enum):
    """Continuation vs reversal labels only - not trade signals."""

    CONTINUATION = "CONTINUATION"
    REVERSAL = "REVERSAL"
    RANGE = "RANGE"
    UNKNOWN = "UNKNOWN"


class ZoneKind(str, Enum):
    SUPPORT = "SUPPORT"
    RESISTANCE = "RESISTANCE"
    BOTH = "BOTH"


class LiquiditySide(str, Enum):
    ABOVE = "ABOVE"  # equal highs / sell-side stops
    BELOW = "BELOW"  # equal lows / buy-side stops


class VolatilityRegimeLabel(str, Enum):
    EXPANSION = "EXPANSION"
    CONTRACTION = "CONTRACTION"
    NEUTRAL = "NEUTRAL"
    UNKNOWN = "UNKNOWN"


class BreakDirection(str, Enum):
    """Directional break relative to level - not an order side."""

    UP = "UP"
    DOWN = "DOWN"


@dataclass(frozen=True, slots=True)
class Pivot:
    kind: PivotKind
    index: int
    price: float
    timestamp: int
    confirmation_index: int
    confirmation_time: int
    confirmation_state: ConfirmationState
    strength: int
    strength_score: float
    label: SwingLabel = SwingLabel.UNKNOWN
    symbol: str = ""
    timeframe: str = ""
    source: CandleSource = "native"
    confidence: float = 1.0


@dataclass(frozen=True, slots=True)
class StructureEvent:
    event_type: StructureEventType
    direction: BreakDirection
    break_kind: BreakKind
    confirmation_state: ConfirmationState
    structural_class: StructuralClass
    level: float
    index: int
    timestamp: int
    confirmation_index: int
    confirmation_time: int
    symbol: str = ""
    timeframe: str = ""
    source: CandleSource = "native"
    confidence: float = 1.0
    ref_pivot_index: int | None = None
    meta: dict[str, float | int | str | bool] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Zone:
    kind: ZoneKind
    mid: float
    low: float
    high: float
    touches: int
    pivot_indices: tuple[int, ...]
    symbol: str = ""
    timeframe: str = ""
    source: CandleSource = "native"
    confidence: float = 1.0
    timestamp: int = 0  # last touch time


@dataclass(frozen=True, slots=True)
class LiquidityPool:
    side: LiquiditySide
    mid: float
    low: float
    high: float
    touches: int
    pivot_indices: tuple[int, ...]
    symbol: str = ""
    timeframe: str = ""
    source: CandleSource = "native"
    confidence: float = 1.0
    timestamp: int = 0


@dataclass(frozen=True, slots=True)
class RangeSnapshot:
    is_consolidating: bool
    envelope_low: float
    envelope_high: float
    envelope_width: float
    lookback: int
    index: int
    timestamp: int
    volatility: VolatilityRegimeLabel = VolatilityRegimeLabel.UNKNOWN
    symbol: str = ""
    timeframe: str = ""
    source: CandleSource = "native"
    confidence: float = 1.0


@dataclass(frozen=True, slots=True)
class StructureState:
    """Aggregated structure pass over a candle sequence."""

    symbol: str
    timeframe: str
    source: CandleSource
    bias: StructureBias
    structural_class: StructuralClass
    pivots: tuple[Pivot, ...] = ()
    confirmed_pivots: tuple[Pivot, ...] = ()
    events: tuple[StructureEvent, ...] = ()
    zones: tuple[Zone, ...] = ()
    liquidity_pools: tuple[LiquidityPool, ...] = ()
    range_snapshot: RangeSnapshot | None = None
    insufficient_history: bool = False
    bar_count: int = 0
    last_timestamp: int | None = None
    confidence: float = 1.0
    notes: tuple[str, ...] = ()

    def events_of(self, *types: StructureEventType) -> tuple[StructureEvent, ...]:
        wanted = set(types)
        return tuple(e for e in self.events if e.event_type in wanted)


def empty_state(
    *,
    symbol: str = "",
    timeframe: str = "",
    source: CandleSource = "native",
    insufficient_history: bool = True,
    bar_count: int = 0,
    notes: Sequence[str] = (),
) -> StructureState:
    return StructureState(
        symbol=symbol,
        timeframe=timeframe,
        source=source,
        bias=StructureBias.UNKNOWN,
        structural_class=StructuralClass.UNKNOWN,
        insufficient_history=insufficient_history,
        bar_count=bar_count,
        notes=tuple(notes),
        confidence=0.0,
    )


__all__ = [
    "BreakDirection",
    "BreakKind",
    "CandleSource",
    "ConfirmationState",
    "LiquidityPool",
    "LiquiditySide",
    "Pivot",
    "PivotKind",
    "RangeSnapshot",
    "StructuralClass",
    "StructureBias",
    "StructureEvent",
    "StructureEventType",
    "StructureState",
    "SwingLabel",
    "VolatilityRegimeLabel",
    "Zone",
    "ZoneKind",
    "empty_state",
]
