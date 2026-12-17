"""Shared fixtures for Phase 13/15 execution tests (mock exchange only)."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.execution.live_authorization import (
    AUTHORIZE_CONFIRMATION,
    LiveAuthorization,
)
from trading_bot.execution.live_broker import CoinDCXLiveBroker, LiveBrokerConfig
from trading_bot.execution.mock_exchange import MockExchange, MockScenario
from trading_bot.execution.reconcile import Reconciler
from trading_bot.execution.tiny_live_checklist import (
    TINY_LIVE_CONFIRMATION,
    TinyLiveChecklist,
    all_items_acked,
)
from trading_bot.risk.decision import RiskDecision
from trading_bot.risk.state import MarketConstraints
from trading_bot.strategies.base import (
    SignalCandidate,
    SignalDirection,
    SignalStatus,
)
from trading_bot.types import Mode

# Synthetic INR price sized so qty*price stays within LIVE_TINY max order (₹100).
_TINY_PRICE = 80_000.0
_TINY_QTY = 0.001  # notional = ₹80


@pytest.fixture
def live_settings() -> Settings:
    return Settings(
        MODE=Mode.LIVE_TINY,
        ENABLE_LIVE_ORDERS=True,
        LIVE_EXECUTION_ENV="mock_test",
        MAX_CANDIDATE_AGE_SEC=120,
        COINDCX_API_KEY="test_key_not_real",
        COINDCX_API_SECRET="test_secret_not_real",
        LIVE_TINY_MAX_ORDER_NOTIONAL_INR=100.0,
        LIVE_TINY_MAX_OPEN_NOTIONAL_INR=200.0,
        LIVE_TINY_MAX_DAILY_NOTIONAL_INR=500.0,
        LIVE_TINY_MAX_ORDERS_PER_DAY=10,
        ALLOW_FULL_LIVE=False,
    )


@pytest.fixture
def paper_settings() -> Settings:
    return Settings(MODE=Mode.PAPER, ENABLE_LIVE_ORDERS=False)


@pytest.fixture
def mock_exchange() -> MockExchange:
    return MockExchange(default_scenario=MockScenario.FULL_FILL)


@pytest.fixture
def armed_auth() -> LiveAuthorization:
    auth = LiveAuthorization(ttl_sec=900)
    auth.arm(
        operator_id="operator_alice",
        reason="phase13_unit_test_arming",
        authenticated=True,
    )
    return auth


@pytest.fixture
def authorized_auth(armed_auth: LiveAuthorization) -> LiveAuthorization:
    armed_auth.authorize(
        operator_id="operator_alice",
        confirmation=AUTHORIZE_CONFIRMATION,
        authenticated=True,
    )
    return armed_auth


@pytest.fixture
def valid_tiny_checklist() -> TinyLiveChecklist:
    cl = TinyLiveChecklist(ttl_hours=8.0)
    cl.acknowledge_checklist(
        operator_id="operator_alice",
        confirmation=TINY_LIVE_CONFIRMATION,
        items=all_items_acked(True),
        live_execution_env="mock_test",
        authenticated=True,
    )
    return cl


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
        entry_ref=_TINY_PRICE,
        invalidation_ref=_TINY_PRICE * 0.98,
        target_ref=_TINY_PRICE * 1.04,
    )


@pytest.fixture
def approved_decision(candidate: SignalCandidate) -> RiskDecision:
    notion = float(_TINY_QTY) * float(candidate.entry_ref)
    return RiskDecision.approve(
        symbol=candidate.symbol,
        candidate_ref="cand-1",
        approved_qty=_TINY_QTY,
        requested_qty=_TINY_QTY,
        entry_ref=float(candidate.entry_ref),
        stop_ref=float(candidate.invalidation_ref),
        target_ref=float(candidate.target_ref),
        risk_amount=1.6,
        risk_pct=0.005,
        notional=notion,
        remaining_exposure=400.0,
        expected_rr=2.0,
        expected_net_edge_r=0.5,
        stop_distance=float(candidate.entry_ref) - float(candidate.invalidation_ref),
        equity=1000.0,
        trading_equity=500.0,
        protected_floor=500.0,
        operational_floor=525.0,
        hwm=1000.0,
        current_exposure=0.0,
        reservation_id="res-1",
    )


def make_broker(
    settings: Settings,
    exchange: MockExchange,
    auth: LiveAuthorization,
    *,
    tiny_checklist: TinyLiveChecklist | None = None,
    **kwargs,
) -> CoinDCXLiveBroker:
    reconciler = Reconciler()
    reconciler.mark_healthy()
    checklist = tiny_checklist
    if checklist is None and settings.MODE in (Mode.LIVE_TINY, Mode.LIVE):
        # Default happy-path checklist for LIVE_TINY broker tests.
        checklist = TinyLiveChecklist(ttl_hours=8.0)
        checklist.acknowledge_checklist(
            operator_id="operator_alice",
            confirmation=TINY_LIVE_CONFIRMATION,
            items=all_items_acked(True),
            live_execution_env=str(settings.LIVE_EXECUTION_ENV or "mock_test"),
            authenticated=True,
        )
    return CoinDCXLiveBroker(
        exchange=exchange,
        settings=settings,
        authorization=auth,
        tiny_checklist=checklist or TinyLiveChecklist(),
        config=LiveBrokerConfig(
            mode=settings.MODE if isinstance(settings.MODE, Mode) else Mode.parse(settings.MODE),
            live_execution_env=str(settings.LIVE_EXECUTION_ENV),
            max_candidate_age_sec=float(settings.MAX_CANDIDATE_AGE_SEC),
        ),
        reconciler=reconciler,
        credentials_present=True,
        market_data_fresh=True,
        equity_known=True,
        available_balance=100_000.0,
        market_constraints=MarketConstraints(
            min_qty=0.0001, min_notional=50.0, qty_step=0.0, known=True
        ),
        **kwargs,
    )
