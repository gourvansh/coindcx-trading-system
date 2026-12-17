"""Structured logging helpers (Phase 9). Never log secrets."""

from __future__ import annotations

import logging
from typing import Any, Mapping

_BANNED = ("secret", "api_key", "apikey", "password", "token", "authorization", "signature")
_log = logging.getLogger("trading_bot")


def redact(payload: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in payload.items():
        if any(b in str(k).lower() for b in _BANNED):
            out[k] = "***REDACTED***"
        elif isinstance(v, Mapping):
            out[k] = redact(v)  # type: ignore[arg-type]
        else:
            out[k] = v
    return out


def log_event(event_type: str, payload: Mapping[str, Any] | None = None, *, level: int = logging.INFO) -> None:
    _log.log(level, "%s %s", event_type, redact(dict(payload or {})))


__all__ = ["log_event", "redact"]
