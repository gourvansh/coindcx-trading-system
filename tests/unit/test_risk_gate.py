"""RiskGate pure approvals - consecutive loss, floor, min edge, overrisk."""

from __future__ import annotations

from config.settings import Settings
from trading_bot.risk.authority import RiskAuthority, ai_may_mutate_risk
from trading_bot.risk.capital_service import CapitalService
from trading_bot.risk.gate import RiskGate
from trading_bot.risk.kill_switch import KillSwitch, KillSwitchClearError
import pytest


def test_can_open_new_entries_consecutive_loss() -> None:
    gate = RiskGate.from_settings(Settings.model_validate({}))
    gate.consecutive_losses = 2
    assert gate.can_open_new_entries() is True
    gate.consecutive_losses = 3
    assert gate.can_open_new_entries() is False


def test_can_approve_trade_rejects_overrisk_and_edge() -> None:
    gate = RiskGate.from_settings(Settings.model_validate({}))
    result = gate.can_approve_trade(
        equity=1000.0,
        estimated_loss=10.0,
        modeled_risk=10.0,  # absolute vs max_risk 0.005 fraction - overrisk
        net_edge_r=0.05,
        max_risk_absolute=2.5,
    )
    assert result.approved is False
    assert "min_order_overrisk" in result.reasons
    assert "min_net_edge_r_not_met" in result.reasons


def test_can_approve_trade_ok() -> None:
    gate = RiskGate.from_settings(Settings.model_validate({}))
    result = gate.can_approve_trade(
        equity=1000.0,
        estimated_loss=10.0,
        modeled_risk=1.0,
        net_edge_r=0.25,
        max_risk_absolute=2.5,
    )
    assert result.approved is True
    assert result.reasons == ()


def test_would_breach_protected_floor_via_gate() -> None:
    gate = RiskGate(capital=CapitalService.default())
    result = gate.can_approve_trade(
        equity=600.0,
        estimated_loss=100.0,  # post 500 <= protected
        modeled_risk=1.0,
        net_edge_r=0.5,
        max_risk_absolute=5.0,
    )
    assert result.approved is False
    assert "would_breach_protected_floor" in result.reasons


def test_capital_service_operational_floor() -> None:
    svc = CapitalService.default()
    assert svc.operational_floor == 525.0
    assert svc.should_enter_capital_protection(525.0) is True
    assert svc.would_breach_protected_floor(600.0, 100.0) is True


def test_ai_cannot_mutate_risk_or_kill_or_floor() -> None:
    assert ai_may_mutate_risk() is False
    auth = RiskAuthority()
    assert auth.ai_may_clear_kill() is False
    assert auth.ai_may_set_protected_floor() is False
    assert auth.ai_may_set_live_orders_flag() is False
    ks = KillSwitch()
    ks.engage("test")
    with pytest.raises(KillSwitchClearError):
        auth.reject_ai_clear_kill(ks)
    assert ks.is_engaged is True
    with pytest.raises(PermissionError):
        auth.reject_ai_floor_mutation(500)
    with pytest.raises(PermissionError):
        auth.reject_ai_live_flag_mutation(True)
