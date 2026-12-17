"""CoinDCX → LiveExchangePort adapter (Phase 13).

Maps REST payloads into LiveOrderRecord. Only constructed with a client that
has allow_order_writes=True after LiveBroker gates. Tests should prefer MockExchange.
"""

from __future__ import annotations

from typing import Any, Mapping

from trading_bot.exchange.coindcx_client import CoinDCXClient
from trading_bot.execution.models import LiveFill, LiveOrderRecord, LiveOrderStatus


def _map_status(raw: Any) -> LiveOrderStatus:
    s = str(raw or "").strip().lower()
    mapping = {
        "open": LiveOrderStatus.ORDER_CONFIRMED,
        "pending": LiveOrderStatus.REQUEST_ACCEPTED,
        "partially_filled": LiveOrderStatus.PARTIAL,
        "partial": LiveOrderStatus.PARTIAL,
        "filled": LiveOrderStatus.FILLED,
        "complete": LiveOrderStatus.FILLED,
        "cancelled": LiveOrderStatus.CANCELLED,
        "canceled": LiveOrderStatus.CANCELLED,
        "rejected": LiveOrderStatus.REJECTED,
        "untriggered": LiveOrderStatus.ORDER_CONFIRMED,
    }
    return mapping.get(s, LiveOrderStatus.UNKNOWN)


def _record_from_payload(
    data: Mapping[str, Any],
    *,
    fallback_client_id: str | None = None,
    fallback_symbol: str | None = None,
    fallback_side: str | None = None,
    fallback_qty: float | None = None,
    fallback_type: str | None = None,
    fallback_price: float | None = None,
) -> LiveOrderRecord:
    # CoinDCX may return list or dict
    payload = data
    if isinstance(data, list) and data:
        payload = data[0] if isinstance(data[0], Mapping) else {}
    if not isinstance(payload, Mapping):
        payload = {}

    cid = str(
        payload.get("client_order_id")
        or payload.get("clientOrderId")
        or fallback_client_id
        or ""
    )
    exch = payload.get("id") or payload.get("order_id")
    filled = float(payload.get("total_quantity") or 0) - float(
        payload.get("remaining_quantity") or payload.get("remaining_qty") or 0
    )
    if "filled_quantity" in payload:
        filled = float(payload["filled_quantity"])
    requested = float(
        payload.get("total_quantity")
        or payload.get("quantity")
        or fallback_qty
        or 0
    )
    avg = payload.get("avg_price") or payload.get("price_per_unit")
    return LiveOrderRecord(
        client_order_id=cid,
        symbol=str(payload.get("market") or payload.get("symbol") or fallback_symbol or ""),
        side=str(payload.get("side") or fallback_side or ""),
        order_type=str(payload.get("order_type") or fallback_type or ""),
        requested_qty=requested,
        filled_qty=max(0.0, filled),
        avg_price=float(avg) if avg is not None else None,
        status=_map_status(payload.get("status")),
        exchange_order_id=str(exch) if exch is not None else None,
        price=float(payload["price_per_unit"])
        if payload.get("price_per_unit") is not None
        else fallback_price,
        fees=float(payload.get("fee_amount") or payload.get("fee") or 0),
        meta={"raw_keys": sorted(str(k) for k in payload.keys())},
    )


class CoinDCXLiveAdapter:
    """Adapter implementing LiveExchangePort over CoinDCXClient."""

    def __init__(self, client: CoinDCXClient) -> None:
        if not getattr(client, "_allow_order_writes", False):
            raise RuntimeError(
                "CoinDCXLiveAdapter requires client with allow_order_writes=True"
            )
        self._client = client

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
        raw = self._client.create_order(
            side=side,
            order_type=order_type,
            market=symbol,
            total_quantity=qty,
            price_per_unit=price,
            client_order_id=client_order_id,
        )
        return _record_from_payload(
            raw if isinstance(raw, Mapping) else {"orders": raw},
            fallback_client_id=client_order_id,
            fallback_symbol=symbol,
            fallback_side=side,
            fallback_qty=qty,
            fallback_type=order_type,
            fallback_price=price,
        )

    def get_order_status(
        self,
        *,
        order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> LiveOrderRecord:
        raw = self._client.get_order_status(
            order_id=order_id, client_order_id=client_order_id
        )
        return _record_from_payload(
            raw if isinstance(raw, Mapping) else {},
            fallback_client_id=client_order_id,
        )

    def cancel_order(
        self,
        *,
        order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> LiveOrderRecord:
        raw = self._client.cancel_order(id=order_id, client_order_id=client_order_id)
        rec = _record_from_payload(
            raw if isinstance(raw, Mapping) else {},
            fallback_client_id=client_order_id,
        )
        if rec.status is LiveOrderStatus.UNKNOWN:
            rec.status = LiveOrderStatus.CANCELLED
        return rec

    def list_open_orders(self, symbol: str | None = None) -> list[LiveOrderRecord]:
        if not symbol:
            return []
        raw = self._client.get_active_orders(symbol)
        orders = raw.get("orders") if isinstance(raw, Mapping) else raw
        if not isinstance(orders, list):
            return []
        out: list[LiveOrderRecord] = []
        for item in orders:
            if isinstance(item, Mapping):
                out.append(_record_from_payload(item, fallback_symbol=symbol))
        return out


__all__ = ["CoinDCXLiveAdapter", "_map_status", "_record_from_payload"]
