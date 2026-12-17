"""Walk-forward windows are chronological and non-shuffled."""

from __future__ import annotations

from tests.backtesting.conftest import long_candidate, loose_market, loose_risk_engine, make_bars
from trading_bot.backtesting.engine import BacktestEngine
from trading_bot.backtesting.models import BacktestConfig
from trading_bot.backtesting.walk_forward import WalkForwardRunner, build_walk_forward_windows


def test_windows_are_chronological_no_shuffle():
    ts = list(range(0, 1000, 10))
    windows = build_walk_forward_windows(
        ts, train_bars=20, validation_bars=10, test_bars=10, step_bars=10
    )
    assert windows
    for w in windows:
        assert w.train_start <= w.train_end < w.validation_start
        assert w.validation_start <= w.validation_end < w.test_start
        assert w.test_start <= w.test_end
    # Monotonic starts
    starts = [w.train_start for w in windows]
    assert starts == sorted(starts)


def test_walk_forward_runner_records_test_untouched():
    bars = make_bars(80)

    def factory(available, primary_tf, idx):
        # Sparse signals
        if idx % 15 != 10:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    eng = BacktestEngine(
        config=BacktestConfig(
            symbols=("BTCINR",), primary_tf="1m", warmup_bars=3, entry_latency_bars=1
        ),
        risk_engine=loose_risk_engine(),
        candidate_factory=factory,
        market_constraints=loose_market(),
    )
    runner = WalkForwardRunner(
        engine=eng,
        train_bars=20,
        validation_bars=10,
        test_bars=10,
        step_bars=10,
        run_train=False,
        run_validation=False,
    )
    folds = runner.run({"1m": bars})
    assert folds
    for fr in folds:
        assert fr.window.test_start <= fr.window.test_end
        assert fr.test.period_start is not None
        assert fr.test.period_start >= fr.window.test_start
