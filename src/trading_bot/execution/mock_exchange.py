"""Deterministic mock exchange for Phase 13 live-path tests.

Scenarios: accept/reject/timeout/duplicate/partial/full fill/cancel/
unknown/network fail/rate limit. NEVER hits production CoinDCX.
"""

from __future__ import annotations

import itertools
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping

from trading_bot.execution.models import LiveFill, LiveOrderRecord, LiveOrderStatus


class MockScenario(str, Enum):
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    TIMEOUT = "TIMEOUT"
    DUPLICATE = "DUPLICATE"
    PARTIAL_FILL = "PARTIAL_FILL"
    FULL_FILL = "FULL_FILL"
    CANCEL_OK = "CANCEL_OK"
    UNKNOWN = "UNKNOWN"
    NETWORK_FAIL = "NETWORK_FAIL"
    RATE_LIMIT = "RATE_LIMIT"


class MockExchangeError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class MockExchange:
    """In-memory exchange. Deterministic; no network."""

    default_scenario: MockScenario = MockScenario.FULL_FILL
    scenario_by_client_id: dict[str, MockScenario] = field(default_factory=dict)
    orders: dict[str, LiveOrderRecord] = field(default_factory=dict)
    by_exchange_id: dict[str, str] = field(default_factory=dict)
    create_calls: int = 0
    cancel_calls: int = 0
    status_calls: int = 0
    _seq: itertools.count = field(default_factory=lambda: itertools.count(1), repr=False)

    def set_scenario(self, client_order_id: str, scenario: MockScenario) -> None:
        self.scenario_by_client_id[client_order_id] = scenario

    def _scenario(self, client_order_id: str) -> MockScenario:
        return self.scenario_by_client_id.get(client_order_id, self.default_scenario)

    def create_order(
        self,
        *,
        client_order_id: str,
        symbol: str,
        side: str,
        order_type: str,
        qty: float,
        price: float | None = None,
        **kwargs: Any,
    ) -> LiveOrderRecord:
        del kwargs
        self.create_calls += 1
        scenario = self._scenario(client_order_id)

        if scenario is MockScenario.NETWORK_FAIL:
            raise MockExchangeError("mock network failure")
        if scenario is MockScenario.RATE_LIMIT:
            raise MockExchangeError("mock rate limited", status_code=429)
        if scenario is MockScenario.TIMEOUT:
            raise MockExchangeError("mock timeout", status_code=408)
        if scenario is MockScenario.REJECT:
            rec = LiveOrderRecord(
                client_order_id=client_order_id,
                symbol=symbol,
                side=side,
                order_type=order_type,
                requested_qty=float(qty),
                status=LiveOrderStatus.REJECTED,
                created_at_ms=int(time.time() * 1000),
                price=price,
            )
            self.orders[client_order_id] = rec
            return rec
        if scenario is MockScenario.UNKNOWN:
            rec = LiveOrderRecord(
                client_order_id=client_order_id,
                symbol=symbol,
                side=side,
                order_type=order_type,
                requested_qty=float(qty),
                status=LiveOrderStatus.UNKNOWN,
                created_at_ms=int(time.time() * 1000),
                price=price,
            )
            self.orders[client_order_id] = rec
            return rec

        # Duplicate: return existing without creating a second exchange id
        if scenario is MockScenario.DUPLICATE and client_order_id in self.orders:
            return self.orders[client_order_id]
        if client_order_id in self.orders:
            # Idempotent accept of same client id
            return self.orders[client_order_id]

        exch_id = f"MOCK-{next(self._seq)}"
        now = int(time.time() * 1000)
        status = LiveOrderStatus.ORDER_CONFIRMED
        filled = 0.0
        avg: float | None = None
        fills: list[LiveFill] = []
        fill_price = float(price) if price is not None else 100.0

        if scenario in (MockScenario.ACCEPT, MockScenario.CANCEL_OK):
            status = LiveOrderStatus.REQUEST_ACCEPTED
        elif scenario is MockScenario.PARTIAL_FILL:
            status = LiveOrderStatus.PARTIAL
            filled = float(qty) * 0.5
            avg = fill_price
            fills = [
                LiveFill(
                    fill_id=f"{exch_id}-f1",
                    qty=filled,
                    price=fill_price,
                    fee=filled * fill_price * 0.001,
                    timestamp_ms=now,
                )
            ]
        elif scenario is MockScenario.FULL_FILL:
            status = LiveOrderStatus.FILLED
            filled = float(qty)
            avg = fill_price
            fills = [
                LiveFill(
                    fill_id=f"{exch_id}-f1",
                    qty=filled,
                    price=fill_price,
                    fee=filled * fill_price * 0.001,
                    timestamp_ms=now,
                )
            ]
        elif scenario is MockScenario.DUPLICATE:
            status = LiveOrderStatus.REQUEST_ACCEPTED

        rec = LiveOrderRecord(
            client_order_id=client_order_id,
            symbol=symbol,
            side=side,
            order_type=order_type,
            requested_qty=float(qty),
            filled_qty=filled,
            avg_price=avg,
            status=status,
            exchange_order_id=exch_id,
            price=price,
            fees=sum(f.fee for f in fills),
            created_at_ms=now,
            updated_at_ms=now,
            fills=fills,
        )
        self.orders[client_order_id] = rec
        self.by_exchange_id[exch_id] = client_order_id
        return rec

    def get_order_status(
        self,
        *,
        order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> LiveOrderRecord:
        self.status_calls += 1
        if client_order_id and client_order_id in self.orders:
            return self.orders[client_order_id]
        if order_id and order_id in self.by_exchange_id:
            return self.orders[self.by_exchange_id[order_id]]
        raise MockExchangeError(f"order not found order_id={order_id} client={client_order_id}")

    def cancel_order(
        self,
        *,
        order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> LiveOrderRecord:
        self.cancel_calls += 1
        rec = self.get_order_status(order_id=order_id, client_order_id=client_order_id)
        if rec.is_terminal and rec.status is not LiveOrderStatus.PARTIAL:
            return rec
        rec.status = LiveOrderStatus.CANCELLED
        rec.updated_at_ms = int(time.time() * 1000)
        return rec

    def get_fills(self, client_order_id: str) -> list[LiveFill]:
        rec = self.orders.get(client_order_id)
        if rec is None:
            return []
        return list(rec.fills)

    def list_open_orders(self, symbol: str | None = None) -> list[LiveOrderRecord]:
        out = []
        for rec in self.orders.values():
            if rec.status in (
                LiveOrderStatus.REQUEST_ACCEPTED,
                LiveOrderStatus.ORDER_CONFIRMED,
                LiveOrderStatus.OPEN,
                LiveOrderStatus.PARTIAL,
            ):
                if symbol is None or rec.symbol == symbol:
                    out.append(rec)
        return out

    def balances(self) -> dict[str, float]:
        return {"INR": 1000.0, "BTC": 0.0}


__all__ = ["MockExchange", "MockExchangeError", "MockScenario"]
