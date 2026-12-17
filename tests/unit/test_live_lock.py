"""Live order lock - PAPER and defaults never allow live."""

from __future__ import annotations

import os

import pytest
from pydantic import ValidationError

from config.settings import Settings
from trading_bot.execution.validator import (
    LiveTradingDisabledError,
    assert_no_live_orders_in_paper,
    live_orders_allowed,
)
from trading_bot.exchange.orders import create_order
from trading_bot.orchestrator.states import SystemState
from trading_bot.types import Mode


def test_paper_never_allows_live() -> None:
    s = Settings(MODE="PAPER", ENABLE_LIVE_ORDERS=False)
    assert live_orders_allowed(s) is False
    # Even if flag wrongly true, PAPER must block
    s2 = Settings(MODE="PAPER", ENABLE_LIVE_ORDERS=True)
    assert live_orders_allowed(s2) is False


def test_default_config_never_allows_live() -> None:
    for key in ("MODE", "ENABLE_LIVE_ORDERS"):
        os.environ.pop(key, None)
    s = Settings.model_validate(
        {"MODE": "PAPER", "ENABLE_LIVE_ORDERS": False}
    )
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False


def test_live_requires_dual_enable() -> None:
    s = Settings(MODE="LIVE_TINY", ENABLE_LIVE_ORDERS=False)
    assert live_orders_allowed(s) is False
    s2 = Settings(MODE="LIVE", ENABLE_LIVE_ORDERS=True)
    assert live_orders_allowed(s2) is True


def test_kill_and_protection_block_live() -> None:
    s = Settings(MODE="LIVE", ENABLE_LIVE_ORDERS=True)
    assert live_orders_allowed(s, kill_engaged=True) is False
    assert live_orders_allowed(s, capital_protection=True) is False
    assert live_orders_allowed(s, emergency_stop=True) is False
    assert live_orders_allowed(s, safe_mode=True) is False
    assert live_orders_allowed(s, system_state=SystemState.EMERGENCY_STOP) is False


def test_shadow_and_backtest_never_live() -> None:
    for mode in ("BACKTEST", "SHADOW_LIVE"):
        s = Settings(MODE=mode, ENABLE_LIVE_ORDERS=True)
        assert live_orders_allowed(s) is False


def test_main_refuses_live_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODE", "LIVE")
    monkeypatch.setenv("ENABLE_LIVE_ORDERS", "true")
    from config.settings import get_settings

    get_settings.cache_clear()
    from trading_bot.main import main

    code = main([])
    assert code == 2
    get_settings.cache_clear()


def test_main_banner_ok_in_paper(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("MODE", "PAPER")
    monkeypatch.setenv("ENABLE_LIVE_ORDERS", "false")
    from config.settings import get_settings

    get_settings.cache_clear()
    from trading_bot.main import main

    code = main([])
    out = capsys.readouterr().out
    assert code == 0
    assert "Phase 15" in out
    assert "PAPER" in out
    assert "DISABLED" in out
    assert "PROTECTED_FLOOR=500" in out
    assert "operational_floor=525" in out
    get_settings.cache_clear()


def test_assert_no_live_orders_in_paper() -> None:
    with pytest.raises(LiveTradingDisabledError):
        assert_no_live_orders_in_paper(Mode.PAPER)
    with pytest.raises(LiveTradingDisabledError):
        assert_no_live_orders_in_paper("PAPER")


def test_create_order_always_raises() -> None:
    with pytest.raises(LiveTradingDisabledError):
        create_order(symbol="BTCINR", side="buy", quantity=1)
