"""Orchestration helper tests."""

from __future__ import annotations

from trading_bot.strategies.base import STRATEGY_IDS, SignalStatus
from trading_bot.strategies.evaluate import evaluate_strategies
from tests.strategies.conftest import trending_up


def test_evaluate_strategies_pure_scored_list():
    ltf = trending_up(90, timeframe="15m")
    htf = trending_up(30, timeframe="1h", step=2.0)
    out = evaluate_strategies({"15m": ltf, "1h": htf}, primary_tf="15m")
    assert len(out) == 10
    names = [c.strategy_name for c in out]
    assert names == list(STRATEGY_IDS)
    for c in out:
        assert c.status in (SignalStatus.SIGNAL, SignalStatus.NO_SIGNAL)
        assert c.total_score is not None
        assert 0 <= c.total_score <= 100
        assert c.classification is not None


def test_evaluate_empty_primary():
    assert evaluate_strategies({"1h": trending_up(10, timeframe="1h")}, primary_tf="15m") == []


def test_evaluate_deterministic():
    ltf = trending_up(80, timeframe="15m")
    a = evaluate_strategies({"15m": ltf}, primary_tf="15m")
    b = evaluate_strategies({"15m": ltf}, primary_tf="15m")
    assert [x.strategy_name for x in a] == [x.strategy_name for x in b]
    assert [x.status for x in a] == [x.status for x in b]
    assert [x.total_score for x in a] == [x.total_score for x in b]
