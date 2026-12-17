"""Shared fixtures for Phase 7 risk engine tests."""

from __future__ import annotations

import pytest

from trading_bot.risk.costs import CostModel
from trading_bot.risk.engine import RiskEngine, RiskEngineConfig
from trading_bot.risk.state import (
    CapitalRuntimeState,
    DataQualityState,
    MarketConstraints,
    PortfolioState,
)
from tests.risk.helpers import make_candidate


@pytest.fixture
def cost_model() -> CostModel:
    return CostModel(fee_rate_per_side=0.0005, slippage_rate_per_side=0.0002)


@pytest.fixture
def engine(cost_model: CostModel) -> RiskEngine:
    return RiskEngine(
        config=RiskEngineConfig(),
        cost_model=cost_model,
    )


@pytest.fixture
def capital_ok() -> CapitalRuntimeState:
    return CapitalRuntimeState(
        equity=1000.0,
        trading_capital=500.0,
        protected_floor=500.0,
        floor_buffer=25.0,
        hwm=1000.0,
        baseline_equity=1000.0,
        consecutive_losses=0,
    )


@pytest.fixture
def portfolio_empty() -> PortfolioState:
    return PortfolioState(positions=())


@pytest.fixture
def market_loose() -> MarketConstraints:
    return MarketConstraints(min_qty=0.0, min_notional=0.0, qty_step=0.0, known=True)


@pytest.fixture
def data_ok() -> DataQualityState:
    return DataQualityState()


@pytest.fixture
def candidate():
    return make_candidate()
