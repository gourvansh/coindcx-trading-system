"""OHLC fill rules + conservative ambiguity (stop first)."""

from __future__ import annotations

from tests.backtesting.conftest import make_candle
from trading_bot.backtesting.execution import (
    AmbiguityResolution,
    check_stop_target,
    entry_raw_price,
    eod_exit_raw_price,
)


def test_entry_raw_price_is_open_not_close():
    c = make_candle(open_time=1, open=100.0, high=110.0, low=90.0, close=105.0)
    assert entry_raw_price(c) == 100.0
    assert eod_exit_raw_price(c) == 105.0


def test_long_stop_and_target_ambiguity_uses_stop_first():
    c = make_candle(open_time=1, open=100.0, high=112.0, low=94.0, close=108.0)
    hit = check_stop_target(c, is_long=True, stop=95.0, target=110.0)
    assert hit.ambiguous is True
    assert hit.resolved == "STOP"
    assert hit.raw_exit_price == 95.0
    assert hit.rule is AmbiguityResolution.STOP_FIRST


def test_short_stop_and_target_ambiguity_uses_stop_first():
    c = make_candle(open_time=1, open=100.0, high=106.0, low=88.0, close=92.0)
    hit = check_stop_target(c, is_long=False, stop=105.0, target=90.0)
    assert hit.ambiguous is True
    assert hit.resolved == "STOP"
    assert hit.raw_exit_price == 105.0


def test_long_target_only():
    c = make_candle(open_time=1, open=100.0, high=112.0, low=99.0, close=111.0)
    hit = check_stop_target(c, is_long=True, stop=95.0, target=110.0)
    assert hit.resolved == "TARGET"
    assert hit.ambiguous is False
    assert hit.raw_exit_price == 110.0


def test_long_stop_only():
    c = make_candle(open_time=1, open=100.0, high=101.0, low=94.0, close=96.0)
    hit = check_stop_target(c, is_long=True, stop=95.0, target=110.0)
    assert hit.resolved == "STOP"
    assert hit.raw_exit_price == 95.0
