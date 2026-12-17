"""Thin portfolio helpers derived from balances (read-only)."""

from __future__ import annotations

from typing import Any

from trading_bot.exchange.account import get_balances
from trading_bot.exchange.coindcx_client import CoinDCXClient

__all__ = ["summarize_balances", "inr_free"]


def summarize_balances(
    balances: list[dict[str, Any]] | None = None,
    *,
    client: CoinDCXClient | None = None,
) -> dict[str, Any]:
    """Return non-secret summary: currency counts and free/locked totals per asset."""
    rows = balances if balances is not None else get_balances(client=client)
    non_zero = []
    for row in rows:
        bal = float(row.get("balance") or 0)
        locked = float(row.get("locked_balance") or 0)
        if bal == 0 and locked == 0:
            continue
        non_zero.append(
            {
                "currency": str(row.get("currency", "")),
                "free": bal,
                "locked": locked,
            }
        )
    return {
        "currency_count": len(rows),
        "non_zero_count": len(non_zero),
        "assets": non_zero,
    }


def inr_free(
    balances: list[dict[str, Any]] | None = None,
    *,
    client: CoinDCXClient | None = None,
) -> float:
    """INR free balance (0.0 if missing)."""
    rows = balances if balances is not None else get_balances(client=client)
    for row in rows:
        if str(row.get("currency", "")).upper() == "INR":
            return float(row.get("balance") or 0)
    return 0.0
