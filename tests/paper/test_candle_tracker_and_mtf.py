"""Closed-candle once semantics + MTF as-of fail-closed."""

from __future__ import annotations

from trading_bot.paper.candle_tracker import CandleTracker
from trading_bot.paper.mtf_gate import mtf_asof_gate
from tests.paper.conftest import make_bars, make_candle


def test_forming_ignored_closed_processed_once():
    tracker = CandleTracker()
    bars = make_bars(3, start=1_700_000_000)
    now = bars[-1].open_time + 30  # last bar still forming
    closed = tracker.new_closed_candles(bars, now_ts=now)
    assert [c.open_time for c in closed] == [bars[0].open_time, bars[1].open_time]
    for c in closed:
        tracker.mark_processed(c)
    assert tracker.new_closed_candles(bars, now_ts=now) == []
    assert tracker.should_process(bars[0], now_ts=bars[0].open_time + 60) is False


def test_duplicate_and_ooo_skipped():
    tracker = CandleTracker()
    bars = make_bars(2)
    now = bars[-1].open_time + 60
    for c in tracker.new_closed_candles(bars, now_ts=now):
        tracker.mark_processed(c)
    assert tracker.new_closed_candles(bars + bars, now_ts=now) == []


def test_mtf_missing_future_synthetic_fail_closed():
    primary = make_bars(5, timeframe="1m")
    as_of = primary[-1].open_time + 60
    now = as_of
    r = mtf_asof_gate(
        {"1m": primary},
        primary_tf="1m",
        as_of=as_of,
        now_ts=now,
        required_htf=("1h",),
    )
    assert r.ok is False

    future_htf = [
        make_candle(
            pair="BTCINR",
            timeframe="1h",
            open_time=as_of + 3600,
            open=100,
            high=101,
            low=99,
            close=100,
        )
    ]
    r2 = mtf_asof_gate(
        {"1m": primary, "1h": future_htf},
        primary_tf="1m",
        as_of=as_of,
        now_ts=now,
        required_htf=("1h",),
    )
    assert r2.ok is False

    syn = [
        make_candle(
            pair="BTCINR",
            timeframe="1h",
            open_time=as_of - 7200,
            open=100,
            high=101,
            low=99,
            close=100,
            source="synthetic",
        )
    ]
    r3 = mtf_asof_gate(
        {"1m": primary, "1h": syn},
        primary_tf="1m",
        as_of=as_of,
        now_ts=now,
        required_htf=("1h",),
        allow_synthetic_htf=False,
    )
    assert r3.ok is False
    assert any("synthetic" in x for x in r3.reasons)
