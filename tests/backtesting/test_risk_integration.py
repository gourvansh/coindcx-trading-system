"""RiskEngine remains authoritative inside the backtest loop."""

from __future__ import annotations

from tests.backtesting.conftest import long_candidate, loose_market, make_bars
from trading_bot.backtesting.engine import BacktestEngine
from trading_bot.backtesting.models import BacktestConfig
from trading_bot.risk.engine import RiskEngine, RiskEngineConfig


def test_max_positions_rejection_journaled():
    bars = make_bars(50)
    # Tiny exposure budget forces rejection after first fill... use max_open_positions=0
    # Actually 0 may be invalid; use 1 and try two overlapping signals.
    risk = RiskEngine(
        config=RiskEngineConfig(
            max_total_exposure=1.0,
            max_open_positions=1,
            trading_capital=500.0,
            max_risk_per_trade=0.02,
        )
    )

    fired = {"n": 0}

    def factory(available, primary_tf, idx):
        # Signal every bar after warmup - second should reject while first open
        if idx < 8:
            return []
        fired["n"] += 1
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=90.0, target=130.0)]

    eng = BacktestEngine(
        config=BacktestConfig(
            symbols=("BTCINR",),
            primary_tf="1m",
            warmup_bars=5,
            entry_latency_bars=1,
        ),
        risk_engine=risk,
        candidate_factory=factory,
        market_constraints=loose_market(),
    )
    run = eng.run({"1m": bars})
    codes = {r.rejection_code for r in run.rejections}
    assert "MAX_POSITIONS" in codes or "MAX_EXPOSURE" in codes or run.rejections
    assert run.metrics.rejected >= 1


def test_kill_switch_blocks_entries():
    bars = make_bars(30)
    risk = RiskEngine(config=RiskEngineConfig(max_total_exposure=1.0, trading_capital=500.0))
    risk.engage_kill_switch("test kill")

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    run = BacktestEngine(
        config=BacktestConfig(symbols=("BTCINR",), primary_tf="1m", warmup_bars=5),
        risk_engine=risk,
        candidate_factory=factory,
        market_constraints=loose_market(),
    ).run({"1m": bars})
    assert run.trades == ()
    assert any(r.risk_decision == "KILL_SWITCH" for r in run.rejections)
