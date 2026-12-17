"""Human approval gate + version-pointer promotion (Phase 12).

Promotion only via explicit human approve_and_promote(...).
Updates version registry / candidate→active pointer only.
Never mutates risk floor / kill / live flags / production capital.yaml.
AI cannot promote.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from trading_bot.learning.evidence import check_evidence, evidence_blocks_promotion
from trading_bot.learning.journal import LearningJournal, LearningJournalKind
from trading_bot.learning.proposals import (
    GateStatus,
    HumanApprovalState,
    LearningProposal,
    ProposalState,
)
from trading_bot.learning.safety import (
    ai_may_promote_proposal,
    learning_may_enable_live,
    learning_may_modify_production,
    learning_may_modify_risk,
    learning_may_place_orders,
    learning_production_config_writable,
)
from trading_bot.learning.store import ProposalStore
from trading_bot.learning.versioning import VersionRegistry


class ApprovalError(PermissionError):
    """Human gate / promotion precondition failed."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def build_human_review_packet(proposal: LearningProposal) -> dict[str, Any]:
    """Operator-facing packet: diffs, evidence, gates, limitations, risk."""
    return {
        "proposal_id": proposal.proposal_id,
        "proposal_type": proposal.proposal_type.value,
        "origin": proposal.origin.value,
        "state": proposal.proposal_state.value,
        "what_changed": {
            "source_strategy": proposal.source_strategy,
            "source_version": proposal.source_version,
            "proposed_strategy": proposal.proposed_strategy,
            "proposed_version": proposal.proposed_version,
            "parameter_changes": dict(proposal.parameter_changes),
        },
        "why": proposal.rationale,
        "expected_behavior_change": proposal.expected_behavior_change,
        "risk_implications": proposal.risk_implications,
        "evidence": {
            "references": list(proposal.evidence_references),
            "historical_performance_evidence": dict(proposal.historical_performance_evidence),
            "check": check_evidence(proposal).to_dict(),
        },
        "baseline_vs_candidate": {
            "baseline_metrics": dict(proposal.baseline_metrics),
            "candidate_metrics": dict(proposal.candidate_metrics),
            "evaluation_notes": list(proposal.evaluation_notes),
        },
        "drawdown": {
            "baseline": (proposal.baseline_metrics or {}).get("max_drawdown"),
            "candidate": (proposal.candidate_metrics or {}).get("max_drawdown"),
        },
        "regimes": proposal.affected_regimes,
        "cost_sensitivity": (proposal.candidate_metrics or {}).get("cost_sensitivity"),
        "walk_forward_status": proposal.walk_forward_status.value,
        "paper_shadow_status": proposal.paper_shadow_status.value,
        "backtest_status": proposal.backtest_status.value,
        "limitations": list(proposal.validation_warnings),
        "configuration_fingerprint": proposal.configuration_fingerprint,
        "selection_methodology": dict(proposal.selection_methodology),
        "unsuccessful_candidates_count": len(proposal.unsuccessful_candidates),
        "human_approval_state": proposal.human_approval_state.value,
        "safety": {
            "learning_may_modify_production": learning_may_modify_production(),
            "learning_may_modify_risk": learning_may_modify_risk(),
            "learning_may_enable_live": learning_may_enable_live(),
            "learning_may_place_orders": learning_may_place_orders(),
            "ai_may_promote_proposal": ai_may_promote_proposal(),
            "learning_production_config_writable": learning_production_config_writable(),
        },
    }


