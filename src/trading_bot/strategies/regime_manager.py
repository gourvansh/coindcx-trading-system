"""Deterministic regime classifier (Phase 6).

Primary labels follow ARCHITECTURE §10. Secondary facets (trend/range,
vol_state, structure_phase) map user-facing Trend / Range / High-vol /
Low-vol / Expansion / Contraction / Transitional tags.

No AI/LLM. No order placement. Thresholds documented in docs/REGIME.md.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Sequence

import numpy as np

from trading_bot.data.candles import Candle
from trading_bot.indicators.pipeline import IndicatorBundle
from trading_bot.structure.types import (
    BreakDirection,
    StructureBias,
    StructureEventType,
    StructureState,
    VolatilityRegimeLabel,
)

# --- Exact thresholds (docs/REGIME.md) ---------------------------------
ADX_TREND = 25.0
ADX_STRONG = 40.0
ADX_RANGE = 20.0

ATR_PCT_HIGH_MULT = 1.50  # vs rolling median → HIGH_VOL
ATR_PCT_LOW_MULT = 0.70  # vs rolling median → LOW_VOL
ATR_PCT_EXPANSION_MULT = 1.25
ATR_PCT_CONTRACTION_MULT = 0.75
ATR_PCT_PANIC_MULT = 3.00
ATR_MEDIAN_LOOKBACK = 50

REL_VOL_SURGE = 2.50
REL_VOL_CONFIRM = 1.20

MIN_BARS_REGIME = 30  # need enough for EMA21 + ATR context
EMA_FAST = 9
EMA_SLOW = 21

# Confidence clamps
CONF_MIN = 0.0
CONF_MAX = 1.0


class RegimeLabel(str, Enum):
    STRONG_BULL = "STRONG_BULL"
    BULL = "BULL"
    WEAK_BULL = "WEAK_BULL"
    SIDEWAYS = "SIDEWAYS"
    HIGH_VOLATILITY_RANGE = "HIGH_VOLATILITY_RANGE"
    WEAK_BEAR = "WEAK_BEAR"
    BEAR = "BEAR"
    STRONG_BEAR = "STRONG_BEAR"
    PANIC = "PANIC"
    UNKNOWN = "UNKNOWN"


class TrendFacet(str, Enum):
    TREND = "Trend"
    RANGE = "Range"
    TRANSITIONAL = "Transitional"


class VolState(str, Enum):
    HIGH_VOL = "High-vol"
    LOW_VOL = "Low-vol"
    NEUTRAL = "Neutral"


class StructurePhase(str, Enum):
    EXPANSION = "Expansion"
    CONTRACTION = "Contraction"
    TRANSITIONAL = "Transitional"
    NEUTRAL = "Neutral"


# Allowed strategy ids per primary regime (docs/REGIME.md).
REGIME_ALLOWED_STRATEGIES: dict[RegimeLabel, frozenset[str]] = {
    RegimeLabel.STRONG_BULL: frozenset(
        {
            "trend_following",
            "momentum",
            "mtf_continuation",
            "breakout",
            "breakout_retest",
            "vol_expansion",
        }
    ),
    RegimeLabel.BULL: frozenset(
        {
            "trend_following",
            "momentum",
            "mtf_continuation",
            "breakout",
            "breakout_retest",
            "sr_rejection",
        }
    ),
    RegimeLabel.WEAK_BULL: frozenset(
        {
            "trend_following",
            "mtf_continuation",
            "mean_reversion",
            "vwap_reversion",
            "sr_rejection",
        }
    ),
    RegimeLabel.SIDEWAYS: frozenset(
        {
            "range_trading",
            "mean_reversion",
            "vwap_reversion",
            "sr_rejection",
        }
    ),
    RegimeLabel.HIGH_VOLATILITY_RANGE: frozenset(
        {
            "range_trading",
            "vol_expansion",
            "sr_rejection",
            "mean_reversion",
        }
    ),
    RegimeLabel.WEAK_BEAR: frozenset(
        {
            "trend_following",
            "mtf_continuation",
            "mean_reversion",
            "vwap_reversion",
            "sr_rejection",
        }
    ),
    RegimeLabel.BEAR: frozenset(
        {
            "trend_following",
            "momentum",
            "mtf_continuation",
            "breakout",
            "breakout_retest",
            "sr_rejection",
        }
    ),
    RegimeLabel.STRONG_BEAR: frozenset(
        {
            "trend_following",
            "momentum",
            "mtf_continuation",
            "breakout",
            "breakout_retest",
            "vol_expansion",
        }
    ),
    RegimeLabel.PANIC: frozenset(),  # no new strategy entries
    RegimeLabel.UNKNOWN: frozenset(),
}


@dataclass(frozen=True, slots=True)
class RegimeState:
    """Explainable regime snapshot."""

    label: RegimeLabel
    symbol: str
    timeframe: str
    timestamp: int
    confidence: float
    allowed_strategy_ids: frozenset[str]
    evidence: Mapping[str, Any] = field(default_factory=dict)
    # Secondary facets (user-facing tags)
    trend_facet: TrendFacet = TrendFacet.TRANSITIONAL
    vol_state: VolState = VolState.NEUTRAL
    structure_phase: StructurePhase = StructurePhase.NEUTRAL
    data_provenance: str = "native"

    @property
    def name(self) -> str:
        return self.label.value


def _last_finite(arr: np.ndarray | None, index: int = -1) -> float | None:
    if arr is None or len(arr) == 0:
        return None
    i = index if index >= 0 else len(arr) + index
    if i < 0 or i >= len(arr):
        return None
    v = float(arr[i])
    if not math.isfinite(v):
        return None
    return v


def _series_at(
    bundle: IndicatorBundle, name: str, key: str | None = None, index: int = -1
) -> float | None:
    res = bundle.results.get(name)
    if res is None:
        return None
    if key is None:
        return _last_finite(res.values, index)
    ser = res.series.get(key)
    if ser is None:
        return None
    return _last_finite(np.asarray(ser, dtype=np.float64), index)


def _atr_pct_series(candles: Sequence[Candle], atr_values: np.ndarray) -> np.ndarray:
    n = len(candles)
    out = np.full(n, np.nan, dtype=np.float64)
    for i in range(n):
        a = float(atr_values[i]) if i < len(atr_values) else float("nan")
        c = float(candles[i].close)
        if math.isfinite(a) and math.isfinite(c) and c > 0:
            out[i] = 100.0 * a / c
    return out


def _rolling_median(arr: np.ndarray, lookback: int, index: int) -> float | None:
    if index < 0 or index >= len(arr):
        return None
    start = max(0, index - lookback + 1)
    window = arr[start : index + 1]
    finite = window[np.isfinite(window)]
    if finite.size < max(5, lookback // 5):
        return None
    return float(np.median(finite))


def _ema_stack_bias(
    ema_fast: float | None, ema_slow: float | None, close: float | None
) -> str:
    """Return 'bull', 'bear', or 'mixed'."""
    if ema_fast is None or ema_slow is None or close is None:
        return "mixed"
    if ema_fast > ema_slow and close > ema_fast:
        return "bull"
    if ema_fast < ema_slow and close < ema_fast:
        return "bear"
    return "mixed"


def _recent_event(
    structure: StructureState, *types: StructureEventType, lookback_bars: int = 5
) -> Any | None:
    if not structure.events or structure.bar_count <= 0:
        return None
    last_i = structure.bar_count - 1
    wanted = set(types)
    recent = [
        e
        for e in structure.events
        if e.event_type in wanted and e.confirmation_index >= last_i - lookback_bars
    ]
    if not recent:
        return None
    return recent[-1]


def _clamp_conf(x: float) -> float:
    return max(CONF_MIN, min(CONF_MAX, float(x)))


def classify_regime(
    candles: Sequence[Candle],
    indicators: IndicatorBundle,
    structure: StructureState,
    *,
    index: int | None = None,
) -> RegimeState:
    """Classify regime at ``index`` (default last bar). Deterministic."""
    symbol = structure.symbol or (candles[0].pair if candles else "")
    timeframe = structure.timeframe or (candles[0].timeframe if candles else "")
    source = structure.source if structure.source else (
        candles[0].source if candles else "native"
    )

    if not candles or len(candles) < MIN_BARS_REGIME or structure.insufficient_history:
        ts = int(candles[-1].open_time) if candles else 0
        return RegimeState(
            label=RegimeLabel.UNKNOWN,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            confidence=0.0,
            allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[RegimeLabel.UNKNOWN],
            evidence={"reason": "insufficient_history", "bars": len(candles)},
            trend_facet=TrendFacet.TRANSITIONAL,
            vol_state=VolState.NEUTRAL,
            structure_phase=StructurePhase.TRANSITIONAL,
            data_provenance=source,
        )

    idx = len(candles) - 1 if index is None else int(index)
    if idx < 0 or idx >= len(candles):
        idx = len(candles) - 1
    ts = int(candles[idx].open_time)
    close = float(candles[idx].close)

    adx_v = _series_at(indicators, "adx_14", index=idx)
    plus_di = _series_at(indicators, "adx_14", "+di", index=idx)
    minus_di = _series_at(indicators, "adx_14", "-di", index=idx)
    ema_f = _series_at(indicators, "ema_9", index=idx)
    ema_s = _series_at(indicators, "ema_21", index=idx)
    atr_v = _series_at(indicators, "atr_14", index=idx)
    rel_vol = _series_at(indicators, "relative_volume_20", index=idx)
    vwap_v = _series_at(indicators, "vwap", index=idx)

    atr_res = indicators.results.get("atr_14")
    atr_pct = None
    atr_med = None
    if atr_res is not None:
        atr_pct_arr = _atr_pct_series(candles, atr_res.values)
        atr_pct = _last_finite(atr_pct_arr, idx)
        atr_med = _rolling_median(atr_pct_arr, ATR_MEDIAN_LOOKBACK, idx)

    ema_bias = _ema_stack_bias(ema_f, ema_s, close)
    price_vs_vwap = None
    if vwap_v is not None and vwap_v > 0:
        price_vs_vwap = (close - vwap_v) / vwap_v

    # Vol facets
    vol_state = VolState.NEUTRAL
    structure_phase = StructurePhase.NEUTRAL
    if atr_pct is not None and atr_med is not None and atr_med > 0:
        ratio = atr_pct / atr_med
        if ratio >= ATR_PCT_HIGH_MULT:
            vol_state = VolState.HIGH_VOL
        elif ratio <= ATR_PCT_LOW_MULT:
            vol_state = VolState.LOW_VOL
        if ratio >= ATR_PCT_EXPANSION_MULT:
            structure_phase = StructurePhase.EXPANSION
        elif ratio <= ATR_PCT_CONTRACTION_MULT:
            structure_phase = StructurePhase.CONTRACTION

    rs = structure.range_snapshot
    if rs is not None:
        if rs.volatility is VolatilityRegimeLabel.EXPANSION:
            structure_phase = StructurePhase.EXPANSION
        elif rs.volatility is VolatilityRegimeLabel.CONTRACTION:
            structure_phase = StructurePhase.CONTRACTION

    bias = structure.bias
    recent_choch = _recent_event(structure, StructureEventType.CHOCH, lookback_bars=3)
    recent_bos = _recent_event(structure, StructureEventType.BOS, lookback_bars=5)

    evidence: dict[str, Any] = {
        "adx": adx_v,
        "plus_di": plus_di,
        "minus_di": minus_di,
        "ema_fast": ema_f,
        "ema_slow": ema_s,
        "ema_bias": ema_bias,
        "close": close,
        "atr": atr_v,
        "atr_pct": atr_pct,
        "atr_pct_median": atr_med,
        "rel_vol": rel_vol,
        "price_vs_vwap": price_vs_vwap,
        "structure_bias": bias.value if bias else None,
        "recent_bos": (
            f"{recent_bos.direction.value}@{recent_bos.level}" if recent_bos else None
        ),
        "recent_choch": (
            f"{recent_choch.direction.value}@{recent_choch.level}"
            if recent_choch
            else None
        ),
        "vol_state": vol_state.value,
        "structure_phase": structure_phase.value,
    }

    # --- Precedence: PANIC > HIGH_VOL range > directional > SIDEWAYS > UNKNOWN
    # PANIC
    panic = False
    if (
        atr_pct is not None
        and atr_med is not None
        and atr_med > 0
        and atr_pct >= ATR_PCT_PANIC_MULT * atr_med
    ):
        surge = rel_vol is not None and rel_vol >= REL_VOL_SURGE
        # abrupt CHoCH against prior strong directional bias
        against = False
        if recent_choch is not None and adx_v is not None and adx_v >= ADX_STRONG:
            if bias is StructureBias.BULLISH and recent_choch.direction is BreakDirection.DOWN:
                against = True
            if bias is StructureBias.BEARISH and recent_choch.direction is BreakDirection.UP:
                against = True
        if surge or against:
            panic = True

    if panic:
        return RegimeState(
            label=RegimeLabel.PANIC,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            confidence=_clamp_conf(0.9),
            allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[RegimeLabel.PANIC],
            evidence={**evidence, "reason": "panic_atr_spike"},
            trend_facet=TrendFacet.TRANSITIONAL,
            vol_state=VolState.HIGH_VOL,
            structure_phase=StructurePhase.EXPANSION,
            data_provenance=source,
        )

    # HIGH_VOLATILITY_RANGE
    high_vol = (
        atr_pct is not None
        and atr_med is not None
        and atr_med > 0
        and atr_pct >= ATR_PCT_HIGH_MULT * atr_med
    )
    ranging = bias is StructureBias.RANGE or (
        adx_v is not None and adx_v < ADX_RANGE
    )
    if high_vol and ranging:
        return RegimeState(
            label=RegimeLabel.HIGH_VOLATILITY_RANGE,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            confidence=_clamp_conf(0.75 if adx_v is not None else 0.55),
            allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[
                RegimeLabel.HIGH_VOLATILITY_RANGE
            ],
            evidence={**evidence, "reason": "high_vol_range"},
            trend_facet=TrendFacet.RANGE,
            vol_state=VolState.HIGH_VOL,
            structure_phase=structure_phase
            if structure_phase is not StructurePhase.NEUTRAL
            else StructurePhase.EXPANSION,
            data_provenance=source,
        )

    # Directional strength
    di_bull = (
        plus_di is not None
        and minus_di is not None
        and plus_di > minus_di
    )
    di_bear = (
        plus_di is not None
        and minus_di is not None
        and minus_di > plus_di
    )

    struct_bull = bias is StructureBias.BULLISH or (
        recent_bos is not None and recent_bos.direction is BreakDirection.UP
    )
    struct_bear = bias is StructureBias.BEARISH or (
        recent_bos is not None and recent_bos.direction is BreakDirection.DOWN
    )

    # Conflict → UNKNOWN / Transitional
    conflict = False
    if ema_bias == "bull" and struct_bear and adx_v is not None and adx_v >= ADX_TREND:
        conflict = True
    if ema_bias == "bear" and struct_bull and adx_v is not None and adx_v >= ADX_TREND:
        conflict = True
    if struct_bull and di_bear and adx_v is not None and adx_v >= ADX_STRONG:
        conflict = True
    if struct_bear and di_bull and adx_v is not None and adx_v >= ADX_STRONG:
        conflict = True

    if conflict or adx_v is None or ema_f is None or ema_s is None:
        # SIDEWAYS if clearly low ADX + range
        if adx_v is not None and adx_v < ADX_RANGE and (
            bias is StructureBias.RANGE or ema_bias == "mixed"
        ):
            return RegimeState(
                label=RegimeLabel.SIDEWAYS,
                symbol=symbol,
                timeframe=timeframe,
                timestamp=ts,
                confidence=_clamp_conf(0.65),
                allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[RegimeLabel.SIDEWAYS],
                evidence={**evidence, "reason": "sideways_low_adx"},
                trend_facet=TrendFacet.RANGE,
                vol_state=vol_state,
                structure_phase=structure_phase,
                data_provenance=source,
            )
        return RegimeState(
            label=RegimeLabel.UNKNOWN,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            confidence=_clamp_conf(0.35 if conflict else 0.2),
            allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[RegimeLabel.UNKNOWN],
            evidence={
                **evidence,
                "reason": "conflict" if conflict else "missing_indicators",
            },
            trend_facet=TrendFacet.TRANSITIONAL,
            vol_state=vol_state,
            structure_phase=StructurePhase.TRANSITIONAL,
            data_provenance=source,
        )

    # Bull path
    bull_score = 0
    if ema_bias == "bull":
        bull_score += 1
    if struct_bull:
        bull_score += 1
    if di_bull:
        bull_score += 1
    if price_vs_vwap is not None and price_vs_vwap > 0:
        bull_score += 1

    bear_score = 0
    if ema_bias == "bear":
        bear_score += 1
    if struct_bear:
        bear_score += 1
    if di_bear:
        bear_score += 1
    if price_vs_vwap is not None and price_vs_vwap < 0:
        bear_score += 1

    if bull_score >= bear_score and bull_score >= 2 and adx_v >= ADX_RANGE:
        if adx_v >= ADX_STRONG and bull_score >= 3:
            label = RegimeLabel.STRONG_BULL
            conf = 0.9
        elif adx_v >= ADX_TREND and bull_score >= 2:
            label = RegimeLabel.BULL
            conf = 0.8
        else:
            label = RegimeLabel.WEAK_BULL
            conf = 0.6
        return RegimeState(
            label=label,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            confidence=_clamp_conf(conf),
            allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[label],
            evidence={**evidence, "reason": "bull_path", "bull_score": bull_score},
            trend_facet=TrendFacet.TREND,
            vol_state=vol_state,
            structure_phase=structure_phase,
            data_provenance=source,
        )

    if bear_score > bull_score and bear_score >= 2 and adx_v >= ADX_RANGE:
        if adx_v >= ADX_STRONG and bear_score >= 3:
            label = RegimeLabel.STRONG_BEAR
            conf = 0.9
        elif adx_v >= ADX_TREND and bear_score >= 2:
            label = RegimeLabel.BEAR
            conf = 0.8
        else:
            label = RegimeLabel.WEAK_BEAR
            conf = 0.6
        return RegimeState(
            label=label,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            confidence=_clamp_conf(conf),
            allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[label],
            evidence={**evidence, "reason": "bear_path", "bear_score": bear_score},
            trend_facet=TrendFacet.TREND,
            vol_state=vol_state,
            structure_phase=structure_phase,
            data_provenance=source,
        )

    # Default sideways / unknown
    if adx_v < ADX_RANGE:
        return RegimeState(
            label=RegimeLabel.SIDEWAYS,
            symbol=symbol,
            timeframe=timeframe,
            timestamp=ts,
            confidence=_clamp_conf(0.6),
            allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[RegimeLabel.SIDEWAYS],
            evidence={**evidence, "reason": "sideways_default"},
            trend_facet=TrendFacet.RANGE,
            vol_state=vol_state,
            structure_phase=structure_phase,
            data_provenance=source,
        )

    return RegimeState(
        label=RegimeLabel.UNKNOWN,
        symbol=symbol,
        timeframe=timeframe,
        timestamp=ts,
        confidence=_clamp_conf(0.3),
        allowed_strategy_ids=REGIME_ALLOWED_STRATEGIES[RegimeLabel.UNKNOWN],
        evidence={**evidence, "reason": "unresolved"},
        trend_facet=TrendFacet.TRANSITIONAL,
        vol_state=vol_state,
        structure_phase=StructurePhase.TRANSITIONAL,
        data_provenance=source,
    )


__all__ = [
    "ADX_RANGE",
    "ADX_STRONG",
    "ADX_TREND",
    "ATR_MEDIAN_LOOKBACK",
    "ATR_PCT_CONTRACTION_MULT",
    "ATR_PCT_EXPANSION_MULT",
    "ATR_PCT_HIGH_MULT",
    "ATR_PCT_LOW_MULT",
    "ATR_PCT_PANIC_MULT",
    "MIN_BARS_REGIME",
    "REGIME_ALLOWED_STRATEGIES",
    "REL_VOL_CONFIRM",
    "REL_VOL_SURGE",
    "RegimeLabel",
    "RegimeState",
    "StructurePhase",
    "TrendFacet",
    "VolState",
    "classify_regime",
]
