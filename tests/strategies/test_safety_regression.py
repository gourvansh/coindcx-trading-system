"""Phase 6 safety regression - PAPER default, live lock, risk untouched."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.exchange.orders import create_order
from trading_bot.execution.validator import LiveTradingDisabledError


ROOT = Path(__file__).resolve().parents[2]


def test_mode_paper_default():
    s = Settings()
    assert s.MODE.value == "PAPER" or str(s.MODE) == "PAPER" or s.MODE.name == "PAPER"
    assert s.ENABLE_LIVE_ORDERS is False


def test_create_order_still_disabled():
    with pytest.raises(LiveTradingDisabledError):
        create_order(pair="BTCINR", side="buy", quantity=1)


def test_phase7_risk_engine_not_started():
    """Phase 7 full risk engine integration must not have been added."""
    risk_dir = ROOT / "src" / "trading_bot" / "risk"
    # Existing Phase 0 helpers may remain; ban new Phase-7 module names if added as stubs only
    banned_new = {"risk_engine.py", "portfolio_risk.py", "daily_limits_engine.py"}
    existing = {p.name for p in risk_dir.glob("*.py")}
    assert not (banned_new & existing), f"Phase 7 files present: {banned_new & existing}"
    # Implementation plan must say STOP before Phase 7
    plan = (ROOT / "docs" / "IMPLEMENTATION_PLAN.md").read_text()
    assert "Phase 6" in plan and "DONE" in plan
    assert "Do not start Phase 7" in plan or "STOP before Phase 7" in plan


def test_strategy_objects_have_no_sizing_fields():
    from trading_bot.strategies.base import SignalCandidate

    fields = set(SignalCandidate.__dataclass_fields__)
    banned = {"size", "qty", "quantity", "risk_inr", "risk_amount", "position_size", "execute"}
    assert not (fields & banned)


def test_capital_floor_and_kill_switch_unchanged():
    from trading_bot.risk import capital_floor, kill_switch

    assert hasattr(capital_floor, "ProtectedFloorState")
    assert hasattr(capital_floor, "default_floor_state")
    assert hasattr(kill_switch, "KillSwitch")
