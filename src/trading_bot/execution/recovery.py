"""Crash recovery for live orders (Phase 13).

Paths: before submit, after send, after accept, before/after persist,
during/after fills, cancel. Reconstruct exchange truth before new risk.
Unknown-state → NO NEW LIVE RISK.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Mapping, Protocol

from trading_bot.execution.idempotency import IdempotencyStore
from trading_bot.execution.models import LiveOrderRecord, LiveOrderStatus


class CrashPhase(str, Enum):
    BEFORE_SUBMIT = "BEFORE_SUBMIT"
    AFTER_SEND = "AFTER_SEND"
    AFTER_ACCEPT = "AFTER_ACCEPT"
    BEFORE_PERSIST = "BEFORE_PERSIST"
    AFTER_PERSIST = "AFTER_PERSIST"
    DURING_FILLS = "DURING_FILLS"
    AFTER_FILLS = "AFTER_FILLS"
    DURING_CANCEL = "DURING_CANCEL"
    AFTER_CANCEL = "AFTER_CANCEL"
    UNKNOWN = "UNKNOWN"


class ExchangeProbe(Protocol):
    def get_order_status(
        self,
        *,
        order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> LiveOrderRecord: ...


JournalHook = Callable[[str, Mapping[str, Any]], None]


def _noop(_e: str, _p: Mapping[str, Any]) -> None:
    return None


@dataclass
class RecoveryResult:
    safe_for_new_risk: bool
    phase: CrashPhase
    reconstructed: LiveOrderRecord | None = None
    action: str = ""
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "safe_for_new_risk": self.safe_for_new_risk,
            "phase": self.phase.value,
            "action": self.action,
            "detail": self.detail,
            "client_order_id": (
                self.reconstructed.client_order_id if self.reconstructed else None
            ),
            "status": (
                self.reconstructed.status.value if self.reconstructed else None
            ),
        }


@dataclass
class CrashRecovery:
    """Reconstruct exchange truth; block new risk while uncertain."""

    idempotency: IdempotencyStore = field(default_factory=IdempotencyStore)
    journal: JournalHook = field(default=_noop)
    block_new_risk: bool = False

    def note_phase(self, client_order_id: str, phase: CrashPhase) -> None:
        if phase in (
            CrashPhase.AFTER_SEND,
            CrashPhase.BEFORE_PERSIST,
            CrashPhase.UNKNOWN,
        ):
            self.idempotency.mark_uncertain(client_order_id)
            self.block_new_risk = True
            self.journal(
                "LIVE_RECOVERY_UNCERTAIN",
                {"client_order_id": client_order_id, "phase": phase.value},
            )

    def recover(
        self,
        *,
        client_order_id: str,
        phase: CrashPhase,
        exchange: ExchangeProbe,
        local: LiveOrderRecord | None = None,
    ) -> RecoveryResult:
        """Query exchange; never blind-retry create under uncertainty."""
        cid = str(client_order_id)

        if phase is CrashPhase.BEFORE_SUBMIT:
            # Nothing sent - clear uncertain, allow new risk for *other* keys
            self.idempotency.clear_uncertain(cid)
            return RecoveryResult(
                safe_for_new_risk=not bool(self.idempotency.uncertain),
                phase=phase,
                reconstructed=local,
                action="noop",
                detail="nothing_sent",
            )

        try:
            remote = exchange.get_order_status(client_order_id=cid)
        except Exception as exc:
            self.idempotency.mark_uncertain(cid)
            self.block_new_risk = True
            self.journal(
                "LIVE_RECOVERY_QUERY_FAILED",
                {"client_order_id": cid, "error": type(exc).__name__},
            )
            return RecoveryResult(
                safe_for_new_risk=False,
                phase=CrashPhase.UNKNOWN,
                reconstructed=local,
                action="fail_closed",
                detail=f"query_failed:{type(exc).__name__}",
            )

        # Persist reconstructed truth
        self.idempotency.mark_executed(cid, remote.to_dict())
        if remote.status in (
            LiveOrderStatus.UNKNOWN,
            LiveOrderStatus.TIMEOUT,
            LiveOrderStatus.PENDING_SUBMIT,
        ):
            self.block_new_risk = True
            return RecoveryResult(
                safe_for_new_risk=False,
                phase=phase,
                reconstructed=remote,
                action="hold",
                detail="exchange_unknown_or_pending",
            )

        self.idempotency.clear_uncertain(cid)
        self.block_new_risk = bool(self.idempotency.uncertain)
        action = "adopt_exchange_truth"
        if remote.status is LiveOrderStatus.REJECTED:
            action = "adopt_rejected"
        elif remote.status is LiveOrderStatus.FILLED:
            action = "adopt_filled"
        elif remote.status is LiveOrderStatus.CANCELLED:
            action = "adopt_cancelled"

        self.journal(
            "LIVE_RECOVERY_DONE",
            {
                "client_order_id": cid,
                "status": remote.status.value,
                "filled_qty": remote.filled_qty,
                "action": action,
            },
        )
        return RecoveryResult(
            safe_for_new_risk=not self.block_new_risk,
            phase=phase,
            reconstructed=remote,
            action=action,
            detail="ok",
        )


__all__ = ["CrashPhase", "CrashRecovery", "RecoveryResult"]
