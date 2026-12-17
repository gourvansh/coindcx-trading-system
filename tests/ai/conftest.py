"""Phase 11 AI advisory fixtures - FakeLLM only, no network."""

from __future__ import annotations

import pytest

from trading_bot.ai.client import FakeLLMClient
from trading_bot.ai.service import AdvisoryService
from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState


@pytest.fixture
def fake_llm() -> FakeLLMClient:
    return FakeLLMClient()


@pytest.fixture
def advisory_service(fake_llm: FakeLLMClient) -> AdvisoryService:
    return AdvisoryService(client=fake_llm)


def make_approved(**kwargs) -> RiskDecision:
    defaults = dict(
        symbol="BTCINR",
        candidate_ref="c1",
        approved_qty=0.01,
        requested_qty=0.01,
        entry_ref=100.0,
        stop_ref=95.0,
        target_ref=110.0,
        risk_amount=5.0,
        risk_pct=0.005,
        notional=1.0,
        remaining_exposure=100.0,
        expected_rr=2.0,
        expected_net_edge_r=0.5,
        stop_distance=5.0,
        equity=1000.0,
        trading_equity=500.0,
        protected_floor=500.0,
        operational_floor=525.0,
        hwm=1000.0,
        current_exposure=0.0,
    )
    defaults.update(kwargs)
    return RiskDecision.approve(**defaults)


def make_rejected(**kwargs) -> RiskDecision:
    defaults = dict(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.RR_TOO_LOW,
        reason="rr low",
        symbol="BTCINR",
        candidate_ref="c2",
    )
    defaults.update(kwargs)
    return RiskDecision.reject(**defaults)
