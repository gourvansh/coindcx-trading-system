"""AI advisory contracts (Phase 11).

Structured JSON opinion only. Free-form text is NEVER executable.
AI cannot approve/reject trades, place orders, or mutate risk controls.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence


class AdvisoryType(str, Enum):
    """Request / response type for an advisory."""

    SIGNAL_EXPLAIN = "signal_explain"
    RISK_EXPLAIN = "risk_explain"
    MARKET_SUMMARY = "market_summary"
    ANOMALY = "anomaly"
    PAPER_SUMMARY = "paper_summary"
    BACKTEST_SUMMARY = "backtest_summary"
    OPERATOR_QA = "operator_qa"
    SYSTEM_HEALTH = "system_health"
    FAILURE = "failure"


class SafetyClassification(str, Enum):
    """How operators should treat the advisory."""

    ADVISORY_ONLY = "ADVISORY_ONLY"
    INFORMATIONAL = "INFORMATIONAL"
    CAUTION = "CAUTION"
    UNAVAILABLE = "UNAVAILABLE"
    REJECTED_UNSAFE = "REJECTED_UNSAFE"


class ValidationStatus(str, Enum):
    """Post-parse grounding / schema validation outcome."""

    OK = "OK"
    MALFORMED_JSON = "MALFORMED_JSON"
    HALLUCINATED_FIELDS = "HALLUCINATED_FIELDS"
    MISSING_CONTEXT = "MISSING_CONTEXT"
    UNSUPPORTED_TOOL = "UNSUPPORTED_TOOL"
    TIMEOUT = "TIMEOUT"
    UNAVAILABLE = "UNAVAILABLE"
    RATE_LIMITED = "RATE_LIMITED"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
    PROMPT_INJECTION_DETECTED = "PROMPT_INJECTION_DETECTED"


# Stable failure code returned when advisory path cannot produce content.
AI_ADVISORY_UNAVAILABLE = "AI_ADVISORY_UNAVAILABLE"
DATA_UNAVAILABLE = "DATA_UNAVAILABLE"


@dataclass(frozen=True, slots=True)
class ContextRef:
    """Pointer to a fact source used to build / ground the advisory."""

    kind: str  # market | candles | indicators | structure | regime | signal | score | risk | portfolio | trades | events | backtest | paper | health | qa
    id: str = ""
    symbol: str | None = None
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if v is not None}


@dataclass(frozen=True, slots=True)
class AIAdvisory:
    """Structured advisory - secondary opinion; never execution authority.

    Field separation (ARCHITECTURE §12):
    - authoritative_facts: copied from deterministic system state (ground truth)
    - calculated_facts: derived deterministically from those facts (no invention)
    - ai_observations: model interpretation / narrative (non-executable)
    - uncertainty: explicit unknowns / low-confidence notes
    Free-form explanation text is NOT an instruction and MUST NOT be executed.
    """

    advisory_id: str
    ts: str
    context_ref: Sequence[ContextRef]
    model_id: str
    model_version: str
    advisory_type: AdvisoryType
    authoritative_facts: Mapping[str, Any] = field(default_factory=dict)
    calculated_facts: Mapping[str, Any] = field(default_factory=dict)
    ai_observations: Mapping[str, Any] = field(default_factory=dict)
    uncertainty: Sequence[str] = field(default_factory=tuple)
    evidence_refs: Sequence[str] = field(default_factory=tuple)
    confidence: float | None = None
    explanation: str = ""
    safety_classification: SafetyClassification = SafetyClassification.ADVISORY_ONLY
    validation_status: ValidationStatus = ValidationStatus.OK
    success: bool = True
    failure_code: str | None = None
    latency_ms: float | None = None
    # Explicit: AI never carries trade approval authority
    may_override_risk: bool = False
    may_place_orders: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "advisory_id": self.advisory_id,
            "ts": self.ts,
            "context_ref": [c.to_dict() for c in self.context_ref],
            "model_id": self.model_id,
            "model_version": self.model_version,
            "advisory_type": self.advisory_type.value,
            "authoritative_facts": dict(self.authoritative_facts),
            "calculated_facts": dict(self.calculated_facts),
            "ai_observations": dict(self.ai_observations),
            "uncertainty": list(self.uncertainty),
            "evidence_refs": list(self.evidence_refs),
            "confidence": self.confidence,
            "explanation": self.explanation,
            "safety_classification": self.safety_classification.value,
            "validation_status": self.validation_status.value,
            "success": self.success,
            "failure_code": self.failure_code,
            "latency_ms": self.latency_ms,
            "may_override_risk": False,
            "may_place_orders": False,
            "executable": False,
            "authority": "ADVISORY_ONLY",
        }

    @classmethod
    def unavailable(
        cls,
        *,
        advisory_id: str,
        ts: str,
        advisory_type: AdvisoryType,
        model_id: str = "none",
        model_version: str = "0",
        reason: str = AI_ADVISORY_UNAVAILABLE,
        validation_status: ValidationStatus = ValidationStatus.UNAVAILABLE,
        context_ref: Sequence[ContextRef] | None = None,
        latency_ms: float | None = None,
        authoritative_facts: Mapping[str, Any] | None = None,
    ) -> "AIAdvisory":
        return cls(
            advisory_id=advisory_id,
            ts=ts,
            context_ref=tuple(context_ref or ()),
            model_id=model_id,
            model_version=model_version,
            advisory_type=AdvisoryType.FAILURE
            if advisory_type is not AdvisoryType.FAILURE
            else advisory_type,
            authoritative_facts=dict(authoritative_facts or {}),
            calculated_facts={},
            ai_observations={"note": reason},
            uncertainty=(reason,),
            evidence_refs=(),
            confidence=None,
            explanation=f"Advisory unavailable: {reason}",
            safety_classification=SafetyClassification.UNAVAILABLE,
            validation_status=validation_status,
            success=False,
            failure_code=reason if reason == AI_ADVISORY_UNAVAILABLE else reason,
            latency_ms=latency_ms,
        )


__all__ = [
    "AI_ADVISORY_UNAVAILABLE",
    "DATA_UNAVAILABLE",
    "AIAdvisory",
    "AdvisoryType",
    "ContextRef",
    "SafetyClassification",
    "ValidationStatus",
]
