"""Thin public market-data wrappers over CoinDCXClient."""

from __future__ import annotations

from typing import Any

from trading_bot.exchange.coindcx_client import CoinDCXClient, client_from_settings

__all__ = [
    "get_ticker",
    "get_markets",
    "get_markets_details",
    "get_candles",
    "get_orderbook",
    "get_trades",
]


def get_ticker(client: CoinDCXClient | None = None) -> list[dict[str, Any]]:
    c = client or client_from_settings()
    try:
        return c.get_ticker()
    finally:
        if client is None:
            c.close()


def get_markets(client: CoinDCXClient | None = None) -> list[str]:
    c = client or client_from_settings()
    try:
        return c.get_markets()
    finally:
        if client is None:
            c.close()


def get_markets_details(client: CoinDCXClient | None = None) -> list[dict[str, Any]]:
    c = client or client_from_settings()
    try:
        return c.get_markets_details()
    finally:
        if client is None:
            c.close()


def get_candles(
    pair: str,
    interval: str,
    *,
    client: CoinDCXClient | None = None,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    c = client or client_from_settings()
    try:
        return c.get_candles(pair, interval, **kwargs)
    finally:
        if client is None:
            c.close()


def get_orderbook(
    pair: str,
    *,
    client: CoinDCXClient | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    c = client or client_from_settings()
    try:
        return c.get_orderbook(pair, **kwargs)
    finally:
        if client is None:
            c.close()


def get_trades(
    pair: str,
    *,
    client: CoinDCXClient | None = None,
    **kwargs: Any,
) -> list[dict[str, Any]]:
    c = client or client_from_settings()
    try:
        return c.get_trades(pair, **kwargs)
    finally:
        if client is None:
            c.close()
