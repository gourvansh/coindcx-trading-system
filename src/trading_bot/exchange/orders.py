"""Order endpoints - Phase 13: module-level create/cancel remain fail-closed.

Live creates go through CoinDCXLiveBroker + gates + mock/adapter.
Direct module create_order / cancel_order ALWAYS raise LiveTradingDisabledError
so PAPER / defaults / CI never place real orders via this shortcut.
"""

from __future__ import annotations

from typing import Any

from trading_bot.execution.validator import (
    LiveTradingDisabledError,
    assert_no_live_orders_in_paper,
    live_orders_allowed,
)
from trading_bot.exchange.coindcx_client import CoinDCXClient, client_from_settings

__all__ = [
    "LiveTradingDisabledError",
    "assert_no_live_orders_in_paper",
    "cancel_order",
    "create_order",
    "get_active_orders",
    "get_order_status",
    "get_trade_history",
    "live_orders_allowed",
]


def create_order(*_args: Any, **_kwargs: Any) -> None:
    """Always raise - use CoinDCXLiveBroker.submit_from_risk after all gates."""
    raise LiveTradingDisabledError(
        "create_order is hard-disabled at module level (LiveTradingDisabledError). "
        "No CoinDCX create-order via exchange.orders; use gated LiveBroker only."
    )


def cancel_order(*_args: Any, **_kwargs: Any) -> None:
    """Always raise - cancel via gated LiveBroker only."""
    raise LiveTradingDisabledError(
        "cancel_order is hard-disabled at module level (LiveTradingDisabledError)."
    )


def get_active_orders(
    market: str,
    *,
    client: CoinDCXClient | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    c = client or client_from_settings()
    try:
        return c.get_active_orders(market, **kwargs)
    finally:
        if client is None:
            c.close()


def get_order_status(
    *,
    order_id: int | str | None = None,
    client_order_id: str | None = None,
    client: CoinDCXClient | None = None,
) -> dict[str, Any]:
    c = client or client_from_settings()
    try:
        return c.get_order_status(order_id=order_id, client_order_id=client_order_id)
    finally:
        if client is None:
            c.close()


def get_trade_history(
    *,
    client: CoinDCXClient | None = None,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    c = client or client_from_settings()
    try:
        return c.get_trade_history(**kwargs)
    finally:
        if client is None:
            c.close()
