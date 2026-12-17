"""Evidence requirements + multi-metric evaluation."""

from __future__ import annotations

import pytest

from trading_bot.learning.approval import ApprovalError
from trading_bot.learning.evaluation import evaluate_candidate_vs_baseline
from trading_bot.learning.evidence import check_evidence, evidence_blocks_promotion
from trading_bot.learning.proposals import ProposalOrigin, ProposalType, create_proposal

from tests.learning.conftest import FULL_EVIDENCE, advance_to_paper_passed


def test_missing_evidence_blocks_promotion(svc):
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.AI,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="2.0.0",
        parameter_changes={"lookback": 5},
        rationale="AI thinks so",
        # intentionally no evidence
    )
    assert evidence_blocks_promotion(prop)
    # Even if we force state, approve_and_promote must block
    advance_to_paper_passed(svc, prop.proposal_id)
    # after BT, evidence may be filled by runner - clear it to simulate missing
    prop = svc.store.get(prop.proposal_id)
    prop.historical_performance_evidence = {}
    prop.evidence_references = []
    prop.candidate_metrics = {}
    prop.configuration_fingerprint = ""
    prop.dataset_ref = None
    svc.store.save(prop)
    with pytest.raises(ApprovalError):
        svc.submit_for_review(prop.proposal_id)


def test_insufficient_sample_warnings():
    prop = create_proposal(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.SYSTEM,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="1.0.1",
        historical_performance_evidence={
            **FULL_EVIDENCE,
            "trade_count": 5,
            "regime_performance": {"trend": {"trades": 2, "expectancy_r": 0.1}},
        },
    )
    check = check_evidence(prop)
    assert check.ok_for_promotion is True  # keys present
    assert any("insufficient sample" in w for w in check.warnings)
    assert any("regime" in w for w in check.warnings)


def test_return_up_risk_up_flagged():
    baseline = {
        "total_net_pnl": 10.0,
        "max_drawdown": 0.05,
        "expectancy_r": 0.2,
        "profit_factor": 1.3,
        "trade_count": 40,
    }
    candidate = {
        "total_net_pnl": 50.0,
        "max_drawdown": 0.20,
        "expectancy_r": 0.25,
        "profit_factor": 1.5,
        "trade_count": 40,
    }
    ev = evaluate_candidate_vs_baseline(baseline, candidate)
    assert "return_up_risk_up_unacceptable" in ev.flags
    assert ev.acceptable is False


def test_cost_sensitivity_and_regime_flags():
    baseline = {"total_net_pnl": 10, "max_drawdown": 0.05, "expectancy_r": 0.2, "profit_factor": 1.2, "trade_count": 40}
    candidate = {
        "total_net_pnl": 12,
        "max_drawdown": 0.05,
        "expectancy_r": 0.21,
        "profit_factor": 1.25,
        "trade_count": 40,
        "cost_sensitivity": {"fragile": True},
        "regime_performance": {
            "a": {"expectancy_r": -0.5},
            "b": {"expectancy_r": -0.4},
        },
    }
    ev = evaluate_candidate_vs_baseline(baseline, candidate)
    assert "cost_sensitivity_fragile" in ev.flags
    assert "regime_unstable" in ev.flags
    assert ev.acceptable is False
