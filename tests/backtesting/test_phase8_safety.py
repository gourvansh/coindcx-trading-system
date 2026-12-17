"""Phase 8 safety: PAPER lock, create_order blocked, Phase 9 not started."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.exchange.orders import cancel_order, create_order
from trading_bot.execution.validator import LiveTradingDisabledError, live_orders_allowed
from trading_bot.types import Mode


def test_settings_still_paper_no_live():
    s = Settings.model_validate({})
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False


def test_create_order_still_disabled():
    with pytest.raises(LiveTradingDisabledError):
        create_order(symbol="BTCINR", side="buy", quantity=1)
    with pytest.raises(LiveTradingDisabledError):
        cancel_order(order_id="x")


def test_phase9_paper_broker_exists_but_no_live():
    root = Path(__file__).resolve().parents[2]
    paper = (root / "src/trading_bot/execution/paper_broker.py").read_text()
    assert "class PaperBroker" in paper
    assert "create_order" not in paper or "call_live_create_order" in paper
    from trading_bot.execution.paper_broker import PaperBroker
    from trading_bot.backtesting.portfolio import PortfolioBook
    from trading_bot.execution.validator import LiveTradingDisabledError
    book = PortfolioBook(starting_equity=1000, protected_floor=500, floor_buffer=25, trading_capital=500)
    broker = PaperBroker(book=book)
    try:
        broker.call_live_create_order()
        assert False, "expected LiveTradingDisabledError"
    except LiveTradingDisabledError:
        pass


def test_backtest_engine_does_not_call_create_order(monkeypatch):
    """Guard: engine path must never touch create_order."""
    calls: list[object] = []

    def boom(*a, **k):
        calls.append((a, k))
        raise AssertionError("create_order must not be called from backtest")

    monkeypatch.setattr("trading_bot.exchange.orders.create_order", boom)
    from tests.backtesting.conftest import long_candidate, loose_market, loose_risk_engine, make_bars
    from trading_bot.backtesting.engine import BacktestEngine
    from trading_bot.backtesting.models import BacktestConfig

    bars = make_bars(25)

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    BacktestEngine(
        config=BacktestConfig(symbols=("BTCINR",), primary_tf="1m", warmup_bars=5),
        risk_engine=loose_risk_engine(),
        candidate_factory=factory,
        market_constraints=loose_market(),
    ).run({"1m": bars})
    assert calls == []
