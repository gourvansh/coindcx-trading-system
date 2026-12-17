"""Loss limits, R:R / net edge, min-order overrisk, rounding, invalid stop."""

from __future__ import annotations

import pytest

from trading_bot.risk.costs import CostModel
from trading_bot.risk.decision import RejectionCode, RiskDecisionState
from trading_bot.risk.engine import RiskEngine, RiskEngineConfig
from trading_bot.risk.state import (
    CapitalRuntimeState,
    DataQualityState,
    MarketConstraints,
    PortfolioState,
)
from trading_bot.strategies.base import SignalStatus
from tests.risk.helpers import make_candidate


def _eval(engine, candidate=None, capital=None, market=None, data=None):
    return engine.evaluate(
        candidate or make_candidate(),
        portfolio=PortfolioState(),
        capital=capital
        or CapitalRuntimeState(equity=1000.0, hwm=1000.0, baseline_equity=1000.0),
        market=market or MarketConstraints(),
        data_quality=data or DataQualityState(),
    )


def test_daily_weekly_consecutive(engine: RiskEngine) -> None:
    c = CapitalRuntimeState(
        equity=1000.0,
        hwm=1000.0,
        daily_realized_pnl=-10.0,  # 10/500 = 2%
        trading_capital=500.0,
    )
    d = _eval(engine, capital=c)
    assert d.rejection_code is RejectionCode.DAILY_LOSS_LIMIT

    c2 = CapitalRuntimeState(
        equity=1000.0,
        hwm=1000.0,
        weekly_realized_pnl=-25.0,  # 5%
        trading_capital=500.0,
    )
    d2 = _eval(engine, capital=c2)
    assert d2.rejection_code is RejectionCode.WEEKLY_LOSS_LIMIT

    c3 = CapitalRuntimeState(equity=1000.0, hwm=1000.0, consecutive_losses=3)
    d3 = _eval(engine, capital=c3)
    assert d3.rejection_code is RejectionCode.CONSECUTIVE_LOSSES
    # Resume path: reduce streak (human review) - no size increase
    c3.consecutive_losses = 0
    d4 = _eval(engine, capital=c3)
    assert d4.approved is True


def test_rr_too_low(engine: RiskEngine) -> None:
    # target close → low RR
    cand = make_candidate(entry=100.0, stop=99.0, target=100.5)  # gross RR 0.5
    d = _eval(engine, candidate=cand)
    assert d.rejection_code is RejectionCode.RR_TOO_LOW


def test_net_edge_boundary() -> None:
    # Zero costs, target such that rr_after=1.2 → edge=0.2 exactly → pass
    engine = RiskEngine(
        config=RiskEngineConfig(min_rr_after_costs=1.0, min_net_edge_r=0.2),
        cost_model=CostModel(0.0, 0.0),
    )
    cand = make_candidate(entry=100.0, stop=99.0, target=101.2)
    d = _eval(engine, candidate=cand)
    assert d.approved is True
    assert d.expected_net_edge_r == pytest.approx(0.2)

    cand2 = make_candidate(entry=100.0, stop=99.0, target=101.19)
    d2 = _eval(engine, candidate=cand2)
    assert d2.rejection_code is RejectionCode.NET_EDGE_TOO_LOW


def test_invalid_stop_and_missing_target(engine: RiskEngine) -> None:
    cand = make_candidate(entry=100.0, stop=100.0, target=103.0)
    d = _eval(engine, candidate=cand)
    assert d.rejection_code is RejectionCode.INVALID_STOP

    cand2 = make_candidate()
    object.__setattr__(cand2, "target_ref", None)
    d2 = _eval(engine, candidate=cand2)
    assert d2.rejection_code is RejectionCode.MISSING_TARGET


def test_not_a_signal(engine: RiskEngine) -> None:
    cand = make_candidate(status=SignalStatus.NO_SIGNAL)
    d = _eval(engine, candidate=cand)
    assert d.rejection_code is RejectionCode.NOT_A_SIGNAL


def test_min_order_overrisk(engine: RiskEngine) -> None:
    # allowed risk = 2.5; min_qty large → risk = min_qty * stop_dist >> 2.5
    market = MarketConstraints(min_qty=100.0, min_notional=0.0, known=True)
    d = _eval(engine, market=market)
    assert d.rejection_code is RejectionCode.MIN_ORDER_OVERRISK
    assert d.approved_qty == 0.0


def test_min_notional_overrisk(engine: RiskEngine) -> None:
    market = MarketConstraints(min_qty=0.0, min_notional=10_000.0, known=True)
    d = _eval(engine, market=market)
    assert d.rejection_code is RejectionCode.MIN_ORDER_OVERRISK


def test_rounding_never_approves_zero(engine: RiskEngine) -> None:
    # Tiny trading equity → tiny qty; large step floors to 0
    capital = CapitalRuntimeState(
        equity=500.1,  # trading_equity=0.1; risk=0.0005; qty=0.0005
        protected_floor=500.0,
        floor_buffer=0.0,
        hwm=500.1,
        baseline_equity=500.1,
    )
    # equity 500.1 with buffer 0 → above protected; operational=500 → ok
    market = MarketConstraints(qty_step=1.0, known=True)
    d = _eval(engine, capital=capital, market=market)
    assert d.approved is False
    assert d.rejection_code is RejectionCode.ROUNDING_REJECT
    assert d.approved_qty == 0.0


def test_fees_slippage_affect_boundary() -> None:
    # High costs push RR below 1.5
    engine = RiskEngine(
        config=RiskEngineConfig(min_rr_after_costs=1.5, min_net_edge_r=0.0),
        cost_model=CostModel(fee_rate_per_side=0.01, slippage_rate_per_side=0.01),
    )
    # gross RR=2; heavy costs
    cand = make_candidate(entry=100.0, stop=99.0, target=102.0)
    d = _eval(engine, candidate=cand)
    assert d.rejection_code is RejectionCode.RR_TOO_LOW
