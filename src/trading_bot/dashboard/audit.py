"""Operational audit trail for dashboard / emergency-stop (Phase 10)."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from trading_bot.dashboard.secrets import redact_mapping


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True, slots=True)
class AuditEvent:
    timestamp: str
    event_type: str
    actor: str
    severity: str
    reason: str | None = None
    symbol: str | None = None
    transition: str | None = None
    related_ids: tuple[str, ...] = ()
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "actor": self.actor,
            "severity": self.severity,
            "reason": self.reason,
            "symbol": self.symbol,
            "transition": self.transition,
            "related_ids": list(self.related_ids),
            "extra": redact_mapping(dict(self.extra)),
        }


@dataclass(slots=True)
class AuditLog:
    """Append-only audit log with optional JSONL persistence (no secrets)."""

    path: Path | None = None
    _events: list[AuditEvent] = field(default_factory=list, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def record(
        self,
        event_type: str,
        *,
        actor: str,
        severity: str = "INFO",
        reason: str | None = None,
        symbol: str | None = None,
        transition: str | None = None,
        related_ids: Sequence[str] | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> AuditEvent:
        ev = AuditEvent(
            timestamp=_utc_now_iso(),
            event_type=str(event_type),
            actor=str(actor or "unknown"),
            severity=str(severity or "INFO"),
            reason=reason,
            symbol=symbol,
            transition=transition,
            related_ids=tuple(str(x) for x in (related_ids or ())),
            extra=redact_mapping(dict(extra or {})),
        )
        with self._lock:
            self._events.append(ev)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(ev.to_dict(), sort_keys=True) + "\n")
        return ev

    @property
    def events(self) -> Sequence[AuditEvent]:
        with self._lock:
            return tuple(self._events)

    def as_dicts(self, *, limit: int | None = None) -> list[dict[str, Any]]:
        with self._lock:
            items = list(self._events)
        if limit is not None and limit >= 0:
            items = items[-limit:]
        return [e.to_dict() for e in items]

    def clear(self) -> None:
        with self._lock:
            self._events.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._events)


__all__ = ["AuditEvent", "AuditLog"]