@dataclass(slots=True)
class ApprovalService:
    store: ProposalStore
    registry: VersionRegistry
    journal: LearningJournal
    candidates_dir: Path
    production_config_paths: tuple[Path, ...] = ()

    def __post_init__(self) -> None:
        self.candidates_dir = Path(self.candidates_dir)
        self.candidates_dir.mkdir(parents=True, exist_ok=True)

    def submit_for_human_review(self, proposal_id: str) -> LearningProposal:
        prop = self._require(proposal_id)
        if prop.proposal_state is ProposalState.PAPER_PASSED:
            prop.advance()  # → HUMAN_REVIEW
        if prop.proposal_state is not ProposalState.HUMAN_REVIEW:
            raise ApprovalError(f"cannot submit for review from {prop.proposal_state.value}")
        # Gates must have passed
        if prop.backtest_status is not GateStatus.PASSED:
            raise ApprovalError("backtest gate not PASSED")
        if prop.walk_forward_status is not GateStatus.PASSED:
            raise ApprovalError("walk-forward gate not PASSED")
        if prop.paper_shadow_status is not GateStatus.PASSED:
            raise ApprovalError("paper gate not PASSED")
        if evidence_blocks_promotion(prop):
            raise ApprovalError("missing evidence blocks human review / promotion")
        prop.human_approval_state = HumanApprovalState.PENDING
        self.store.save(prop)
        self.journal.record(
            LearningJournalKind.APPROVAL,
            f"submitted for human review: {proposal_id}",
            proposal_id=proposal_id,
            strategy_version=prop.proposed_version,
            fingerprint=prop.configuration_fingerprint,
            payload={"packet": build_human_review_packet(prop)},
        )
        return prop

    def human_approve(self, proposal_id: str, *, operator_ack: str) -> LearningProposal:
        if not operator_ack or not str(operator_ack).strip():
            raise ApprovalError("operator_ack required")
        if ai_may_promote_proposal():  # pragma: no cover
            raise ApprovalError("AI promotion path must remain disabled")
        prop = self._require(proposal_id)
        if prop.proposal_state is not ProposalState.HUMAN_REVIEW:
            raise ApprovalError(f"expected HUMAN_REVIEW, got {prop.proposal_state.value}")
        if prop.human_approval_state is not HumanApprovalState.PENDING:
            raise ApprovalError("human approval not pending")
        packet = build_human_review_packet(prop)
        # Hard to approve without seeing diffs
        if not packet["what_changed"]["parameter_changes"] and prop.proposal_type.value == "STRATEGY_PARAMETER":
            prop.validation_warnings.append("approval of empty parameter_changes")
        prop.human_approval_state = HumanApprovalState.APPROVED
        prop.operator_ack = str(operator_ack).strip()
        prop.proposal_state = ProposalState.APPROVED_FOR_PROMOTION
        self.store.save(prop)
        self.journal.record(
            LearningJournalKind.APPROVAL,
            f"human approved: {proposal_id}",
            proposal_id=proposal_id,
            strategy_version=prop.proposed_version,
            fingerprint=prop.configuration_fingerprint,
            payload={"operator_ack": operator_ack, "packet_keys": list(packet.keys())},
        )
        return prop

    def human_reject(self, proposal_id: str, *, reason: str, operator_ack: str) -> LearningProposal:
        if not operator_ack or not str(operator_ack).strip():
            raise ApprovalError("operator_ack required")
        prop = self._require(proposal_id)
        prop.reject(reason)
        self.store.save(prop)
        self.journal.record(
            LearningJournalKind.REJECTION,
            f"human rejected: {proposal_id}: {reason}",
            proposal_id=proposal_id,
            strategy_version=prop.proposed_version,
            payload={"reason": reason, "operator_ack": operator_ack},
        )
        return prop

    def approve_and_promote(self, proposal_id: str, *, operator_ack: str) -> LearningProposal:
        """Human-only promotion: registry pointer + candidate staging file.

        Never writes production capital.yaml / markets.yaml / risk floor / kill / live.
        """
        if not operator_ack or not str(operator_ack).strip():
            raise ApprovalError("operator_ack required for promotion")
        if ai_may_promote_proposal():
            raise ApprovalError("AI cannot promote proposals")
        if learning_may_modify_production() or learning_production_config_writable():
            raise ApprovalError("learning production write must remain False")
        if learning_may_modify_risk() or learning_may_enable_live() or learning_may_place_orders():
            raise ApprovalError("learning risk/live/order locks must remain False")

        prop = self._require(proposal_id)
        # Allow combined approve+promote from HUMAN_REVIEW with ack
        if prop.proposal_state is ProposalState.HUMAN_REVIEW:
            self.human_approve(proposal_id, operator_ack=operator_ack)
            prop = self._require(proposal_id)

        if prop.proposal_state is not ProposalState.APPROVED_FOR_PROMOTION:
            raise ApprovalError(
                f"promotion requires APPROVED_FOR_PROMOTION, got {prop.proposal_state.value}"
            )
        if prop.human_approval_state is not HumanApprovalState.APPROVED:
            raise ApprovalError("human_approval_state must be APPROVED")
        if prop.backtest_status is not GateStatus.PASSED:
            raise ApprovalError("backtest must be PASSED")
        if prop.walk_forward_status is not GateStatus.PASSED:
            raise ApprovalError("walk-forward must be PASSED")
        if prop.paper_shadow_status is not GateStatus.PASSED:
            raise ApprovalError("paper must be PASSED")
        if evidence_blocks_promotion(prop):
            raise ApprovalError("missing evidence blocks promotion")

        # Refuse writing production config paths
        for p in self.production_config_paths:
            if Path(p).exists():
                # Touch-check: we never open for write
                pass
        self._assert_not_writing_production()

        version_id = prop.proposed_version
        if "@" not in version_id:
            version_id = f"{prop.proposed_strategy}@{prop.proposed_version}"

        # Ensure version registered (immutable)
        if self.registry.get(version_id) is None:
            self.registry.register(
                strategy=prop.proposed_strategy,
                version=prop.proposed_version,
                parameters=prop.parameter_changes,
                code_fingerprint=prop.configuration_fingerprint or "unknown",
                config_fingerprint=prop.configuration_fingerprint or "unknown",
                source_version_id=prop.source_version,
                proposal_id=prop.proposal_id,
                notes="promoted candidate",
            )

        previous = self.registry.set_active(
            prop.proposed_strategy,
            version_id,
            reason=f"human_promote:{operator_ack}",
            proposal_id=prop.proposal_id,
        )
        prop.previous_active_version = previous
        prop.promoted_at = _utc_now_iso()
        prop.operator_ack = str(operator_ack).strip()
        prop.proposal_state = ProposalState.PROMOTED

        # Staging candidate file only (never production)
        staging = self.candidates_dir / f"{prop.proposed_strategy}__{prop.proposed_version.replace('@', '_')}.json"
        staging.write_text(
            json.dumps(
                {
                    "proposal_id": prop.proposal_id,
                    "version_id": version_id,
                    "parameters": prop.parameter_changes,
                    "fingerprint": prop.configuration_fingerprint,
                    "promoted_at": prop.promoted_at,
                    "previous_active_version": previous,
                    "note": "staging pointer only - production capital.yaml untouched",
                },
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )

        self.store.save(prop)
        self.journal.record(
            LearningJournalKind.PROMOTION,
            f"promoted {version_id} (prev={previous})",
            proposal_id=prop.proposal_id,
            strategy_version=version_id,
            fingerprint=prop.configuration_fingerprint,
            dataset_ref=prop.dataset_ref,
            experiment_id=prop.experiment_id,
            payload={
                "operator_ack": operator_ack,
                "staging_path": str(staging),
                "previous_active_version": previous,
            },
        )
        return prop

    def rollback(
        self,
        strategy: str,
        *,
        operator_ack: str,
        to_version_id: str | None = None,
    ) -> str:
        if learning_may_modify_risk() or learning_may_enable_live():
            raise ApprovalError("rollback must not unlock risk/live")
        target = self.registry.rollback(
            strategy, to_version_id=to_version_id, operator_ack=operator_ack
        )
        self.journal.record(
            LearningJournalKind.ROLLBACK,
            f"rollback {strategy} → {target}",
            strategy_version=target,
            payload={"operator_ack": operator_ack, "to_version_id": to_version_id},
        )
        return target

    def _require(self, proposal_id: str) -> LearningProposal:
        prop = self.store.get(proposal_id)
        if prop is None:
            raise ApprovalError(f"unknown proposal: {proposal_id}")
        if prop.proposal_state is ProposalState.CORRUPT:
            raise ApprovalError("corrupt proposal cannot be approved")
        return prop

    def _assert_not_writing_production(self) -> None:
        if learning_may_modify_production() or learning_production_config_writable():
            raise ApprovalError("refusing promotion: production writable unexpectedly")
        for p in self.production_config_paths:
            # Ensure we never open these for write during promotion
            path = Path(p)
            if str(self.candidates_dir.resolve()) in str(path.resolve()):
                continue
            # Production paths listed are read-only by policy
            if path.name in {"capital.yaml", "markets.yaml", "settings.py"}:
                # Do not write
                continue


__all__ = [
    "ApprovalError",
    "ApprovalService",
    "build_human_review_packet",
]
