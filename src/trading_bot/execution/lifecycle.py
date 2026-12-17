"""Paper / live execution lifecycle states (Phase 9 + Phase 13).

Paper: CANDIDATE → RISK_APPROVED → PAPER_ORDER_SUBMITTED → ACKNOWLEDGED → …
Live:  CANDIDATE → RISK_APPROVED → LIVE_ORDER_SUBMITTED → REQUEST_ACCEPTED
         → ORDER_CONFIRMED → PARTIAL | FILLED → …
"""

from __future__ import annotations

from enum import Enum


class OrderLifecycle(str, Enum):
    CANDIDATE = "CANDIDATE"
    RISK_APPROVED = "RISK_APPROVED"
    PAPER_ORDER_SUBMITTED = "PAPER_ORDER_SUBMITTED"
    LIVE_ORDER_SUBMITTED = "LIVE_ORDER_SUBMITTED"
    REQUEST_ACCEPTED = "REQUEST_ACCEPTED"
    ORDER_CONFIRMED = "ORDER_CONFIRMED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIAL = "PARTIAL"
    FILLED = "FILLED"
    POSITION_OPEN = "POSITION_OPEN"
    CLOSING = "CLOSING"
    CLOSED = "CLOSED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"
    TIMEOUT = "TIMEOUT"


# Legal forward transitions (fail-closed on illegal jumps).
ALLOWED_TRANSITIONS: dict[OrderLifecycle, frozenset[OrderLifecycle]] = {
    OrderLifecycle.CANDIDATE: frozenset(
        {OrderLifecycle.RISK_APPROVED, OrderLifecycle.REJECTED, OrderLifecycle.FAILED}
    ),
    OrderLifecycle.RISK_APPROVED: frozenset(
        {
            OrderLifecycle.PAPER_ORDER_SUBMITTED,
            OrderLifecycle.LIVE_ORDER_SUBMITTED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.FAILED,
            OrderLifecycle.REJECTED,
        }
    ),
    OrderLifecycle.PAPER_ORDER_SUBMITTED: frozenset(
        {
            OrderLifecycle.ACKNOWLEDGED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.FAILED,
        }
    ),
    OrderLifecycle.LIVE_ORDER_SUBMITTED: frozenset(
        {
            OrderLifecycle.REQUEST_ACCEPTED,
            OrderLifecycle.ORDER_CONFIRMED,
            OrderLifecycle.REJECTED,
            OrderLifecycle.FAILED,
            OrderLifecycle.TIMEOUT,
            OrderLifecycle.UNKNOWN,
            OrderLifecycle.CANCELLED,
        }
    ),
    OrderLifecycle.REQUEST_ACCEPTED: frozenset(
        {
            OrderLifecycle.ORDER_CONFIRMED,
            OrderLifecycle.PARTIAL,
            OrderLifecycle.FILLED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.REJECTED,
            OrderLifecycle.FAILED,
            OrderLifecycle.UNKNOWN,
            OrderLifecycle.TIMEOUT,
        }
    ),
    OrderLifecycle.ORDER_CONFIRMED: frozenset(
        {
            OrderLifecycle.PARTIAL,
            OrderLifecycle.FILLED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.FAILED,
            OrderLifecycle.UNKNOWN,
        }
    ),
    OrderLifecycle.ACKNOWLEDGED: frozenset(
        {
            OrderLifecycle.PARTIAL,
            OrderLifecycle.FILLED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.FAILED,
        }
    ),
    OrderLifecycle.PARTIAL: frozenset(
        {
            OrderLifecycle.PARTIAL,
            OrderLifecycle.FILLED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.FAILED,
            OrderLifecycle.POSITION_OPEN,
            OrderLifecycle.UNKNOWN,
        }
    ),
    OrderLifecycle.FILLED: frozenset({OrderLifecycle.POSITION_OPEN, OrderLifecycle.FAILED}),
    OrderLifecycle.POSITION_OPEN: frozenset(
        {OrderLifecycle.CLOSING, OrderLifecycle.CLOSED, OrderLifecycle.FAILED}
    ),
    OrderLifecycle.CLOSING: frozenset(
        {OrderLifecycle.CLOSED, OrderLifecycle.PARTIAL, OrderLifecycle.FAILED}
    ),
    OrderLifecycle.UNKNOWN: frozenset(
        {
            OrderLifecycle.REQUEST_ACCEPTED,
            OrderLifecycle.ORDER_CONFIRMED,
            OrderLifecycle.PARTIAL,
            OrderLifecycle.FILLED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.REJECTED,
            OrderLifecycle.FAILED,
            OrderLifecycle.TIMEOUT,
        }
    ),
    OrderLifecycle.TIMEOUT: frozenset(
        {
            OrderLifecycle.UNKNOWN,
            OrderLifecycle.REQUEST_ACCEPTED,
            OrderLifecycle.ORDER_CONFIRMED,
            OrderLifecycle.PARTIAL,
            OrderLifecycle.FILLED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.REJECTED,
            OrderLifecycle.FAILED,
        }
    ),
    OrderLifecycle.CLOSED: frozenset(),
    OrderLifecycle.CANCELLED: frozenset(),
    OrderLifecycle.REJECTED: frozenset(),
    OrderLifecycle.FAILED: frozenset(),
}


def assert_transition(current: OrderLifecycle, target: OrderLifecycle) -> None:
    allowed = ALLOWED_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ValueError(f"illegal lifecycle transition {current.value} → {target.value}")


def status_to_lifecycle(status: str) -> OrderLifecycle:
    """Map LiveOrderStatus / exchange status strings into lifecycle."""
    s = str(status).strip().upper()
    mapping = {
        "PENDING_SUBMIT": OrderLifecycle.LIVE_ORDER_SUBMITTED,
        "REQUEST_ACCEPTED": OrderLifecycle.REQUEST_ACCEPTED,
        "ORDER_CONFIRMED": OrderLifecycle.ORDER_CONFIRMED,
        "OPEN": OrderLifecycle.ORDER_CONFIRMED,
        "PARTIAL": OrderLifecycle.PARTIAL,
        "FILLED": OrderLifecycle.FILLED,
        "CANCELLED": OrderLifecycle.CANCELLED,
        "REJECTED": OrderLifecycle.REJECTED,
        "TIMEOUT": OrderLifecycle.TIMEOUT,
        "UNKNOWN": OrderLifecycle.UNKNOWN,
        "FAILED": OrderLifecycle.FAILED,
    }
    return mapping.get(s, OrderLifecycle.UNKNOWN)


__all__ = [
    "ALLOWED_TRANSITIONS",
    "OrderLifecycle",
    "assert_transition",
    "status_to_lifecycle",
]
