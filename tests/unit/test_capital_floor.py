"""Unit tests for ProtectedFloorState."""

from __future__ import annotations

import pytest

from trading_bot.risk.capital_floor import ProtectedFloorState, default_floor_state


def test_operational_floor_includes_buffer() -> None:
    state = ProtectedFloorState(protected_floor=500.0, floor_buffer=25.0)
    assert state.operational_floor == 525.0


def test_equity_at_operational_floor_triggers_protection() -> None:
    state = default_floor_state()
    assert state.should_enter_capital_protection(525.0) is True
    assert state.should_enter_capital_protection(524.99) is True


def test_equity_above_operational_floor_no_protection() -> None:
    state = default_floor_state()
    assert state.should_enter_capital_protection(525.01) is False
    assert state.should_enter_capital_protection(1000.0) is False


def test_equity_at_or_below_protected_floor_triggers_protection() -> None:
    state = default_floor_state()
    assert state.should_enter_capital_protection(500.0) is True
    assert state.should_enter_capital_protection(100.0) is True


def test_trade_that_would_leave_equity_at_protected_floor_rejected() -> None:
    state = default_floor_state(protected_floor=500.0, floor_buffer=25.0)
    # equity 600, loss 100 → post 500 <= protected → breach
    assert state.would_breach_floor(equity=600.0, estimated_loss=100.0) is True


def test_trade_that_would_leave_equity_below_protected_floor_rejected() -> None:
    state = default_floor_state()
    assert state.would_breach_floor(equity=600.0, estimated_loss=150.0) is True


def test_trade_that_keeps_equity_above_protected_floor_allowed() -> None:
    state = default_floor_state()
    # 600 - 50 = 550 > 500
    assert state.would_breach_floor(equity=600.0, estimated_loss=50.0) is False


def test_buffer_is_configurable() -> None:
    tight = ProtectedFloorState(protected_floor=500.0, floor_buffer=0.0)
    wide = ProtectedFloorState(protected_floor=500.0, floor_buffer=100.0)
    assert tight.operational_floor == 500.0
    assert wide.operational_floor == 600.0
    assert tight.should_enter_capital_protection(550.0) is False
    assert wide.should_enter_capital_protection(550.0) is True


def test_negative_params_rejected() -> None:
    with pytest.raises(ValueError):
        ProtectedFloorState(protected_floor=-1.0, floor_buffer=0.0)
    with pytest.raises(ValueError):
        ProtectedFloorState(protected_floor=500.0, floor_buffer=-5.0)


def test_negative_estimated_loss_treated_as_zero() -> None:
    state = default_floor_state()
    assert state.would_breach_floor(equity=600.0, estimated_loss=-50.0) is False
