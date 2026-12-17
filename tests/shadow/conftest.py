"""Fixtures for Phase 14 shadow-live tests."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.execution.mock_exchange import MockExchange, MockScenario
from trading_bot.execution.shadow_models import MarketSnapshot
from trading_bot.risk.decision import RiskDecision
from trading_bot.strategies.base import (
    SignalCandidate,
    SignalDirection,
    SignalStatus,
)
from trading_bot.types import Mode


@pytest.fixture
def paper_settings() -> Settings:
    return Settings(MODE=Mode.PAPER, ENABLE_LIVE_ORDERS=False)


@pytest.fixture
def shadow_settings() -> Settings:
    return Settings(MODE=Mode.SHADOW_LIVE, ENABLE_LIVE_ORDERS=False)


@pytest.fixture
def live_settings() -> Settings:
    return Settings(
        MODE=Mode.LIVE_TINY,
        ENABLE_LIVE_ORDERS=True,
        LIVE_EXECUTION_ENV="mock_test",
        MAX_CANDIDATE_AGE_SEC=120,
        COINDCX_API_KEY="test_key_not_real",
        COINDCX_API_SECRET="test_secret_not_real",
    )


@pytest.fixture
def mock_exchange() -> MockExchange:
    return MockExchange(default_scenario=MockScenario.FULL_FILL)


@pytest.fixture
def candidate() -> SignalCandidate:
    return SignalCandidate(
        symbol="BTCINR",
        timeframe="5m",
        timestamp=1_700_000_000_000,
        strategy_name="trend_following",
        strategy_version="1.0.0",
        regime="TREND",
        direction=SignalDirection.LONG,
        status=SignalStatus.SIGNAL,
        entry_ref=5_000_000.0,
        invalidation_ref=4_900_000.0,
        target_ref=5_200_000.0,
    )


@pytest.fixture
def approved_decision(candidate: SignalCandidate) -> RiskDecision:
    return RiskDecision.approve(
        symbol=candidate.symbol,
        candidate_ref="cand-1",
        approved_qty=0.001,
        requested_qty=0.001,
        entry_ref=float(candidate.entry_ref),
        stop_ref=float(candidate.invalidation_ref),
        target_ref=float(candidate.target_ref),
        risk_amount=100.0,
        risk_pct=0.005,
        notional=5000.0,
        remaining_exposure=400.0,
        expected_rr=2.0,
        expected_net_edge_r=0.5,
        stop_distance=100_000.0,
        equity=1000.0,
        trading_equity=500.0,
        protected_floor=500.0,
        operational_floor=525.0,
        hwm=1000.0,
        current_exposure=0.0,
        reservation_id="res-1",
    )


@pytest.fixture
def fillable_market(candidate: SignalCandidate) -> MarketSnapshot:
    """Ask low enough that ask*(1+model_slip) stays <= limit entry."""
    entry = float(candidate.entry_ref)
    ask = entry / 1.0005 - 1.0
    return MarketSnapshot(
        symbol=candidate.symbol,
        bid=ask - 500.0,
        ask=ask,
        mid=ask - 250.0,
        last=ask,
        bid_qty=10.0,
        ask_qty=10.0,
        source="synthetic",
    )
