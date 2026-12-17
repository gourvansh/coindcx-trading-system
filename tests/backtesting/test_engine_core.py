"""Event-driven engine: chronology, latency, risk, determinism."""

from __future__ import annotations

from dataclasses import replace

from tests.backtesting.conftest import (
    long_candidate,
    loose_market,
    loose_risk_engine,
    make_bars,
    make_candle,
)
from trading_bot.backtesting.engine import BacktestEngine
from trading_bot.backtesting.models import BacktestConfig, ExitReason
from trading_bot.strategies.base import SignalClassification


def _engine(factory, **cfg_kw) -> BacktestEngine:
    cfg = BacktestConfig(
        symbols=("BTCINR",),
        primary_tf="1m",
        warmup_bars=5,
        entry_latency_bars=1,
        **cfg_kw,
    )
    return BacktestEngine(
        config=cfg,
        risk_engine=loose_risk_engine(),
        candidate_factory=factory,
        market_constraints=loose_market(),
    )


def test_chronological_next_bar_entry_and_target():
    bars = make_bars(40)

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    run = _engine(factory).run({"1m": bars})
    assert len(run.trades) == 1
    t = run.trades[0]
    assert t.entry_ts == bars[11].open_time
    assert t.exit_reason == ExitReason.TARGET.value
    assert t.hold_bars >= 1
    assert t.fees > 0
    assert run.equity_end != run.equity_start


def test_stop_hit_on_ambiguous_bar():
    bars = make_bars(12, drift=0.0)
    bars[11] = make_candle(
        open_time=bars[11].open_time, open=100.0, high=100.5, low=99.5, close=100.0
    )
    bars.append(
        make_candle(
            open_time=bars[11].open_time + 60,
            open=100.0,
            high=112.0,
            low=94.0,
            close=108.0,
        )
    )
    for _ in range(5):
        bars.append(
            make_candle(
                open_time=bars[-1].open_time + 60,
                open=108.0,
                high=109.0,
                low=107.0,
                close=108.0,
            )
        )

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=110.0)]

    run = _engine(factory).run({"1m": bars})
    assert len(run.trades) == 1
    assert run.trades[0].exit_reason == ExitReason.STOP.value
    assert run.trades[0].exit_price < 100.0


def test_deterministic_rerun():
    bars = make_bars(35)

    def factory(available, primary_tf, idx):
        if idx != 8:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    eng = _engine(factory)
    a = eng.run({"1m": bars})
    b = eng.run({"1m": bars})
    assert a.fingerprint == b.fingerprint
    assert [t.to_dict() for t in a.trades] == [t.to_dict() for t in b.trades]
    assert a.equity_curve == b.equity_curve
    assert a.net_pnl == b.net_pnl


def test_warmup_suppresses_early_signals():
    bars = make_bars(20)

    def factory(available, primary_tf, idx):
        if idx != 2:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    run = _engine(factory).run({"1m": bars})
    assert run.trades == ()
    assert run.rejections == ()


def test_score_gate_rejection_recorded():
    bars = make_bars(30)

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        cand = long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)
        return [
            replace(
                cand,
                classification=SignalClassification.NO_TRADE,
                total_score=10.0,
            )
        ]

    run = _engine(factory).run({"1m": bars})
    assert run.trades == ()
    assert len(run.rejections) == 1
    assert run.rejections[0].rejection_code == "SCORE_GATE"
