"""LearningService - Phase 12 lifecycle orchestration.

OBSERVE → ANALYZE → PROPOSE → BACKTEST → WALK-FORWARD → PAPER → HUMAN REVIEW → PROMOTION

No continuous auto-optimizer. No live orders. No silent production mutation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from trading_bot.learning.anti_overfit import SelectionRecord, forbid_blind_optimize_loop
from trading_bot.learning.approval import ApprovalError, ApprovalService, build_human_review_packet
from trading_bot.learning.evidence import check_evidence
from trading_bot.learning.fingerprint import ConfigurationFingerprint
from trading_bot.learning.journal import LearningJournal, LearningJournalKind
from trading_bot.learning.proposals import (
    LearningProposal,
    ProposalOrigin,
    ProposalState,
    ProposalType,
    create_proposal,
)
from trading_bot.learning.safety import (
    ai_may_promote_proposal,
    learning_may_enable_live,
    learning_may_modify_production,
    learning_may_modify_risk,
    learning_may_place_orders,
)
from trading_bot.learning.store import ProposalStore
from trading_bot.learning.validation import GateResult, ValidationPipeline
from trading_bot.learning.versioning import VersionRegistry, format_version_id


DEFAULT_LEARNING_ROOT = Path("var/learning")
DEFAULT_CANDIDATES = Path("config/candidates")


@dataclass(slots=True)
class LearningService:
    root: Path = field(default_factory=lambda: Path(DEFAULT_LEARNING_ROOT))
    candidates_dir: Path = field(default_factory=lambda: Path(DEFAULT_CANDIDATES))
    production_config_paths: tuple[Path, ...] = field(
        default_factory=lambda: (
            Path("config/capital.yaml"),
            Path("config/markets.yaml"),
            Path("config/settings.py"),
        )
    )
    store: ProposalStore | None = None
    registry: VersionRegistry | None = None
    journal: LearningJournal | None = None
    validation: ValidationPipeline | None = None
    approval: ApprovalService | None = None

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.candidates_dir = Path(self.candidates_dir)
        self.candidates_dir.mkdir(parents=True, exist_ok=True)
        if self.store is None:
            self.store = ProposalStore(self.root)
        if self.registry is None:
            self.registry = VersionRegistry(self.root / "versions")
        if self.journal is None:
            self.journal = LearningJournal(self.root / "learning_journal.jsonl")
        if self.validation is None:
            self.validation = ValidationPipeline()
        if self.approval is None:
            self.approval = ApprovalService(
                store=self.store,
                registry=self.registry,
                journal=self.journal,
                candidates_dir=self.candidates_dir,
                production_config_paths=self.production_config_paths,
            )
        # Hard safety - continuous optimize forbidden
        assert forbid_blind_optimize_loop() is False
        assert learning_may_modify_production() is False
        assert ai_may_promote_proposal() is False

    # --- observe / analyze (journal only) ---

    def observe(self, summary: str, *, payload: Mapping[str, Any] | None = None, strategy_version: str | None = None) -> None:
        assert self.journal is not None
        self.journal.record(
            LearningJournalKind.OBSERVATION,
            summary,
            strategy_version=strategy_version,
            payload=payload,
        )

    def hypothesize(self, summary: str, *, payload: Mapping[str, Any] | None = None, strategy_version: str | None = None) -> None:
        assert self.journal is not None
        self.journal.record(
            LearningJournalKind.HYPOTHESIS,
            summary,
            strategy_version=strategy_version,
            payload=payload,
        )

    # --- propose ---

    def propose(
        self,
        *,
        proposal_type: ProposalType | str,
        origin: ProposalOrigin | str,
        source_strategy: str,
        source_version: str,
        proposed_version: str,
        parameter_changes: Mapping[str, Any] | None = None,
        rationale: str = "",
        evidence_references: Sequence[Mapping[str, Any]] | None = None,
        historical_performance_evidence: Mapping[str, Any] | None = None,
        affected_regimes: Sequence[str] | None = None,
        expected_behavior_change: str = "",
        risk_implications: str = "",
        dataset_ref: str | None = None,
        experiment_id: str | None = None,
        fingerprint: ConfigurationFingerprint | None = None,
        selection: SelectionRecord | None = None,
        ensure_source_registered: bool = True,
    ) -> LearningProposal:
        assert self.store is not None and self.registry is not None and self.journal is not None
        # Risk proposals cannot directly modify production risk - same validation path
        fp = fingerprint.digest() if fingerprint is not None else ""
        if fingerprint is not None and not dataset_ref:
            dataset_ref = str((fingerprint.data_range or {}).get("ref") or dataset_ref)

        source_id = format_version_id(source_strategy, source_version)
        if ensure_source_registered and self.registry.get(source_id) is None:
            self.registry.register(
                strategy=source_strategy,
                version=source_version,
                parameters={},
                code_fingerprint="source",
                config_fingerprint=fp or "source",
                set_active=self.registry.active_version(source_strategy) is None,
            )

        # Register candidate version (immutable) - never mutate source
        cand_id = format_version_id(source_strategy, proposed_version)
        if self.registry.get(cand_id) is None:
            self.registry.register(
                strategy=source_strategy,
                version=proposed_version,
                parameters=dict(parameter_changes or {}),
                code_fingerprint=fp or "candidate",
                config_fingerprint=fp or "candidate",
                source_version_id=source_id,
                notes="candidate from proposal",
            )

        prop = create_proposal(
            proposal_type=proposal_type,
            origin=origin,
            source_strategy=source_strategy,
            source_version=source_id,
            proposed_strategy=source_strategy,
            proposed_version=cand_id,
            parameter_changes=parameter_changes,
            rationale=rationale,
            evidence_references=evidence_references,
            affected_regimes=affected_regimes,
            expected_behavior_change=expected_behavior_change,
            risk_implications=risk_implications,
            historical_performance_evidence=historical_performance_evidence,
            configuration_fingerprint=fp,
            dataset_ref=dataset_ref,
            experiment_id=experiment_id,
        )
        if selection is not None:
            prop.selection_methodology = selection.to_dict()
            prop.evaluated_configs = list(selection.evaluated_configs)
            prop.unsuccessful_candidates = list(selection.unsuccessful_candidates)

        self.store.save(prop)
        self.journal.record(
            LearningJournalKind.PROPOSAL,
            f"created proposal {prop.proposal_id} ({prop.origin.value})",
            proposal_id=prop.proposal_id,
            strategy_version=prop.proposed_version,
            dataset_ref=dataset_ref,
            experiment_id=experiment_id,
            fingerprint=fp,
            payload={"type": prop.proposal_type.value, "parameter_changes": prop.parameter_changes},
        )
        return prop

    # --- validate chain ---

    def run_backtest(self, proposal_id: str, **kwargs: Any) -> GateResult:
        assert self.store is not None and self.validation is not None and self.journal is not None
        prop = self._get(proposal_id)
        result = self.validation.run_backtest(prop, **kwargs)
        self.store.save(prop)
        kind = LearningJournalKind.RESULT if result.passed else LearningJournalKind.FAILURE
        self.journal.record(
            kind,
            f"backtest {'passed' if result.passed else 'failed'}: {proposal_id}",
            proposal_id=proposal_id,
            strategy_version=prop.proposed_version,
            fingerprint=prop.configuration_fingerprint,
            payload=result.to_dict(),
        )
        return result

    def run_walk_forward(self, proposal_id: str, **kwargs: Any) -> GateResult:
        assert self.store is not None and self.validation is not None and self.journal is not None
        prop = self._get(proposal_id)
        result = self.validation.run_walk_forward(prop, **kwargs)
        self.store.save(prop)
        kind = LearningJournalKind.RESULT if result.passed else LearningJournalKind.FAILURE
        self.journal.record(
            kind,
            f"walk-forward {'passed' if result.passed else 'failed'}: {proposal_id}",
            proposal_id=proposal_id,
            strategy_version=prop.proposed_version,
            fingerprint=prop.configuration_fingerprint,
            payload=result.to_dict(),
        )
        return result

    def run_paper(self, proposal_id: str, **kwargs: Any) -> GateResult:
        assert self.store is not None and self.validation is not None and self.journal is not None
        prop = self._get(proposal_id)
        result = self.validation.run_paper(prop, **kwargs)
        self.store.save(prop)
        kind = LearningJournalKind.RESULT if result.passed else LearningJournalKind.FAILURE
        self.journal.record(
            kind,
            f"paper {'passed' if result.passed else 'failed'}: {proposal_id}",
            proposal_id=proposal_id,
            strategy_version=prop.proposed_version,
            fingerprint=prop.configuration_fingerprint,
            payload=result.to_dict(),
        )
        # Paper success does not auto-promote
        assert prop.proposal_state is not ProposalState.PROMOTED
        return result

    def review_packet(self, proposal_id: str) -> dict[str, Any]:
        return build_human_review_packet(self._get(proposal_id))

    def submit_for_review(self, proposal_id: str) -> LearningProposal:
        assert self.approval is not None
        return self.approval.submit_for_human_review(proposal_id)

    def approve_and_promote(self, proposal_id: str, *, operator_ack: str) -> LearningProposal:
        """Explicit human promotion only."""
        assert self.approval is not None
        if ai_may_promote_proposal():
            raise ApprovalError("AI cannot promote")
        if learning_may_modify_risk() or learning_may_enable_live() or learning_may_place_orders():
            raise ApprovalError("safety locks violated")
        return self.approval.approve_and_promote(proposal_id, operator_ack=operator_ack)

    def reject(self, proposal_id: str, *, reason: str, operator_ack: str) -> LearningProposal:
        assert self.approval is not None
        return self.approval.human_reject(proposal_id, reason=reason, operator_ack=operator_ack)

    def rollback(self, strategy: str, *, operator_ack: str, to_version_id: str | None = None) -> str:
        assert self.approval is not None
        return self.approval.rollback(strategy, operator_ack=operator_ack, to_version_id=to_version_id)

    def evidence_status(self, proposal_id: str) -> dict[str, Any]:
        return check_evidence(self._get(proposal_id)).to_dict()

    def _get(self, proposal_id: str) -> LearningProposal:
        assert self.store is not None
        prop = self.store.get(proposal_id)
        if prop is None:
            raise KeyError(proposal_id)
        return prop


__all__ = ["DEFAULT_CANDIDATES", "DEFAULT_LEARNING_ROOT", "LearningService"]
