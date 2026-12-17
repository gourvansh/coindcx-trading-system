"""BacktestRun contract, config fingerprint, and journal record types (Phase 8)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence
from uuid import uuid4

ENGINE_VERSION = "8.0.0"


class ExitReason(str, Enum):
    STOP = "STOP"
    TARGET = "TARGET"
    SIGNAL_EXIT = "SIGNAL_EXIT"
    END_OF_DATA = "END_OF_DATA"
    KILL = "KILL"
    CAPITAL_PROTECTION = "CAPITAL_PROTECTION"
    MANUAL = "MANUAL"


class FillSide(str, Enum):
    ENTRY = "ENTRY"
    EXIT = "EXIT"


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """Inputs that define a reproducible backtest run."""

    symbols: tuple[str, ...]
    primary_tf: str
    start_ts: int | None = None
    end_ts: int | None = None
    starting_equity: float = 1000.0
    protected_floor: float = 500.0
    floor_buffer: float = 25.0
    trading_capital: float = 500.0
    fee_rate_per_side: float = 0.001
    slippage_rate_per_side: float = 0.0005
    warmup_bars: int = 50
    strategy_versions: Mapping[str, str] = field(default_factory=dict)
    risk_config: Mapping[str, Any] = field(default_factory=dict)
    engine_version: str = ENGINE_VERSION
    # Entry fills on next bar open (1-bar latency). Documented assumption.
    entry_latency_bars: int = 1
    min_score_classification: str = "OPTIONAL"  # STRONG | OPTIONAL
    allow_short: bool = True

    def fingerprint(self) -> str:
        payload = {
            "symbols": list(self.symbols),
            "primary_tf": self.primary_tf,
            "start_ts": self.start_ts,
            "end_ts": self.end_ts,
            "starting_equity": self.starting_equity,
            "protected_floor": self.protected_floor,
            "floor_buffer": self.floor_buffer,
            "trading_capital": self.trading_capital,
            "fee_rate_per_side": self.fee_rate_per_side,
            "slippage_rate_per_side": self.slippage_rate_per_side,
            "warmup_bars": self.warmup_bars,
            "strategy_versions": dict(self.strategy_versions),
            "risk_config": dict(self.risk_config),
            "engine_version": self.engine_version,
            "entry_latency_bars": self.entry_latency_bars,
            "min_score_classification": self.min_score_classification,
            "allow_short": self.allow_short,
        }
        blob = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class CostBreakdown:
    entry_fee: float
    exit_fee: float
    entry_slippage: float
    exit_slippage: float

    @property
    def total_fees(self) -> float:
        return float(self.entry_fee) + float(self.exit_fee)

    @property
    def total_slippage(self) -> float:
        return float(self.entry_slippage) + float(self.exit_slippage)

    @property
    def total_costs(self) -> float:
        return self.total_fees + self.total_slippage

    def to_dict(self) -> dict[str, float]:
        return {
            "entry_fee": self.entry_fee,
            "exit_fee": self.exit_fee,
            "entry_slippage": self.entry_slippage,
            "exit_slippage": self.exit_slippage,
            "total_fees": self.total_fees,
            "total_slippage": self.total_slippage,
            "total_costs": self.total_costs,
        }


@dataclass(frozen=True, slots=True)
class TradeRecord:
    """Closed (or flat) trade journal row."""

    trade_id: str
    symbol: str
    strategy_name: str
    strategy_version: str
    direction: str
    entry_ts: int
    exit_ts: int
    entry_price: float
    exit_price: float
    stop_ref: float
    target_ref: float
    qty: float
    gross_pnl: float
    fees: float
    slippage: float
    net_pnl: float
    r_multiple: float
    hold_bars: int
    exit_reason: str
    regime: str
    score: float | None
    risk_decision: str
    cost_breakdown: Mapping[str, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class RejectedCandidateRecord:
    """Journal row for a risk-rejected (or score-filtered) candidate."""

    timestamp: int
    symbol: str
    strategy_name: str
    strategy_version: str
    rejection_code: str
    rejection_reason: str
    risk_decision: str
    entry_ref: float | None
    stop_ref: float | None
    target_ref: float | None
    score: float | None
    regime: str
    candidate_ref: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class MetricsReport:
    # Returns
    total_net_pnl: float = 0.0
    total_gross_pnl: float = 0.0
    total_fees: float = 0.0
    total_slippage: float = 0.0
    avg_trade_net: float = 0.0
    avg_win: float = 0.0
    avg_loss: float = 0.0
    # Trade stats
    candidates: int = 0
    approved: int = 0
    rejected: int = 0
    executed: int = 0
    wins: int = 0
    losses: int = 0
    win_rate: float | None = None
    avg_r: float | None = None
    median_r: float | None = None
    expectancy_r: float | None = None
    profit_factor: float | None = None
    # Risk
    max_drawdown: float = 0.0
    max_drawdown_duration_bars: int = 0
    max_consecutive_losses: int = 0
    exposure_utilization_peak: float = 0.0
    capital_protection_events: int = 0
    kill_events: int = 0
    # Optional ratios (None when sample insufficient)
    sharpe_like: float | None = None
    sortino_like: float | None = None
    warnings: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class AttributionBucket:
    key: str
    trades: int
    net_pnl: float
    avg_r: float | None
    win_rate: float | None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BacktestRun:
    """Machine-readable backtest result contract."""

    run_id: str
    fingerprint: str
    period_start: int | None
    period_end: int | None
    equity_start: float
    equity_end: float
    net_pnl: float
    max_drawdown: float
    metrics: MetricsReport
    trades: tuple[TradeRecord, ...]
    rejections: tuple[RejectedCandidateRecord, ...]
    equity_curve: tuple[tuple[int, float], ...]
    cost_stats: Mapping[str, float]
    attributions: Mapping[str, Sequence[Mapping[str, Any]]] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    config: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "fingerprint": self.fingerprint,
            "period_start": self.period_start,
            "period_end": self.period_end,
            "equity_start": self.equity_start,
            "equity_end": self.equity_end,
            "net_pnl": self.net_pnl,
            "max_drawdown": self.max_drawdown,
            "metrics": self.metrics.to_dict(),
            "trades": [t.to_dict() for t in self.trades],
            "rejections": [r.to_dict() for r in self.rejections],
            "equity_curve": list(self.equity_curve),
            "cost_stats": dict(self.cost_stats),
            "attributions": {k: [dict(x) for x in v] for k, v in self.attributions.items()},
            "warnings": list(self.warnings),
            "config": dict(self.config),
        }

    @staticmethod
    def new_run_id() -> str:
        return uuid4().hex[:12]


__all__ = [
    "ENGINE_VERSION",
    "AttributionBucket",
    "BacktestConfig",
    "BacktestRun",
    "CostBreakdown",
    "ExitReason",
    "FillSide",
    "MetricsReport",
    "RejectedCandidateRecord",
    "TradeRecord",
]
