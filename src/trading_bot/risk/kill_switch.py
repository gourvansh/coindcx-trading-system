"""Kill switch - Phase 0 real implementation + Phase 7 persistence.

AI / automated advisors must never clear the switch. Clearing requires
explicit human_ack=True. State is serializable for auditable persistence.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping


class KillSwitchClearError(PermissionError):
    """Raised when clear is attempted without human acknowledgment."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class KillSwitch:
    """Process-local kill switch state (persistable)."""

    engaged: bool = False
    reason: str | None = None
    engaged_at: str | None = None
    cleared_at: str | None = None
    _engage_count: int = field(default=0, repr=False)

    def engage(self, reason: str) -> None:
        """Engage the kill switch with a human-readable reason."""
        text = (reason or "").strip() or "unspecified"
        self.engaged = True
        self.reason = text
        self.engaged_at = _utc_now_iso()
        self.cleared_at = None
        self._engage_count += 1

    def clear(self, *, human_ack: bool = False) -> None:
        """Clear only when human_ack is True. AI cannot clear."""
        if not human_ack:
            raise KillSwitchClearError(
                "KillSwitch.clear requires human_ack=True; AI cannot clear"
            )
        self.engaged = False
        self.reason = None
        self.cleared_at = _utc_now_iso()

    @property
    def is_engaged(self) -> bool:
        return self.engaged

    def to_dict(self) -> dict[str, Any]:
        """Serializable snapshot (no secrets)."""
        return {
            "engaged": bool(self.engaged),
            "reason": self.reason,
            "engaged_at": self.engaged_at,
            "cleared_at": self.cleared_at,
            "engage_count": int(self._engage_count),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "KillSwitch":
        ks = cls(
            engaged=bool(data.get("engaged", False)),
            reason=data.get("reason"),
            engaged_at=data.get("engaged_at"),
            cleared_at=data.get("cleared_at"),
        )
        ks._engage_count = int(data.get("engage_count", 0) or 0)
        return ks

    def save(self, path: str | Path) -> None:
        """Persist state to a JSON file (auditable)."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "KillSwitch":
        """Load persisted state; missing file → disengaged switch."""
        p = Path(path)
        if not p.is_file():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("kill switch persistence must be a JSON object")
        return cls.from_dict(raw)
