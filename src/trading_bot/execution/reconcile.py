"""Startup / ongoing LOCAL vs exchange reconciliation (Phase 13).

Mismatch → LIVE ENTRY BLOCKED (fail closed). No new live risk until healthy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

from trading_bot.execution.models import LiveOrderRecord, LiveOrderStatus


class OrderSource(Protocol):
    def list_open_orders(self, symbol: str | None = None) -> Sequence[LiveOrderRecord]: ...


@dataclass(frozen=True, slots=True)
class ReconcileMismatch:
    kind: str
    client_order_id: str | None
    detail: str


@dataclass(frozen=True, slots=True)
class ReconcileReport:
    healthy: bool
    local_count: int
    exchange_count: int
    mismatches: tuple[ReconcileMismatch, ...] = ()
    blocked_reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "healthy": self.healthy,
            "local_count": self.local_count,
            "exchange_count": self.exchange_count,
            "blocked_reason": self.blocked_reason,
            "mismatches": [
                {
                    "kind": m.kind,
                    "client_order_id": m.client_order_id,
                    "detail": m.detail,
                }
                for m in self.mismatches
            ],
        }


@dataclass
class Reconciler:
    """Compare local open orders vs exchange open orders."""

    last_report: ReconcileReport | None = None
    _healthy: bool = False

    @property
    def healthy(self) -> bool:
        return bool(self._healthy)

    def mark_unhealthy(self, reason: str) -> ReconcileReport:
        report = ReconcileReport(
            healthy=False,
            local_count=0,
            exchange_count=0,
            mismatches=(ReconcileMismatch("forced", None, reason),),
            blocked_reason=reason,
        )
        self.last_report = report
        self._healthy = False
        return report

    def mark_healthy(self) -> None:
        self._healthy = True
        self.last_report = ReconcileReport(
            healthy=True, local_count=0, exchange_count=0
        )

    def reconcile(
        self,
        *,
        local_orders: Mapping[str, LiveOrderRecord] | Sequence[LiveOrderRecord],
        exchange: OrderSource,
        symbol: str | None = None,
    ) -> ReconcileReport:
        if isinstance(local_orders, Mapping):
            local_list = list(local_orders.values())
        else:
            local_list = list(local_orders)

        local_open = {
            o.client_order_id: o
            for o in local_list
            if o.status
            in (
                LiveOrderStatus.PENDING_SUBMIT,
                LiveOrderStatus.REQUEST_ACCEPTED,
                LiveOrderStatus.ORDER_CONFIRMED,
                LiveOrderStatus.OPEN,
                LiveOrderStatus.PARTIAL,
                LiveOrderStatus.UNKNOWN,
                LiveOrderStatus.TIMEOUT,
            )
        }
        try:
            exch_list = list(exchange.list_open_orders(symbol))
        except Exception as exc:  # fail closed
            report = ReconcileReport(
                healthy=False,
                local_count=len(local_open),
                exchange_count=0,
                mismatches=(
                    ReconcileMismatch(
                        "exchange_query_failed",
                        None,
                        f"{type(exc).__name__}: query failed",
                    ),
                ),
                blocked_reason="exchange_query_failed",
            )
            self.last_report = report
            self._healthy = False
            return report

        exch_by_client = {o.client_order_id: o for o in exch_list}
        mismatches: list[ReconcileMismatch] = []

        for cid, local in local_open.items():
            remote = exch_by_client.get(cid)
            if remote is None and local.status not in (
                LiveOrderStatus.UNKNOWN,
                LiveOrderStatus.TIMEOUT,
                LiveOrderStatus.PENDING_SUBMIT,
            ):
                mismatches.append(
                    ReconcileMismatch(
                        "local_missing_on_exchange",
                        cid,
                        f"local status={local.status.value}",
                    )
                )
            elif remote is not None:
                # Filled qty divergence
                if abs(float(local.filled_qty) - float(remote.filled_qty)) > 1e-9:
                    mismatches.append(
                        ReconcileMismatch(
                            "filled_qty_mismatch",
                            cid,
                            f"local={local.filled_qty} exchange={remote.filled_qty}",
                        )
                    )

        for cid, remote in exch_by_client.items():
            if cid not in local_open:
                mismatches.append(
                    ReconcileMismatch(
                        "exchange_missing_locally",
                        cid,
                        f"exchange status={remote.status.value}",
                    )
                )

        healthy = len(mismatches) == 0
        report = ReconcileReport(
            healthy=healthy,
            local_count=len(local_open),
            exchange_count=len(exch_by_client),
            mismatches=tuple(mismatches),
            blocked_reason=None if healthy else "reconcile_mismatch",
        )
        self.last_report = report
        self._healthy = healthy
        return report


__all__ = [
    "ReconcileMismatch",
    "ReconcileReport",
    "Reconciler",
]
