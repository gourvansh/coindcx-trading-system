"""Phase 15 go-live checklist - human-acked, audited, fail-closed.

Required before any LIVE_TINY order path can submit.
Process restart invalidates a previously VALID checklist (loads as EXPIRED),
matching LiveAuthorization restart semantics. TTL also expires validity.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from trading_bot.dashboard.secrets import redact_mapping

JournalHook = Callable[[str, Mapping[str, Any]], None]

# Distinct from live-auth phrase I_AUTHORIZE_LIVE_TRADING.
TINY_LIVE_CONFIRMATION = "I_AUTHORIZE_TINY_LIVE"

FORBIDDEN_OPERATORS: frozenset[str] = frozenset(
    {
        "ai",
        "learning",
        "strategy",
        "system",
        "startup",
        "system_boot",
        "orchestrator",
        "dashboard",
        "dashboard_read",
    }
)

# All items required; key → human-readable label.
REQUIRED_CHECKLIST_ITEMS: tuple[tuple[str, str], ...] = (
    ("mode_live_tiny", "MODE will be LIVE_TINY (not accidental LIVE)"),
    ("enable_live_orders", "ENABLE_LIVE_ORDERS will be true"),
    ("live_execution_env", "LIVE_EXECUTION_ENV ∈ {mac, vps} for real; mock_test for tests"),
    ("credentials_present", "Credentials present (boolean ack; never store secrets)"),
    ("ip_bound_key", "IP-bound / least-privilege API key acknowledged"),
    ("kill_clear", "Kill switch clear (or will re-check at submit)"),
    ("capital_clear", "Capital protection clear (or will re-check at submit)"),
    ("equity_known", "Equity / account known (or will re-check at submit)"),
    ("data_freshness", "Market data freshness healthy (or will re-check at submit)"),
    ("reconcile_healthy", "Reconcile healthy (or will re-check at submit)"),
    ("shadow_reviewed", "Phase 14 shadow comparison reviewed"),
    ("tiny_caps_ack", "LIVE_TINY notional/order caps acknowledged"),
    ("floor_ack", "₹500 protected floor / no floor override acknowledged"),
)


class ChecklistState(str, Enum):
    INCOMPLETE = "INCOMPLETE"
    VALID = "VALID"
    EXPIRED = "EXPIRED"
    REVOKED = "REVOKED"


class TinyLiveChecklistError(PermissionError):
    """Checklist transition / precondition failed."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_now_iso() -> str:
    return _utc_now().isoformat()


def _noop_journal(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


@dataclass(frozen=True, slots=True)
class ChecklistItemResult:
    key: str
    label: str
    acknowledged: bool
    detail: str = ""


@dataclass(frozen=True, slots=True)
class ChecklistEvaluation:
    complete: bool
    state: ChecklistState
    results: tuple[ChecklistItemResult, ...]
    missing: tuple[str, ...] = ()
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "complete": self.complete,
            "state": self.state.value,
            "missing": list(self.missing),
            "detail": self.detail,
            "results": [
                {
                    "key": r.key,
                    "label": r.label,
                    "acknowledged": r.acknowledged,
                    "detail": r.detail,
                }
                for r in self.results
            ],
        }


