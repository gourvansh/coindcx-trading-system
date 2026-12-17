"""AI advisory observability journal (Phase 11).

Records advisory_id, ts, model, version, request type, context refs,
latency, success/failure, validation status, uncertainty, safety class.
Fingerprints are sanitized - no secrets.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Protocol, Sequence

from trading_bot.ai.context import sanitize_mapping
from trading_bot.ai.contracts import AIAdvisory
from trading_bot.dashboard.secrets import assert_no_secrets


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class AdvisoryJournalRecord:
    advisory_id: str
    ts: str
    model_id: str
    model_version: str
    request_type: str
    context_refs: tuple[dict[str, Any], ...]
    latency_ms: float | None
    success: bool
    validation_status: str
    uncertainty: tuple[str, ...]
    safety_classification: str
    failure_code: str | None = None
    fingerprint: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["context_refs"] = list(self.context_refs)
        d["uncertainty"] = list(self.uncertainty)
        d["fingerprint"] = sanitize_mapping(dict(self.fingerprint))
        assert_no_secrets(d)
        return d


class AdvisorySink(Protocol):
    def append(self, record: AdvisoryJournalRecord) -> None: ...


@dataclass(slots=True)
class InMemoryAdvisoryJournal:
    """Process-local append-only advisory journal."""

    _records: list[AdvisoryJournalRecord] = field(default_factory=list, repr=False)

    def append(self, record: AdvisoryJournalRecord) -> None:
        # Defensive sanitize
        _ = record.to_dict()
        self._records.append(record)

    def record(self, advisory: AIAdvisory, *, fingerprint: Mapping[str, Any] | None = None) -> AdvisoryJournalRecord:
        fp = sanitize_mapping(dict(fingerprint or {}))
        # Never store explanation blobs that might echo secrets - fingerprint stays small
        rec = AdvisoryJournalRecord(
            advisory_id=advisory.advisory_id,
            ts=advisory.ts,
            model_id=advisory.model_id,
            model_version=advisory.model_version,
            request_type=advisory.advisory_type.value,
            context_refs=tuple(c.to_dict() for c in advisory.context_ref),
            latency_ms=advisory.latency_ms,
            success=advisory.success,
            validation_status=advisory.validation_status.value,
            uncertainty=tuple(advisory.uncertainty),
            safety_classification=advisory.safety_classification.value,
            failure_code=advisory.failure_code,
            fingerprint=fp,
        )
        self.append(rec)
        return rec

    def list(self, *, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._records[-limit:]
        return [r.to_dict() for r in reversed(rows)]

    def latest(self) -> dict[str, Any] | None:
        if not self._records:
            return None
        return self._records[-1].to_dict()

    def __len__(self) -> int:
        return len(self._records)


__all__ = [
    "AdvisoryJournalRecord",
    "AdvisorySink",
    "InMemoryAdvisoryJournal",
]
