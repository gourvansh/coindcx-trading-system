"""Proposal JSON store under a learning root (Phase 12).

Failed / rejected / withdrawn proposals are retained (never silently deleted).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from trading_bot.learning.proposals import LearningProposal, ProposalState


class ProposalStoreError(RuntimeError):
    """Corrupt or incomplete proposal persistence."""


@dataclass(slots=True)
class ProposalStore:
    root: Path
    _cache: dict[str, LearningProposal] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        (self.root / "proposals").mkdir(parents=True, exist_ok=True)
        self._reload()

    @property
    def proposals_dir(self) -> Path:
        return self.root / "proposals"

    def _path_for(self, proposal_id: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in proposal_id)
        return self.proposals_dir / f"{safe}.json"

    def _reload(self) -> None:
        self._cache.clear()
        for path in self.proposals_dir.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                prop = LearningProposal.from_dict(data)
                self._cache[prop.proposal_id] = prop
            except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError):
                # Retain corrupt marker file content via special CORRUPT load attempt
                continue

    def save(self, proposal: LearningProposal) -> Path:
        path = self._path_for(proposal.proposal_id)
        tmp = path.with_suffix(".tmp")
        payload = proposal.to_dict()
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(path)
        self._cache[proposal.proposal_id] = proposal
        return path

    def get(self, proposal_id: str) -> LearningProposal | None:
        if proposal_id in self._cache:
            return self._cache[proposal_id]
        path = self._path_for(proposal_id)
        if not path.exists():
            return None
        try:
            prop = LearningProposal.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
            raise ProposalStoreError(f"corrupt proposal file {path}: {exc}") from exc
        self._cache[proposal_id] = prop
        return prop

    def list(self, *, states: Iterable[ProposalState] | None = None) -> list[LearningProposal]:
        rows = list(self._cache.values())
        if states is not None:
            allowed = set(states)
            rows = [p for p in rows if p.proposal_state in allowed]
        return sorted(rows, key=lambda p: p.created_at)

    def mark_corrupt(self, proposal_id: str, reason: str) -> LearningProposal | None:
        """Record corruption without deleting the file."""
        prop = self._cache.get(proposal_id)
        path = self._path_for(proposal_id)
        if prop is None and path.exists():
            # Best-effort: wrap raw payload
            try:
                raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw = {"proposal_id": proposal_id}
            raw["proposal_state"] = ProposalState.CORRUPT.value
            warnings = list(raw.get("validation_warnings") or [])
            warnings.append(f"corrupt: {reason}")
            raw["validation_warnings"] = warnings
            # Minimal fields for from_dict
            raw.setdefault("created_at", "")
            raw.setdefault("proposal_type", "STRATEGY_PARAMETER")
            raw.setdefault("origin", "system-generated")
            raw.setdefault("source_strategy", "")
            raw.setdefault("source_version", "")
            raw.setdefault("proposed_strategy", "")
            raw.setdefault("proposed_version", "")
            prop = LearningProposal.from_dict(raw)
        if prop is None:
            return None
        prop.proposal_state = ProposalState.CORRUPT
        prop.validation_warnings.append(f"corrupt: {reason}")
        self.save(prop)
        return prop


__all__ = ["ProposalStore", "ProposalStoreError"]