@dataclass
class TinyLiveChecklist:
    """In-process tiny-live go-live checklist. Persistable; restart-safe."""

    state: ChecklistState = ChecklistState.INCOMPLETE
    operator_id: str | None = None
    confirmed_at: str | None = None
    expires_at: str | None = None
    revoked_at: str | None = None
    item_acks: dict[str, bool] = field(default_factory=dict)
    live_execution_env_ack: str = ""
    ttl_hours: float = 8.0
    audit: list[dict[str, Any]] = field(default_factory=list, repr=False)
    journal: JournalHook = field(default=_noop_journal, repr=False)

    # --- queries ----------------------------------------------------------

    def _expire_if_needed(self) -> None:
        if self.state is not ChecklistState.VALID:
            return
        if not self.expires_at:
            self._set_state(ChecklistState.EXPIRED, actor="system", reason="missing_expiry")
            return
        try:
            exp = datetime.fromisoformat(self.expires_at)
        except ValueError:
            self._set_state(ChecklistState.EXPIRED, actor="system", reason="bad_expiry")
            return
        if _utc_now() >= exp:
            self._set_state(ChecklistState.EXPIRED, actor="system", reason="ttl_elapsed")

    @property
    def is_valid(self) -> bool:
        self._expire_if_needed()
        return self.state is ChecklistState.VALID

    def is_checklist_valid(self) -> bool:
        """Fail-closed helper used by gates."""
        return self.is_valid

    def _set_state(
        self,
        new_state: ChecklistState,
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
        self.journal("TINY_LIVE_CHECKLIST_TRANSITION", cleaned)

    # --- evaluate / acknowledge -------------------------------------------

    def evaluate_checklist(
        self,
        *,
        items: Mapping[str, bool] | None = None,
        live_execution_env: str | None = None,
    ) -> ChecklistEvaluation:
        """Evaluate required items. Does not mutate validity by itself."""
        acks = dict(self.item_acks)
        if items:
            for k, v in items.items():
                acks[k] = bool(v)
        env = (
            live_execution_env
            if live_execution_env is not None
            else self.live_execution_env_ack
        )
        env_l = str(env or "").strip().lower()
        results: list[ChecklistItemResult] = []
        missing: list[str] = []
        for key, label in REQUIRED_CHECKLIST_ITEMS:
            ok = bool(acks.get(key))
            detail = ""
            if key == "live_execution_env":
                env_ok = env_l in {"mac", "vps", "mock_test"}
                ok = ok and env_ok
                detail = f"env={env_l!r}"
                if not env_ok:
                    missing.append(key)
            elif not ok:
                missing.append(key)
            results.append(
                ChecklistItemResult(key=key, label=label, acknowledged=ok, detail=detail)
            )
        complete = len(missing) == 0
        self._expire_if_needed()
        state = self.state if complete else ChecklistState.INCOMPLETE
        if complete and self.state is ChecklistState.VALID:
            state = ChecklistState.VALID
        elif not complete:
            state = ChecklistState.INCOMPLETE
        else:
            state = self.state
        return ChecklistEvaluation(
            complete=complete,
            state=state,
            results=tuple(results),
            missing=tuple(missing),
            detail="all required items acknowledged" if complete else "missing required items",
        )

    def acknowledge_checklist(
        self,
        *,
        operator_id: str,
        confirmation: str,
        items: Mapping[str, bool],
        live_execution_env: str,
        authenticated: bool = True,
        ttl_hours: float | None = None,
    ) -> ChecklistEvaluation:
        """Human ack all required items + confirmation phrase → VALID (TTL-bound)."""
        if not authenticated:
            raise TinyLiveChecklistError("acknowledge requires authenticated operator")
        op = (operator_id or "").strip()
        if not op or op.lower() in FORBIDDEN_OPERATORS:
            raise TinyLiveChecklistError(f"acknowledge refused for operator_id={operator_id!r}")
        if confirmation != TINY_LIVE_CONFIRMATION:
            raise TinyLiveChecklistError("acknowledge confirmation phrase mismatch")
        env = str(live_execution_env or "").strip().lower()
        if env not in {"mac", "vps", "mock_test"}:
            raise TinyLiveChecklistError(
                f"live_execution_env={live_execution_env!r}; need mac|vps|mock_test"
            )
        # Require every required key present and true
        normalized: dict[str, bool] = {}
        for key, _label in REQUIRED_CHECKLIST_ITEMS:
            if key not in items or not bool(items[key]):
                raise TinyLiveChecklistError(f"required checklist item not acknowledged: {key}")
            normalized[key] = True
        ttl = float(ttl_hours if ttl_hours is not None else self.ttl_hours)
        if ttl <= 0:
            raise TinyLiveChecklistError("ttl_hours must be > 0")
        # Clamp to documented 4–24h operational band (allow test overrides via explicit <4 if needed)
        if ttl_hours is None and not (4.0 <= ttl <= 24.0):
            # Default path: keep configured ttl if slightly outside; still fail absurd
            if ttl > 72 or ttl < 0.01:
                raise TinyLiveChecklistError("ttl_hours out of sane range")
        now = _utc_now()
        self.operator_id = op
        self.item_acks = normalized
        self.live_execution_env_ack = env
        self.confirmed_at = now.isoformat()
        self.expires_at = (now + timedelta(hours=ttl)).isoformat()
        self.revoked_at = None
        self.ttl_hours = ttl
        self._set_state(
            ChecklistState.VALID,
            actor=op,
            reason="checklist_acknowledged",
            extra={
                "ttl_hours": ttl,
                "expires_at": self.expires_at,
                "live_execution_env": env,
                "items": sorted(normalized.keys()),
            },
        )
        return self.evaluate_checklist()

    def revoke(self, *, operator_id: str, reason: str = "revoked") -> None:
        self.revoked_at = _utc_now_iso()
        self._set_state(ChecklistState.REVOKED, actor=operator_id, reason=reason)

    def invalidate(self, *, actor: str = "system", reason: str = "invalidated") -> None:
        """Force EXPIRED (e.g. process restart policy)."""
        self._set_state(ChecklistState.EXPIRED, actor=actor, reason=reason)
        self.expires_at = _utc_now_iso()

    # --- persistence (VALID never silently restored across restart) -------

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state.value,
            "operator_id": self.operator_id,
            "confirmed_at": self.confirmed_at,
            "expires_at": self.expires_at,
            "revoked_at": self.revoked_at,
            "item_acks": dict(self.item_acks),
            "live_execution_env_ack": self.live_execution_env_ack,
            "ttl_hours": float(self.ttl_hours),
            "audit": list(self.audit[-50:]),
        }

    @classmethod
    def from_dict(
        cls, data: Mapping[str, Any], *, on_process_start: bool = False
    ) -> "TinyLiveChecklist":
        raw_state = str(data.get("state", ChecklistState.INCOMPLETE.value))
        try:
            state = ChecklistState(raw_state)
        except ValueError:
            state = ChecklistState.INCOMPLETE
        # Process restart must NOT silently restore VALID.
        if on_process_start and state is ChecklistState.VALID:
            state = ChecklistState.EXPIRED
        cl = cls(
            state=state,
            operator_id=data.get("operator_id"),
            confirmed_at=data.get("confirmed_at"),
            expires_at=(
                None
                if (on_process_start and raw_state == ChecklistState.VALID.value)
                else data.get("expires_at")
            ),
            revoked_at=data.get("revoked_at"),
            item_acks=dict(data.get("item_acks") or {}),
            live_execution_env_ack=str(data.get("live_execution_env_ack") or ""),
            ttl_hours=float(data.get("ttl_hours", 8.0) or 8.0),
            audit=list(data.get("audit") or []),
        )
        if on_process_start and raw_state == ChecklistState.VALID.value:
            cl.audit.append(
                {
                    "from": ChecklistState.VALID.value,
                    "to": ChecklistState.EXPIRED.value,
                    "actor": "process_restart",
                    "reason": "VALID checklist not restored across restart",
                    "timestamp": _utc_now_iso(),
                }
            )
        return cl

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(
            json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    @classmethod
    def load(cls, path: str | Path, *, on_process_start: bool = True) -> "TinyLiveChecklist":
        p = Path(path)
        if not p.is_file():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("tiny live checklist persistence must be a JSON object")
        return cls.from_dict(raw, on_process_start=on_process_start)

    def audit_tail(self, *, limit: int = 20) -> Sequence[dict[str, Any]]:
        return tuple(self.audit[-limit:])


def all_items_acked(value: bool = True) -> dict[str, bool]:
    """Helper for tests / ops scripts - all required keys set to value."""
    return {key: bool(value) for key, _ in REQUIRED_CHECKLIST_ITEMS}


__all__ = [
    "FORBIDDEN_OPERATORS",
    "REQUIRED_CHECKLIST_ITEMS",
    "TINY_LIVE_CONFIRMATION",
    "ChecklistEvaluation",
    "ChecklistItemResult",
    "ChecklistState",
    "TinyLiveChecklist",
    "TinyLiveChecklistError",
    "all_items_acked",
]
