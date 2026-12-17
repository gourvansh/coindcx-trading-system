"""Phase 9 paper trading journal - structured events, no secrets."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


_BANNED = ("secret", "api_key", "apikey", "password", "token", "authorization", "signature")


def _redact(payload: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in payload.items():
        if any(b in str(k).lower() for b in _BANNED):
            out[k] = "***REDACTED***"
        elif isinstance(v, Mapping):
            out[k] = _redact(v)
        else:
            out[k] = v
    return out


@dataclass(frozen=True, slots=True)
class JournalEvent:
    timestamp: str
    event_type: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"timestamp": self.timestamp, "event_type": self.event_type, "payload": _redact(dict(self.payload))}


@dataclass(slots=True)
class PaperJournal:
    """Append-only in-memory journal (optionally mirrored to a list sink)."""

    _events: list[JournalEvent] = field(default_factory=list, repr=False)

    def record(self, event_type: str, payload: Mapping[str, Any] | None = None) -> JournalEvent:
        ev = JournalEvent(timestamp=_utc_now_iso(), event_type=str(event_type), payload=_redact(dict(payload or {})))
        self._events.append(ev)
        return ev

    def __call__(self, event_type: str, payload: Mapping[str, Any] | None = None) -> JournalEvent:
        return self.record(event_type, payload)

    @property
    def events(self) -> Sequence[JournalEvent]:
        return tuple(self._events)

    def clear(self) -> None:
        self._events.clear()

    def __len__(self) -> int:
        return len(self._events)

    def as_dicts(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in self._events]


__all__ = ["JournalEvent", "PaperJournal"]
