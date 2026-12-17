"""Backtest / walk-forward / paper validation adapters (Phase 12).

Reuses Phase 8 BacktestEngine + WalkForwardRunner and Phase 9 paper metrics.
Inject fakes in unit tests - no live CoinDCX required.
Paper success does NOT auto-promote.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence

from trading_bot.learning.evidence import check_evidence
from trading_bot.learning.evaluation import evaluate_candidate_vs_baseline
from trading_bot.learning.proposals import GateStatus, LearningProposal, ProposalState


class BacktestRunner(Protocol):
    def run(self, proposal: LearningProposal, **kwargs: Any) -> Mapping[str, Any]:
        """Return metrics dict with at least trade_count / expectancy / DD / PF."""
        ...


class WalkForwardValidator(Protocol):
    def run(self, proposal: LearningProposal, **kwargs: Any) -> Mapping[str, Any]:
        ...


class PaperValidator(Protocol):
    def run(self, proposal: LearningProposal, **kwargs: Any) -> Mapping[str, Any]:
        ...


@dataclass(frozen=True, slots=True)
class GateResult:
    passed: bool
    status: GateStatus
    metrics: Mapping[str, Any] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "status": self.status.value,
            "metrics": dict(self.metrics),
            "warnings": list(self.warnings),
            "error": self.error,
        }


def _metrics_from_backtest_run(run: Any) -> dict[str, Any]:
    """Normalize BacktestRun or plain mapping into evidence-friendly metrics."""
    if isinstance(run, Mapping):
        m = dict(run.get("metrics") or run)
        out = dict(m)
        out.setdefault("trade_count", m.get("executed") or m.get("trade_count") or 0)
        out.setdefault("max_drawdown", run.get("max_drawdown", m.get("max_drawdown", 0.0)))
        out.setdefault("total_net_pnl", run.get("net_pnl", m.get("total_net_pnl", 0.0)))
        if "fingerprint" in run:
            out.setdefault("config_fingerprint", run["fingerprint"])
        return out
    # Duck-type BacktestRun
    metrics = getattr(run, "metrics", None)
    md = metrics.to_dict() if metrics is not None and hasattr(metrics, "to_dict") else dict(metrics or {})
    out = dict(md)
    out.setdefault("trade_count", md.get("executed") or 0)
    out.setdefault("max_drawdown", getattr(run, "max_drawdown", md.get("max_drawdown", 0.0)))
    out.setdefault("total_net_pnl", getattr(run, "net_pnl", md.get("total_net_pnl", 0.0)))
    fp = getattr(run, "fingerprint", None)
    if fp:
        out.setdefault("config_fingerprint", fp)
    return out


@dataclass(slots=True)
class ValidationPipeline:
    """Thin orchestrator calling injected BT / WF / paper runners."""

    backtest_runner: BacktestRunner | None = None
    walk_forward_runner: WalkForwardValidator | None = None
    paper_runner: PaperValidator | None = None
    baseline_metrics: dict[str, Any] = field(default_factory=dict)

    def run_backtest(self, proposal: LearningProposal, **kwargs: Any) -> GateResult:
        if proposal.proposal_state not in (
            ProposalState.DRAFT,
            ProposalState.BACKTEST_REQUIRED,
        ):
            return GateResult(
                passed=False,
                status=GateStatus.FAILED,
                error=f"invalid state for backtest: {proposal.proposal_state.value}",
            )
        proposal.proposal_state = ProposalState.BACKTEST_REQUIRED
        proposal.backtest_status = GateStatus.REQUIRED
        if self.backtest_runner is None:
            proposal.backtest_status = GateStatus.FAILED
            proposal.mark_gate_failed()
            return GateResult(passed=False, status=GateStatus.FAILED, error="no backtest runner")
        try:
            raw = self.backtest_runner.run(proposal, **kwargs)
            metrics = _metrics_from_backtest_run(raw)
            proposal.candidate_metrics.update(metrics)
            hist = dict(proposal.historical_performance_evidence)
            hist.update({k: metrics[k] for k in ("trade_count", "expectancy_r", "profit_factor", "max_drawdown", "win_rate") if k in metrics})
            if "config_fingerprint" in metrics:
                hist["config_fingerprint"] = metrics["config_fingerprint"]
                proposal.configuration_fingerprint = str(metrics["config_fingerprint"])
            if proposal.dataset_ref:
                hist.setdefault("dataset_ref", proposal.dataset_ref)
            elif metrics.get("dataset_ref"):
                hist.setdefault("dataset_ref", metrics["dataset_ref"])
                if not proposal.dataset_ref:
                    proposal.dataset_ref = str(metrics["dataset_ref"])
            proposal.historical_performance_evidence = hist
            # Compare vs baseline when provided
            warnings: list[str] = []
            if self.baseline_metrics:
                ev = evaluate_candidate_vs_baseline(self.baseline_metrics, metrics)
                proposal.baseline_metrics = dict(self.baseline_metrics)
                proposal.evaluation_notes.extend(ev.notes)
                proposal.evaluation_notes.extend(ev.flags)
                if not ev.acceptable:
                    proposal.backtest_status = GateStatus.FAILED
                    proposal.validation_warnings.append("backtest evaluation unacceptable")
                    proposal.mark_gate_failed()
                    return GateResult(passed=False, status=GateStatus.FAILED, metrics=metrics, warnings=tuple(ev.flags))
            evidence = check_evidence(proposal)
            warnings.extend(evidence.warnings)
            proposal.validation_warnings.extend(evidence.warnings)
            proposal.backtest_status = GateStatus.PASSED
            proposal.proposal_state = ProposalState.BACKTEST_PASSED
            return GateResult(passed=True, status=GateStatus.PASSED, metrics=metrics, warnings=tuple(warnings))
        except Exception as exc:  # noqa: BLE001 - record failure, never silent delete
            proposal.backtest_status = GateStatus.FAILED
            proposal.validation_warnings.append(f"backtest error: {exc}")
            proposal.mark_gate_failed()
            return GateResult(passed=False, status=GateStatus.FAILED, error=str(exc))

    def run_walk_forward(self, proposal: LearningProposal, **kwargs: Any) -> GateResult:
        if proposal.proposal_state is not ProposalState.BACKTEST_PASSED:
            # Allow explicit WALK_FORWARD_REQUIRED
            if proposal.proposal_state is not ProposalState.WALK_FORWARD_REQUIRED:
                return GateResult(
                    passed=False,
                    status=GateStatus.FAILED,
                    error=f"invalid state for walk-forward: {proposal.proposal_state.value}",
                )
        else:
            proposal.advance()  # BACKTEST_PASSED → WALK_FORWARD_REQUIRED

        proposal.walk_forward_status = GateStatus.REQUIRED
        if self.walk_forward_runner is None:
            proposal.walk_forward_status = GateStatus.FAILED
            proposal.mark_gate_failed()
            return GateResult(passed=False, status=GateStatus.FAILED, error="no walk-forward runner")
        try:
            raw = self.walk_forward_runner.run(proposal, **kwargs)
            metrics = dict(raw) if isinstance(raw, Mapping) else _metrics_from_backtest_run(raw)
            proposal.candidate_metrics["walk_forward_metrics"] = metrics
            hist = dict(proposal.historical_performance_evidence)
            hist["walk_forward_metrics"] = metrics
            proposal.historical_performance_evidence = hist
            if metrics.get("failed") or metrics.get("passed") is False:
                proposal.walk_forward_status = GateStatus.FAILED
                proposal.mark_gate_failed()
                return GateResult(passed=False, status=GateStatus.FAILED, metrics=metrics)
            proposal.walk_forward_status = GateStatus.PASSED
            proposal.proposal_state = ProposalState.WALK_FORWARD_PASSED
            return GateResult(passed=True, status=GateStatus.PASSED, metrics=metrics)
        except Exception as exc:  # noqa: BLE001
            proposal.walk_forward_status = GateStatus.FAILED
            proposal.validation_warnings.append(f"walk-forward error: {exc}")
            proposal.mark_gate_failed()
            return GateResult(passed=False, status=GateStatus.FAILED, error=str(exc))

    def run_paper(self, proposal: LearningProposal, **kwargs: Any) -> GateResult:
        if proposal.proposal_state is ProposalState.WALK_FORWARD_PASSED:
            proposal.advance()  # → PAPER_REQUIRED
        elif proposal.proposal_state is not ProposalState.PAPER_REQUIRED:
            return GateResult(
                passed=False,
                status=GateStatus.FAILED,
                error=f"invalid state for paper: {proposal.proposal_state.value}",
            )
        proposal.paper_shadow_status = GateStatus.REQUIRED
        if self.paper_runner is None:
            proposal.paper_shadow_status = GateStatus.FAILED
            proposal.mark_gate_failed()
            return GateResult(passed=False, status=GateStatus.FAILED, error="no paper runner")
        try:
            raw = self.paper_runner.run(proposal, **kwargs)
            metrics = dict(raw) if isinstance(raw, Mapping) else {}
            proposal.candidate_metrics["paper_metrics"] = metrics
            hist = dict(proposal.historical_performance_evidence)
            hist["paper_metrics"] = metrics
            proposal.historical_performance_evidence = hist
            if metrics.get("failed") or metrics.get("passed") is False:
                proposal.paper_shadow_status = GateStatus.FAILED
                proposal.mark_gate_failed()
                return GateResult(passed=False, status=GateStatus.FAILED, metrics=metrics)
            proposal.paper_shadow_status = GateStatus.PASSED
            proposal.proposal_state = ProposalState.PAPER_PASSED
            # Explicit: paper success does NOT auto-promote
            return GateResult(passed=True, status=GateStatus.PASSED, metrics=metrics)
        except Exception as exc:  # noqa: BLE001
            proposal.paper_shadow_status = GateStatus.FAILED
            proposal.validation_warnings.append(f"paper error: {exc}")
            proposal.mark_gate_failed()
            return GateResult(passed=False, status=GateStatus.FAILED, error=str(exc))


def adapt_backtest_engine(
    engine_factory: Callable[..., Any],
    *,
    candles_by_tf: Mapping[str, Sequence[Any]],
    run_kwargs: Mapping[str, Any] | None = None,
) -> BacktestRunner:
    """Build a BacktestRunner that calls Phase 8 BacktestEngine.run(...)."""

    class _Adapter:
        def run(self, proposal: LearningProposal, **kwargs: Any) -> Mapping[str, Any]:
            engine = engine_factory(proposal=proposal, **kwargs)
            result = engine.run(candles_by_tf, **dict(run_kwargs or {}), **kwargs)
            return _metrics_from_backtest_run(result)

    return _Adapter()


__all__ = [
    "BacktestRunner",
    "GateResult",
    "PaperValidator",
    "ValidationPipeline",
    "WalkForwardValidator",
    "adapt_backtest_engine",
]
