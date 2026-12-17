"""Crash / restart recovery checks - Phase 1 + Phase 9 paper hooks.

Phase 1: no auto-resume from locked states without human_ack.
Phase 9: paper state reload/validate is handled by `trading_bot.paper.runtime.PaperRuntime.recover`
(fail-closed on corrupt/ambiguous state; blocks new entries).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from trading_bot.orchestrator.fsm import InvalidTransitionError, TradingFSM
from trading_bot.orchestrator.states import HUMAN_ACK_REQUIRED_STATES, SystemState

if TYPE_CHECKING:
    from config.settings import Settings


@dataclass(frozen=True, slots=True)
class RecoveryCheckResult:
    ok: bool
    state: SystemState
    reasons: tuple[str, ...]
    requires_human_ack: bool


def restart_enters_starting(fsm: TradingFSM) -> SystemState:
    """On process restart, FSM must enter STARTING before any activity."""
    fsm.state = SystemState.STARTING
    fsm._live_execution_enabled = False  # noqa: SLF001 - intentional reset
    fsm._history.append(SystemState.STARTING)  # noqa: SLF001
    return fsm.state


def clear_checks_for_resume(
    fsm: TradingFSM,
    *,
    human_ack: bool,
    previous_state: SystemState | None = None,
) -> RecoveryCheckResult:
    """Require human_ack to leave CAPITAL_PROTECTION / EMERGENCY_STOP / HALTED.

    No auto-resume: without human_ack, recovery fails closed.
    """
    reasons: list[str] = []
    prior = previous_state if previous_state is not None else fsm.state

    if prior in HUMAN_ACK_REQUIRED_STATES and not human_ack:
        return RecoveryCheckResult(
            ok=False,
            state=prior,
            reasons=(
                f"no_auto_resume_from_{prior.value}",
                "human_ack_required",
            ),
            requires_human_ack=True,
        )

    if fsm.kill_switch.is_engaged and not human_ack:
        return RecoveryCheckResult(
            ok=False,
            state=fsm.state,
            reasons=("kill_still_engaged", "human_ack_required"),
            requires_human_ack=True,
        )

    if human_ack and prior in HUMAN_ACK_REQUIRED_STATES:
        if fsm.kill_switch.is_engaged:
            fsm.kill_switch.clear(human_ack=True)
        try:
            restart_enters_starting(fsm)
            fsm.transition(SystemState.DATA_SYNC, human_ack=True)
            fsm.transition(SystemState.WAITING, human_ack=True)
        except InvalidTransitionError as exc:
            reasons.append(str(exc))
            return RecoveryCheckResult(
                ok=False,
                state=fsm.state,
                reasons=tuple(reasons),
                requires_human_ack=True,
            )

    return RecoveryCheckResult(
        ok=True,
        state=fsm.state,
        reasons=tuple(reasons),
        requires_human_ack=False,
    )


def prepare_restart(
    settings: "Settings",
    *,
    last_known_state: SystemState | None = None,
    human_ack: bool = False,
) -> tuple[TradingFSM, RecoveryCheckResult]:
    """Build FSM in STARTING and apply recovery clear checks."""
    fsm = TradingFSM.from_settings(settings)
    restart_enters_starting(fsm)
    result = clear_checks_for_resume(
        fsm,
        human_ack=human_ack,
        previous_state=last_known_state,
    )
    if not result.ok and last_known_state in HUMAN_ACK_REQUIRED_STATES:
        # Stay locked: reflect prior locked state until human acknowledges.
        fsm.state = last_known_state  # type: ignore[assignment]
    return fsm, result
