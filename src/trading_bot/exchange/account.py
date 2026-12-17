"""Thin read-only account wrappers (balances)."""

from __future__ import annotations

from typing import Any

from trading_bot.exchange.coindcx_client import CoinDCXClient, client_from_settings

__all__ = ["get_balances"]


def get_balances(client: CoinDCXClient | None = None) -> list[dict[str, Any]]:
    c = client or client_from_settings()
    try:
        return c.get_balances()
    finally:
        if client is None:
            c.close()
