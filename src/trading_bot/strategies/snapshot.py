"""Build indicator/structure snapshots for strategy evaluation (Phase 6)."""

from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import numpy as np

from trading_bot.data.candles import Candle
from trading_bot.indicators.pipeline import IndicatorBundle
from trading_bot.strategies.regime_manager import (
    ATR_MEDIAN_LOOKBACK,
    _atr_pct_series,
    _ema_stack_bias,
    _last_finite,
    _rolling_median,
    _series_at,
)
from trading_bot.structure.types import (
    BreakDirection,
    StructureBias,
    StructureEventType,
    StructureState,
    ZoneKind,
)


def build_indicator_snapshot(
    candles: Sequence[Candle],
    bundle: IndicatorBundle,
    *,
    index: int = -1,
) -> dict[str, Any]:
    idx = len(candles) - 1 if index < 0 else int(index)
    close = float(candles[idx].close)
    high = float(candles[idx].high)
    low = float(candles[idx].low)
    volume = float(candles[idx].volume)

    adx = _series_at(bundle, "adx_14", index=idx)
    plus_di = _series_at(bundle, "adx_14", "+di", index=idx)
    minus_di = _series_at(bundle, "adx_14", "-di", index=idx)
    ema9 = _series_at(bundle, "ema_9", index=idx)
    ema21 = _series_at(bundle, "ema_21", index=idx)
    sma20 = _series_at(bundle, "sma_20", index=idx)
    rsi = _series_at(bundle, "rsi_14", index=idx)
    atr = _series_at(bundle, "atr_14", index=idx)
    vwap = _series_at(bundle, "vwap", index=idx)
    rel_vol = _series_at(bundle, "relative_volume_20", index=idx)
    vol_ma = _series_at(bundle, "volume_ma_20", index=idx)
    roc = _series_at(bundle, "roc_12", index=idx)
    macd_hist = _series_at(bundle, "macd", "histogram", index=idx)
    bb_upper = _series_at(bundle, "bollinger", "upper", index=idx)
    bb_lower = _series_at(bundle, "bollinger", "lower", index=idx)
    bb_mid = _series_at(bundle, "bollinger", index=idx)

    atr_pct = None
    atr_med = None
    atr_ratio = None
    atr_res = bundle.results.get("atr_14")
    if atr_res is not None:
        atr_pct_arr = _atr_pct_series(candles, atr_res.values)
        atr_pct = _last_finite(atr_pct_arr, idx)
        atr_med = _rolling_median(atr_pct_arr, ATR_MEDIAN_LOOKBACK, idx)
        if atr_pct is not None and atr_med is not None and atr_med > 0:
            atr_ratio = atr_pct / atr_med

    ema_bias = _ema_stack_bias(ema9, ema21, close)
    price_vs_vwap = None
    if vwap is not None and vwap > 0:
        price_vs_vwap = (close - vwap) / vwap

    return {
        "index": idx,
        "close": close,
        "high": high,
        "low": low,
        "volume": volume,
        "adx": adx,
        "adx_14": adx,
        "plus_di": plus_di,
        "minus_di": minus_di,
        "ema_9": ema9,
        "ema_21": ema21,
        "sma_20": sma20,
        "ema_bias": ema_bias,
        "rsi": rsi,
        "rsi_14": rsi,
        "atr": atr,
        "atr_14": atr,
        "atr_pct": atr_pct,
        "atr_pct_median": atr_med,
        "atr_pct_ratio": atr_ratio,
        "atr_ratio": atr_ratio,
        "vwap": vwap,
        "price_vs_vwap": price_vs_vwap,
        "relative_volume": rel_vol,
        "relative_volume_20": rel_vol,
        "volume_ma": vol_ma,
        "roc": roc,
        "roc_12": roc,
        "macd_hist": macd_hist,
        "bb_upper": bb_upper,
        "bb_lower": bb_lower,
        "bb_mid": bb_mid,
        "volatility_ok": (
            atr_ratio is not None and 0.7 <= atr_ratio <= 2.0
            if atr_ratio is not None
            else None
        ),
    }


