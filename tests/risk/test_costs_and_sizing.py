"""Cost model + sizing helpers."""

from __future__ import annotations

from pytest import approx

from trading_bot.risk.costs import CostModel
from trading_bot.risk.sizing import (
    modeled_risk_for_qty,
    qty_from_risk,
    risk_amount_from_equity,
    stop_distance,
)


def test_sizing_formula() -> None:
    # trading_equity 500, 0.5% → 2.5 risk; stop 1 → qty 2.5
    assert risk_amount_from_equity(500.0, 0.005) == 2.5
    assert stop_distance(100.0, 99.0) == 1.0
    assert qty_from_risk(2.5, 100.0, 99.0) == 2.5
    assert modeled_risk_for_qty(2.5, 100.0, 99.0) == 2.5


def test_qty_zero_on_invalid_stop() -> None:
    assert qty_from_risk(2.5, 100.0, 100.0) == 0.0


def test_rr_and_net_edge() -> None:
    cm = CostModel(fee_rate_per_side=0.0, slippage_rate_per_side=0.0)
    dist, gross, rr, edge = cm.evaluate_rr_and_edge(entry=100.0, stop=99.0, target=103.0)
    assert dist == 1.0
    assert gross == 3.0
    assert rr == 3.0
    assert edge == 2.0


def test_costs_reduce_rr() -> None:
    cm = CostModel(fee_rate_per_side=0.001, slippage_rate_per_side=0.0)
    _d, _g, rr, edge = cm.evaluate_rr_and_edge(entry=100.0, stop=99.0, target=103.0)
    # cost_per_unit = 100*0.001 + 103*0.001 = 0.203; cost_r=0.203
    assert rr == approx(3.0 - 0.203)
    assert edge == approx(rr - 1.0)
