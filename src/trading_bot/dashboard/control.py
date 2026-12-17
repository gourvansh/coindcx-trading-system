"""Emergency-stop / resume control plane (Phase 10).

Authoritative path: authenticated + confirmation → KillSwitch.engage via
TradingFSM / RiskEngine → persist → audit → return verified backend state.
Never claims stopped without verifying kill_switch.is_engaged.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Callable

from trading_bot.orchestrator.states import SystemState

if TYPE_CHECKING:
    from trading_bot.dashboard.audit import AuditLog
    from trading_bot.dashboard.realtime import EventHub
    from trading_bot.orchestrator.fsm import TradingFSM
    from trading_bot.risk.engine import RiskEngine
    from trading_bot.risk.kill_switch import KillSwitch


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


CONSEQUENCES_EMERGENCY_STOP = [
    "Engage authoritative KillSwitch (blocks new entries and risk-increasing actions).",
    "Transition FSM to EMERGENCY_STOP (human_ack required to leave).",
    "Does NOT delete positions, reset PnL, or change strategy/risk parameters.",
    "Does NOT place, cancel, or modify exchange orders via CoinDCX write APIs.",
    "Resume requires a separate authorized backend action with human_ack.",
]

CONSEQUENCES_RESUME = [
    "Clear KillSwitch only with human_ack=True (AI cannot clear).",
    "Transition FSM out of EMERGENCY_STOP/HALTED only with human_ack.",
    "Does NOT re-enable live orders or mutate risk limits.",
    "Capital protection (if active) requires a separate human resume.",
]


@dataclass(slots=True)
class _PendingConfirm:
    token: str
    action: str
    expires_at: float
    actor: str


@dataclass(slots=True)
class ControlService:
    """Confirmation-token gate + authoritative kill/resume."""

    kill_switch: "KillSwitch | None" = None
    risk_engine: "RiskEngine | None" = None
    fsm: "TradingFSM | None" = None
    audit: "AuditLog | None" = None
    hub: "EventHub | None" = None
    confirm_ttl_sec: float = 60.0
    _pending: dict[str, _PendingConfirm] = field(default_factory=dict, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    # Optional injectables for failure simulation in tests
    persist_hook: Callable[[], None] | None = None
    backend_down: bool = False
    # Optional outbound alert (e.g. Telegram). Must never undo kill engagement.
    # Signature: (event: str, payload: dict) -> Any (prefer dict with ok/error, no secrets)
    alert_notifier: Callable[[str, dict[str, Any]], Any] | None = None

    def prepare(self, action: str, *, actor: str) -> dict[str, Any]:
        if action not in ("emergency_stop", "resume"):
            raise ValueError(f"unsupported action: {action}")
        token = secrets.token_urlsafe(24)
        expires = time.time() + float(self.confirm_ttl_sec)
        with self._lock:
            # Drop expired
            now = time.time()
            expired = [k for k, v in self._pending.items() if v.expires_at < now]
            for k in expired:
                del self._pending[k]
            self._pending[token] = _PendingConfirm(
                token=token, action=action, expires_at=expires, actor=actor
            )
        consequences = (
            CONSEQUENCES_EMERGENCY_STOP
            if action == "emergency_stop"
            else CONSEQUENCES_RESUME
        )
        return {
            "confirm_token": token,
            "expires_at": datetime.fromtimestamp(expires, tz=timezone.utc).isoformat(),
            "consequences": list(consequences),
            "message": (
                "Confirm with POST including confirm_token, reason, and acknowledged=true"
            ),
            "action": action,
        }

    def _consume_token(self, token: str, action: str) -> _PendingConfirm:
        with self._lock:
            pending = self._pending.pop(token, None)
        if pending is None:
            raise PermissionError("INVALID_OR_EXPIRED_CONFIRM_TOKEN")
        if pending.expires_at < time.time():
            raise PermissionError("INVALID_OR_EXPIRED_CONFIRM_TOKEN")
        if pending.action != action:
            raise PermissionError("CONFIRM_TOKEN_ACTION_MISMATCH")
        return pending

    def _verified_kill_state(self) -> dict[str, Any]:
        ks = self._resolve_kill()
        if ks is None:
            return {
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": {"engaged": None, "reason": None},
                "error": "KILL_SWITCH_UNAVAILABLE",
            }
        snap = ks.to_dict()
        engaged = bool(ks.is_engaged)
        return {
            "verified": True,
            "state": "EMERGENCY_STOP" if engaged else "CLEAR",
            "kill_switch": snap,
            "fsm": self.fsm.state.value if self.fsm is not None else None,
        }

    def _resolve_kill(self) -> "KillSwitch | None":
        if self.kill_switch is not None:
            return self.kill_switch
        if self.risk_engine is not None:
            return self.risk_engine.kill_switch
        if self.fsm is not None:
            return self.fsm.kill_switch
        return None

    def _dispatch_alert(self, event: str, payload: dict[str, Any]) -> dict[str, Any] | None:
        """Fire optional notifier. Failures are audited; never raise to caller."""
        if self.alert_notifier is None:
            return None
        try:
            raw = self.alert_notifier(event, dict(payload))
            if isinstance(raw, dict):
                info = {
                    k: raw.get(k)
                    for k in (
                        "ok",
                        "disabled",
                        "status_code",
                        "error",
                        "api_ok",
                        "message_id",
                        "description",
                    )
                    if k in raw
                }
            else:
                info = {"ok": bool(raw)}
            if not info.get("ok") and not info.get("disabled"):
                if self.audit is not None:
                    self.audit.record(
                        "TELEGRAM_ALERT_FAILED",
                        actor=str(payload.get("actor") or "system"),
                        severity="WARNING",
                        reason=str(payload.get("reason") or event),
                        extra={"event": event, "alert": info},
                    )
            elif info.get("ok"):
                if self.audit is not None:
                    self.audit.record(
                        "TELEGRAM_ALERT_SENT",
                        actor=str(payload.get("actor") or "system"),
                        severity="INFO",
                        reason=str(payload.get("reason") or event),
                        extra={
                            "event": event,
                            "message_id": info.get("message_id"),
                            "status_code": info.get("status_code"),
                        },
                    )
            return info
        except Exception as exc:  # noqa: BLE001
            info = {"ok": False, "error": type(exc).__name__}
            if self.audit is not None:
                self.audit.record(
                    "TELEGRAM_ALERT_FAILED",
                    actor=str(payload.get("actor") or "system"),
                    severity="WARNING",
                    reason=str(payload.get("reason") or event),
                    extra={"event": event, "alert": info},
                )
            return info

    def emergency_stop(
        self,
        *,
        confirm_token: str,
        reason: str,
        acknowledged: bool,
        actor: str,
    ) -> dict[str, Any]:
        if self.backend_down:
            if self.audit is not None:
                self.audit.record(
                    "EMERGENCY_STOP_FAILED",
                    actor=actor,
                    severity="CRITICAL",
                    reason="backend_down",
                    extra={"error": "BACKEND_UNAVAILABLE"},
                )
            return {
                "ok": False,
                "action": "emergency_stop",
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": {},
                "message": "Backend unavailable; stop NOT verified",
                "already_active": False,
                "error": "BACKEND_UNAVAILABLE",
            }
        if not acknowledged:
            raise PermissionError("ACKNOWLEDGEMENT_REQUIRED")
        text = (reason or "").strip()
        if not text:
            raise ValueError("reason required")
        self._consume_token(confirm_token, "emergency_stop")

        ks = self._resolve_kill()
        if ks is None and self.fsm is None and self.risk_engine is None:
            if self.audit is not None:
                self.audit.record(
                    "EMERGENCY_STOP_FAILED",
                    actor=actor,
                    severity="CRITICAL",
                    reason=text,
                    extra={"error": "NO_AUTHORITATIVE_BACKEND"},
                )
            return {
                "ok": False,
                "action": "emergency_stop",
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": {},
                "message": "No authoritative kill backend; stop NOT claimed",
                "already_active": False,
                "error": "NO_AUTHORITATIVE_BACKEND",
            }

        already = bool(ks.is_engaged) if ks is not None else False
        try:
            if self.fsm is not None:
                self.fsm.engage_kill_switch(text)
            elif self.risk_engine is not None:
                self.risk_engine.engage_kill_switch(text)
            elif ks is not None:
                ks.engage(text)
            if self.persist_hook is not None:
                self.persist_hook()
            elif self.risk_engine is not None:
                self.risk_engine._persist_kill()
        except Exception as exc:  # noqa: BLE001
            if self.audit is not None:
                self.audit.record(
                    "EMERGENCY_STOP_FAILED",
                    actor=actor,
                    severity="CRITICAL",
                    reason=text,
                    extra={"error": type(exc).__name__},
                )
            return {
                "ok": False,
                "action": "emergency_stop",
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": {},
                "message": f"Stop failed: {type(exc).__name__}; NOT verified",
                "already_active": already,
                "error": type(exc).__name__,
            }

        verified = self._verified_kill_state()
        if not verified.get("verified") or not (
            verified.get("kill_switch") or {}
        ).get("engaged"):
            if self.audit is not None:
                self.audit.record(
                    "EMERGENCY_STOP_UNVERIFIED",
                    actor=actor,
                    severity="CRITICAL",
                    reason=text,
                    extra={"verified": verified},
                )
            return {
                "ok": False,
                "action": "emergency_stop",
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": verified.get("kill_switch") or {},
                "fsm": verified.get("fsm"),
                "message": "Kill engage attempted but state NOT verified engaged",
                "already_active": already,
                "error": "STATE_UNVERIFIED",
            }

        audit_id = None
        if self.audit is not None:
            ev = self.audit.record(
                "EMERGENCY_STOP",
                actor=actor,
                severity="CRITICAL",
                reason=text,
                transition="→EMERGENCY_STOP",
                extra={
                    "already_active": already,
                    "kill": verified.get("kill_switch"),
                },
            )
            audit_id = f"{ev.timestamp}:{ev.event_type}"

        if self.hub is not None:
            self.hub.publish(
                "risk",
                {"alert": "KILL_SWITCH", "kill_switch": verified.get("kill_switch")},
            )
            self.hub.publish("health", {"fsm": verified.get("fsm")})

        telegram_alert = self._dispatch_alert(
            "EMERGENCY_STOP",
            {
                "reason": text,
                "actor": actor,
                "already_active": already,
                "state": "EMERGENCY_STOP",
            },
        )

        return {
            "ok": True,
            "action": "emergency_stop",
            "verified": True,
            "state": "EMERGENCY_STOP",
            "kill_switch": verified.get("kill_switch") or {},
            "fsm": verified.get("fsm"),
            "message": (
                "Kill switch already engaged (idempotent)"
                if already
                else "Emergency stop engaged and verified"
            ),
            "already_active": already,
            "audit_id": audit_id,
            "telegram_alert": telegram_alert,
        }

    def resume(
        self,
        *,
        confirm_token: str,
        reason: str,
        acknowledged: bool,
        human_ack: bool,
        actor: str,
    ) -> dict[str, Any]:
        """Authorized resume matching RISK.md - requires human_ack."""
        if self.backend_down:
            return {
                "ok": False,
                "action": "resume",
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": {},
                "message": "Backend unavailable; resume NOT verified",
                "error": "BACKEND_UNAVAILABLE",
            }
        if not acknowledged or not human_ack:
            raise PermissionError("HUMAN_ACK_REQUIRED")
        text = (reason or "").strip()
        if not text:
            raise ValueError("reason required")
        self._consume_token(confirm_token, "resume")

        ks = self._resolve_kill()
        if ks is None and self.risk_engine is None:
            return {
                "ok": False,
                "action": "resume",
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": {},
                "message": "No kill backend; resume NOT claimed",
                "error": "NO_AUTHORITATIVE_BACKEND",
            }

        try:
            if self.risk_engine is not None:
                self.risk_engine.clear_kill_switch(human_ack=True)
            elif ks is not None:
                ks.clear(human_ack=True)
            if self.fsm is not None and self.fsm.state in (
                SystemState.EMERGENCY_STOP,
                SystemState.HALTED,
            ):
                self.fsm.transition(SystemState.SAFE_MODE, human_ack=True)
            if self.persist_hook is not None:
                self.persist_hook()
            elif self.risk_engine is not None:
                self.risk_engine._persist_kill()
        except Exception as exc:  # noqa: BLE001
            if self.audit is not None:
                self.audit.record(
                    "RESUME_FAILED",
                    actor=actor,
                    severity="ERROR",
                    reason=text,
                    extra={"error": type(exc).__name__},
                )
            return {
                "ok": False,
                "action": "resume",
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "kill_switch": {},
                "message": f"Resume failed: {type(exc).__name__}",
                "error": type(exc).__name__,
            }

        verified = self._verified_kill_state()
        engaged = bool((verified.get("kill_switch") or {}).get("engaged"))
        if engaged:
            return {
                "ok": False,
                "action": "resume",
                "verified": True,
                "state": "EMERGENCY_STOP",
                "kill_switch": verified.get("kill_switch") or {},
                "fsm": verified.get("fsm"),
                "message": "Resume attempted but kill still engaged",
                "error": "STILL_ENGAGED",
            }

        if self.audit is not None:
            self.audit.record(
                "RESUME",
                actor=actor,
                severity="WARNING",
                reason=text,
                transition="EMERGENCY_STOP→SAFE_MODE",
                extra={"kill": verified.get("kill_switch")},
            )
        if self.hub is not None:
            self.hub.publish("risk", {"alert": "RESUME", "kill_switch": verified.get("kill_switch")})

        return {
            "ok": True,
            "action": "resume",
            "verified": True,
            "state": "CLEAR",
            "kill_switch": verified.get("kill_switch") or {},
            "fsm": verified.get("fsm"),
            "message": "Kill switch cleared with human_ack; FSM → SAFE_MODE if was stopped",
        }


__all__ = [
    "CONSEQUENCES_EMERGENCY_STOP",
    "CONSEQUENCES_RESUME",
    "ControlService",
]
