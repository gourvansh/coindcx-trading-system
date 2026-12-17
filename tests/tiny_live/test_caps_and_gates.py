"""LIVE_TINY caps + gate wiring - MockExchange only."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.execution.gates import LiveGateSnapshot, evaluate_live_gates
from trading_bot.execution.live_authorization import LiveAuthState
from trading_bot.execution.models import LiveOrderStatus
from trading_bot.execution.tiny_live_checklist import TinyLiveChecklist
from trading_bot.execution.validator import (
    ExecutionValidationError,
    LiveTradingDisabledError,
    live_orders_allowed,
)
from trading_bot.risk.decision import RiskDecision
from trading_bot.types import Mode

from tests.execution.conftest import make_broker


def _base_snap(**kwargs):
    base = dict(
        mode=Mode.LIVE_TINY,
        enable_live_orders=True,
        credentials_present=True,
        live_execution_env="mock_test",
        risk_approved=True,
        market_data_fresh=True,
        reconciliation_healthy=True,
        equity_known=True,
        candidate_age_sec=5,
        max_candidate_age_sec=120,
        execution_params_valid=True,
        exchange_constraints_ok=True,
        live_auth_state=LiveAuthState.AUTHORIZED,
        tiny_checklist_valid=True,
        order_notional_inr=80.0,
    )
    base.update(kwargs)
    return LiveGateSnapshot(**base)


def test_checklist_gate_blocks_when_invalid():
    ev = evaluate_live_gates(_base_snap(tiny_checklist_valid=False))
    assert ev.allowed is False
    assert "tiny_live_checklist_valid" in ev.failed


def test_over_max_order_notional_rejects():
    ev = evaluate_live_gates(_base_snap(order_notional_inr=150.0, max_order_notional_inr=100.0))
    assert ev.allowed is False
    assert "tiny_max_order_notional" in ev.failed


def test_within_caps_gates_pass():
    ev = evaluate_live_gates(_base_snap(order_notional_inr=80.0))
    assert ev.allowed is True


def test_mode_live_requires_allow_full_live():
    ev = evaluate_live_gates(
        LiveGateSnapshot(
            mode=Mode.LIVE,
            enable_live_orders=True,
            credentials_present=True,
            live_execution_env="mock_test",
            risk_approved=True,
            market_data_fresh=True,
            reconciliation_healthy=True,
            equity_known=True,
            execution_params_valid=True,
            exchange_constraints_ok=True,
            live_auth_state=LiveAuthState.AUTHORIZED,
            allow_full_live=False,
            tiny_checklist_valid=True,  # must NOT unlock full LIVE alone
        )
    )
    assert ev.allowed is False
    assert "allow_full_live" in ev.failed


def test_mock_submit_ok_within_caps(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision, valid_tiny_checklist
):
    broker = make_broker(
        live_settings, mock_exchange, authorized_auth, tiny_checklist=valid_tiny_checklist
    )
    rec = broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert rec.status is LiveOrderStatus.FILLED
    assert mock_exchange.create_calls == 1
    assert broker.tiny_usage.daily_orders == 1


def test_over_cap_submit_rejects(
    live_settings, mock_exchange, authorized_auth, candidate, valid_tiny_checklist
):
    # Blow max order notional
    decision = RiskDecision.approve(
        symbol=candidate.symbol,
        candidate_ref="cand-over",
        approved_qty=0.01,
        requested_qty=0.01,
        entry_ref=float(candidate.entry_ref),
        stop_ref=float(candidate.invalidation_ref),
        target_ref=float(candidate.target_ref),
        risk_amount=10.0,
        risk_pct=0.02,
        notional=float(0.01) * float(candidate.entry_ref),  # 800 INR
        remaining_exposure=100.0,
        expected_rr=2.0,
        expected_net_edge_r=0.5,
        stop_distance=1000.0,
        equity=1000.0,
        trading_equity=500.0,
        protected_floor=500.0,
        operational_floor=525.0,
        hwm=1000.0,
        current_exposure=0.0,
        reservation_id="res-over",
    )
    broker = make_broker(
        live_settings, mock_exchange, authorized_auth, tiny_checklist=valid_tiny_checklist
    )
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, decision, candidate_age_sec=5)
    assert mock_exchange.create_calls == 0


def test_dual_enable_missing_blocks(paper_settings):
    assert live_orders_allowed(paper_settings) is False
    s = Settings(MODE=Mode.LIVE_TINY, ENABLE_LIVE_ORDERS=False)
    assert live_orders_allowed(s) is False


def test_auth_not_authorized_blocks(
    live_settings, mock_exchange, candidate, approved_decision, valid_tiny_checklist
):
    from trading_bot.execution.live_authorization import LiveAuthorization

    broker = make_broker(
        live_settings,
        mock_exchange,
        LiveAuthorization(),
        tiny_checklist=valid_tiny_checklist,
    )
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert mock_exchange.create_calls == 0


def test_checklist_missing_blocks_submit(
    live_settings, mock_exchange, authorized_auth, candidate, approved_decision
):
    broker = make_broker(
        live_settings,
        mock_exchange,
        authorized_auth,
        tiny_checklist=TinyLiveChecklist(),  # incomplete
    )
    with pytest.raises(ExecutionValidationError):
        broker.submit_from_risk(candidate, approved_decision, candidate_age_sec=5)
    assert mock_exchange.create_calls == 0


def test_defaults_create_order_blocked():
    from trading_bot.exchange.orders import create_order

    with pytest.raises(LiveTradingDisabledError):
        create_order(symbol="BTCINR", side="buy", quantity=1)


def test_build_live_broker_refuses_full_live_without_flag(mock_exchange, authorized_auth):
    from trading_bot.execution.broker_factory import build_live_broker

    settings = Settings(
        MODE=Mode.LIVE,
        ENABLE_LIVE_ORDERS=True,
        LIVE_EXECUTION_ENV="mock_test",
        ALLOW_FULL_LIVE=False,
    )
    with pytest.raises(LiveTradingDisabledError, match="ALLOW_FULL_LIVE"):
        build_live_broker(
            exchange=mock_exchange, settings=settings, authorization=authorized_auth
        )
