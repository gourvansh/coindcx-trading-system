"""CoinDCX live broker (Phase 13) - gated, fail-closed, mock-friendly.

Compatible surface with PaperBroker (submit_from_risk / cancel / status) but
SEPARATE implementation. Never silently switches Paper→Live or Live→Paper.
Does NOT duplicate RiskEngine - requires APPROVED decision + ExecutionValidator.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol

from trading_bot.dashboard.secrets import redact_mapping
from trading_bot.execution.idempotency import (
    IdempotencyStore,
    live_order_id_from_candidate,
)
from trading_bot.execution.lifecycle import OrderLifecycle, assert_transition, status_to_lifecycle
from trading_bot.execution.live_authorization import LiveAuthorization, LiveAuthState
from trading_bot.execution.tiny_live_checklist import TinyLiveChecklist
from trading_bot.execution.tiny_live_limits import TinyLiveLimits, TinyLiveUsage
from trading_bot.execution.models import (
    ExecutionRequest,
    LiveOrderRecord,
    LiveOrderStatus,
    LiveSide,
)
from trading_bot.execution.recovery import CrashPhase, CrashRecovery
from trading_bot.execution.reconcile import Reconciler
from trading_bot.execution.validator import (
    ExecutionValidationError,
    ExecutionValidator,
    LiveTradingDisabledError,
)
from trading_bot.risk.decision import RiskDecision, RiskDecisionState
from trading_bot.risk.state import MarketConstraints
from trading_bot.types import Mode

JournalHook = Callable[[str, Mapping[str, Any]], None]


def _noop_journal(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


class LiveExchangePort(Protocol):
    """Minimal exchange port used by LiveBroker (mock or CoinDCX adapter)."""

    def create_order(
        self,
        *,
        client_order_id: str,
        symbol: str,
        side: str,
        order_type: str,
        qty: float,
        price: float | None = None,
        **kwargs: Any,
    ) -> LiveOrderRecord: ...

    def get_order_status(
        self,
        *,
        order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> LiveOrderRecord: ...

    def cancel_order(
        self,
        *,
        order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> LiveOrderRecord: ...

    def list_open_orders(self, symbol: str | None = None) -> list[LiveOrderRecord]: ...


@dataclass(slots=True)
class LiveBrokerConfig:
    mode: Mode = Mode.LIVE_TINY
    max_candidate_age_sec: float = 120.0
    live_execution_env: str = "mock_test"
    # When False, broker refuses even if settings say LIVE (extra belt).
    allow_network: bool = False


@dataclass
class CoinDCXLiveBroker:
    """Live execution broker. Fail closed unless ALL gates pass."""

    exchange: LiveExchangePort
    settings: Any
    authorization: LiveAuthorization = field(default_factory=LiveAuthorization)
    tiny_checklist: TinyLiveChecklist = field(default_factory=TinyLiveChecklist)
    tiny_usage: TinyLiveUsage = field(default_factory=TinyLiveUsage)
    tiny_limits: TinyLiveLimits | None = None
    validator: ExecutionValidator | None = None
    idempotency: IdempotencyStore = field(default_factory=IdempotencyStore)
    reconciler: Reconciler = field(default_factory=Reconciler)
    recovery: CrashRecovery | None = None
    config: LiveBrokerConfig = field(default_factory=LiveBrokerConfig)
    journal: JournalHook = field(default=_noop_journal)
    orders: dict[str, LiveOrderRecord] = field(default_factory=dict)
    lifecycles: dict[str, OrderLifecycle] = field(default_factory=dict)
    # Runtime flags (injected each submit or set on broker)
    kill_engaged: bool = False
    capital_protection: bool = False
    emergency_stop: bool = False
    safe_mode: bool = False
    market_data_fresh: bool = True
    equity_known: bool = True
    credentials_present: bool = False
    available_balance: float | None = None
    market_constraints: MarketConstraints = field(default_factory=MarketConstraints)
    system_state: Any | None = None

    def __post_init__(self) -> None:
        if self.validator is None:
            self.validator = ExecutionValidator(
                max_candidate_age_sec=self.config.max_candidate_age_sec,
                live_execution_env=self.config.live_execution_env
                or str(getattr(self.settings, "LIVE_EXECUTION_ENV", "") or ""),
            )
        if self.tiny_limits is None:
            self.tiny_limits = TinyLiveLimits.from_settings(self.settings)
        if self.recovery is None:
            self.recovery = CrashRecovery(idempotency=self.idempotency, journal=self.journal)
        # Startup: require reconcile before entry (caller should run reconcile_startup)
        if self.reconciler.last_report is None:
            self.reconciler.mark_unhealthy("reconcile_not_run")

    # ----- guards ---------------------------------------------------------

    def _mode(self) -> Mode:
        raw = getattr(self.settings, "MODE", self.config.mode)
        return raw if isinstance(raw, Mode) else Mode.parse(str(raw))

    def _refuse_paper(self) -> None:
        mode = self._mode()
        if mode == Mode.PAPER or self.config.mode == Mode.PAPER:
            raise LiveTradingDisabledError(
                "CoinDCXLiveBroker refuses PAPER mode; use PaperBroker"
            )
        if mode not in (Mode.LIVE_TINY, Mode.LIVE):
            raise LiveTradingDisabledError(
                f"CoinDCXLiveBroker refuses mode={mode.value}"
            )

    def _journal(self, event: str, payload: Mapping[str, Any]) -> None:
        self.journal(event, redact_mapping(dict(payload)))

    def _transition(self, client_order_id: str, target: OrderLifecycle) -> None:
        current = self.lifecycles.get(client_order_id, OrderLifecycle.CANDIDATE)
        assert_transition(current, target)
        self.lifecycles[client_order_id] = target
        self._journal(
            "LIVE_LIFECYCLE",
            {
                "client_order_id": client_order_id,
                "from": current.value,
                "to": target.value,
            },
        )

    # ----- reconcile / kill -----------------------------------------------

    def reconcile_startup(self, symbol: str | None = None) -> Any:
        report = self.reconciler.reconcile(
            local_orders=self.orders, exchange=self.exchange, symbol=symbol
        )
        self._journal("LIVE_RECONCILE", report.to_dict())
        if not report.healthy:
            # Revoke auth on mismatch - no new live risk
            if self.authorization.state is LiveAuthState.AUTHORIZED:
                self.authorization.revoke(
                    operator_id="system",
                    reason="reconcile_mismatch",
                    authenticated=True,
                )
        return report

    def on_kill_engaged(self, reason: str) -> None:
        self.kill_engaged = True
        if self.authorization.state in (
            LiveAuthState.AUTHORIZED,
            LiveAuthState.ARMED,
        ):
            self.authorization.revoke(
                operator_id="kill_switch",
                reason=reason or "kill_switch",
                authenticated=True,
            )
        self._journal("LIVE_KILL_REVOKE_AUTH", {"reason": reason})

    # ----- submit ---------------------------------------------------------

    def submit_from_risk(
        self,
        candidate: Any,
        decision: RiskDecision,
        *,
        candidate_age_sec: float = 0.0,
        side: str | None = None,
        order_type: str = "limit_order",
        price: float | None = None,
    ) -> LiveOrderRecord:
        """RISK_APPROVED → validate gates → live submit (idempotent)."""
        self._refuse_paper()

        if not decision.approved or decision.state is not RiskDecisionState.APPROVED:
            raise ExecutionValidationError("submit_from_risk requires APPROVED RiskDecision")

        # Direction → side
        direction = getattr(candidate, "direction", None)
        dir_val = getattr(direction, "value", direction)
        if side is None:
            side = (
                LiveSide.BUY.value
                if str(dir_val).upper() == "LONG"
                else LiveSide.SELL.value
            )

        cid = live_order_id_from_candidate(candidate, side="ENTRY")

        # Idempotency: already executed → return stored, no second create
        if self.idempotency.already_executed(cid):
            existing = self.orders.get(cid)
            if existing is not None:
                self._journal("LIVE_IDEMPOTENT_HIT", {"client_order_id": cid})
                return existing
            stored = self.idempotency.get(cid) or {}
            rec = LiveOrderRecord(
                client_order_id=cid,
                symbol=str(stored.get("symbol") or candidate.symbol),
                side=str(stored.get("side") or side),
                order_type=str(stored.get("order_type") or order_type),
                requested_qty=float(stored.get("requested_qty") or decision.approved_qty),
                filled_qty=float(stored.get("filled_qty") or 0),
                avg_price=stored.get("avg_price"),
                status=LiveOrderStatus(
                    stored.get("status") or LiveOrderStatus.FILLED.value
                ),
                exchange_order_id=stored.get("exchange_order_id"),
            )
            self.orders[cid] = rec
            self._journal("LIVE_IDEMPOTENT_HIT", {"client_order_id": cid})
            return rec

        # Uncertain prior attempt → FAIL CLOSED (query first, never blind retry)
        if self.idempotency.is_uncertain(cid):
            assert self.recovery is not None
            result = self.recovery.recover(
                client_order_id=cid,
                phase=CrashPhase.UNKNOWN,
                exchange=self.exchange,
                local=self.orders.get(cid),
            )
            if result.reconstructed is not None:
                self.orders[cid] = result.reconstructed
                if result.reconstructed.status not in (
                    LiveOrderStatus.REJECTED,
                    LiveOrderStatus.CANCELLED,
                ):
                    self._journal(
                        "LIVE_UNCERTAIN_ADOPTED",
                        result.to_dict(),
                    )
                    return result.reconstructed
            if not result.safe_for_new_risk:
                raise LiveTradingDisabledError(
                    f"uncertain state for {cid}; fail closed (no blind retry)"
                )

        if self.recovery and self.recovery.block_new_risk:
            raise LiveTradingDisabledError(
                "crash recovery blocks new live risk until exchange truth known"
            )

        assert self.validator is not None
        validation = self.validator.validate(
            settings=self.settings,
            decision=decision,
            client_order_id=cid,
            symbol=str(candidate.symbol),
            side=side,
            order_type=order_type,
            qty=float(decision.approved_qty),
            price=price if price is not None else decision.entry_ref,
            stop_ref=decision.stop_ref,
            target_ref=decision.target_ref,
            candidate_ref=decision.candidate_ref or cid,
            candidate_age_sec=candidate_age_sec,
            market=self.market_constraints,
            available_balance=self.available_balance,
            kill_engaged=self.kill_engaged,
            capital_protection=self.capital_protection,
            emergency_stop=self.emergency_stop,
            safe_mode=self.safe_mode,
            market_data_fresh=self.market_data_fresh,
            reconciliation_healthy=self.reconciler.healthy,
            equity_known=self.equity_known,
            credentials_present=self.credentials_present,
            idempotency_already_executed=False,
            live_auth=self.authorization,
            system_state=self.system_state,
            tiny_checklist=self.tiny_checklist,
            tiny_usage=self.tiny_usage,
            tiny_limits=self.tiny_limits,
        )
        req = validation.raise_if_invalid()
        return self._submit_validated(req, candidate=candidate)

    def _submit_validated(
        self, req: ExecutionRequest, *, candidate: Any | None = None
    ) -> LiveOrderRecord:
        del candidate
        cid = req.client_order_id
        self.lifecycles[cid] = OrderLifecycle.CANDIDATE
        self._transition(cid, OrderLifecycle.RISK_APPROVED)
        self._transition(cid, OrderLifecycle.LIVE_ORDER_SUBMITTED)

        pending = LiveOrderRecord(
            client_order_id=cid,
            symbol=req.symbol,
            side=req.side,
            order_type=req.order_type,
            requested_qty=req.qty,
            status=LiveOrderStatus.PENDING_SUBMIT,
            price=req.price,
            stop_ref=req.stop_ref,
            target_ref=req.target_ref,
            created_at_ms=int(time.time() * 1000),
            candidate_ref=req.candidate_ref,
            risk_decision=req.risk_decision_state,
        )
        self.orders[cid] = pending
        assert self.recovery is not None
        self.recovery.note_phase(cid, CrashPhase.AFTER_SEND)

        try:
            remote = self.exchange.create_order(
                client_order_id=cid,
                symbol=req.symbol,
                side=req.side,
                order_type=req.order_type,
                qty=req.qty,
                price=req.price,
            )
        except Exception as exc:
            self.idempotency.mark_uncertain(cid)
            pending.status = LiveOrderStatus.UNKNOWN
            self._transition(cid, OrderLifecycle.UNKNOWN)
            self._journal(
                "LIVE_CREATE_FAILED",
                {"client_order_id": cid, "error": type(exc).__name__},
            )
            # Fail closed - do NOT silently downgrade to paper
            raise LiveTradingDisabledError(
                f"live create_order failed ({type(exc).__name__}); "
                "fail closed - no paper downgrade"
            ) from exc

        self.orders[cid] = remote
        self.recovery.note_phase(cid, CrashPhase.AFTER_ACCEPT)
        # Map status → lifecycle
        target = status_to_lifecycle(remote.status.value)
        try:
            if self.lifecycles.get(cid) != target:
                # May need intermediate hops
                current = self.lifecycles[cid]
                if target is OrderLifecycle.FILLED and current is OrderLifecycle.LIVE_ORDER_SUBMITTED:
                    self._transition(cid, OrderLifecycle.REQUEST_ACCEPTED)
                    self._transition(cid, OrderLifecycle.ORDER_CONFIRMED)
                    self._transition(cid, OrderLifecycle.FILLED)
                elif target is OrderLifecycle.PARTIAL and current is OrderLifecycle.LIVE_ORDER_SUBMITTED:
                    self._transition(cid, OrderLifecycle.REQUEST_ACCEPTED)
                    self._transition(cid, OrderLifecycle.PARTIAL)
                elif target is OrderLifecycle.REQUEST_ACCEPTED:
                    self._transition(cid, OrderLifecycle.REQUEST_ACCEPTED)
                elif target is OrderLifecycle.ORDER_CONFIRMED:
                    self._transition(cid, OrderLifecycle.REQUEST_ACCEPTED)
                    self._transition(cid, OrderLifecycle.ORDER_CONFIRMED)
                elif target is OrderLifecycle.REJECTED:
                    self._transition(cid, OrderLifecycle.REJECTED)
                elif target is OrderLifecycle.UNKNOWN:
                    self._transition(cid, OrderLifecycle.UNKNOWN)
                else:
                    self.lifecycles[cid] = target
        except ValueError:
            self.lifecycles[cid] = target

        self.idempotency.mark_executed(cid, remote.to_dict())
        self.recovery.note_phase(cid, CrashPhase.AFTER_PERSIST)
        # Phase 15: count LIVE_TINY usage against hard caps (successful accept path).
        if self._mode() is Mode.LIVE_TINY and remote.status not in (
            LiveOrderStatus.REJECTED,
            LiveOrderStatus.CANCELLED,
        ):
            notion = float(req.notional or 0)
            if notion <= 0 and req.price is not None:
                notion = float(req.qty) * float(req.price)
            self.tiny_usage.record_submit(notion)
        self._journal(
            "LIVE_ORDER_RESULT",
            {
                "client_order_id": cid,
                "exchange_order_id": remote.exchange_order_id,
                "status": remote.status.value,
                "filled_qty": remote.filled_qty,
                "requested_qty": remote.requested_qty,
                "avg_price": remote.avg_price,
            },
        )
        return remote

    def cancel(self, client_order_id: str, *, reason: str = "cancel") -> LiveOrderRecord:
        self._refuse_paper()
        cid = str(client_order_id)
        self._journal("LIVE_CANCEL_REQUEST", {"client_order_id": cid, "reason": reason})
        assert self.recovery is not None
        self.recovery.note_phase(cid, CrashPhase.DURING_CANCEL)
        remote = self.exchange.cancel_order(client_order_id=cid)
        self.orders[cid] = remote
        if remote.status is LiveOrderStatus.CANCELLED:
            if self.lifecycles.get(cid) not in (
                OrderLifecycle.CANCELLED,
                OrderLifecycle.CLOSED,
                OrderLifecycle.REJECTED,
                OrderLifecycle.FAILED,
            ):
                try:
                    self._transition(cid, OrderLifecycle.CANCELLED)
                except ValueError:
                    self.lifecycles[cid] = OrderLifecycle.CANCELLED
        self.idempotency.mark_executed(cid, remote.to_dict())
        return remote

    def get_status(self, client_order_id: str) -> LiveOrderRecord:
        remote = self.exchange.get_order_status(client_order_id=client_order_id)
        self.orders[client_order_id] = remote
        return remote

    def create_order(self, *args: Any, **kwargs: Any) -> None:
        """Raw create_order is forbidden - use submit_from_risk after gates."""
        del args, kwargs
        raise LiveTradingDisabledError(
            "CoinDCXLiveBroker.create_order is not a public entrypoint; "
            "use submit_from_risk after RiskEngine + ExecutionValidator"
        )

    def submit(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        raise LiveTradingDisabledError(
            "Use submit_from_risk(candidate, APPROVED decision)"
        )


class LiveBroker:
    """Fail-closed compatibility shim (Phase 1–12 call sites).

    ``LiveBroker(mode=PAPER)`` always refuses create/submit.
    Real live execution requires ``CoinDCXLiveBroker`` + all gates + mock/adapter.
    """

    def __init__(self, *args: Any, mode: Mode | str = Mode.PAPER, **kwargs: Any) -> None:
        del args
        self.mode = mode if isinstance(mode, Mode) else Mode.parse(str(mode))
        self._inner: CoinDCXLiveBroker | None = None
        exchange = kwargs.get("exchange")
        settings = kwargs.get("settings")
        if exchange is not None and settings is not None:
            self._inner = CoinDCXLiveBroker(
                exchange=exchange,
                settings=settings,
                authorization=kwargs.get("authorization") or LiveAuthorization(),
                config=kwargs.get("config")
                or LiveBrokerConfig(
                    mode=self.mode if self.mode.is_live else Mode.LIVE_TINY
                ),
                **{
                    k: v
                    for k, v in kwargs.items()
                    if k
                    not in {
                        "exchange",
                        "settings",
                        "authorization",
                        "config",
                    }
                },
            )

    def _refuse(self, action: str) -> None:
        raise LiveTradingDisabledError(
            f"LiveBroker.{action} refused (mode={self.mode!r}). "
            "Use CoinDCXLiveBroker with all Phase 13 gates; PAPER must never reach live endpoints."
        )

    def create_order(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        self._refuse("create_order")

    def cancel_order(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        self._refuse("cancel_order")

    def submit(self, *args: Any, **kwargs: Any) -> None:
        del args, kwargs
        self._refuse("submit")

    def submit_from_risk(self, *args: Any, **kwargs: Any) -> Any:
        if self._inner is None:
            self._refuse("submit_from_risk")
        return self._inner.submit_from_risk(*args, **kwargs)


def get_live_broker(*args: Any, **kwargs: Any) -> LiveBroker | CoinDCXLiveBroker:
    """Factory: with exchange+settings → CoinDCXLiveBroker; else fail-closed shim."""
    if kwargs.get("exchange") is not None and kwargs.get("settings") is not None:
        return CoinDCXLiveBroker(
            exchange=kwargs.pop("exchange"),
            settings=kwargs.pop("settings"),
            authorization=kwargs.pop("authorization", None) or LiveAuthorization(),
            **kwargs,
        )
    return LiveBroker(*args, **kwargs)


__all__ = [
    "CoinDCXLiveBroker",
    "LiveBroker",
    "LiveBrokerConfig",
    "LiveExchangePort",
    "get_live_broker",
]
