"""Metrics + BacktestRun contract."""

from __future__ import annotations

from tests.backtesting.conftest import long_candidate, loose_market, loose_risk_engine, make_bars
from trading_bot.backtesting.engine import BacktestEngine, run_cost_sensitivity
from trading_bot.backtesting.metrics import compute_metrics, regime_attribution
from trading_bot.backtesting.models import BacktestConfig, TradeRecord


def test_metrics_empty_sample_withholds_ratios():
    m = compute_metrics([])
    assert m.executed == 0
    assert m.sharpe_like is None
    assert any("sharpe" in w.lower() or "sortino" in w.lower() for w in m.warnings)


def test_backtest_run_contract_fields():
    bars = make_bars(40)

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    run = BacktestEngine(
        config=BacktestConfig(symbols=("BTCINR",), primary_tf="1m", warmup_bars=5),
        risk_engine=loose_risk_engine(),
        candidate_factory=factory,
        market_constraints=loose_market(),
    ).run({"1m": bars})
    d = run.to_dict()
    for key in (
        "run_id",
        "fingerprint",
        "period_start",
        "period_end",
        "equity_start",
        "equity_end",
        "net_pnl",
        "max_drawdown",
        "metrics",
        "trades",
        "rejections",
        "equity_curve",
        "cost_stats",
        "attributions",
        "warnings",
        "config",
    ):
        assert key in d
    assert d["fingerprint"] == run.fingerprint
    assert isinstance(d["trades"], list)
    buckets = regime_attribution(run.trades)
    assert isinstance(buckets, list)


def test_cost_sensitivity_report_only():
    bars = make_bars(40)

    def factory(available, primary_tf, idx):
        if idx != 10:
            return []
        c = available[primary_tf][-1]
        return [long_candidate(ts=c.open_time, entry=100.0, stop=95.0, target=115.0)]

    eng = BacktestEngine(
        config=BacktestConfig(symbols=("BTCINR",), primary_tf="1m", warmup_bars=5),
        risk_engine=loose_risk_engine(),
        candidate_factory=factory,
        market_constraints=loose_market(),
    )
    summary = run_cost_sensitivity(eng, {"1m": bars})
    assert "baseline_net_pnl" in summary
    assert "higher_fee_net_pnl" in summary
    assert "higher_slippage_net_pnl" in summary
