"""Backtest costs stay aligned with Phase 7 CostModel."""

from __future__ import annotations

from trading_bot.backtesting.costs import BacktestCostModel, DEFAULT_BACKTEST_COST_MODEL
from trading_bot.risk.costs import DEFAULT_COST_MODEL


def test_default_rates_match_phase7():
    assert DEFAULT_BACKTEST_COST_MODEL.fee_rate_per_side == DEFAULT_COST_MODEL.fee_rate_per_side
    assert (
        DEFAULT_BACKTEST_COST_MODEL.slippage_rate_per_side
        == DEFAULT_COST_MODEL.slippage_rate_per_side
    )


def test_entry_slippage_is_adverse():
    cm = BacktestCostModel(fee_rate_per_side=0.001, slippage_rate_per_side=0.001)
    fill_l, fee_l, slip_l = cm.entry_fill(100.0, 2.0, is_long=True)
    fill_s, fee_s, slip_s = cm.entry_fill(100.0, 2.0, is_long=False)
    assert fill_l > 100.0
    assert fill_s < 100.0
    assert fee_l > 0 and slip_l > 0
    assert fee_s > 0 and slip_s > 0


def test_roundtrip_breakdown():
    cm = DEFAULT_BACKTEST_COST_MODEL
    bd = cm.build_breakdown(
        entry_fee=1.0, exit_fee=1.1, entry_slippage=0.5, exit_slippage=0.6
    )
    d = bd.to_dict()
    assert d["total_fees"] == 2.1
    assert d["total_slippage"] == 1.1
    assert d["total_costs"] == 3.2
