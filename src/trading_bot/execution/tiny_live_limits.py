"""Phase 15 LIVE_TINY hard caps - stricter than full LIVE.

Defaults sized for ₹500 trading capital. Enforced when MODE=LIVE_TINY.
MODE=LIVE must NOT silently inherit these as “full live unlocked”.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Mapping


# Conservative defaults (INR) for ₹500 trading slice.
DEFAULT_MAX_ORDER_NOTIONAL_INR = 100.0
DEFAULT_MAX_OPEN_NOTIONAL_INR = 200.0
DEFAULT_MAX_DAILY_NOTIONAL_INR = 500.0
DEFAULT_MAX_ORDERS_PER_DAY = 10
DEFAULT_CHECKLIST_TTL_HOURS = 8.0


@dataclass(frozen=True, slots=True)
class TinyLiveLimits:
    max_order_notional_inr: float = DEFAULT_MAX_ORDER_NOTIONAL_INR
    max_open_notional_inr: float = DEFAULT_MAX_OPEN_NOTIONAL_INR
    max_daily_notional_inr: float = DEFAULT_MAX_DAILY_NOTIONAL_INR
    max_orders_per_day: int = DEFAULT_MAX_ORDERS_PER_DAY

    @classmethod
    def from_settings(cls, settings: Any) -> "TinyLiveLimits":
        return cls(
            max_order_notional_inr=float(
                getattr(
                    settings,
                    "LIVE_TINY_MAX_ORDER_NOTIONAL_INR",
                    DEFAULT_MAX_ORDER_NOTIONAL_INR,
                )
                or DEFAULT_MAX_ORDER_NOTIONAL_INR
            ),
            max_open_notional_inr=float(
                getattr(
                    settings,
                    "LIVE_TINY_MAX_OPEN_NOTIONAL_INR",
                    DEFAULT_MAX_OPEN_NOTIONAL_INR,
                )
                or DEFAULT_MAX_OPEN_NOTIONAL_INR
            ),
            max_daily_notional_inr=float(
                getattr(
                    settings,
                    "LIVE_TINY_MAX_DAILY_NOTIONAL_INR",
                    DEFAULT_MAX_DAILY_NOTIONAL_INR,
                )
                or DEFAULT_MAX_DAILY_NOTIONAL_INR
            ),
            max_orders_per_day=int(
                getattr(
                    settings,
                    "LIVE_TINY_MAX_ORDERS_PER_DAY",
                    DEFAULT_MAX_ORDERS_PER_DAY,
                )
                or DEFAULT_MAX_ORDERS_PER_DAY
            ),
        )


@dataclass(frozen=True, slots=True)
class TinyCapCheck:
    allowed: bool
    reason: str = ""
    order_notional: float = 0.0
    projected_open: float = 0.0
    projected_daily: float = 0.0
    projected_orders: int = 0


@dataclass
class TinyLiveUsage:
    """In-process daily counters for LIVE_TINY (UTC day)."""

    day: str = ""
    daily_notional_inr: float = 0.0
    daily_orders: int = 0
    open_notional_inr: float = 0.0

    def _ensure_today(self) -> None:
        today = datetime.now(timezone.utc).date().isoformat()
        if self.day != today:
            self.day = today
            self.daily_notional_inr = 0.0
            self.daily_orders = 0

    def check(
        self,
        order_notional: float,
        *,
        limits: TinyLiveLimits,
    ) -> TinyCapCheck:
        self._ensure_today()
        notion = float(order_notional)
        if notion <= 0:
            return TinyCapCheck(allowed=False, reason="order_notional_non_positive", order_notional=notion)
        if notion > float(limits.max_order_notional_inr) + 1e-9:
            return TinyCapCheck(
                allowed=False,
                reason=(
                    f"order_notional={notion}>max_order={limits.max_order_notional_inr}"
                ),
                order_notional=notion,
            )
        projected_open = float(self.open_notional_inr) + notion
        if projected_open > float(limits.max_open_notional_inr) + 1e-9:
            return TinyCapCheck(
                allowed=False,
                reason=(
                    f"open_notional={projected_open}>max_open={limits.max_open_notional_inr}"
                ),
                order_notional=notion,
                projected_open=projected_open,
            )
        projected_daily = float(self.daily_notional_inr) + notion
        if projected_daily > float(limits.max_daily_notional_inr) + 1e-9:
            return TinyCapCheck(
                allowed=False,
                reason=(
                    f"daily_notional={projected_daily}>max_daily={limits.max_daily_notional_inr}"
                ),
                order_notional=notion,
                projected_daily=projected_daily,
            )
        projected_orders = int(self.daily_orders) + 1
        if projected_orders > int(limits.max_orders_per_day):
            return TinyCapCheck(
                allowed=False,
                reason=(
                    f"daily_orders={projected_orders}>max_orders={limits.max_orders_per_day}"
                ),
                order_notional=notion,
                projected_orders=projected_orders,
            )
        return TinyCapCheck(
            allowed=True,
            order_notional=notion,
            projected_open=projected_open,
            projected_daily=projected_daily,
            projected_orders=projected_orders,
        )

    def record_submit(self, order_notional: float) -> None:
        self._ensure_today()
        notion = float(order_notional)
        self.daily_notional_inr += notion
        self.daily_orders += 1
        self.open_notional_inr += notion

    def record_close(self, order_notional: float) -> None:
        self.open_notional_inr = max(0.0, float(self.open_notional_inr) - float(order_notional))

    def snapshot(self) -> dict[str, Any]:
        self._ensure_today()
        return {
            "day": self.day,
            "daily_notional_inr": self.daily_notional_inr,
            "daily_orders": self.daily_orders,
            "open_notional_inr": self.open_notional_inr,
        }

    def to_dict(self) -> dict[str, Any]:
        return self.snapshot()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> "TinyLiveUsage":
        if not data:
            return cls()
        return cls(
            day=str(data.get("day") or ""),
            daily_notional_inr=float(data.get("daily_notional_inr") or 0),
            daily_orders=int(data.get("daily_orders") or 0),
            open_notional_inr=float(data.get("open_notional_inr") or 0),
        )


__all__ = [
    "DEFAULT_CHECKLIST_TTL_HOURS",
    "DEFAULT_MAX_DAILY_NOTIONAL_INR",
    "DEFAULT_MAX_OPEN_NOTIONAL_INR",
    "DEFAULT_MAX_ORDER_NOTIONAL_INR",
    "DEFAULT_MAX_ORDERS_PER_DAY",
    "TinyCapCheck",
    "TinyLiveLimits",
    "TinyLiveUsage",
]
