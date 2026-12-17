"""exchange package - CoinDCX client (read + Phase 13 gated writes).

Default allow_order_writes=False. Module create_order always fail-closed.
Live submits go through trading_bot.execution.CoinDCXLiveBroker + gates.
"""

from trading_bot.exchange.coindcx_client import (
    CoinDCXAPIError,
    CoinDCXAuthError,
    CoinDCXClient,
    LiveTradingDisabledError,
)
from trading_bot.exchange.orders import create_order

__all__ = [
    "CoinDCXAPIError",
    "CoinDCXAuthError",
    "CoinDCXClient",
    "LiveTradingDisabledError",
    "create_order",
]
