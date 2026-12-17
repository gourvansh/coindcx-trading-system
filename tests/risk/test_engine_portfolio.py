"""Portfolio limits, exposure, concurrent reservation."""

from __future__ import annotations

import threading

import pytest

from trading_bot.risk.decision import RejectionCode, RiskDecisionState
from trading_bot.risk.engine import RiskEngine
from trading_bot.risk.state import (
    CapitalRuntimeState,
    DataQualityState,
    MarketConstraints,
    OpenPosition,
    PortfolioState,
)
from tests.risk.helpers import make_candidate


def _base(engine, portfolio, capital=None, market=None, reserve=True):
    return engine.evaluate(
        make_candidate(),
        portfolio=portfolio,
        capital=capital
        or CapitalRuntimeState(equity=1000.0, hwm=1000.0, baseline_equity=1000.0),
        market=market or MarketConstraints(),
        data_quality=DataQualityState(),
        reserve=reserve,
    )


def test_zero_one_two_positions(engine: RiskEngine) -> None:
    # Wider stop → smaller notional so exposure does not mask position-count checks
    from tests.risk.helpers import make_candidate

    def eval_pos(portfolio):
        return engine.evaluate(
            make_candidate(entry=100.0, stop=90.0, target=130.0),  # qty≈0.25, notional≈25
            portfolio=portfolio,
            capital=CapitalRuntimeState(equity=1000.0, hwm=1000.0, baseline_equity=1000.0),
            market=MarketConstraints(),
            data_quality=DataQualityState(),
        )

    d0 = eval_pos(PortfolioState())
    assert d0.approved is True, d0.rejection_code
    engine.release_reservation(d0)

    pos1 = PortfolioState(
        positions=(OpenPosition("ETHINR", 0.1, 10.0, 1.0),)
    )
    d1 = eval_pos(pos1)
    assert d1.approved is True, d1.rejection_code
    engine.release_reservation(d1)

    pos2 = PortfolioState(
        positions=(
            OpenPosition("ETHINR", 0.1, 10.0, 1.0),
            OpenPosition("SOLINR", 0.1, 10.0, 1.0),
        )
    )
    d2 = eval_pos(pos2)
    assert d2.rejection_code is RejectionCode.MAX_POSITIONS


def test_max_exposure(engine: RiskEngine) -> None:
    # max exposure = 0.5 * 500 = 250
    pos = PortfolioState(
        positions=(OpenPosition("ETHINR", 1.0, 200.0, 200.0),)
    )
    # candidate notional ≈ 2.5 * 100 = 250 → total 450 > 250
    d = _base(engine, pos)
    assert d.rejection_code in (
        RejectionCode.MAX_EXPOSURE,
        RejectionCode.EXPOSURE_RESERVATION_CONFLICT,
    )


def test_concurrent_candidates_serialized(engine: RiskEngine) -> None:
    """Two threads cannot both reserve past max exposure/positions."""
    capital = CapitalRuntimeState(equity=1000.0, hwm=1000.0)
    market = MarketConstraints()
    data = DataQualityState()
    results: list = []
    barrier = threading.Barrier(2)

    def worker(sym: str) -> None:
        barrier.wait()
        d = engine.evaluate(
            make_candidate(symbol=sym),
            portfolio=PortfolioState(),
            capital=capital,
            market=market,
            data_quality=data,
            reserve=True,
        )
        results.append(d)

    # Max positions=2, empty portfolio - both could pass positions,
    # but push exposure: each notional ~250 with default sizing.
    # Default qty=2.5, notional=250 each → max_exposure=250 → only one fits.
    t1 = threading.Thread(target=worker, args=("BTCINR",))
    t2 = threading.Thread(target=worker, args=("ETHINR",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    approved = [r for r in results if r.approved]
    rejected = [r for r in results if not r.approved]
    assert len(approved) == 1
    assert len(rejected) == 1
    assert rejected[0].rejection_code in (
        RejectionCode.MAX_EXPOSURE,
        RejectionCode.EXPOSURE_RESERVATION_CONFLICT,
        RejectionCode.MAX_POSITIONS,
    )


def test_invalid_position_state(engine: RiskEngine) -> None:
    d = _base(engine, PortfolioState(invalid=True))
    assert d.rejection_code is RejectionCode.INVALID_POSITION_STATE
