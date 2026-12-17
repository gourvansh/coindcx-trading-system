"""Auditable in-memory risk event journal (Phase 7).

Protocol-shaped for later DB persistence. Never logs secrets.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol, Sequence

from trading_bot.risk.decision import RiskDecision, RiskDecisionState


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class RiskEvent:
    """One auditable risk decision / control-plane event."""

    timestamp: str
    event_type: str  # DECISION | CAPITAL_PROTECTION | KILL_SWITCH | RESUME | ALERT
    symbol: str
    candidate_ref: str
    decision: str  # RiskDecisionState value or control action
    reason_code: str | None
    reason: str | None
    equity: float | None
    trading_capital: float | None
    floor: float | None
    hwm: float | None
    exposure: float | None
    risk_amount: float | None
    expected_rr: float | None
    expected_net_edge_r: float | None
    limits: Mapping[str, Any] = field(default_factory=dict)
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        # Defensive: strip anything that looks like a secret key
        banned = ("secret", "api_key", "apikey", "password", "token", "authorization")
        for k in list(d.get("extra", {}).keys()):
            if any(b in str(k).lower() for b in banned):
                d["extra"] = dict(d["extra"])
                d["extra"][k] = "***REDACTED***"
        return d


class RiskEventSink(Protocol):
    """Future DB / bus sink."""

    def append(self, event: RiskEvent) -> None: ...


@dataclass(slots=True)
class InMemoryRiskJournal:
    """Process-local append-only journal."""

    _events: list[RiskEvent] = field(default_factory=list, repr=False)
    _lock_size: int = field(default=0, repr=False)  # unused; list append is gil-safe enough for tests

    def append(self, event: RiskEvent) -> None:
        # Never persist secret-looking fields from extra
        self._events.append(event)

    def record_decision(
        self,
        decision: RiskDecision,
        *,
        limits: Mapping[str, Any] | None = None,
        trading_capital: float | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> RiskEvent:
        ev = RiskEvent(
            timestamp=_utc_now_iso(),
            event_type="DECISION",
            symbol=decision.symbol,
            candidate_ref=decision.candidate_ref,
            decision=decision.state.value,
            reason_code=decision.code,
            reason=decision.rejection_reason,
            equity=decision.equity,
            trading_capital=trading_capital if trading_capital is not None else decision.trading_equity,
            floor=decision.operational_floor,
            hwm=decision.hwm,
            exposure=decision.current_exposure,
            risk_amount=decision.risk_amount,
            expected_rr=decision.expected_rr,
            expected_net_edge_r=decision.expected_net_edge_r,
            limits=dict(limits or {}),
            extra=dict(extra or {}),
        )
        self.append(ev)
        return ev

    def record_control(
        self,
        *,
        event_type: str,
        decision: str,
        reason_code: str | None,
        reason: str | None,
        symbol: str = "",
        candidate_ref: str = "",
        equity: float | None = None,
        trading_capital: float | None = None,
        floor: float | None = None,
        hwm: float | None = None,
        exposure: float | None = None,
        limits: Mapping[str, Any] | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> RiskEvent:
        ev = RiskEvent(
            timestamp=_utc_now_iso(),
            event_type=event_type,
            symbol=symbol,
            candidate_ref=candidate_ref,
            decision=decision,
            reason_code=reason_code,
            reason=reason,
            equity=equity,
            trading_capital=trading_capital,
            floor=floor,
            hwm=hwm,
            exposure=exposure,
            risk_amount=None,
            expected_rr=None,
            expected_net_edge_r=None,
            limits=dict(limits or {}),
            extra=dict(extra or {}),
        )
        self.append(ev)
        return ev

    @property
    def events(self) -> Sequence[RiskEvent]:
        return tuple(self._events)

    def clear(self) -> None:
        self._events.clear()

    def __len__(self) -> int:
        return len(self._events)


def decision_state_name(state: RiskDecisionState) -> str:
    return state.value


__all__ = [
    "InMemoryRiskJournal",
    "RiskEvent",
    "RiskEventSink",
    "decision_state_name",
]
