"""Technical indicators - Phase 4.

Pure deterministic calculations over validated OHLCV. No orders, sizing,
regime, or AI. See docs/INDICATORS.md for conventions.
"""

from trading_bot.indicators.adx import DEFAULT_ADX_PERIOD, adx
from trading_bot.indicators.atr import DEFAULT_ATR_PERIOD, atr, true_range
from trading_bot.indicators.bollinger import (
    BB_DDOF,
    DEFAULT_BB_PERIOD,
    DEFAULT_BB_STD,
    bollinger,
)
from trading_bot.indicators.ema import (
    DEFAULT_EMA_PERIODS,
    ema,
    ema_9,
    ema_21,
    ema_50,
    ema_100,
    ema_200,
)
from trading_bot.indicators.macd import (
    DEFAULT_FAST,
    DEFAULT_SIGNAL,
    DEFAULT_SLOW,
    macd,
)
from trading_bot.indicators.obv import obv
from trading_bot.indicators.pipeline import IndicatorBundle, compute_default_indicators
from trading_bot.indicators.roc import DEFAULT_ROC_PERIOD, roc
from trading_bot.indicators.rsi import DEFAULT_RSI_PERIOD, rsi
from trading_bot.indicators.sma import (
    DEFAULT_SMA_PERIODS,
    sma,
    sma_20,
    sma_50,
    sma_100,
    sma_200,
)
from trading_bot.indicators.stoch_rsi import (
    DEFAULT_SMOOTH_D,
    DEFAULT_SMOOTH_K,
    DEFAULT_STOCH_PERIOD,
    stoch_rsi,
)
from trading_bot.indicators.types import (
    IndicatorResult,
    InsufficientData,
    as_float_array,
    ohlcv_from_candles,
)
from trading_bot.indicators.volume import (
    DEFAULT_VOLUME_MA_PERIOD,
    relative_volume,
    volume_ma,
)
from trading_bot.indicators.vwap import vwap

__all__ = [
    "InsufficientData",
    "IndicatorResult",
    "IndicatorBundle",
    "as_float_array",
    "ohlcv_from_candles",
    "compute_default_indicators",
    "ema",
    "ema_9",
    "ema_21",
    "ema_50",
    "ema_100",
    "ema_200",
    "DEFAULT_EMA_PERIODS",
    "sma",
    "sma_20",
    "sma_50",
    "sma_100",
    "sma_200",
    "DEFAULT_SMA_PERIODS",
    "rsi",
    "DEFAULT_RSI_PERIOD",
    "macd",
    "DEFAULT_FAST",
    "DEFAULT_SLOW",
    "DEFAULT_SIGNAL",
    "stoch_rsi",
    "DEFAULT_STOCH_PERIOD",
    "DEFAULT_SMOOTH_K",
    "DEFAULT_SMOOTH_D",
    "roc",
    "DEFAULT_ROC_PERIOD",
    "atr",
    "true_range",
    "DEFAULT_ATR_PERIOD",
    "adx",
    "DEFAULT_ADX_PERIOD",
    "bollinger",
    "DEFAULT_BB_PERIOD",
    "DEFAULT_BB_STD",
    "BB_DDOF",
    "vwap",
    "obv",
    "volume_ma",
    "relative_volume",
    "DEFAULT_VOLUME_MA_PERIOD",
]
