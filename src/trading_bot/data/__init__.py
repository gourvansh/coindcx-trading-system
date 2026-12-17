"""data package - Phase 3 candle ingest, validation, freshness."""

from trading_bot.data.candles import (
    SUPPORTED_TIMEFRAMES,
    Candle,
    CandleIngestor,
    CandleStore,
    IngestResult,
    MarketDataSource,
    aggregate_ohlcv,
    candle_from_raw,
)
from trading_bot.data.data_quality import (
    NO_NEW_TRADE,
    apply_health_to_gate,
    evaluate_market_data_health,
    sync_gate_from_store,
)
from trading_bot.data.freshness import (
    DEFAULT_MAX_AGE_SEC,
    FreshnessPolicy,
    MarketDataHealth,
    is_fresh,
    market_data_healthy,
)
from trading_bot.data.validation import CandleValidationError, ValidationError

__all__ = [
    "SUPPORTED_TIMEFRAMES",
    "Candle",
    "CandleIngestor",
    "CandleStore",
    "IngestResult",
    "MarketDataSource",
    "aggregate_ohlcv",
    "candle_from_raw",
    "NO_NEW_TRADE",
    "apply_health_to_gate",
    "evaluate_market_data_health",
    "sync_gate_from_store",
    "DEFAULT_MAX_AGE_SEC",
    "FreshnessPolicy",
    "MarketDataHealth",
    "is_fresh",
    "market_data_healthy",
    "CandleValidationError",
    "ValidationError",
]
