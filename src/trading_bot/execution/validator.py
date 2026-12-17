"""Execution validator - Phase 1 live lock + Phase 13 pre-broker checks.

live_orders_allowed() is the coarse dual-enable + kill/capital check.
ExecutionValidator runs BEFORE LiveBroker and does NOT re-implement RiskEngine.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Mapping, Sequence

from trading_bot.execution.gates import (
    LiveGateSnapshot,
    LiveGatesEvaluation,
    evaluate_live_gates,
)
from trading_bot.execution.live_authorization import LiveAuthState, LiveAuthorization
from trading_bot.execution.models import ExecutionRequest, LiveOrderType, LiveSide
from trading_bot.execution.tiny_live_checklist import TinyLiveChecklist
from trading_bot.execution.tiny_live_limits import TinyLiveLimits, TinyLiveUsage
from trading_bot.risk.decision import RiskDecision, RiskDecisionState
from trading_bot.risk.state import MarketConstraints
from trading_bot.types import Mode

if TYPE_CHECKING:
    from config.settings import Settings


class LiveTradingDisabledError(RuntimeError):
    """Raised when live order path is invoked while disabled."""


class ExecutionValidationError(ValueError):
    """Pre-broker execution validation failed (fail closed)."""


def assert_no_live_orders_in_paper(mode: Mode | str) -> None:
    """PAPER must never reach create-order - raise LiveTradingDisabledError."""
    parsed = mode if isinstance(mode, Mode) else Mode.parse(mode)
    if parsed == Mode.PAPER:
        raise LiveTradingDisabledError(
            "PAPER mode cannot place live orders (assert_no_live_orders_in_paper)"
        )
    if parsed not in (Mode.LIVE_TINY, Mode.LIVE):
        raise LiveTradingDisabledError(
            f"Mode {parsed.value} cannot place live orders"
        )


def live_orders_allowed(
    settings: "Settings",
    *,
    kill_engaged: bool = False,
    capital_protection: bool = False,
    emergency_stop: bool = False,
    safe_mode: bool = False,
    system_state: Any | None = None,
) -> bool:
    """Return True only when coarse live-order gates pass (fail-closed).

    Full Phase 13 gate set (auth, reconcile, freshness, …) is in
    ``evaluate_live_gates`` / ``ExecutionValidator``.
    """
    mode_raw = getattr(settings, "MODE", Mode.PAPER)
    if isinstance(mode_raw, Mode):
        mode = mode_raw
    else:
        try:
            mode = Mode.parse(mode_raw)
        except ValueError:
            return False

    enable = bool(getattr(settings, "ENABLE_LIVE_ORDERS", False))

    if mode not in (Mode.LIVE_TINY, Mode.LIVE):
        return False
    if not enable:
        return False
    if kill_engaged:
        return False
    if capital_protection or emergency_stop or safe_mode:
        return False

    if system_state is not None:
        name = getattr(system_state, "value", system_state)
        blocking = {
            "SAFE_MODE",
            "CAPITAL_PROTECTION",
            "EMERGENCY_STOP",
            "HALTED",
            "RECONCILING",
            "STARTING",
        }
        if str(name) in blocking:
            return False

    return True


@dataclass(frozen=True, slots=True)
class ExecutionValidationResult:
    ok: bool
    request: ExecutionRequest | None = None
    errors: tuple[str, ...] = ()
    gates: LiveGatesEvaluation | None = None

    def raise_if_invalid(self) -> ExecutionRequest:
        if not self.ok or self.request is None:
            msg = "; ".join(self.errors) or "execution validation failed"
            raise ExecutionValidationError(msg)
        return self.request


@dataclass
class ExecutionValidator:
    """Pre-LiveBroker checks: symbol/side/qty/price/type/min/precision/freshness/age.

    Does NOT duplicate RiskEngine sizing - requires RiskDecision.APPROVED.
    """

    max_candidate_age_sec: float = 120.0
    live_execution_env: str = ""
    require_limit_price: bool = False

    def validate(
        self,
        *,
        settings: "Settings",
        decision: RiskDecision,
        client_order_id: str,
        symbol: str,
        side: str,
        order_type: str = LiveOrderType.LIMIT.value,
        qty: float | None = None,
        price: float | None = None,
        stop_ref: float | None = None,
        target_ref: float | None = None,
        candidate_ref: str = "",
        candidate_age_sec: float = 0.0,
        market: MarketConstraints | None = None,
        available_balance: float | None = None,
        kill_engaged: bool = False,
        capital_protection: bool = False,
        emergency_stop: bool = False,
        safe_mode: bool = False,
        market_data_fresh: bool = True,
        reconciliation_healthy: bool = True,
        equity_known: bool = True,
        credentials_present: bool = False,
        idempotency_already_executed: bool = False,
        live_auth: LiveAuthorization | None = None,
        system_state: Any | None = None,
        post_trade_exposure_ok: bool = True,
        tiny_checklist: TinyLiveChecklist | None = None,
        tiny_usage: TinyLiveUsage | None = None,
        tiny_limits: TinyLiveLimits | None = None,
    ) -> ExecutionValidationResult:
        errors: list[str] = []

        if not decision.approved or decision.state is not RiskDecisionState.APPROVED:
            errors.append(
                f"risk_not_approved state={decision.state.value} approved={decision.approved}"
            )

        sym = str(symbol or decision.symbol or "").strip().upper()
        if not sym:
            errors.append("symbol_missing")

        side_l = str(side).strip().lower()
        if side_l not in (LiveSide.BUY.value, LiveSide.SELL.value):
            errors.append(f"invalid_side={side!r}")

        otype = str(order_type).strip().lower()
        if otype not in (LiveOrderType.LIMIT.value, LiveOrderType.MARKET.value):
            errors.append(f"invalid_order_type={order_type!r}")

        approved_qty = float(qty if qty is not None else decision.approved_qty)
        if approved_qty <= 0:
            errors.append("qty_must_be_positive")

        px = price if price is not None else decision.entry_ref
        if otype == LiveOrderType.LIMIT.value and (px is None or float(px) <= 0):
            errors.append("limit_price_required")
        if self.require_limit_price and (px is None or float(px) <= 0):
            errors.append("price_required")

        stop = stop_ref if stop_ref is not None else decision.stop_ref
        target = target_ref if target_ref is not None else decision.target_ref

        constraints_ok = True
        mkt = market or MarketConstraints()
        if not mkt.known:
            constraints_ok = False
            errors.append("exchange_constraints_unknown")
        else:
            if mkt.min_qty > 0 and approved_qty + 1e-15 < mkt.min_qty:
                constraints_ok = False
                errors.append(f"qty<{mkt.min_qty}")
            notion = approved_qty * float(px or 0)
            if mkt.min_notional > 0 and notion + 1e-15 < mkt.min_notional:
                constraints_ok = False
                errors.append(f"notional<{mkt.min_notional}")
            rounded = mkt.round_qty_down(approved_qty)
            if abs(rounded - approved_qty) > 1e-12:
                # Precision mismatch - fail closed rather than silently resize
                constraints_ok = False
                errors.append("qty_precision_mismatch")

        if available_balance is not None and px is not None:
            need = approved_qty * float(px)
            if side_l == LiveSide.BUY.value and need > float(available_balance) + 1e-9:
                errors.append("insufficient_balance")

        if not post_trade_exposure_ok:
            errors.append("post_trade_exposure_blocked")

        if float(candidate_age_sec) > float(self.max_candidate_age_sec):
            errors.append(
                f"candidate_stale age={candidate_age_sec}>{self.max_candidate_age_sec}"
            )

        if not client_order_id or not str(client_order_id).strip():
            errors.append("client_order_id_missing")

        params_valid = len(errors) == 0

        auth_state = (
            live_auth.state if live_auth is not None else LiveAuthState.DISABLED
        )
        # Re-check auth expiry
        if live_auth is not None:
            _ = live_auth.is_authorized
            auth_state = live_auth.state

        env = self.live_execution_env or str(
            getattr(settings, "LIVE_EXECUTION_ENV", "") or ""
        )
        max_age = float(
            getattr(settings, "MAX_CANDIDATE_AGE_SEC", self.max_candidate_age_sec)
            or self.max_candidate_age_sec
        )

        limits = tiny_limits or TinyLiveLimits.from_settings(settings)
        usage = tiny_usage or TinyLiveUsage()
        usage_snap = usage.snapshot()
        order_notional = float(
            decision.notional
            if decision.notional
            else (approved_qty * float(px or 0))
        )
        checklist_ok = bool(tiny_checklist.is_checklist_valid()) if tiny_checklist is not None else False
        allow_full = bool(getattr(settings, "ALLOW_FULL_LIVE", False))

        snap = LiveGateSnapshot(
            mode=getattr(settings, "MODE", Mode.PAPER),
            enable_live_orders=bool(getattr(settings, "ENABLE_LIVE_ORDERS", False)),
            credentials_present=bool(credentials_present),
            live_execution_env=env,
            risk_approved=bool(
                decision.approved and decision.state is RiskDecisionState.APPROVED
            ),
            kill_engaged=kill_engaged,
            capital_protection=capital_protection,
            emergency_stop=emergency_stop,
            safe_mode=safe_mode,
            market_data_fresh=market_data_fresh,
            reconciliation_healthy=reconciliation_healthy,
            equity_known=equity_known,
            candidate_age_sec=float(candidate_age_sec),
            max_candidate_age_sec=max_age,
            idempotency_already_executed=idempotency_already_executed,
            execution_params_valid=params_valid,
            exchange_constraints_ok=constraints_ok and mkt.known,
            live_auth_state=auth_state,
            system_state=system_state,
            tiny_checklist_valid=checklist_ok,
            allow_full_live=allow_full,
            order_notional_inr=order_notional,
            open_notional_inr=float(usage_snap.get("open_notional_inr") or 0),
            daily_notional_inr=float(usage_snap.get("daily_notional_inr") or 0),
            daily_orders=int(usage_snap.get("daily_orders") or 0),
            max_order_notional_inr=float(limits.max_order_notional_inr),
            max_open_notional_inr=float(limits.max_open_notional_inr),
            max_daily_notional_inr=float(limits.max_daily_notional_inr),
            max_orders_per_day=int(limits.max_orders_per_day),
        )
        gates = evaluate_live_gates(snap)
        if not gates.allowed:
            errors.append(f"gates_failed:{','.join(gates.failed)}")

        if errors:
            return ExecutionValidationResult(ok=False, errors=tuple(errors), gates=gates)

        req = ExecutionRequest(
            client_order_id=str(client_order_id),
            symbol=sym,
            side=side_l,
            order_type=otype,
            qty=approved_qty,
            price=float(px) if px is not None else None,
            stop_ref=float(stop) if stop is not None else None,
            target_ref=float(target) if target is not None else None,
            candidate_ref=candidate_ref or decision.candidate_ref or "",
            candidate_age_sec=float(candidate_age_sec),
            risk_decision_state=decision.state.value,
            reservation_id=decision.reservation_id,
            notional=float(decision.notional or (approved_qty * float(px or 0))),
            equity=decision.equity,
        )
        return ExecutionValidationResult(ok=True, request=req, gates=gates)


__all__ = [
    "ExecutionValidationError",
    "ExecutionValidationResult",
    "ExecutionValidator",
    "LiveTradingDisabledError",
    "assert_no_live_orders_in_paper",
    "live_orders_allowed",
]
