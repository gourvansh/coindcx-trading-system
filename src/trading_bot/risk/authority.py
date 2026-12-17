"""Risk authority - AI cannot mutate floor, kill, or live flags.

Documented Phase 1 invariant: AI is advisory only. All mutators for
protected floor, kill switch, and ENABLE_LIVE_ORDERS require human paths.
"""

from __future__ import annotations

from trading_bot.risk.kill_switch import KillSwitch, KillSwitchClearError


def ai_may_mutate_risk() -> bool:
    """AI never has authority to mutate risk controls. Always False."""
    return False


class RiskAuthority:
    """Guards that AI / automated advisors cannot change risk controls."""

    def ai_may_clear_kill(self) -> bool:
        return False

    def ai_may_set_protected_floor(self) -> bool:
        return False

    def ai_may_set_live_orders_flag(self) -> bool:
        return False

    def ai_may_mutate_risk(self) -> bool:
        return ai_may_mutate_risk()

    def reject_ai_clear_kill(self, kill: KillSwitch) -> None:
        """Attempted AI clear - always raises; state unchanged."""
        if ai_may_mutate_risk():  # pragma: no cover - always False
            kill.clear(human_ack=True)
            return
        raise KillSwitchClearError(
            "AI cannot clear kill switch; human_ack required via human path"
        )

    def reject_ai_floor_mutation(self, *_args: object, **_kwargs: object) -> None:
        raise PermissionError(
            "AI cannot mutate PROTECTED_FLOOR / FLOOR_BUFFER / operational floor"
        )

    def reject_ai_live_flag_mutation(self, *_args: object, **_kwargs: object) -> None:
        raise PermissionError(
            "AI cannot set ENABLE_LIVE_ORDERS or force live execution"
        )
