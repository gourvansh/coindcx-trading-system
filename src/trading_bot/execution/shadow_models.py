"""Phase 14 shadow-live domain models - intended vs would-fill (never create-order)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class MarketSnapshot:
    """Public / mock market view used for would-fill estimation (read-only)."""

    symbol: str
    bid: float | None = None
    ask: float | None = None
    mid: float | None = None
    last: float | None = None
    bid_qty: float | None = None
    ask_qty: float | None = None
    timestamp_ms: int | None = None
    source: str = "synthetic"

    def resolved_mid(self) -> float | None:
        if self.mid is not None and float(self.mid) > 0:
            return float(self.mid)
        if self.bid is not None and self.ask is not None:
            b, a = float(self.bid), float(self.ask)
            if b > 0 and a > 0:
                return (b + a) / 2.0
        if self.last is not None and float(self.last) > 0:
            return float(self.last)
        return None


@dataclass(frozen=True, slots=True)
class IntendedOrder:
    """Risk-approved execution intent that WOULD be submitted in live mode."""

    client_order_id: str
    symbol: str
    side: str
    order_type: str
    qty: float
    price: float | None
    stop_ref: float | None
    target_ref: float | None
    candidate_ref: str
    risk_decision_id: str
    reservation_id: str | None = None
    notional: float = 0.0
    strategy_name: str = ""
    strategy_version: str = ""
    meta: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "client_order_id": self.client_order_id,
            "symbol": self.symbol,
            "side": self.side,
            "order_type": self.order_type,
            "qty": self.qty,
            "price": self.price,
            "stop_ref": self.stop_ref,
            "target_ref": self.target_ref,
            "candidate_ref": self.candidate_ref,
            "risk_decision_id": self.risk_decision_id,
            "reservation_id": self.reservation_id,
            "notional": self.notional,
            "strategy_name": self.strategy_name,
            "strategy_version": self.strategy_version,
            "meta": dict(self.meta),
        }


@dataclass(frozen=True, slots=True)
class WouldFillEstimate:
    """Simulated / market-derived fill estimate - never an exchange write."""

    fillable: bool
    estimated_qty: float
    estimated_price: float | None
    estimated_fee: float
    estimated_slippage: float
    estimated_notional: float
    reference_mid: float | None = None
    reference_bid: float | None = None
    reference_ask: float | None = None
    reference_last: float | None = None
    model_slippage_rate: float = 0.0
    reject_reason: str | None = None
    source: str = "synthetic"

    def to_dict(self) -> dict[str, Any]:
        return {
            "fillable": self.fillable,
            "estimated_qty": self.estimated_qty,
            "estimated_price": self.estimated_price,
            "estimated_fee": self.estimated_fee,
            "estimated_slippage": self.estimated_slippage,
            "estimated_notional": self.estimated_notional,
            "reference_mid": self.reference_mid,
            "reference_bid": self.reference_bid,
            "reference_ask": self.reference_ask,
            "reference_last": self.reference_last,
            "model_slippage_rate": self.model_slippage_rate,
            "reject_reason": self.reject_reason,
            "source": self.source,
        }


@dataclass(frozen=True, slots=True)
class ShadowComparison:
    """Deltas between intended order and would-fill estimate."""

    intended: IntendedOrder
    would_fill: WouldFillEstimate
    price_delta: float | None
    slippage_vs_model: float | None
    notional_delta: float | None
    fee_estimate: float
    feasible: bool
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "intended": self.intended.to_dict(),
            "would_fill": self.would_fill.to_dict(),
            "price_delta": self.price_delta,
            "slippage_vs_model": self.slippage_vs_model,
            "notional_delta": self.notional_delta,
            "fee_estimate": self.fee_estimate,
            "feasible": self.feasible,
            "notes": list(self.notes),
        }


@dataclass(frozen=True, slots=True)
class ShadowReport:
    """Persisted/journaled shadow outcome for one submit attempt."""

    comparison: ShadowComparison | None
    recorded: bool
    blocked: bool
    block_reason: str | None = None
    timestamp: str = ""
    client_order_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "recorded": self.recorded,
            "blocked": self.blocked,
            "block_reason": self.block_reason,
            "timestamp": self.timestamp,
            "client_order_id": self.client_order_id,
            "comparison": None if self.comparison is None else self.comparison.to_dict(),
        }


@dataclass(slots=True)
class ShadowDailySummary:
    """Daily aggregate hook for shadow metrics."""

    day: str
    intents_seen: int = 0
    intents_recorded: int = 0
    intents_blocked: int = 0
    risk_rejected: int = 0
    fillable: int = 0
    not_fillable: int = 0
    total_intended_notional: float = 0.0
    total_would_notional: float = 0.0
    total_fees: float = 0.0
    reject_reasons: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "intents_seen": self.intents_seen,
            "intents_recorded": self.intents_recorded,
            "intents_blocked": self.intents_blocked,
            "risk_rejected": self.risk_rejected,
            "fillable": self.fillable,
            "not_fillable": self.not_fillable,
            "total_intended_notional": self.total_intended_notional,
            "total_would_notional": self.total_would_notional,
            "total_fees": self.total_fees,
            "reject_reasons": dict(self.reject_reasons),
            "fillable_rate": (
                (self.fillable / self.intents_recorded) if self.intents_recorded else None
            ),
        }


__all__ = [
    "IntendedOrder",
    "MarketSnapshot",
    "ShadowComparison",
    "ShadowDailySummary",
    "ShadowReport",
    "WouldFillEstimate",
]
