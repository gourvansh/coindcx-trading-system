"""Live execution domain models (Phase 13).

Separate REQUEST_ACCEPTED vs ORDER_CONFIRMED vs FILLED.
Track filled qty (not requested), fees, exchange + client IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping


class LiveOrderStatus(str, Enum):
    """Exchange-facing / local order status (fail-closed unknown)."""

    PENDING_SUBMIT = "PENDING_SUBMIT"
    REQUEST_ACCEPTED = "REQUEST_ACCEPTED"
    ORDER_CONFIRMED = "ORDER_CONFIRMED"
    OPEN = "OPEN"
    PARTIAL = "PARTIAL"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    TIMEOUT = "TIMEOUT"
    UNKNOWN = "UNKNOWN"
    FAILED = "FAILED"


class LiveSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class LiveOrderType(str, Enum):
    MARKET = "market_order"
    LIMIT = "limit_order"


@dataclass(frozen=True, slots=True)
class LiveFill:
    fill_id: str
    qty: float
    price: float
    fee: float = 0.0
    timestamp_ms: int | None = None
    raw: Mapping[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class LiveOrderRecord:
    """Persisted live order truth - filled qty is authoritative for risk."""

    client_order_id: str
    symbol: str
    side: str
    order_type: str
    requested_qty: float
    filled_qty: float = 0.0
    avg_price: float | None = None
    status: LiveOrderStatus = LiveOrderStatus.PENDING_SUBMIT
    exchange_order_id: str | None = None
    price: float | None = None
    stop_ref: float | None = None
    target_ref: float | None = None
    fees: float = 0.0
    created_at_ms: int | None = None
    updated_at_ms: int | None = None
    candidate_ref: str = ""
    risk_decision: str = ""
    fills: list[LiveFill] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def remaining_qty(self) -> float:
        return max(0.0, float(self.requested_qty) - float(self.filled_qty))

    @property
    def is_terminal(self) -> bool:
        return self.status in (
            LiveOrderStatus.FILLED,
            LiveOrderStatus.CANCELLED,
            LiveOrderStatus.REJECTED,
            LiveOrderStatus.FAILED,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "client_order_id": self.client_order_id,
            "exchange_order_id": self.exchange_order_id,
            "symbol": self.symbol,
            "side": self.side,
            "order_type": self.order_type,
            "requested_qty": self.requested_qty,
            "filled_qty": self.filled_qty,
            "avg_price": self.avg_price,
            "status": self.status.value,
            "price": self.price,
            "stop_ref": self.stop_ref,
            "target_ref": self.target_ref,
            "fees": self.fees,
            "created_at_ms": self.created_at_ms,
            "updated_at_ms": self.updated_at_ms,
            "candidate_ref": self.candidate_ref,
            "risk_decision": self.risk_decision,
            "fills": [
                {
                    "fill_id": f.fill_id,
                    "qty": f.qty,
                    "price": f.price,
                    "fee": f.fee,
                    "timestamp_ms": f.timestamp_ms,
                }
                for f in self.fills
            ],
            "meta": dict(self.meta),
        }


@dataclass(frozen=True, slots=True)
class ExecutionRequest:
    """Validated intent handed to LiveBroker after RiskEngine APPROVED."""

    client_order_id: str
    symbol: str
    side: str
    order_type: str
    qty: float
    price: float | None = None
    stop_ref: float | None = None
    target_ref: float | None = None
    candidate_ref: str = ""
    candidate_age_sec: float = 0.0
    risk_decision_state: str = ""
    reservation_id: str | None = None
    notional: float = 0.0
    equity: float | None = None
    meta: Mapping[str, Any] = field(default_factory=dict)


__all__ = [
    "ExecutionRequest",
    "LiveFill",
    "LiveOrderRecord",
    "LiveOrderStatus",
    "LiveOrderType",
    "LiveSide",
]
