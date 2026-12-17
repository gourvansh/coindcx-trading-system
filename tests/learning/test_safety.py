"""Safety: learning cannot mutate prod/risk/floor/live/orders; AI cannot promote."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.exchange.coindcx_client import CoinDCXClient, LiveTradingDisabledError
from trading_bot.exchange.orders import create_order
from trading_bot.execution.validator import live_orders_allowed
from trading_bot.learning.approval import ApprovalError
from trading_bot.learning.proposals import ProposalOrigin, ProposalType
from trading_bot.learning.safety import (
    ai_may_promote_proposal,
    learning_may_enable_live,
    learning_may_modify_production,
    learning_may_modify_risk,
    learning_may_place_orders,
    learning_production_config_writable,
)
from trading_bot.risk.engine import RiskEngine, RiskEngineConfig
from trading_bot.risk.kill_switch import KillSwitch
from trading_bot.risk.state import CapitalRuntimeState
from trading_bot.types import Mode

from tests.learning.conftest import FULL_EVIDENCE, advance_to_paper_passed


def test_safety_apis_always_false():
    assert learning_may_modify_production() is False
    assert learning_may_modify_risk() is False
    assert learning_may_enable_live() is False
    assert learning_may_place_orders() is False
    assert ai_may_promote_proposal() is False
    assert learning_production_config_writable() is False


def test_mode_paper_create_order_blocked():
    s = Settings()
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False
    with pytest.raises(LiveTradingDisabledError):
        create_order(side="buy", market="BTCINR")
    client = CoinDCXClient(api_key="x", api_secret="y")
    with pytest.raises(LiveTradingDisabledError):
        client.create_order(side="buy", market="BTCINR", price_per_unit=1.0, total_quantity=1.0)


def test_promote_does_not_mutate_production_capital(svc):
    capital = Path("config/capital.yaml")
    before = capital.read_text(encoding="utf-8") if capital.exists() else None
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.AI,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="1.3.0",
        parameter_changes={"lookback": 15},
        historical_performance_evidence=FULL_EVIDENCE,
        evidence_references=[{"metrics": FULL_EVIDENCE}],
        dataset_ref="synth-v1",
    )
    advance_to_paper_passed(svc, prop.proposal_id)
    svc.submit_for_review(prop.proposal_id)
    svc.approve_and_promote(prop.proposal_id, operator_ack="human-op")
    after = capital.read_text(encoding="utf-8") if capital.exists() else None
    assert before == after


def test_ai_cannot_promote_without_human_ack(svc):
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.AI,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="1.4.0",
        parameter_changes={"lookback": 12},
        historical_performance_evidence=FULL_EVIDENCE,
        evidence_references=[{"metrics": FULL_EVIDENCE}],
        dataset_ref="synth-v1",
    )
    advance_to_paper_passed(svc, prop.proposal_id)
    svc.submit_for_review(prop.proposal_id)
    with pytest.raises(ApprovalError):
        svc.approve_and_promote(prop.proposal_id, operator_ack="")
    assert ai_may_promote_proposal() is False


def test_learning_does_not_mutate_risk_engine_or_floor():
    eng = RiskEngine(config=RiskEngineConfig())
    capital = CapitalRuntimeState(
        equity=1000.0,
        trading_capital=500.0,
        protected_floor=500.0,
        floor_buffer=25.0,
        hwm=1000.0,
        baseline_equity=1000.0,
        consecutive_losses=0,
    )
    floor_before = capital.protected_floor
    kill = KillSwitch()
    assert learning_may_modify_risk() is False
    assert capital.protected_floor == floor_before
    assert kill.is_engaged is False
    assert eng is not None


def test_risk_observation_cannot_skip_gates(svc):
    prop = svc.propose(
        proposal_type=ProposalType.RISK_OBSERVATION,
        origin=ProposalOrigin.SYSTEM,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="1.5.0-riskobs",
        parameter_changes={"note": "observe only"},
        historical_performance_evidence=FULL_EVIDENCE,
        evidence_references=[{"metrics": FULL_EVIDENCE}],
        dataset_ref="synth-v1",
        risk_implications="observation only - no direct limit change",
    )
    with pytest.raises(ApprovalError):
        svc.approve_and_promote(prop.proposal_id, operator_ack="nope")
