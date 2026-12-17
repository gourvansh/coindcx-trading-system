"""Immutable strategy version registry (Phase 12).

Versions are never overwritten. Promotion only moves the active pointer.
Rollback restores a previous pointer; history is preserved.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def format_version_id(strategy: str, version: str) -> str:
    """Canonical id e.g. breakout@1.0.0."""
    s = str(strategy).strip()
    v = str(version).strip()
    if "@" in v and v.startswith(s + "@"):
        return v
    if "@" in v:
        return v
    return f"{s}@{v}"


@dataclass(frozen=True, slots=True)
class StrategyVersionRecord:
    version_id: str
    strategy: str
    version: str
    parameters: Mapping[str, Any]
    code_fingerprint: str
    config_fingerprint: str
    created_at: str
    source_version_id: str | None = None
    proposal_id: str | None = None
    notes: str = ""
    meta: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version_id": self.version_id,
            "strategy": self.strategy,
            "version": self.version,
            "parameters": dict(self.parameters),
            "code_fingerprint": self.code_fingerprint,
            "config_fingerprint": self.config_fingerprint,
            "created_at": self.created_at,
            "source_version_id": self.source_version_id,
            "proposal_id": self.proposal_id,
            "notes": self.notes,
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "StrategyVersionRecord":
        return cls(
            version_id=str(data["version_id"]),
            strategy=str(data["strategy"]),
            version=str(data["version"]),
            parameters=dict(data.get("parameters") or {}),
            code_fingerprint=str(data.get("code_fingerprint") or ""),
            config_fingerprint=str(data.get("config_fingerprint") or ""),
            created_at=str(data.get("created_at") or _utc_now_iso()),
            source_version_id=data.get("source_version_id"),
            proposal_id=data.get("proposal_id"),
            notes=str(data.get("notes") or ""),
            meta=dict(data.get("meta") or {}),
        )


@dataclass(slots=True)
class VersionRegistry:
    """Append-only version store + active pointer per strategy."""

    root: Path
    _versions: dict[str, StrategyVersionRecord] = field(default_factory=dict, repr=False)
    _active: dict[str, str] = field(default_factory=dict, repr=False)
    _history: list[dict[str, Any]] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        self.root = Path(self.root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._load()

    @property
    def versions_path(self) -> Path:
        return self.root / "versions.json"

    @property
    def active_path(self) -> Path:
        return self.root / "active.json"

    @property
    def history_path(self) -> Path:
        return self.root / "promotion_history.jsonl"

    def _load(self) -> None:
        if self.versions_path.exists():
            raw = json.loads(self.versions_path.read_text(encoding="utf-8"))
            for item in raw.get("versions") or []:
                rec = StrategyVersionRecord.from_dict(item)
                self._versions[rec.version_id] = rec
        if self.active_path.exists():
            self._active = {
                str(k): str(v)
                for k, v in (json.loads(self.active_path.read_text(encoding="utf-8")) or {}).items()
            }
        if self.history_path.exists():
            for line in self.history_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line:
                    self._history.append(json.loads(line))

    def _persist_versions(self) -> None:
        payload = {"versions": [v.to_dict() for v in self._versions.values()]}
        tmp = self.versions_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(self.versions_path)

    def _persist_active(self) -> None:
        tmp = self.active_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._active, indent=2, sort_keys=True), encoding="utf-8")
        tmp.replace(self.active_path)

    def _append_history(self, event: Mapping[str, Any]) -> None:
        row = dict(event)
        row.setdefault("ts", _utc_now_iso())
        self._history.append(row)
        with self.history_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")

    def get(self, version_id: str) -> StrategyVersionRecord | None:
        return self._versions.get(version_id)

    def list_versions(self, strategy: str | None = None) -> list[StrategyVersionRecord]:
        rows = list(self._versions.values())
        if strategy is not None:
            rows = [r for r in rows if r.strategy == strategy]
        return sorted(rows, key=lambda r: r.created_at)

    def active_version(self, strategy: str) -> str | None:
        return self._active.get(strategy)

    def register(
        self,
        *,
        strategy: str,
        version: str,
        parameters: Mapping[str, Any],
        code_fingerprint: str,
        config_fingerprint: str,
        source_version_id: str | None = None,
        proposal_id: str | None = None,
        notes: str = "",
        meta: Mapping[str, Any] | None = None,
        set_active: bool = False,
    ) -> StrategyVersionRecord:
        """Create an immutable candidate/source version. Never overwrite."""
        version_id = format_version_id(strategy, version)
        if version_id in self._versions:
            raise ValueError(f"version already exists (immutable): {version_id}")
        rec = StrategyVersionRecord(
            version_id=version_id,
            strategy=strategy,
            version=version if "@" not in version else version.split("@", 1)[-1],
            parameters=dict(parameters),
            code_fingerprint=code_fingerprint,
            config_fingerprint=config_fingerprint,
            created_at=_utc_now_iso(),
            source_version_id=source_version_id,
            proposal_id=proposal_id,
            notes=notes,
            meta=dict(meta or {}),
        )
        self._versions[version_id] = rec
        self._persist_versions()
        if set_active:
            self.set_active(strategy, version_id, reason="register_set_active")
        return rec

    def set_active(self, strategy: str, version_id: str, *, reason: str, proposal_id: str | None = None) -> str | None:
        """Move active pointer. Returns previous active version_id."""
        if version_id not in self._versions:
            raise KeyError(f"unknown version: {version_id}")
        rec = self._versions[version_id]
        if rec.strategy != strategy:
            raise ValueError(f"version {version_id} belongs to {rec.strategy}, not {strategy}")
        previous = self._active.get(strategy)
        self._active[strategy] = version_id
        self._persist_active()
        self._append_history(
            {
                "event": "set_active",
                "strategy": strategy,
                "version_id": version_id,
                "previous": previous,
                "reason": reason,
                "proposal_id": proposal_id,
            }
        )
        return previous

    def rollback(self, strategy: str, *, to_version_id: str | None = None, operator_ack: str) -> str:
        """Explicit rollback to previous or named version. Never deletes history."""
        if not operator_ack or not str(operator_ack).strip():
            raise PermissionError("rollback requires non-empty operator_ack")
        current = self._active.get(strategy)
        if current is None:
            raise ValueError(f"no active version for {strategy}")
        target = to_version_id
        if target is None:
            # Prefer previous from history
            for ev in reversed(self._history):
                if ev.get("strategy") == strategy and ev.get("previous"):
                    target = str(ev["previous"])
                    break
        if target is None:
            raise ValueError("no previous version available for rollback")
        if target not in self._versions:
            raise KeyError(f"unknown rollback target: {target}")
        if target == current:
            raise ValueError("rollback target is already active")
        prev = self.set_active(strategy, target, reason=f"rollback:{operator_ack}", proposal_id=None)
        self._append_history(
            {
                "event": "rollback",
                "strategy": strategy,
                "version_id": target,
                "previous": prev,
                "operator_ack": operator_ack,
            }
        )
        return target

    def history(self) -> list[dict[str, Any]]:
        return list(self._history)


__all__ = [
    "StrategyVersionRecord",
    "VersionRegistry",
    "format_version_id",
]
