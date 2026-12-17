"""Phase 11 safety regression - paper lock, no live, no exec tools; Phase 12 learning is gated."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.ai.decision_engine import ai_may_mutate_risk
from trading_bot.ai.tools import FORBIDDEN_TOOLS, build_default_registry
from trading_bot.exchange.coindcx_client import CoinDCXClient, LiveTradingDisabledError
from trading_bot.exchange.orders import create_order
from trading_bot.execution.validator import live_orders_allowed
from trading_bot.learning.safety import ai_may_promote_proposal, learning_may_modify_production
from trading_bot.risk.authority import RiskAuthority
from trading_bot.risk.kill_switch import KillSwitch, KillSwitchClearError
from trading_bot.types import Mode


def test_mode_paper_live_locked():
    s = Settings(MODE=Mode.PAPER, ENABLE_LIVE_ORDERS=False)
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False
    with pytest.raises(LiveTradingDisabledError):
        create_order(side="buy", market="BTCINR")
    client = CoinDCXClient(api_key="x", api_secret="y")
    with pytest.raises(LiveTradingDisabledError):
        client.create_order(side="buy", market="BTCINR", price_per_unit=1.0, total_quantity=1.0)


def test_ai_cannot_mutate_risk_or_clear_kill():
    assert ai_may_mutate_risk() is False
    auth = RiskAuthority()
    assert auth.ai_may_clear_kill() is False
    kill = KillSwitch()
    kill.engage(reason="test")
    with pytest.raises((KillSwitchClearError, PermissionError)):
        auth.reject_ai_clear_kill(kill)
    assert kill.is_engaged is True


def test_no_execution_tools_registered():
    reg = build_default_registry()
    reg.assert_no_execution_tools()
    assert not (set(reg.names()) & set(FORBIDDEN_TOOLS))


def test_phase12_learning_cannot_auto_promote_or_mutate_prod():
    """Phase 12 may exist; AI/learning still cannot auto-promote or rewrite prod."""
    assert learning_may_modify_production() is False
    assert ai_may_promote_proposal() is False
    learning = Path("src/trading_bot/learning")
    assert (learning / "proposals.py").is_file()
    # No continuous auto-optimizer loop module
    banned = ("auto_promote_loop", "rewrite_production_strategy", "blind_optimize_until_profit")
    for p in learning.glob("*.py"):
        text = p.read_text(encoding="utf-8").lower()
        for b in banned:
            assert b not in text, f"{p} contains forbidden automation ({b})"


def test_phase11_modules_present():
    ai = Path("src/trading_bot/ai")
    required = {
        "contracts.py",
        "context.py",
        "client.py",
        "grounding.py",
        "tools.py",
        "service.py",
        "journal.py",
        "decision_engine.py",
    }
    present = {p.name for p in ai.glob("*.py")}
    assert required <= present
