"""Phase 1 FSM - kill, capital protection, PAPER never enables live."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.orchestrator.fsm import InvalidTransitionError, TradingFSM
from trading_bot.orchestrator.loop import run_phase1_idle_boot
from trading_bot.orchestrator.recovery import clear_checks_for_resume, prepare_restart
from trading_bot.orchestrator.states import SystemState
from trading_bot.types import Mode


def test_boot_to_waiting_no_live() -> None:
    settings = Settings.model_validate({})
    fsm = run_phase1_idle_boot(settings)
    assert fsm.state == SystemState.WAITING
    assert fsm.live_execution_enabled is False
    assert fsm.mode == Mode.PAPER


def test_fsm_cannot_enable_live_in_paper() -> None:
    fsm = TradingFSM(mode=Mode.PAPER)
    assert fsm.enable_live_execution() is False
    assert fsm.live_execution_enabled is False
    fsm._live_execution_enabled = True  # hostile attempt
    assert fsm.live_execution_enabled is False  # PAPER property forces False


def test_kill_switch_to_emergency_stop() -> None:
    fsm = TradingFSM(mode=Mode.PAPER)
    fsm.boot_to_waiting()
    state = fsm.engage_kill_switch("manual test")
    assert state == SystemState.EMERGENCY_STOP
    assert fsm.kill_switch.is_engaged is True
    assert fsm.can_open_new_entries() is False
    assert fsm.live_execution_enabled is False


def test_kill_switch_halt() -> None:
    fsm = TradingFSM()
    assert fsm.engage_kill_switch("halt", halt=True) == SystemState.HALTED


def test_capital_protection_on_floor() -> None:
    fsm = TradingFSM.from_settings(Settings.model_validate({}))
    fsm.boot_to_waiting()
    # operational floor default 525
    state = fsm.evaluate_capital(525.0)
    assert state == SystemState.CAPITAL_PROTECTION
    assert fsm.can_open_new_entries() is False


def test_no_auto_resume_without_human_ack() -> None:
    fsm = TradingFSM()
    fsm.engage_kill_switch("fault")
    result = clear_checks_for_resume(fsm, human_ack=False)
    assert result.ok is False
    assert result.requires_human_ack is True
    assert "human_ack_required" in result.reasons


def test_resume_with_human_ack() -> None:
    fsm = TradingFSM()
    fsm.engage_kill_switch("fault")
    result = clear_checks_for_resume(
        fsm, human_ack=True, previous_state=SystemState.EMERGENCY_STOP
    )
    assert result.ok is True
    assert fsm.state == SystemState.WAITING
    assert fsm.kill_switch.is_engaged is False


def test_cannot_leave_capital_protection_without_ack() -> None:
    fsm = TradingFSM()
    fsm.state = SystemState.CAPITAL_PROTECTION
    with pytest.raises(InvalidTransitionError):
        fsm.transition(SystemState.WAITING, human_ack=False)
    fsm.transition(SystemState.WAITING, human_ack=True)
    assert fsm.state == SystemState.WAITING


def test_prepare_restart_locked_without_ack() -> None:
    settings = Settings.model_validate({})
    fsm, result = prepare_restart(
        settings,
        last_known_state=SystemState.CAPITAL_PROTECTION,
        human_ack=False,
    )
    assert result.ok is False
    assert fsm.state == SystemState.CAPITAL_PROTECTION


def test_no_trading_lifecycle_from_starting() -> None:
    fsm = TradingFSM()
    with pytest.raises(InvalidTransitionError):
        fsm.transition(SystemState.ENTERING)
