"""Live broker path - mock exchange only; never hits CoinDCX production."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.execution.broker_factory import select_broker_kind
from trading_bot.execution.idempotency import live_order_id_from_candidate
from trading_bot.execution.live_authorization import LiveAuthState
from trading_bot.execution.models import LiveOrderStatus
from trading_bot.execution.mock_exchange import MockScenario
from trading_bot.execution.validator import (
    ExecutionValidationError,
    LiveTradingDisabledError,
    live_orders_allowed,
)
from trading_bot.exchange.orders import create_order
from trading_bot.exchange.coindcx_client import CoinDCXClient
from trading_bot.types import Mode

from tests.execution.conftest import make_broker


def test_paper_selects_paper_only(paper_settings):
    assert select_broker_kind(paper_settings) == "paper"
    assert live_orders_allowed(paper_settings) is False


def test_paper_never_hits_live_http(paper_settings, mock_exchange, authorized_auth, candidate, approved_decision):
    # Factory refuses building live broker under PAPER
    from trading_bot.execution.broker_factory import build_live_broker

    with pytest.raises(LiveTradingDisabledError):
        build_live_broker(
            exchange=mock_exchange, settings=paper_settings, authorization=authorized_auth
        )
    # Even a mis-constructed live broker refuses PAPER submit
    broker = make_broker(paper_settings, mock_exchange, authorized_auth)
    with pytest.raises(LiveTradingDisabledError):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert mock_exchange.create_calls == 0


def test_live_without_auth_blocked(live_settings, mock_exchange, candidate, approved_decision):
    from trading_bot.execution.live_authorization import LiveAuthorization

    broker = make_broker(live_settings, mock_exchange, LiveAuthorization())
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)


def test_live_all_gates_mock_fill(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision
):
    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    rec = broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert rec.status is LiveOrderStatus.FILLED
    assert rec.filled_qty == pytest.approx(0.001)  # tiny-live sized fixture
    assert rec.filled_qty == rec.requested_qty
    assert mock_exchange.create_calls == 1
    # idempotent second submit
    rec2 = broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert rec2.client_order_id == rec.client_order_id
    assert mock_exchange.create_calls == 1


def test_risk_rejection_never_reaches_exchange(
    live_settings, mock_exchange, authorized_auth, candidate
):
    from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState

    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    rejected = RiskDecision.reject(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.RR_TOO_LOW,
        reason="rr",
        symbol="BTCINR",
    )
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, rejected, candidate_age_sec=5)
    assert mock_exchange.create_calls == 0


def test_kill_switch_blocks_and_revokes_auth(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision
):
    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    broker.on_kill_engaged("test_kill")
    assert authorized_auth.state is LiveAuthState.REVOKED
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert mock_exchange.create_calls == 0


def test_partial_fill_tracks_filled_qty(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision
):
    cid = live_order_id_from_candidate(candidate)
    mock_exchange.set_scenario(cid, MockScenario.PARTIAL_FILL)
    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    rec = broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert rec.status is LiveOrderStatus.PARTIAL
    assert rec.filled_qty == pytest.approx(0.0005)
    assert rec.remaining_qty == pytest.approx(0.0005)


def test_reject_scenario(live_settings, mock_exchange, authorized_auth, candidate, approved_decision):
    cid = live_order_id_from_candidate(candidate)
    mock_exchange.set_scenario(cid, MockScenario.REJECT)
    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    rec = broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert rec.status is LiveOrderStatus.REJECTED


def test_network_fail_no_paper_downgrade(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision
):
    cid = live_order_id_from_candidate(candidate)
    mock_exchange.set_scenario(cid, MockScenario.NETWORK_FAIL)
    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    with pytest.raises(LiveTradingDisabledError, match="no paper downgrade"):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)


def test_module_create_order_still_blocked():
    with pytest.raises(LiveTradingDisabledError):
        create_order(symbol="BTCINR", side="buy", quantity=1)


def test_client_default_create_still_blocked():
    client = CoinDCXClient(api_key="k", api_secret="s", allow_order_writes=False)
    try:
        with pytest.raises(LiveTradingDisabledError):
            client.create_order(
                side="buy",
                order_type="limit_order",
                market="BTCINR",
                total_quantity=0.001,
                price_per_unit=1.0,
            )
    finally:
        client.close()


def test_defaults_still_paper():
    s = Settings()
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert s.LIVE_EXECUTION_ENV == ""
    assert live_orders_allowed(s) is False


def test_live_without_credentials_blocked(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision
):
    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    broker.credentials_present = False
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)


def test_reconcile_mismatch_blocks(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision
):
    broker = make_broker(live_settings, mock_exchange, authorized_auth)
    broker.reconciler.mark_unhealthy("startup_mismatch")
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
