"""Explicit human live-authorization state machine (Phase 13).

DISABLED → ARMED → AUTHORIZED (+ EXPIRED / REVOKED).

Requires authenticated operator, confirmation phrase, reason, timestamp, audit.
AI / learning / strategy / dashboard-read / startup MUST NOT enable live.
Process restart MUST NOT silently restore AUTHORIZED.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from trading_bot.dashboard.secrets import redact_mapping

JournalHook = Callable[[str, Mapping[str, Any]], None]


class LiveAuthState(str, Enum):
    DISABLED = "DISABLED"
    ARMED = "ARMED"
    AUTHORIZED = "AUTHORIZED"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class LiveAuthError(PermissionError):
    """Authorization transition / precondition failed."""


# Confirmation phrase required to AUTHORIZE (human must type exactly).
AUTHORIZE_CONFIRMATION = "I_AUTHORIZE_LIVE_TRADING"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def _noop_journal(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


@dataclass
class LiveAuthorization:
    """In-process live authorization. Persistable, restart-safe (AUTHORIZED expires)."""

    state: LiveAuthState = LiveAuthState.DISABLED
    operator_id: str | None = None
    reason: str | None = None
    armed_at: str | None = None
    authorized_at: str | None = None
    expires_at: str | None = None
    revoked_at: str | None = None
    confirmation_token: str | None = None
    ttl_sec: int = 900
    audit: list[dict[str, Any]] = field(default_factory=list, repr=False)
    journal: JournalHook = field(default=_noop_journal, repr=False)

    # --- queries ----------------------------------------------------------

    @property
    def is_authorized(self) -> bool:
        self._expire_if_needed()
        return self.state is LiveAuthState.AUTHORIZED

    def _expire_if_needed(self) -> None:
        if self.state is not LiveAuthState.AUTHORIZED:
            return
        if not self.expires_at:
            self._set_state(LiveAuthState.EXPIRED, actor="system", reason="missing_expiry")
            return
        try:
            exp = datetime.fromisoformat(self.expires_at)
        except ValueError:
            self._set_state(LiveAuthState.EXPIRED, actor="system", reason="bad_expiry")
            return
        if _utc_now() >= exp:
            self._set_state(LiveAuthState.EXPIRED, actor="system", reason="ttl_elapsed")

    def _set_state(
        self,
        new_state: LiveAuthState,
        *,
        actor: str,
        reason: str | None = None,
        extra: Mapping[str, Any] | None = None,
    ) -> None:
        prev = self.state
        self.state = new_state
        payload = {
            "from": prev.value,
            "to": new_state.value,
            "actor": actor,
            "reason": reason,
            "operator_id": self.operator_id,
            "timestamp": _utc_now_iso(),
            **(dict(extra or {})),
        }
        cleaned = redact_mapping(payload)
        self.audit.append(cleaned)
        self.journal("LIVE_AUTH_TRANSITION", cleaned)

    # --- transitions ------------------------------------------------------

    def arm(
        self,
        *,
        operator_id: str,
        reason: str,
        authenticated: bool,
    ) -> None:
        """DISABLED / EXPIRED / REVOKED → ARMED. Requires authenticated operator."""
        if not authenticated:
            raise LiveAuthError("arm requires authenticated operator")
        op = (operator_id or "").strip()
        if not op or op.lower() in {"ai", "learning", "strategy", "system", "startup"}:
            raise LiveAuthError(f"arm refused for operator_id={operator_id!r}")
        text = (reason or "").strip()
        if len(text) < 8:
            raise LiveAuthError("arm requires a non-trivial reason (>=8 chars)")
        if self.state not in (
            LiveAuthState.DISABLED,
            LiveAuthState.EXPIRED,
            LiveAuthState.REVOKED,
            LiveAuthState.ARMED,
        ):
            raise LiveAuthError(f"cannot arm from state={self.state.value}")
        self.operator_id = op
        self.reason = text
        self.armed_at = _utc_now_iso()
        self.authorized_at = None
        self.expires_at = None
        self.revoked_at = None
        self.confirmation_token = secrets.token_hex(8)
        self._set_state(LiveAuthState.ARMED, actor=op, reason=text)

    def authorize(
        self,
        *,
        operator_id: str,
        confirmation: str,
        authenticated: bool,
        ttl_sec: int | None = None,
    ) -> None:
        """ARMED → AUTHORIZED. Requires exact confirmation phrase + same operator."""
        if not authenticated:
            raise LiveAuthError("authorize requires authenticated operator")
        if self.state is not LiveAuthState.ARMED:
            raise LiveAuthError(f"authorize requires ARMED; got {self.state.value}")
        op = (operator_id or "").strip()
        if op != self.operator_id:
            raise LiveAuthError("authorize operator_id must match arm operator")
        if confirmation != AUTHORIZE_CONFIRMATION:
            raise LiveAuthError("authorize confirmation phrase mismatch")
        ttl = int(ttl_sec if ttl_sec is not None else self.ttl_sec)
        if ttl <= 0:
            raise LiveAuthError("ttl_sec must be > 0")
        now = _utc_now()
        self.authorized_at = now.isoformat()
        from datetime import timedelta

        self.expires_at = (now + timedelta(seconds=ttl)).isoformat()
        self._set_state(
            LiveAuthState.AUTHORIZED,
            actor=op,
            reason=self.reason,
            extra={"ttl_sec": ttl, "expires_at": self.expires_at},
        )

    def revoke(self, *, operator_id: str, reason: str, authenticated: bool = True) -> None:
        """Any active state → REVOKED. Kill switch / emergency also call this."""
        if not authenticated and operator_id not in {"kill_switch", "system"}:
            raise LiveAuthError("revoke requires authenticated operator")
        text = (reason or "").strip() or "revoked"
        self.revoked_at = _utc_now_iso()
        self._set_state(LiveAuthState.REVOKED, actor=operator_id, reason=text)

    def disable(self, *, actor: str = "operator", reason: str = "disabled") -> None:
        self.operator_id = None
        self.reason = None
        self.armed_at = None
        self.authorized_at = None
        self.expires_at = None
        self.confirmation_token = None
        self._set_state(LiveAuthState.DISABLED, actor=actor, reason=reason)

    # --- forbidden actors -------------------------------------------------

    def refuse_non_human_enable(self, actor: str) -> None:
        """AI/learning/strategy/dashboard-read/startup must not enable live."""
        banned = {
            "ai",
            "learning",
            "strategy",
            "dashboard",
            "dashboard_read",
            "startup",
            "system_boot",
            "orchestrator",
        }
        if str(actor).strip().lower() in banned:
            raise LiveAuthError(f"{actor} cannot enable live authorization")

    # --- persistence (AUTHORIZED never silently restored) -----------------

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "operator_id": self.operator_id,
            "reason": self.reason,
            "armed_at": self.armed_at,
            "authorized_at": self.authorized_at,
            "expires_at": self.expires_at,
            "revoked_at": self.revoked_at,
            "ttl_sec": int(self.ttl_sec),
            # confirmation_token intentionally omitted from durable persist
            "audit": list(self.audit[-50:]),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, on_process_start: bool = False) -> "LiveAuthorization":
        raw_state = str(data.get("state", LiveAuthState.DISABLED.value))
        try:
            state = LiveAuthState(raw_state)
        except ValueError:
            state = LiveAuthState.DISABLED
        # Process restart must NOT silently restore AUTHORIZED.
        if on_process_start and state is LiveAuthState.AUTHORIZED:
            state = LiveAuthState.EXPIRED
        auth = cls(
            state=state,
            operator_id=data.get("operator_id"),
            reason=data.get("reason"),
            armed_at=data.get("armed_at"),
            authorized_at=data.get("authorized_at"),
            expires_at=None if (on_process_start and raw_state == LiveAuthState.AUTHORIZED.value) else data.get("expires_at"),
            revoked_at=data.get("revoked_at"),
            ttl_sec=int(data.get("ttl_sec", 900) or 900),
            audit=list(data.get("audit") or []),
        )
        if on_process_start and raw_state == LiveAuthState.AUTHORIZED.value:
            auth.audit.append(
                {
                    "from": LiveAuthState.AUTHORIZED.value,
                    "to": LiveAuthState.EXPIRED.value,
                    "actor": "process_restart",
                    "reason": "AUTHORIZED not restored across restart",
                    "timestamp": _utc_now_iso(),
                }
            )
        return auth

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path, *, on_process_start: bool = True) -> "LiveAuthorization":
        p = Path(path)
        if not p.is_file():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("live authorization persistence must be a JSON object")
        return cls.from_dict(raw, on_process_start=on_process_start)

    def audit_tail(self, *, limit: int = 20) -> Sequence[dict[str, Any]]:
        return tuple(self.audit[-limit:])


__all__ = [
    "AUTHORIZE_CONFIRMATION",
    "LiveAuthError",
    "LiveAuthState",
    "LiveAuthorization",
]
