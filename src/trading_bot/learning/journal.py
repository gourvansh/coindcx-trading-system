"""Learning journal (Phase 12) + paper journal re-exports for compatibility.

Persists: observation, hypothesis, proposal, experiments, results,
rejected proposals, approval/rejection, promotion, rollback.
Secrets are redacted. History is reconstructable and append-only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Mapping
from uuid import uuid4

from trading_bot.dashboard.secrets import assert_no_secrets, redact_mapping
from trading_bot.paper.journal import JournalEvent, PaperJournal


class LearningJournalKind(str, Enum):
    OBSERVATION = "observation"
    HYPOTHESIS = "hypothesis"
    PROPOSAL = "proposal"
    EXPERIMENT = "experiment"
    RESULT = "result"
    REJECTED = "rejected"
    APPROVAL = "approval"
    REJECTION = "rejection"
    PROMOTION = "promotion"
    ROLLBACK = "rollback"
    FAILURE = "failure"
    WARNING = "warning"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class LearningJournalEntry:
    entry_id: str
    ts: str
    kind: LearningJournalKind
    summary: str
    strategy_version: str | None = None
    proposal_id: str | None = None
    dataset_ref: str | None = None
    experiment_id: str | None = None
    fingerprint: str | None = None
    payload: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = {
            "entry_id": self.entry_id,
            "ts": self.ts,
            "kind": self.kind.value,
            "summary": self.summary,
            "strategy_version": self.strategy_version,
            "proposal_id": self.proposal_id,
            "dataset_ref": self.dataset_ref,
            "experiment_id": self.experiment_id,
            "fingerprint": self.fingerprint,
            "payload": redact_mapping(dict(self.payload)),
        }
        assert_no_secrets(d)
        return d

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LearningJournalEntry":
        return cls(
            entry_id=str(data["entry_id"]),
            ts=str(data.get("ts") or _utc_now_iso()),
            kind=LearningJournalKind(str(data["kind"])),
            summary=str(data.get("summary") or ""),
            strategy_version=data.get("strategy_version"),
            proposal_id=data.get("proposal_id"),
            dataset_ref=data.get("dataset_ref"),
            experiment_id=data.get("experiment_id"),
            fingerprint=data.get("fingerprint"),
            payload=dict(data.get("payload") or {}),
        )


@dataclass(slots=True)
class LearningJournal:
    """Append-only JSONL learning journal."""

    path: Path
    _entries: list[LearningJournalEntry] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                self._entries.append(LearningJournalEntry.from_dict(json.loads(line)))

    def append(self, entry: LearningJournalEntry) -> LearningJournalEntry:
        row = entry.to_dict()
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
        self._entries.append(entry)
        return entry

    def record(
        self,
        kind: LearningJournalKind | str,
        summary: str,
        *,
        strategy_version: str | None = None,
        proposal_id: str | None = None,
        dataset_ref: str | None = None,
        experiment_id: str | None = None,
        fingerprint: str | None = None,
        payload: Mapping[str, Any] | None = None,
    ) -> LearningJournalEntry:
        k = kind if isinstance(kind, LearningJournalKind) else LearningJournalKind(str(kind))
        entry = LearningJournalEntry(
            entry_id=f"lje_{uuid4().hex[:12]}",
            ts=_utc_now_iso(),
            kind=k,
            summary=summary,
            strategy_version=strategy_version,
            proposal_id=proposal_id,
            dataset_ref=dataset_ref,
            experiment_id=experiment_id,
            fingerprint=fingerprint,
            payload=dict(payload or {}),
        )
        return self.append(entry)

    def list(
        self,
        *,
        kind: LearningJournalKind | None = None,
        proposal_id: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        rows = self._entries
        if kind is not None:
            rows = [e for e in rows if e.kind is kind]
        if proposal_id is not None:
            rows = [e for e in rows if e.proposal_id == proposal_id]
        return [e.to_dict() for e in rows[-limit:]]

    def __len__(self) -> int:
        return len(self._entries)


__all__ = [
    "JournalEvent",
    "LearningJournal",
    "LearningJournalEntry",
    "LearningJournalKind",
    "PaperJournal",
]
