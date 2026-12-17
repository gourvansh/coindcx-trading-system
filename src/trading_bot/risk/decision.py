"""RiskDecision contract - Phase 7 machine-readable risk outcomes.

Risk is the FINAL authority before execution. STRONG ≠ tradable.
Every rejection carries a deterministic reason code (never vague "risk failed").
Rounding must NEVER turn a reject into an approve.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping


class RiskDecisionState(str, Enum):
    """Top-level decision states for the risk engine."""

    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CAPITAL_PROTECTION = "CAPITAL_PROTECTION"
    KILL_SWITCH = "KILL_SWITCH"
    DATA_UNSAFE = "DATA_UNSAFE"


class RejectionCode(str, Enum):
    """Deterministic rejection / block codes (stable for journals & tests)."""

    # Per-trade / sizing
    RISK_TOO_HIGH = "RISK_TOO_HIGH"
    INVALID_STOP = "INVALID_STOP"
    MIN_ORDER_OVERRISK = "MIN_ORDER_OVERRISK"
    MIN_QTY_NOT_MET = "MIN_QTY_NOT_MET"
    MIN_NOTIONAL_NOT_MET = "MIN_NOTIONAL_NOT_MET"
    ROUNDING_REJECT = "ROUNDING_REJECT"

    # Floors / capital
    FLOOR_BREACH = "FLOOR_BREACH"
    CAPITAL_PROTECTION_ACTIVE = "CAPITAL_PROTECTION_ACTIVE"
    MISSING_EQUITY = "MISSING_EQUITY"

    # Portfolio
    MAX_POSITIONS = "MAX_POSITIONS"
    MAX_EXPOSURE = "MAX_EXPOSURE"
    EXPOSURE_RESERVATION_CONFLICT = "EXPOSURE_RESERVATION_CONFLICT"
    INVALID_POSITION_STATE = "INVALID_POSITION_STATE"

    # Loss limits
    DAILY_LOSS_LIMIT = "DAILY_LOSS_LIMIT"
    WEEKLY_LOSS_LIMIT = "WEEKLY_LOSS_LIMIT"
    MAX_DRAWDOWN = "MAX_DRAWDOWN"
    CONSECUTIVE_LOSSES = "CONSECUTIVE_LOSSES"

    # Trade quality
    RR_TOO_LOW = "RR_TOO_LOW"
    NET_EDGE_TOO_LOW = "NET_EDGE_TOO_LOW"
    MISSING_TARGET = "MISSING_TARGET"
    NOT_A_SIGNAL = "NOT_A_SIGNAL"

    # Unsafe / fail-closed
    STALE_DATA = "STALE_DATA"
    DATA_UNSAFE = "DATA_UNSAFE"
    RECONCILIATION_FAILED = "RECONCILIATION_FAILED"
    RISK_STATE_CORRUPT = "RISK_STATE_CORRUPT"
    MISSING_EXCHANGE_CONSTRAINTS = "MISSING_EXCHANGE_CONSTRAINTS"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    SAFE_MODE = "SAFE_MODE"

    # Kill
    KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"


# Map decision state → default code when state itself is the outcome
_STATE_DEFAULT_CODE: Mapping[RiskDecisionState, RejectionCode | None] = {
    RiskDecisionState.APPROVED: None,
    RiskDecisionState.CAPITAL_PROTECTION: RejectionCode.CAPITAL_PROTECTION_ACTIVE,
    RiskDecisionState.KILL_SWITCH: RejectionCode.KILL_SWITCH_ACTIVE,
    RiskDecisionState.DATA_UNSAFE: RejectionCode.DATA_UNSAFE,
    RiskDecisionState.REJECTED: None,
}


@dataclass(frozen=True, slots=True)
class RiskDecision:
    """Machine-readable risk evaluation result.

    Approved sizing fields are populated on APPROVED; on rejection they may
    still carry diagnostic requested/computed values but ``approved`` is False
    and ``rejection_code`` is set. Rounding never flips reject → approve.
    """

    state: RiskDecisionState
    approved: bool
    rejection_code: RejectionCode | None = None
    rejection_reason: str | None = None

    # Candidate identity
    symbol: str = ""
    candidate_ref: str = ""

    # Sizing (diagnostic even when rejected)
    requested_qty: float = 0.0
    approved_qty: float = 0.0
    entry_ref: float | None = None
    stop_ref: float | None = None
    target_ref: float | None = None
    risk_amount: float = 0.0
    risk_pct: float = 0.0
    notional: float = 0.0
    remaining_exposure: float = 0.0

    # Quality diagnostics
    expected_rr: float | None = None
    expected_net_edge_r: float | None = None
    stop_distance: float | None = None

    # Capital snapshot at decision time
    equity: float | None = None
    trading_equity: float | None = None
    protected_floor: float | None = None
    operational_floor: float | None = None
    hwm: float | None = None
    current_exposure: float | None = None

    # Reservation handle (opaque id) when APPROVED and reserved
    reservation_id: str | None = None

    meta: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        # Invariant: APPROVED ⟺ approved True and no rejection_code
        if self.state is RiskDecisionState.APPROVED:
            if not self.approved:
                raise ValueError("APPROVED decision must have approved=True")
            if self.rejection_code is not None:
                raise ValueError("APPROVED decision must not carry rejection_code")
        else:
            if self.approved:
                raise ValueError(f"{self.state.value} decision must have approved=False")
            if self.rejection_code is None:
                raise ValueError(f"{self.state.value} decision requires rejection_code")

    @property
    def code(self) -> str | None:
        """Stable string code for journals (None when approved)."""
        if self.rejection_code is None:
            return None
        return self.rejection_code.value

    @classmethod
    def approve(
        cls,
        *,
        symbol: str,
        candidate_ref: str,
        approved_qty: float,
        requested_qty: float,
        entry_ref: float,
        stop_ref: float,
        target_ref: float | None,
        risk_amount: float,
        risk_pct: float,
        notional: float,
        remaining_exposure: float,
        expected_rr: float,
        expected_net_edge_r: float,
        stop_distance: float,
        equity: float,
        trading_equity: float,
        protected_floor: float,
        operational_floor: float,
        hwm: float,
        current_exposure: float,
        reservation_id: str | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> "RiskDecision":
        return cls(
            state=RiskDecisionState.APPROVED,
            approved=True,
            symbol=symbol,
            candidate_ref=candidate_ref,
            requested_qty=float(requested_qty),
            approved_qty=float(approved_qty),
            entry_ref=float(entry_ref),
            stop_ref=float(stop_ref),
            target_ref=None if target_ref is None else float(target_ref),
            risk_amount=float(risk_amount),
            risk_pct=float(risk_pct),
            notional=float(notional),
            remaining_exposure=float(remaining_exposure),
            expected_rr=float(expected_rr),
            expected_net_edge_r=float(expected_net_edge_r),
            stop_distance=float(stop_distance),
            equity=float(equity),
            trading_equity=float(trading_equity),
            protected_floor=float(protected_floor),
            operational_floor=float(operational_floor),
            hwm=float(hwm),
            current_exposure=float(current_exposure),
            reservation_id=reservation_id,
            meta=dict(meta or {}),
        )

    @classmethod
    def reject(
        cls,
        *,
        state: RiskDecisionState,
        code: RejectionCode,
        reason: str,
        symbol: str = "",
        candidate_ref: str = "",
        requested_qty: float = 0.0,
        approved_qty: float = 0.0,
        entry_ref: float | None = None,
        stop_ref: float | None = None,
        target_ref: float | None = None,
        risk_amount: float = 0.0,
        risk_pct: float = 0.0,
        notional: float = 0.0,
        remaining_exposure: float = 0.0,
        expected_rr: float | None = None,
        expected_net_edge_r: float | None = None,
        stop_distance: float | None = None,
        equity: float | None = None,
        trading_equity: float | None = None,
        protected_floor: float | None = None,
        operational_floor: float | None = None,
        hwm: float | None = None,
        current_exposure: float | None = None,
        meta: Mapping[str, Any] | None = None,
    ) -> "RiskDecision":
        if state is RiskDecisionState.APPROVED:
            raise ValueError("reject() cannot produce APPROVED")
        # Normalize blocking states
        if state is RiskDecisionState.REJECTED and code in (
            RejectionCode.KILL_SWITCH_ACTIVE,
        ):
            state = RiskDecisionState.KILL_SWITCH
        if state is RiskDecisionState.REJECTED and code in (
            RejectionCode.CAPITAL_PROTECTION_ACTIVE,
        ):
            state = RiskDecisionState.CAPITAL_PROTECTION
        if state is RiskDecisionState.REJECTED and code in (
            RejectionCode.STALE_DATA,
            RejectionCode.DATA_UNSAFE,
            RejectionCode.RECONCILIATION_FAILED,
            RejectionCode.RISK_STATE_CORRUPT,
            RejectionCode.MISSING_EQUITY,
            RejectionCode.MISSING_EXCHANGE_CONSTRAINTS,
        ):
            state = RiskDecisionState.DATA_UNSAFE
        return cls(
            state=state,
            approved=False,
            rejection_code=code,
            rejection_reason=reason,
            symbol=symbol,
            candidate_ref=candidate_ref,
            requested_qty=float(requested_qty),
            approved_qty=0.0,  # never approve via rounding side-channel
            entry_ref=entry_ref,
            stop_ref=stop_ref,
            target_ref=target_ref,
            risk_amount=float(risk_amount),
            risk_pct=float(risk_pct),
            notional=float(notional),
            remaining_exposure=float(remaining_exposure),
            expected_rr=expected_rr,
            expected_net_edge_r=expected_net_edge_r,
            stop_distance=stop_distance,
            equity=equity,
            trading_equity=trading_equity,
            protected_floor=protected_floor,
            operational_floor=operational_floor,
            hwm=hwm,
            current_exposure=current_exposure,
            reservation_id=None,
            meta=dict(meta or {}),
        )


__all__ = [
    "RejectionCode",
    "RiskDecision",
    "RiskDecisionState",
]
