"""Phase 7 safety regression - PAPER lock, no live, no Phase 8 engine, AI authority."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.exchange.orders import create_order, cancel_order
from trading_bot.execution.validator import LiveTradingDisabledError, live_orders_allowed
from trading_bot.risk.authority import ai_may_mutate_risk
from trading_bot.types import Mode


def test_settings_default_paper_no_live() -> None:
    s = Settings.model_validate({})
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False


def test_create_order_still_disabled() -> None:
    with pytest.raises(LiveTradingDisabledError):
        create_order(symbol="BTCINR", side="buy", quantity=1)
    with pytest.raises(LiveTradingDisabledError):
        cancel_order(order_id="x")


def test_ai_may_not_mutate_risk() -> None:
    assert ai_may_mutate_risk() is False


def test_phase8_backtest_implemented_phase9_not_started() -> None:
    root = Path(__file__).resolve().parents[2]
    engine = (root / "src/trading_bot/backtesting/engine.py").read_text()
    walk = (root / "src/trading_bot/backtesting/walk_forward.py").read_text()
    costs = (root / "src/trading_bot/backtesting/costs.py").read_text()
    assert "class BacktestEngine" in engine
    assert "build_walk_forward_windows" in walk or "class WalkForwardRunner" in walk
    assert "class BacktestCostModel" in costs
    # Phase 9 paper loop still stubbed
    paper = (root / "src/trading_bot/execution/paper_broker.py").read_text()
    assert "class PaperBroker" in paper


def test_no_credentials_required_for_risk_import() -> None:
    from trading_bot.risk import RiskEngine

    e = RiskEngine()
    assert e.config.max_risk_per_trade == 0.005
