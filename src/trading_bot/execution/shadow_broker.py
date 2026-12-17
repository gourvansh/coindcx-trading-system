"""Phase 14 ShadowBroker - records intended vs would-fill; never create-order.

Compatible high-level surface with PaperBroker.submit_from_risk, but:
- MODE must be SHADOW_LIVE
- Does NOT place paper fills or live orders
- Works with ENABLE_LIVE_ORDERS=false and without live auth AUTHORIZED
- Kill switch / capital protection block new risk intents (fail closed)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from trading_bot.dashboard.secrets import redact_mapping
from trading_bot.execution.shadow_engine import ShadowEngine
from trading_bot.execution.shadow_models import MarketSnapshot, ShadowDailySummary, ShadowReport
from trading_bot.execution.validator import LiveTradingDisabledError
from trading_bot.risk.decision import RiskDecision, RiskDecisionState
from trading_bot.types import Mode

JournalHook = Callable[[str, Mapping[str, Any]], None]


def _noop_journal(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


@dataclass(slots=True)
class ShadowBrokerConfig:
    mode: Mode = Mode.SHADOW_LIVE
    order_type: str = "limit_order"
    # Extra belt: even if an exchange handle is passed, writes stay forbidden.
    allow_order_writes: bool = False


@dataclass
class ShadowBroker:
    """Shadow execution broker - intent + would-fill only."""

    settings: Any
    engine: ShadowEngine = field(default_factory=ShadowEngine)
    config: ShadowBrokerConfig = field(default_factory=ShadowBrokerConfig)
    journal: JournalHook = field(default=_noop_journal)
    market: MarketSnapshot | None = None
    # Optional exchange handle - MUST never receive create_order from shadow.
    exchange: Any | None = None
    kill_engaged: bool = False
    capital_protection: bool = False
    emergency_stop: bool = False
    safe_mode: bool = False
    create_order_attempts: int = 0
    reports: list[ShadowReport] = field(default_factory=list)

    def __post_init__(self) -> None:
        # Wire journal into engine if still default
        if self.engine.journal is _noop_journal or self.engine.journal.__name__ == "_noop_journal":
            self.engine.journal = self._journal

    def _mode(self) -> Mode:
        raw = getattr(self.settings, "MODE", self.config.mode)
        return raw if isinstance(raw, Mode) else Mode.parse(str(raw))

    def _journal(self, event: str, payload: Mapping[str, Any]) -> None:
        self.journal(event, redact_mapping(dict(payload)))

    def _guard_mode(self) -> None:
        mode = self._mode()
        if mode != Mode.SHADOW_LIVE or self.config.mode != Mode.SHADOW_LIVE:
            raise LiveTradingDisabledError(
                f"ShadowBroker requires MODE=SHADOW_LIVE; got {mode.value}"
            )
        if self.config.allow_order_writes:
            raise LiveTradingDisabledError(
                "ShadowBroker forbids allow_order_writes=True"
            )

    def _block_reason(self) -> str | None:
        if self.kill_engaged:
            return "kill_switch"
        if self.capital_protection:
            return "capital_protection"
        if self.emergency_stop:
            return "emergency_stop"
        if self.safe_mode:
            return "safe_mode"
        return None

    @property
    def allow_order_writes(self) -> bool:
        """Always False - shadow never enables exchange writes."""
        return False

    def create_order(self, *args: Any, **kwargs: Any) -> None:
        """Hard trap - shadow path must never place orders."""
        del args, kwargs
        self.create_order_attempts += 1
        raise LiveTradingDisabledError(
            "ShadowBroker.create_order is forbidden (Phase 14 shadow-live)"
        )

    def call_live_create_order(self, *args: Any, **kwargs: Any) -> None:
        self.create_order(*args, **kwargs)

    def set_market(self, market: MarketSnapshot) -> None:
        self.market = market

    def on_kill_engaged(self, reason: str = "kill_switch") -> None:
        self.kill_engaged = True
        self._journal("SHADOW_KILL_ENGAGED", {"reason": reason})

    def on_capital_protection(self, reason: str = "capital_protection") -> None:
        self.capital_protection = True
        self._journal("SHADOW_CAPITAL_PROTECTION", {"reason": reason})

    def submit_from_risk(
        self,
        candidate: Any,
        decision: RiskDecision,
        *,
        signal_bar_index: int = 0,
        market: MarketSnapshot | None = None,
        side: str | None = None,
        order_type: str | None = None,
        price: float | None = None,
    ) -> ShadowReport:
        """Risk-approved → record intended + would-fill. Never create-order."""
        self._guard_mode()
        del signal_bar_index  # accepted for PaperBroker-compatible signature

        # Assert no live writes even if a mock/live exchange was attached
        if self.exchange is not None:
            create_before = int(getattr(self.exchange, "create_calls", 0) or 0)

        block = self._block_reason()
        snap = market or self.market
        if snap is None and block is None:
            # Fail closed on missing market for would-fill - still record intent path
            # as not fillable via empty synthetic snapshot
            snap = MarketSnapshot(symbol=str(getattr(candidate, "symbol", "")))

        report = self.engine.run(
            candidate,
            decision,
            snap,  # type: ignore[arg-type]
            order_type=order_type or self.config.order_type,
            side=side,
            price=price,
            blocked=block is not None,
            block_reason=block,
        )
        self.reports.append(report)

        if self.exchange is not None:
            create_after = int(getattr(self.exchange, "create_calls", 0) or 0)
            if create_after != create_before:
                raise LiveTradingDisabledError(
                    "ShadowBroker detected exchange create_order call - abort"
                )

        return report

    def daily_summary(self, day: str | None = None) -> ShadowDailySummary:
        return self.engine.daily_summary(day)


__all__ = ["ShadowBroker", "ShadowBrokerConfig"]
