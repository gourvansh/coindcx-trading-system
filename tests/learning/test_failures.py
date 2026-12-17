"""Failure handling: failed BT/paper, corrupt proposal, incomplete experiment."""

from __future__ import annotations

import json

import pytest

from trading_bot.learning.proposals import ProposalOrigin, ProposalState, ProposalType
from trading_bot.learning.service import LearningService
from trading_bot.learning.store import ProposalStore, ProposalStoreError
from trading_bot.learning.validation import ValidationPipeline

from tests.learning.conftest import (
    FULL_EVIDENCE,
    FakeBacktestRunner,
    FakePaperRunner,
    FakeWalkForwardRunner,
)


def test_failed_backtest_recorded_not_deleted(learning_root, candidates_dir):
    pipeline = ValidationPipeline(
        backtest_runner=FakeBacktestRunner(fail=True),
        walk_forward_runner=FakeWalkForwardRunner(),
        paper_runner=FakePaperRunner(),
    )
    svc = LearningService(root=learning_root, candidates_dir=candidates_dir, validation=pipeline)
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.SYSTEM,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="9.0.0",
        parameter_changes={"x": 1},
        historical_performance_evidence=FULL_EVIDENCE,
        dataset_ref="synth-v1",
    )
    result = svc.run_backtest(prop.proposal_id)
    assert result.passed is False
    stored = svc.store.get(prop.proposal_id)
    assert stored.proposal_state is ProposalState.BACKTEST_FAILED
    assert svc.store.get(prop.proposal_id) is not None
    assert any(e["kind"] == "failure" for e in svc.journal.list(proposal_id=prop.proposal_id))


def test_failed_paper_recorded(learning_root, candidates_dir):
    pipeline = ValidationPipeline(
        backtest_runner=FakeBacktestRunner(),
        walk_forward_runner=FakeWalkForwardRunner(),
        paper_runner=FakePaperRunner(fail=True),
    )
    svc = LearningService(root=learning_root, candidates_dir=candidates_dir, validation=pipeline)
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.HUMAN,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="9.1.0",
        parameter_changes={"x": 2},
        historical_performance_evidence=FULL_EVIDENCE,
        evidence_references=[{"metrics": FULL_EVIDENCE}],
        dataset_ref="synth-v1",
    )
    assert svc.run_backtest(prop.proposal_id).passed
    assert svc.run_walk_forward(prop.proposal_id).passed
    result = svc.run_paper(prop.proposal_id)
    assert result.passed is False
    stored = svc.store.get(prop.proposal_id)
    assert stored.proposal_state is ProposalState.PAPER_FAILED


def test_corrupt_proposal_handling(tmp_path):
    store = ProposalStore(tmp_path / "learning")
    bad = store.proposals_dir / "lp_bad.json"
    bad.write_text("{not-json", encoding="utf-8")
    # reload skips unreadable; mark_corrupt on known id
    store2 = ProposalStore(tmp_path / "learning")
    # write a nearly-valid then corrupt via mark
    from trading_bot.learning.proposals import create_proposal

    prop = create_proposal(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.SYSTEM,
        source_strategy="s",
        source_version="1",
        proposed_version="2",
    )
    store2.save(prop)
    marked = store2.mark_corrupt(prop.proposal_id, "incomplete experiment")
    assert marked is not None
    assert marked.proposal_state is ProposalState.CORRUPT


def test_incomplete_experiment_missing_runner(learning_root, candidates_dir):
    svc = LearningService(
        root=learning_root,
        candidates_dir=candidates_dir,
        validation=ValidationPipeline(),  # no runners
    )
    prop = svc.propose(
        proposal_type=ProposalType.STRATEGY_PARAMETER,
        origin=ProposalOrigin.SYSTEM,
        source_strategy="breakout",
        source_version="1.0.0",
        proposed_version="9.2.0",
        parameter_changes={},
        historical_performance_evidence=FULL_EVIDENCE,
        dataset_ref="synth-v1",
    )
    result = svc.run_backtest(prop.proposal_id)
    assert result.passed is False
    assert "no backtest runner" in (result.error or "")
