"""Shared fixtures for Phase 12 learning tests."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

import pytest

from trading_bot.learning.proposals import LearningProposal
from trading_bot.learning.service import LearningService
from trading_bot.learning.validation import ValidationPipeline


class FakeBacktestRunner:
    def __init__(self, metrics: Mapping[str, Any] | None = None, *, fail: bool = False) -> None:
        self.metrics = dict(
            metrics
            or {
                "trade_count": 40,
                "expectancy_r": 0.25,
                "profit_factor": 1.4,
                "max_drawdown": 0.08,
                "win_rate": 0.55,
                "total_net_pnl": 50.0,
                "avg_r": 0.2,
                "median_r": 0.15,
                "config_fingerprint": "abc123fingerprint",
                "dataset_ref": "synth-v1",
            }
        )
        self.fail = fail
        self.calls = 0

    def run(self, proposal: LearningProposal, **kwargs: Any) -> Mapping[str, Any]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("backtest boom")
        out = dict(self.metrics)
        out.setdefault("dataset_ref", proposal.dataset_ref or "synth-v1")
        return out


class FakeWalkForwardRunner:
    def __init__(self, metrics: Mapping[str, Any] | None = None, *, fail: bool = False) -> None:
        self.metrics = dict(metrics or {"passed": True, "expectancy_r": 0.2, "trade_count": 20})
        self.fail = fail

    def run(self, proposal: LearningProposal, **kwargs: Any) -> Mapping[str, Any]:
        if self.fail:
            raise RuntimeError("wf boom")
        return dict(self.metrics)


class FakePaperRunner:
    def __init__(self, metrics: Mapping[str, Any] | None = None, *, fail: bool = False) -> None:
        self.metrics = dict(metrics or {"passed": True, "trade_count": 12, "expectancy_r": 0.1})
        self.fail = fail

    def run(self, proposal: LearningProposal, **kwargs: Any) -> Mapping[str, Any]:
        if self.fail:
            raise RuntimeError("paper boom")
        return dict(self.metrics)


FULL_EVIDENCE = {
    "trade_count": 40,
    "expectancy_r": 0.25,
    "profit_factor": 1.4,
    "max_drawdown": 0.08,
    "win_rate": 0.55,
    "dataset_ref": "synth-v1",
    "config_fingerprint": "abc123fingerprint",
}


@pytest.fixture
def learning_root(tmp_path: Path) -> Path:
    return tmp_path / "learning"


@pytest.fixture
def candidates_dir(tmp_path: Path) -> Path:
    d = tmp_path / "candidates"
    d.mkdir()
    return d


@pytest.fixture
def svc(learning_root: Path, candidates_dir: Path) -> LearningService:
    bt = FakeBacktestRunner()
    wf = FakeWalkForwardRunner()
    paper = FakePaperRunner()
    pipeline = ValidationPipeline(
        backtest_runner=bt,
        walk_forward_runner=wf,
        paper_runner=paper,
        baseline_metrics={
            "trade_count": 40,
            "expectancy_r": 0.2,
            "profit_factor": 1.3,
            "max_drawdown": 0.09,
            "win_rate": 0.5,
            "total_net_pnl": 40.0,
        },
    )
    return LearningService(
        root=learning_root,
        candidates_dir=candidates_dir,
        production_config_paths=(
            Path("config/capital.yaml"),
            Path("config/markets.yaml"),
        ),
        validation=pipeline,
    )


def advance_to_paper_passed(svc: LearningService, proposal_id: str) -> None:
    assert svc.run_backtest(proposal_id).passed
    assert svc.run_walk_forward(proposal_id).passed
    assert svc.run_paper(proposal_id).passed
