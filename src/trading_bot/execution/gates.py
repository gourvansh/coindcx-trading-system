"""Independent live-execution gates (Phase 13 + Phase 15 tiny-live).

ANY fail → FAIL CLOSED.

Authoritative chain ends here before LiveBroker:
… → RISK ENGINE → EXECUTION VALIDATOR → LIVE GATES → LIVE EXECUTION
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from trading_bot.execution.live_authorization import LiveAuthorization, LiveAuthState
from trading_bot.execution.tiny_live_limits import (
    DEFAULT_MAX_DAILY_NOTIONAL_INR,
    DEFAULT_MAX_OPEN_NOTIONAL_INR,
    DEFAULT_MAX_ORDER_NOTIONAL_INR,
    DEFAULT_MAX_ORDERS_PER_DAY,
)
from trading_bot.types import Mode

# Environments permitted for live order writes (Mac/VPS/mock_test for CI).
ALLOWED_LIVE_ENVIRONMENTS: frozenset[str] = frozenset(
    {"mac", "vps", "mock_test"}
)


@dataclass(frozen=True, slots=True)
class LiveGateSnapshot:
    """Inputs for gate evaluation (no secrets)."""

    mode: Mode | str = Mode.PAPER
    enable_live_orders: bool = False
    credentials_present: bool = False
    live_execution_env: str = ""
    risk_approved: bool = False
    kill_engaged: bool = False
    capital_protection: bool = False
    emergency_stop: bool = False
    safe_mode: bool = False
    market_data_fresh: bool = False
    reconciliation_healthy: bool = False
    equity_known: bool = False
    candidate_age_sec: float = 0.0
    max_candidate_age_sec: float = 120.0
    idempotency_already_executed: bool = False
    execution_params_valid: bool = False
    exchange_constraints_ok: bool = False
    live_auth_state: LiveAuthState | str = LiveAuthState.DISABLED
    system_state: str | None = None
    # Phase 15 - tiny-live checklist + caps + full-live promotion
    tiny_checklist_valid: bool = False
    allow_full_live: bool = False
    order_notional_inr: float | None = None
    open_notional_inr: float = 0.0
    daily_notional_inr: float = 0.0
    daily_orders: int = 0
    max_order_notional_inr: float = DEFAULT_MAX_ORDER_NOTIONAL_INR
    max_open_notional_inr: float = DEFAULT_MAX_OPEN_NOTIONAL_INR
    max_daily_notional_inr: float = DEFAULT_MAX_DAILY_NOTIONAL_INR
    max_orders_per_day: int = DEFAULT_MAX_ORDERS_PER_DAY


@dataclass(frozen=True, slots=True)
class GateResult:
    name: str
    passed: bool
    detail: str = ""


@dataclass(frozen=True, slots=True)
class LiveGatesEvaluation:
    allowed: bool
    results: tuple[GateResult, ...]
    failed: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "failed": list(self.failed),
            "results": [
                {"name": r.name, "passed": r.passed, "detail": r.detail} for r in self.results
            ],
        }


def _parse_mode(mode: Mode | str) -> Mode | None:
    if isinstance(mode, Mode):
        return mode
    try:
        return Mode.parse(mode)
    except ValueError:
        return None


def _auth_state(raw: LiveAuthState | str) -> LiveAuthState:
    if isinstance(raw, LiveAuthState):
        return raw
    try:
        return LiveAuthState(str(raw))
    except ValueError:
        return LiveAuthState.DISABLED


def evaluate_live_gates(snap: LiveGateSnapshot) -> LiveGatesEvaluation:
    """Evaluate ALL independent gates. Fail closed on any failure."""
    results: list[GateResult] = []

    mode = _parse_mode(snap.mode)
    mode_ok = mode in (Mode.LIVE_TINY, Mode.LIVE)
    results.append(
        GateResult(
            "mode_live",
            mode_ok,
            f"mode={getattr(mode, 'value', snap.mode)!r}; need LIVE_TINY|LIVE",
        )
    )

    results.append(
        GateResult(
            "enable_live_orders",
            bool(snap.enable_live_orders),
            "ENABLE_LIVE_ORDERS must be true",
        )
    )

    results.append(
        GateResult(
            "credentials",
            bool(snap.credentials_present),
            "authenticated live credentials required",
        )
    )

    env = str(snap.live_execution_env or "").strip().lower()
    env_ok = env in ALLOWED_LIVE_ENVIRONMENTS
    results.append(
        GateResult(
            "live_execution_env",
            env_ok,
            f"env={env!r}; allowed={sorted(ALLOWED_LIVE_ENVIRONMENTS)}",
        )
    )

    results.append(
        GateResult(
            "risk_approved",
            bool(snap.risk_approved),
            "RiskEngine decision must be APPROVED",
        )
    )

    results.append(
        GateResult(
            "kill_switch_inactive",
            not bool(snap.kill_engaged),
            "kill switch must be inactive",
        )
    )

    results.append(
        GateResult(
            "capital_protection_inactive",
            not bool(snap.capital_protection),
            "capital protection must be inactive",
        )
    )

    # Treat emergency/safe as capital-adjacent blocks for new live risk
    results.append(
        GateResult(
            "emergency_safe_clear",
            not (bool(snap.emergency_stop) or bool(snap.safe_mode)),
            "emergency_stop/safe_mode must be clear",
        )
    )

    results.append(
        GateResult(
            "market_data_fresh",
            bool(snap.market_data_fresh),
            "market data must be fresh",
        )
    )

    results.append(
        GateResult(
            "reconciliation_healthy",
            bool(snap.reconciliation_healthy),
            "reconciliation must be healthy",
        )
    )

    results.append(
        GateResult(
            "equity_known",
            bool(snap.equity_known),
            "account/equity must be known",
        )
    )

    age_ok = float(snap.candidate_age_sec) <= float(snap.max_candidate_age_sec)
    results.append(
        GateResult(
            "candidate_not_stale",
            age_ok,
            f"age={snap.candidate_age_sec} max={snap.max_candidate_age_sec}",
        )
    )

    results.append(
        GateResult(
            "idempotency_clear",
            not bool(snap.idempotency_already_executed),
            "idempotency key must not already be executed",
        )
    )

    results.append(
        GateResult(
            "execution_params_valid",
            bool(snap.execution_params_valid),
            "execution params must be valid",
        )
    )

    results.append(
        GateResult(
            "exchange_constraints",
            bool(snap.exchange_constraints_ok),
            "exchange constraints must be satisfied",
        )
    )

    auth = _auth_state(snap.live_auth_state)
    results.append(
        GateResult(
            "live_authorization",
            auth is LiveAuthState.AUTHORIZED,
            f"live_auth_state={auth.value}; need AUTHORIZED",
        )
    )

    if snap.system_state is not None:
        blocking = {
            "SAFE_MODE",
            "CAPITAL_PROTECTION",
            "EMERGENCY_STOP",
            "HALTED",
            "RECONCILING",
            "STARTING",
        }
        name = str(getattr(snap.system_state, "value", snap.system_state))
        results.append(
            GateResult(
                "system_state_clear",
                name not in blocking,
                f"system_state={name}",
            )
        )

    # --- Phase 15 ---------------------------------------------------------
    if mode is Mode.LIVE_TINY:
        results.append(
            GateResult(
                "tiny_live_checklist_valid",
                bool(snap.tiny_checklist_valid),
                "LIVE_TINY requires valid go-live checklist (I_AUTHORIZE_TINY_LIVE)",
            )
        )
        # Cap checks when order notional is known (validator/broker path).
        if snap.order_notional_inr is not None:
            notion = float(snap.order_notional_inr)
            results.append(
                GateResult(
                    "tiny_max_order_notional",
                    notion <= float(snap.max_order_notional_inr) + 1e-9 and notion > 0,
                    f"order={notion} max={snap.max_order_notional_inr}",
                )
            )
            projected_open = float(snap.open_notional_inr) + notion
            results.append(
                GateResult(
                    "tiny_max_open_notional",
                    projected_open <= float(snap.max_open_notional_inr) + 1e-9,
                    f"projected_open={projected_open} max={snap.max_open_notional_inr}",
                )
            )
            projected_daily = float(snap.daily_notional_inr) + notion
            results.append(
                GateResult(
                    "tiny_max_daily_notional",
                    projected_daily <= float(snap.max_daily_notional_inr) + 1e-9,
                    f"projected_daily={projected_daily} max={snap.max_daily_notional_inr}",
                )
            )
            projected_orders = int(snap.daily_orders) + 1
            results.append(
                GateResult(
                    "tiny_max_orders_per_day",
                    projected_orders <= int(snap.max_orders_per_day),
                    f"projected_orders={projected_orders} max={snap.max_orders_per_day}",
                )
            )

    if mode is Mode.LIVE:
        # Full LIVE is stricter: explicit promotion flag; tiny checklist alone is NOT enough.
        results.append(
            GateResult(
                "allow_full_live",
                bool(snap.allow_full_live),
                "MODE=LIVE requires ALLOW_FULL_LIVE=true (post-tiny promotion; default false)",
            )
        )

    failed = tuple(r.name for r in results if not r.passed)
    return LiveGatesEvaluation(
        allowed=len(failed) == 0,
        results=tuple(results),
        failed=failed,
    )


def live_auth_authorized(auth: LiveAuthorization | None) -> bool:
    if auth is None:
        return False
    return bool(auth.is_authorized)


__all__ = [
    "ALLOWED_LIVE_ENVIRONMENTS",
    "GateResult",
    "LiveGateSnapshot",
    "LiveGatesEvaluation",
    "evaluate_live_gates",
    "live_auth_authorized",
]
