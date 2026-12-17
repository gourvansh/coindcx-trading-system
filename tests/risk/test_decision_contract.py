"""RiskDecision contract invariants."""

from __future__ import annotations

import pytest

from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState


def test_approve_requires_no_code() -> None:
    d = RiskDecision.approve(
        symbol="BTCINR",
        candidate_ref="c1",
        approved_qty=1.0,
        requested_qty=1.0,
        entry_ref=100.0,
        stop_ref=99.0,
        target_ref=103.0,
        risk_amount=1.0,
        risk_pct=0.005,
        notional=100.0,
        remaining_exposure=150.0,
        expected_rr=2.0,
        expected_net_edge_r=1.0,
        stop_distance=1.0,
        equity=1000.0,
        trading_equity=500.0,
        protected_floor=500.0,
        operational_floor=525.0,
        hwm=1000.0,
        current_exposure=0.0,
    )
    assert d.approved is True
    assert d.state is RiskDecisionState.APPROVED
    assert d.rejection_code is None
    assert d.code is None


def test_reject_requires_code_and_not_approved() -> None:
    d = RiskDecision.reject(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.RISK_TOO_HIGH,
        reason="too high",
    )
    assert d.approved is False
    assert d.approved_qty == 0.0
    assert d.rejection_code is RejectionCode.RISK_TOO_HIGH
    assert d.code == "RISK_TOO_HIGH"


def test_reject_promotes_kill_and_data_states() -> None:
    k = RiskDecision.reject(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.KILL_SWITCH_ACTIVE,
        reason="kill",
    )
    assert k.state is RiskDecisionState.KILL_SWITCH
    u = RiskDecision.reject(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.STALE_DATA,
        reason="stale",
    )
    assert u.state is RiskDecisionState.DATA_UNSAFE


def test_invariant_approved_with_code_raises() -> None:
    with pytest.raises(ValueError):
        RiskDecision(
            state=RiskDecisionState.APPROVED,
            approved=True,
            rejection_code=RejectionCode.RISK_TOO_HIGH,
        )
