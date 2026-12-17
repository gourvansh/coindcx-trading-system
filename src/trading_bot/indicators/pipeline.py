"""Thin indicator pipeline over validated Candle sequences.

Preserves pair/timeframe/source metadata. Rejects invalid OHLC via
``data.validation``. Does **not** trade, size, or score.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from trading_bot.data.candles import Candle
from trading_bot.data.validation import CandleValidationError, validate_candle_schema
from trading_bot.indicators.adx import adx
from trading_bot.indicators.atr import atr
from trading_bot.indicators.bollinger import bollinger
from trading_bot.indicators.ema import ema
from trading_bot.indicators.macd import macd
from trading_bot.indicators.obv import obv
from trading_bot.indicators.roc import roc
from trading_bot.indicators.rsi import rsi
from trading_bot.indicators.sma import sma
from trading_bot.indicators.stoch_rsi import stoch_rsi
from trading_bot.indicators.types import IndicatorResult, InsufficientData, ohlcv_from_candles
from trading_bot.indicators.volume import relative_volume, volume_ma
from trading_bot.indicators.vwap import vwap


@dataclass(frozen=True, slots=True)
class IndicatorBundle:
    """Named indicator results for one candle sequence."""

    pair: str
    timeframe: str
    source: str
    length: int
    results: Mapping[str, IndicatorResult] = field(default_factory=dict)
    meta: Mapping[str, Any] = field(default_factory=dict)


def _validate_candle_sequence(candles: Sequence[Candle]) -> None:
    if not candles:
        raise InsufficientData("pipeline", 0, 1, detail="empty candle sequence")
    pair0 = candles[0].pair
    tf0 = candles[0].timeframe
    src0 = candles[0].source
    prev_t: int | None = None
    for i, c in enumerate(candles):
        if c.pair != pair0:
            raise CandleValidationError(
                f"pipeline: mixed pairs at index {i} ({c.pair!r} vs {pair0!r})"
            )
        if c.timeframe != tf0:
            raise CandleValidationError(
                f"pipeline: mixed timeframes at index {i} ({c.timeframe!r} vs {tf0!r})"
            )
        if c.source != src0:
            raise CandleValidationError(
                f"pipeline: mixed sources at index {i} ({c.source!r} vs {src0!r}); "
                "refusing to claim synthetic as native"
            )
        validate_candle_schema(
            {
                "open_time": c.open_time,
                "open": c.open,
                "high": c.high,
                "low": c.low,
                "close": c.close,
                "volume": c.volume,
            }
        )
        if prev_t is not None:
            if c.open_time < prev_t:
                raise CandleValidationError(
                    f"pipeline: non-monotonic open_time at index {i} "
                    f"({c.open_time} < {prev_t})"
                )
            if c.open_time == prev_t:
                raise CandleValidationError(
                    f"pipeline: duplicate open_time at index {i} ({c.open_time})"
                )
        prev_t = c.open_time


def compute_default_indicators(candles: Sequence[Candle]) -> IndicatorBundle:
    """Compute the Phase-4 default indicator set on a validated series.

    Raises InsufficientData / CandleValidationError - never fabricates bars.
    """
    _validate_candle_sequence(candles)
    _o, high, low, close, volume = ohlcv_from_candles(candles)
    pair = candles[0].pair
    timeframe = candles[0].timeframe
    source = candles[0].source

    results: dict[str, IndicatorResult] = {}
    # Only include indicators that have enough history; skip with note in meta
    skipped: list[str] = []

    def _try(name: str, fn) -> None:  # type: ignore[no-untyped-def]
        try:
            results[name] = fn()
        except InsufficientData:
            skipped.append(name)

    _try("ema_9", lambda: ema(close, 9))
    _try("ema_21", lambda: ema(close, 21))
    _try("sma_20", lambda: sma(close, 20))
    _try("rsi_14", lambda: rsi(close, 14))
    _try("macd", lambda: macd(close))
    _try("stoch_rsi", lambda: stoch_rsi(close))
    _try("roc_12", lambda: roc(close, 12))
    _try("atr_14", lambda: atr(high, low, close, 14))
    _try("adx_14", lambda: adx(high, low, close, 14))
    _try("bollinger", lambda: bollinger(close))
    _try("vwap", lambda: vwap(high, low, close, volume))
    _try("obv", lambda: obv(close, volume))
    _try("volume_ma_20", lambda: volume_ma(volume, 20))
    _try("relative_volume_20", lambda: relative_volume(volume, 20))

    return IndicatorBundle(
        pair=pair,
        timeframe=timeframe,
        source=source,
        length=len(candles),
        results=results,
        meta={"skipped_insufficient": tuple(skipped)},
    )


__all__ = ["IndicatorBundle", "compute_default_indicators"]
