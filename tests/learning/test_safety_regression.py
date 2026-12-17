"""Phase 12/13 safety regression - PAPER defaults, learning cannot enable live."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.exchange.orders import create_order
from trading_bot.exchange.coindcx_client import LiveTradingDisabledError
from trading_bot.execution.validator import live_orders_allowed
from trading_bot.learning import (
    ai_may_promote_proposal,
    learning_may_enable_live,
    learning_may_modify_production,
    learning_may_modify_risk,
    learning_may_place_orders,
)
from trading_bot.types import Mode


def test_defaults_paper_live_locked():
    s = Settings()
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False
    with pytest.raises(LiveTradingDisabledError):
        create_order(side="buy", market="BTCINR")


def test_learning_locks():
    assert learning_may_modify_production() is False
    assert learning_may_modify_risk() is False
    assert learning_may_enable_live() is False
    assert learning_may_place_orders() is False
    assert ai_may_promote_proposal() is False


def test_phase12_modules_present():
    root = Path("src/trading_bot/learning")
    required = {
        "proposals.py",
        "journal.py",
        "safety.py",
        "versioning.py",
        "fingerprint.py",
        "evidence.py",
        "evaluation.py",
        "validation.py",
        "approval.py",
        "service.py",
        "store.py",
        "anti_overfit.py",
    }
    present = {p.name for p in root.glob("*.py")}
    assert required <= present


def test_phase13_defaults_locked_learning_cannot_enable():
    """Phase 13 path exists but defaults remain locked; learning never enables live."""
    live_broker = Path("src/trading_bot/execution/live_broker.py").read_text(encoding="utf-8")
    assert "CoinDCXLiveBroker" in live_broker or "LiveBroker" in live_broker
    orders = Path("src/trading_bot/exchange/orders.py").read_text(encoding="utf-8")
    assert "LiveTradingDisabledError" in orders
    learning = Path("src/trading_bot/learning")
    for p in learning.glob("*.py"):
        text = p.read_text(encoding="utf-8")
        assert "create_order(" not in text
        assert "ENABLE_LIVE_ORDERS=True" not in text
        assert "ENABLE_LIVE_ORDERS = True" not in text
    s = Settings()
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False


def test_docs_learning_present():
    assert Path("docs/LEARNING.md").is_file()
