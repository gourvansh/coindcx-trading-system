"""Anti-look-ahead: future primary/HTF mutations must not change past decisions."""

from __future__ import annotations

from dataclasses import replace

from tests.backtesting.conftest import long_candidate, loose_market, loose_risk_engine, make_bars
from trading_bot.backtesting.engine import BacktestEngine
from trading_bot.backtesting.models import BacktestConfig
from trading_bot.strategies.mtf import closed_htf_candles


def test_future_primary_mutation_does_not_change_past_trade():
    bars = make_bars(40)

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        # Decision must only see data up to idx
        assert len(available[primary_tf]) == idx + 1
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    eng = BacktestEngine(
        config=BacktestConfig(
            symbols=("BTCINR",), primary_tf="1m", warmup_bars=5, entry_latency_bars=1
        ),
        risk_engine=loose_risk_engine(),
        candidate_factory=factory,
        market_constraints=loose_market(),
    )
    base = eng.run({"1m": bars})

    mutated = list(bars)
    # Corrupt a far-future bar
    mutated[-1] = replace(mutated[-1], high=mutated[-1].high * 10, close=mutated[-1].close * 10)
    alt = eng.run({"1m": mutated})
    assert [t.to_dict() for t in base.trades] == [t.to_dict() for t in alt.trades]
    assert base.rejections == alt.rejections


def test_closed_htf_excludes_unclosed_bars():
    primary = make_bars(30, timeframe="1m")
    htf = make_bars(5, timeframe="5m", step=300, start=primary[0].open_time)
    as_of = primary[10].open_time
    closed = closed_htf_candles(htf, as_of=as_of)
    for c in closed:
        # bar close time = open_time + tf seconds; must be <= as_of
        assert c.open_time + 300 <= as_of + 0  # closed by as_of
