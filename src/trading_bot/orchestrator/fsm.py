"""Phase 1 orchestrator FSM - control plane only; does not trade.

PAPER mode: live_execution_enabled is always False.
No transition enables create-order / live order state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from trading_bot.orchestrator.states import (
    BLOCKING_STATES,
    HUMAN_ACK_REQUIRED_STATES,
    SystemState,
    TRADING_LIFECYCLE_STATES,
)
from trading_bot.risk.capital_service import CapitalService
from trading_bot.risk.gate import RiskGate
from trading_bot.risk.kill_switch import KillSwitch
from trading_bot.types import Mode

if TYPE_CHECKING:
    from config.settings import Settings
    from trading_bot.risk.engine import RiskEngine


class InvalidTransitionError(ValueError):
    """Raised when an FSM transition is not allowed."""


@dataclass
class TradingFSM:
    """Finite-state machine for Phase 1 control plane."""

    mode: Mode = Mode.PAPER
    state: SystemState = SystemState.STARTING
    kill_switch: KillSwitch = field(default_factory=KillSwitch)
    capital: CapitalService = field(default_factory=CapitalService.default)
    risk_gate: RiskGate | None = None
    risk_engine: "RiskEngine | None" = None
    equity: float = 1000.0
    _live_execution_enabled: bool = field(default=False, repr=False)
    _history: list[SystemState] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.mode, Mode):
            self.mode = Mode.parse(self.mode)
        if self.risk_gate is None:
            self.risk_gate = RiskGate(capital=self.capital)
        # PAPER (and all Phase 1 non-dual-enabled modes) never enable live.
        self._live_execution_enabled = False
        self._history.append(self.state)

    @classmethod
    def from_settings(cls, settings: "Settings") -> "TradingFSM":
        from trading_bot.risk.engine import RiskEngine

        capital = CapitalService.from_settings(settings)
        gate = RiskGate.from_settings(settings, capital=capital)
        kill = KillSwitch()
        engine = RiskEngine.from_settings(settings, kill_switch=kill)
        return cls(
            mode=settings.MODE if isinstance(settings.MODE, Mode) else Mode.parse(settings.MODE),
            state=SystemState.STARTING,
            capital=capital,
            risk_gate=gate,
            risk_engine=engine,
            kill_switch=kill,
            equity=float(settings.TOTAL_CAPITAL),
        )

    @property
    def live_execution_enabled(self) -> bool:
        """Live execution flag - always False in PAPER; never auto-enabled in Phase 1."""
        if self.mode == Mode.PAPER:
            return False
        if self.mode not in (Mode.LIVE_TINY, Mode.LIVE):
            return False
        return bool(self._live_execution_enabled)

    def enable_live_execution(self, *, force: bool = False) -> bool:
        """Attempt to enable live execution. Phase 1 / PAPER: always refused."""
        del force  # no force path in Phase 1
        self._live_execution_enabled = False
        return False

    def is_blocking(self) -> bool:
        return self.state in BLOCKING_STATES

    def can_open_new_entries(self) -> bool:
        assert self.risk_gate is not None
        self.risk_gate.kill_engaged = self.kill_switch.is_engaged
        self.risk_gate.capital_protection_active = (
            self.state == SystemState.CAPITAL_PROTECTION
            or self.capital.should_enter_capital_protection(self.equity)
        )
        self.risk_gate.emergency_stop = self.state == SystemState.EMERGENCY_STOP
        if self.is_blocking():
            return False
        return self.risk_gate.can_open_new_entries()

    def set_market_data_health(self, healthy: bool) -> None:
        """Phase 3: push freshness result into RiskGate (stale → no new entries)."""
        assert self.risk_gate is not None
        self.risk_gate.market_data_healthy = bool(healthy)

    def _require_human_ack_to_leave(self, target: SystemState, human_ack: bool) -> None:
        if self.state in HUMAN_ACK_REQUIRED_STATES and target not in HUMAN_ACK_REQUIRED_STATES:
            if not human_ack:
                raise InvalidTransitionError(
                    f"Cannot leave {self.state.value} → {target.value} without human_ack=True"
                )

    def transition(self, target: SystemState, *, human_ack: bool = False) -> SystemState:
        """Transition to target state with Phase 1 safety rules."""
        if target is self.state:
            return self.state

        self._require_human_ack_to_leave(target, human_ack)

        # Cannot transition into a "live order" lifecycle while live is disabled.
        # Phase 1: ENTERING/MANAGING/EXITING are allowed as paper-only placeholders
        # only when not in blocking states - but we still never set live flag.
        if target in TRADING_LIFECYCLE_STATES and self.live_execution_enabled:
            # Defensive: should be unreachable in Phase 1
            raise InvalidTransitionError("Live trading lifecycle forbidden in Phase 1")

        # From STARTING, only progress toward DATA_SYNC / WAITING / SAFE / locked
        if self.state == SystemState.STARTING and target in TRADING_LIFECYCLE_STATES:
            raise InvalidTransitionError(
                "Cannot enter trading lifecycle directly from STARTING"
            )

        self.state = target
        self._history.append(target)
        self._sync_gate_flags()
        return self.state

    def _sync_gate_flags(self) -> None:
        assert self.risk_gate is not None
        self.risk_gate.kill_engaged = self.kill_switch.is_engaged
        self.risk_gate.capital_protection_active = (
            self.state == SystemState.CAPITAL_PROTECTION
        )
        self.risk_gate.emergency_stop = self.state in (
            SystemState.EMERGENCY_STOP,
            SystemState.HALTED,
        )

    def engage_kill_switch(self, reason: str, *, halt: bool = False) -> SystemState:
        """Engage kill → EMERGENCY_STOP (or HALTED if halt=True)."""
        self.kill_switch.engage(reason)
        if self.risk_engine is not None:
            # Keep engine kill in sync (same instance preferred; engage is idempotent)
            if self.risk_engine.kill_switch is not self.kill_switch:
                self.risk_engine.kill_switch.engage(reason)
            else:
                # Already engaged above; still journal/alert via engine path if not double-engaged count
                self.risk_engine.journal.record_control(
                    event_type="KILL_SWITCH",
                    decision="KILL_SWITCH",
                    reason_code="KILL_SWITCH_ACTIVE",
                    reason=reason,
                )
                self.risk_engine.alert_hook(
                    "KILL_SWITCH",
                    {"reason": reason, "code": "KILL_SWITCH_ACTIVE"},
                )
            self.risk_engine._persist_kill()
        target = SystemState.HALTED if halt else SystemState.EMERGENCY_STOP
        self.state = target
        self._history.append(target)
        self._live_execution_enabled = False
        self._sync_gate_flags()
        return self.state

    def evaluate_capital(self, equity: float | None = None) -> SystemState:
        """If equity <= operational floor → CAPITAL_PROTECTION."""
        if equity is not None:
            self.equity = float(equity)
        if self.capital.should_enter_capital_protection(self.equity):
            if self.state not in (
                SystemState.EMERGENCY_STOP,
                SystemState.HALTED,
            ):
                self.state = SystemState.CAPITAL_PROTECTION
                self._history.append(self.state)
                self._live_execution_enabled = False
                self._sync_gate_flags()
                if self.risk_engine is not None:
                    self.risk_engine.enter_capital_protection(
                        equity=self.equity,
                        reason=(
                            f"equity {self.equity} <= operational_floor "
                            f"{self.capital.operational_floor}"
                        ),
                    )
        return self.state

    def boot_to_waiting(self) -> SystemState:
        """Phase 1 idle boot: STARTING → DATA_SYNC → WAITING (no trading)."""
        if self.state != SystemState.STARTING:
            raise InvalidTransitionError(
                f"boot_to_waiting requires STARTING, got {self.state.value}"
            )
        self.transition(SystemState.DATA_SYNC)
        self.transition(SystemState.WAITING)
        self._live_execution_enabled = False
        return self.state

    @property
    def history(self) -> tuple[SystemState, ...]:
        return tuple(self._history)
