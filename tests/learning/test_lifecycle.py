"""Proposal lifecycle: create → BT → WF → paper → review → promote / reject / rollback."""

from __future__ import annotations

from trading_bot.learning.proposals import (
    HumanApprovalState,
    ProposalOrigin,
    ProposalState,
    ProposalType,
)
from trading_bot.learning.versioning import format_version_id

from tests.learning.conftest import FULL_EVIDENCE, advance_to_paper_passed


def test_full_lifecycle_promote_and_rollback(svc):
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.HUMAN,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="1.1.0",
        parameter_changes={"lookback": 20},
        rationale="tighten lookback on evidence",
        historical_performance_evidence=FULL_EVIDENCE,
        evidence_references=[{"metrics": FULL_EVIDENCE, "dataset_ref": "synth-v1"}],
        dataset_ref="synth-v1",
        risk_implications="slightly higher turnover",
        expected_behavior_change="fewer false breakouts",
    )
    assert prop.proposal_state is ProposalState.DRAFT
    assert prop.proposed_version == "breakout@1.1.0"
    assert svc.registry.get("breakout@1.0.0") is not None
    assert svc.registry.get("breakout@1.1.0") is not None

    advance_to_paper_passed(svc, prop.proposal_id)
    prop = svc.store.get(prop.proposal_id)
    assert prop.proposal_state is ProposalState.PAPER_PASSED

    svc.submit_for_review(prop.proposal_id)
    prop = svc.store.get(prop.proposal_id)
    assert prop.proposal_state is ProposalState.HUMAN_REVIEW
    assert prop.human_approval_state is HumanApprovalState.PENDING

    packet = svc.review_packet(prop.proposal_id)
    assert "what_changed" in packet
    assert packet["what_changed"]["parameter_changes"]["lookback"] == 20
    assert packet["safety"]["ai_may_promote_proposal"] is False

    promoted = svc.approve_and_promote(prop.proposal_id, operator_ack="operator-ack-promote-1")
    assert promoted.proposal_state is ProposalState.PROMOTED
    assert svc.registry.active_version("breakout") == "breakout@1.1.0"

    # staging candidate file exists; production capital untouched content-wise
    staging_files = list(svc.candidates_dir.glob("*.json"))
    assert staging_files

    rolled = svc.rollback("breakout", operator_ack="operator-ack-rollback-1")
    assert rolled == "breakout@1.0.0"
    assert svc.registry.active_version("breakout") == "breakout@1.0.0"
    # history preserved - both versions still present
    assert svc.registry.get("breakout@1.1.0") is not None
    assert svc.registry.get("breakout@1.0.0") is not None


def test_reject_path(svc):
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.SYSTEM,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="1.2.0",
        parameter_changes={"lookback": 30},
        historical_performance_evidence=FULL_EVIDENCE,
        evidence_references=[{"metrics": FULL_EVIDENCE}],
        dataset_ref="synth-v1",
    )
    advance_to_paper_passed(svc, prop.proposal_id)
    svc.submit_for_review(prop.proposal_id)
    rejected = svc.reject(prop.proposal_id, reason="not worth it", operator_ack="op-reject")
    assert rejected.proposal_state is ProposalState.REJECTED
    # retained
    assert svc.store.get(prop.proposal_id) is not None


def test_format_version_id():
    assert format_version_id("breakout", "1.0.0") == "breakout@1.0.0"
    assert format_version_id("breakout", "breakout@1.0.0") == "breakout@1.0.0"