def build_structure_snapshot(
    structure: StructureState,
    *,
    close: float,
    lookback_events: int = 8,
) -> dict[str, Any]:
    last_i = max(0, structure.bar_count - 1)
    events = [
        e
        for e in structure.events
        if e.confirmation_index >= last_i - lookback_events
    ]
    bos = [e for e in events if e.event_type is StructureEventType.BOS]
    choch = [e for e in events if e.event_type is StructureEventType.CHOCH]
    breakouts = [
        e
        for e in events
        if e.event_type
        in (StructureEventType.BREAKOUT, StructureEventType.BOS)
    ]
    retests = [e for e in events if e.event_type is StructureEventType.RETEST]

    nearest_sup = None
    nearest_res = None
    for z in structure.zones:
        if z.kind in (ZoneKind.SUPPORT, ZoneKind.BOTH):
            if nearest_sup is None or abs(z.mid - close) < abs(nearest_sup - close):
                nearest_sup = z.mid
        if z.kind in (ZoneKind.RESISTANCE, ZoneKind.BOTH):
            if nearest_res is None or abs(z.mid - close) < abs(nearest_res - close):
                nearest_res = z.mid

    tol = close * 0.003 if close > 0 else 0.0
    near_support = nearest_sup is not None and abs(close - nearest_sup) <= tol
    near_resistance = nearest_res is not None and abs(close - nearest_res) <= tol

    last_bos = bos[-1] if bos else None
    last_choch = choch[-1] if choch else None
    last_bo = breakouts[-1] if breakouts else None

    range_low = None
    range_high = None
    consolidating = False
    if structure.range_snapshot is not None:
        range_low = structure.range_snapshot.envelope_low
        range_high = structure.range_snapshot.envelope_high
        consolidating = structure.range_snapshot.is_consolidating

    # liquidity: pools exist and volume context deferred to indicators
    liq_count = len(structure.liquidity_pools)
    liquidity_ok = liq_count >= 0  # default permissive; strategies may override

    return {
        "bias": structure.bias.value,
        "structural_class": structure.structural_class.value,
        "insufficient_history": structure.insufficient_history,
        "bos_aligned": False,  # filled by caller given direction
        "choch_against": False,
        "last_bos_direction": last_bos.direction.value if last_bos else None,
        "last_choch_direction": last_choch.direction.value if last_choch else None,
        "last_breakout_direction": last_bo.direction.value if last_bo else None,
        "has_retest": len(retests) > 0,
        "near_support": near_support,
        "near_resistance": near_resistance,
        "nearest_support": nearest_sup,
        "nearest_resistance": nearest_res,
        "broke_resistance": (
            last_bo is not None and last_bo.direction is BreakDirection.UP
        ),
        "broke_support": (
            last_bo is not None and last_bo.direction is BreakDirection.DOWN
        ),
        "range_low": range_low,
        "range_high": range_high,
        "consolidating": consolidating,
        "liquidity_pools_count": liq_count,
        "liquidity_ok": liquidity_ok if liq_count > 0 or not consolidating else True,
        "sr_rejection": False,
    }


def enrich_structure_for_direction(
    snap: Mapping[str, Any],
    direction: str,
) -> dict[str, Any]:
    out = dict(snap)
    bias = out.get("bias")
    bos_dir = out.get("last_bos_direction")
    choch_dir = out.get("last_choch_direction")
    if direction == "LONG":
        out["bos_aligned"] = bos_dir == "UP" or bias == "BULLISH"
        out["choch_against"] = choch_dir == "DOWN"
    elif direction == "SHORT":
        out["bos_aligned"] = bos_dir == "DOWN" or bias == "BEARISH"
        out["choch_against"] = choch_dir == "UP"
    return out


def finite_or_none(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return f


__all__ = [
    "build_indicator_snapshot",
    "build_structure_snapshot",
    "enrich_structure_for_direction",
    "finite_or_none",
]
