"""LearningProposal contract and lifecycle (Phase 12).

Every output is a **proposal**, never a silent production change.
Lifecycle:
  DRAFT → BACKTEST_REQUIRED → BACKTEST_PASSED → WALK_FORWARD_REQUIRED
  → WALK_FORWARD_PASSED → PAPER_REQUIRED → PAPER_PASSED → HUMAN_REVIEW
  → APPROVED_FOR_PROMOTION → PROMOTED
Failure / rejection: BACKTEST_FAILED, WALK_FORWARD_FAILED, PAPER_FAILED,
REJECTED, WITHDRAWN, CORRUPT.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping, Sequence
from uuid import uuid4


class ProposalType(str, Enum):
    STRATEGY_PARAMETER = "STRATEGY_PARAMETER"
    STRATEGY_LOGIC = "STRATEGY_LOGIC"
    REGIME = "REGIME"
    EXECUTION_QUALITY = "EXECUTION_QUALITY"
    DATA_QUALITY = "DATA_QUALITY"
    RISK_OBSERVATION = "RISK_OBSERVATION"


class ProposalOrigin(str, Enum):
    HUMAN = "human-generated"
    AI = "AI-generated"
    SYSTEM = "system-generated"


class ProposalState(str, Enum):
    DRAFT = "DRAFT"
    BACKTEST_REQUIRED = "BACKTEST_REQUIRED"
    BACKTEST_PASSED = "BACKTEST_PASSED"
    BACKTEST_FAILED = "BACKTEST_FAILED"
    WALK_FORWARD_REQUIRED = "WALK_FORWARD_REQUIRED"
    WALK_FORWARD_PASSED = "WALK_FORWARD_PASSED"
    WALK_FORWARD_FAILED = "WALK_FORWARD_FAILED"
    PAPER_REQUIRED = "PAPER_REQUIRED"
    PAPER_PASSED = "PAPER_PASSED"
    PAPER_FAILED = "PAPER_FAILED"
    HUMAN_REVIEW = "HUMAN_REVIEW"
    APPROVED_FOR_PROMOTION = "APPROVED_FOR_PROMOTION"
    PROMOTED = "PROMOTED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"
    CORRUPT = "CORRUPT"


class HumanApprovalState(str, Enum):
    NOT_REQUESTED = "NOT_REQUESTED"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


class GateStatus(str, Enum):
    NOT_RUN = "NOT_RUN"
    REQUIRED = "REQUIRED"
    PASSED = "PASSED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    WARNING = "WARNING"


# Forward-only happy-path transitions (failure/terminal handled separately).
_FORWARD: dict[ProposalState, ProposalState] = {
    ProposalState.DRAFT: ProposalState.BACKTEST_REQUIRED,
    ProposalState.BACKTEST_REQUIRED: ProposalState.BACKTEST_PASSED,
    ProposalState.BACKTEST_PASSED: ProposalState.WALK_FORWARD_REQUIRED,
    ProposalState.WALK_FORWARD_REQUIRED: ProposalState.WALK_FORWARD_PASSED,
    ProposalState.WALK_FORWARD_PASSED: ProposalState.PAPER_REQUIRED,
    ProposalState.PAPER_REQUIRED: ProposalState.PAPER_PASSED,
    ProposalState.PAPER_PASSED: ProposalState.HUMAN_REVIEW,
    ProposalState.HUMAN_REVIEW: ProposalState.APPROVED_FOR_PROMOTION,
    ProposalState.APPROVED_FOR_PROMOTION: ProposalState.PROMOTED,
}

_FAILURE_MAP: dict[ProposalState, ProposalState] = {
    ProposalState.BACKTEST_REQUIRED: ProposalState.BACKTEST_FAILED,
    ProposalState.WALK_FORWARD_REQUIRED: ProposalState.WALK_FORWARD_FAILED,
    ProposalState.PAPER_REQUIRED: ProposalState.PAPER_FAILED,
}

_TERMINAL = frozenset(
    {
        ProposalState.PROMOTED,
        ProposalState.REJECTED,
        ProposalState.WITHDRAWN,
        ProposalState.CORRUPT,
        ProposalState.BACKTEST_FAILED,
        ProposalState.WALK_FORWARD_FAILED,
        ProposalState.PAPER_FAILED,
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_proposal_id() -> str:
    return f"lp_{uuid4().hex[:12]}"


@dataclass(slots=True)
class LearningProposal:
    """Machine-readable learning proposal. Never auto-applied to production."""

    proposal_id: str
    created_at: str
    proposal_type: ProposalType
    origin: ProposalOrigin
    source_strategy: str
    source_version: str
    proposed_strategy: str
    proposed_version: str
    parameter_changes: dict[str, Any] = field(default_factory=dict)
    rationale: str = ""
    evidence_references: list[dict[str, Any]] = field(default_factory=list)
    affected_regimes: list[str] = field(default_factory=list)
    expected_behavior_change: str = ""
    risk_implications: str = ""
    historical_performance_evidence: dict[str, Any] = field(default_factory=dict)
    backtest_status: GateStatus = GateStatus.NOT_RUN
    walk_forward_status: GateStatus = GateStatus.NOT_RUN
    paper_shadow_status: GateStatus = GateStatus.NOT_RUN
    validation_warnings: list[str] = field(default_factory=list)
    proposal_state: ProposalState = ProposalState.DRAFT
    human_approval_state: HumanApprovalState = HumanApprovalState.NOT_REQUESTED
    configuration_fingerprint: str = ""
    experiment_id: str | None = None
    dataset_ref: str | None = None
    selection_methodology: dict[str, Any] = field(default_factory=dict)
    evaluated_configs: list[dict[str, Any]] = field(default_factory=list)
    unsuccessful_candidates: list[dict[str, Any]] = field(default_factory=list)
    baseline_metrics: dict[str, Any] = field(default_factory=dict)
    candidate_metrics: dict[str, Any] = field(default_factory=dict)
    evaluation_notes: list[str] = field(default_factory=list)
    operator_ack: str | None = None
    promoted_at: str | None = None
    previous_active_version: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "created_at": self.created_at,
            "proposal_type": self.proposal_type.value,
            "origin": self.origin.value,
            "source_strategy": self.source_strategy,
            "source_version": self.source_version,
            "proposed_strategy": self.proposed_strategy,
            "proposed_version": self.proposed_version,
            "parameter_changes": dict(self.parameter_changes),
            "rationale": self.rationale,
            "evidence_references": list(self.evidence_references),
            "affected_regimes": list(self.affected_regimes),
            "expected_behavior_change": self.expected_behavior_change,
            "risk_implications": self.risk_implications,
            "historical_performance_evidence": dict(self.historical_performance_evidence),
            "backtest_status": self.backtest_status.value,
            "walk_forward_status": self.walk_forward_status.value,
            "paper_shadow_status": self.paper_shadow_status.value,
            "validation_warnings": list(self.validation_warnings),
            "proposal_state": self.proposal_state.value,
            "human_approval_state": self.human_approval_state.value,
            "configuration_fingerprint": self.configuration_fingerprint,
            "experiment_id": self.experiment_id,
            "dataset_ref": self.dataset_ref,
            "selection_methodology": dict(self.selection_methodology),
            "evaluated_configs": list(self.evaluated_configs),
            "unsuccessful_candidates": list(self.unsuccessful_candidates),
            "baseline_metrics": dict(self.baseline_metrics),
            "candidate_metrics": dict(self.candidate_metrics),
            "evaluation_notes": list(self.evaluation_notes),
            "operator_ack": self.operator_ack,
            "promoted_at": self.promoted_at,
            "previous_active_version": self.previous_active_version,
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LearningProposal":
        if not isinstance(data, Mapping) or "proposal_id" not in data:
            raise ValueError("corrupt proposal: missing proposal_id")
        try:
            return cls(
                proposal_id=str(data["proposal_id"]),
                created_at=str(data.get("created_at") or _utc_now_iso()),
                proposal_type=ProposalType(str(data.get("proposal_type") or ProposalType.STRATEGY_PARAMETER.value)),
                origin=ProposalOrigin(str(data.get("origin") or ProposalOrigin.SYSTEM.value)),
                source_strategy=str(data.get("source_strategy") or ""),
                source_version=str(data.get("source_version") or ""),
                proposed_strategy=str(data.get("proposed_strategy") or ""),
                proposed_version=str(data.get("proposed_version") or ""),
                parameter_changes=dict(data.get("parameter_changes") or {}),
                rationale=str(data.get("rationale") or ""),
                evidence_references=[dict(x) for x in (data.get("evidence_references") or [])],
                affected_regimes=[str(x) for x in (data.get("affected_regimes") or [])],
                expected_behavior_change=str(data.get("expected_behavior_change") or ""),
                risk_implications=str(data.get("risk_implications") or ""),
                historical_performance_evidence=dict(data.get("historical_performance_evidence") or {}),
                backtest_status=GateStatus(str(data.get("backtest_status") or GateStatus.NOT_RUN.value)),
                walk_forward_status=GateStatus(str(data.get("walk_forward_status") or GateStatus.NOT_RUN.value)),
                paper_shadow_status=GateStatus(str(data.get("paper_shadow_status") or GateStatus.NOT_RUN.value)),
                validation_warnings=[str(x) for x in (data.get("validation_warnings") or [])],
                proposal_state=ProposalState(str(data.get("proposal_state") or ProposalState.DRAFT.value)),
                human_approval_state=HumanApprovalState(
                    str(data.get("human_approval_state") or HumanApprovalState.NOT_REQUESTED.value)
                ),
                configuration_fingerprint=str(data.get("configuration_fingerprint") or ""),
                experiment_id=data.get("experiment_id"),
                dataset_ref=data.get("dataset_ref"),
                selection_methodology=dict(data.get("selection_methodology") or {}),
                evaluated_configs=[dict(x) for x in (data.get("evaluated_configs") or [])],
                unsuccessful_candidates=[dict(x) for x in (data.get("unsuccessful_candidates") or [])],
                baseline_metrics=dict(data.get("baseline_metrics") or {}),
                candidate_metrics=dict(data.get("candidate_metrics") or {}),
                evaluation_notes=[str(x) for x in (data.get("evaluation_notes") or [])],
                operator_ack=data.get("operator_ack"),
                promoted_at=data.get("promoted_at"),
                previous_active_version=data.get("previous_active_version"),
                meta=dict(data.get("meta") or {}),
            )
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError(f"corrupt proposal payload: {exc}") from exc

    def is_terminal(self) -> bool:
        return self.proposal_state in _TERMINAL

    def advance(self) -> None:
        if self.proposal_state in _TERMINAL:
            raise ValueError(f"cannot advance terminal state {self.proposal_state.value}")
        nxt = _FORWARD.get(self.proposal_state)
        if nxt is None:
            raise ValueError(f"no forward transition from {self.proposal_state.value}")
        self.proposal_state = nxt

    def mark_gate_failed(self) -> None:
        failed = _FAILURE_MAP.get(self.proposal_state)
        if failed is None:
            raise ValueError(f"cannot mark failure from {self.proposal_state.value}")
        self.proposal_state = failed

    def reject(self, reason: str = "") -> None:
        self.proposal_state = ProposalState.REJECTED
        self.human_approval_state = HumanApprovalState.REJECTED
        if reason:
            self.validation_warnings.append(f"rejected: {reason}")

    def withdraw(self, reason: str = "") -> None:
        self.proposal_state = ProposalState.WITHDRAWN
        self.human_approval_state = HumanApprovalState.WITHDRAWN
        if reason:
            self.validation_warnings.append(f"withdrawn: {reason}")


def create_proposal(
    *,
    proposal_type: ProposalType | str,
    origin: ProposalOrigin | str,
    source_strategy: str,
    source_version: str,
    proposed_strategy: str | None = None,
    proposed_version: str,
    parameter_changes: Mapping[str, Any] | None = None,
    rationale: str = "",
    evidence_references: Sequence[Mapping[str, Any]] | None = None,
    affected_regimes: Sequence[str] | None = None,
    expected_behavior_change: str = "",
    risk_implications: str = "",
    historical_performance_evidence: Mapping[str, Any] | None = None,
    configuration_fingerprint: str = "",
    dataset_ref: str | None = None,
    experiment_id: str | None = None,
) -> LearningProposal:
    """Create a DRAFT proposal (candidate version; never mutates source)."""
    ptype = proposal_type if isinstance(proposal_type, ProposalType) else ProposalType(str(proposal_type))
    orig = origin if isinstance(origin, ProposalOrigin) else ProposalOrigin(str(origin))
    return LearningProposal(
        proposal_id=new_proposal_id(),
        created_at=_utc_now_iso(),
        proposal_type=ptype,
        origin=orig,
        source_strategy=source_strategy,
        source_version=source_version,
        proposed_strategy=proposed_strategy or source_strategy,
        proposed_version=proposed_version,
        parameter_changes=dict(parameter_changes or {}),
        rationale=rationale,
        evidence_references=[dict(x) for x in (evidence_references or [])],
        affected_regimes=[str(x) for x in (affected_regimes or [])],
        expected_behavior_change=expected_behavior_change,
        risk_implications=risk_implications,
        historical_performance_evidence=dict(historical_performance_evidence or {}),
        configuration_fingerprint=configuration_fingerprint,
        dataset_ref=dataset_ref,
        experiment_id=experiment_id,
        proposal_state=ProposalState.DRAFT,
        backtest_status=GateStatus.NOT_RUN,
        walk_forward_status=GateStatus.NOT_RUN,
        paper_shadow_status=GateStatus.NOT_RUN,
    )


__all__ = [
    "GateStatus",
    "HumanApprovalState",
    "LearningProposal",
    "ProposalOrigin",
    "ProposalState",
    "ProposalType",
    "create_proposal",
    "new_proposal_id",
]
