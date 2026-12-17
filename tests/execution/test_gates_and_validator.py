"""Gate evaluation + ExecutionValidator tests."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.execution.gates import LiveGateSnapshot, evaluate_live_gates
from trading_bot.execution.live_authorization import LiveAuthState
from trading_bot.execution.validator import (
    ExecutionValidationError,
    ExecutionValidator,
)
from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState
from trading_bot.risk.state import MarketConstraints
from trading_bot.types import Mode


def test_all_gates_pass():
    snap = LiveGateSnapshot(
        mode=Mode.LIVE_TINY,
        enable_live_orders=True,
        credentials_present=True,
        live_execution_env="mock_test",
        risk_approved=True,
        market_data_fresh=True,
        reconciliation_healthy=True,
        equity_known=True,
        candidate_age_sec=10,
        max_candidate_age_sec=120,
        execution_params_valid=True,
        exchange_constraints_ok=True,
        live_auth_state=LiveAuthState.AUTHORIZED,
        tiny_checklist_valid=True,
        order_notional_inr=80.0,
    )
    ev = evaluate_live_gates(snap)
    assert ev.allowed is True
    assert ev.failed == ()


def test_any_gate_fail_closed():
    snap = LiveGateSnapshot(
        mode=Mode.LIVE,
        enable_live_orders=True,
        credentials_present=True,
        live_execution_env="mock_test",
        risk_approved=True,
        kill_engaged=True,
        market_data_fresh=True,
        reconciliation_healthy=True,
        equity_known=True,
        execution_params_valid=True,
        exchange_constraints_ok=True,
        live_auth_state=LiveAuthState.AUTHORIZED,
        allow_full_live=True,
    )
    ev = evaluate_live_gates(snap)
    assert ev.allowed is False
    assert "kill_switch_inactive" in ev.failed


def test_paper_mode_fails_gate():
    snap = LiveGateSnapshot(
        mode=Mode.PAPER,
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
    )
    assert evaluate_live_gates(snap).allowed is False


def test_validator_rejects_non_approved(live_settings, authorized_auth, approved_decision):
    rejected = RiskDecision.reject(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.RISK_TOO_HIGH,
        reason="too high",
        symbol="BTCINR",
    )
    v = ExecutionValidator(live_execution_env="mock_test")
    result = v.validate(
        settings=live_settings,
        decision=rejected,
        client_order_id="live_abc",
        symbol="BTCINR",
        side="buy",
        qty=0.001,
        price=80_000,
        credentials_present=True,
        live_auth=authorized_auth,
        market=MarketConstraints(min_qty=0.0001, min_notional=50, known=True),
    )
    assert result.ok is False
    with pytest.raises(ExecutionValidationError):
        result.raise_if_invalid()


def test_validator_stale_candidate(live_settings, authorized_auth, approved_decision):
    v = ExecutionValidator(live_execution_env="mock_test", max_candidate_age_sec=30)
    result = v.validate(
        settings=live_settings,
        decision=approved_decision,
        client_order_id="live_abc",
        symbol="BTCINR",
        side="buy",
        qty=0.001,
        price=80_000,
        candidate_age_sec=999,
        credentials_present=True,
        live_auth=authorized_auth,
        market=MarketConstraints(min_qty=0.0001, min_notional=50, known=True),
        reconciliation_healthy=True,
        market_data_fresh=True,
        equity_known=True,
    )
    assert result.ok is False
