"""100-point signal scorer (Phase 6).

Independent clampable components. Missing data → that component 0.
Regime mismatch → heavy discount (documented). Classification only -
does NOT bypass risk / floors / kill switch.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

from trading_bot.strategies.base import (
    SignalCandidate,
    SignalClassification,
    SignalDirection,
    SignalStatus,
)
from trading_bot.strategies.regime_manager import RegimeLabel

# Component maxima (sum = 100)
W_TREND = 20.0
W_STRUCTURE = 15.0
W_MOMENTUM = 15.0
W_VOLUME = 15.0
W_SR = 10.0
W_VOLATILITY = 10.0
W_MTF = 10.0
W_LIQUIDITY = 5.0

STRONG_THRESHOLD = 80.0
OPTIONAL_THRESHOLD = 70.0

# Regime mismatch: multiply total by this (docs/STRATEGIES.md / REGIME.md)
REGIME_MISMATCH_FACTOR = 0.25


@dataclass(frozen=True, slots=True)
class ScoreBreakdown:
    """Inspectable named component scores (each already clamped to its max)."""

    trend: float
    structure: float
    momentum: float
    volume: float
    sr: float
    volatility: float
    mtf: float
    liquidity: float
    total: float
    classification: SignalClassification
    regime_discount_applied: bool = False

    def as_dict(self) -> dict[str, float]:
        return {
            "trend": self.trend,
            "structure": self.structure,
            "momentum": self.momentum,
            "volume": self.volume,
            "sr": self.sr,
            "volatility": self.volatility,
            "mtf": self.mtf,
            "liquidity": self.liquidity,
        }


def _clamp(v: float, lo: float, hi: float) -> float:
    if not math.isfinite(v):
        return lo
    return max(lo, min(hi, float(v)))


def _f(d: Mapping[str, Any], *keys: str) -> float | None:
    for k in keys:
        if k in d and d[k] is not None:
            try:
                v = float(d[k])
            except (TypeError, ValueError):
                continue
            if math.isfinite(v):
                return v
    return None


def _classify(total: float) -> SignalClassification:
    if total >= STRONG_THRESHOLD:
        return SignalClassification.STRONG
    if total >= OPTIONAL_THRESHOLD:
        return SignalClassification.OPTIONAL
    return SignalClassification.NO_TRADE


def score_components_from_contexts(
    *,
    direction: SignalDirection,
    indicator_context: Mapping[str, Any],
    structure_context: Mapping[str, Any],
    mtf_alignment: Mapping[str, Any],
    evidence: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Compute raw (clamped) component scores from contexts. Missing → 0."""
    ev = evidence or {}
    ind = indicator_context
    st = structure_context
    mtf = mtf_alignment

    # --- trend (20): ADX strength + EMA alignment vs direction
    trend = 0.0
    adx = _f(ind, "adx", "adx_14")
    ema_bias = str(ind.get("ema_bias") or ev.get("ema_bias") or "")
    if adx is not None:
        # scale: ADX 20→8, 25→12, 40→20
        if adx >= 40:
            trend += 12.0
        elif adx >= 25:
            trend += 9.0
        elif adx >= 20:
            trend += 5.0
        else:
            trend += 2.0
    if direction is SignalDirection.LONG and ema_bias == "bull":
        trend += 8.0
    elif direction is SignalDirection.SHORT and ema_bias == "bear":
        trend += 8.0
    elif ema_bias == "mixed":
        trend += 2.0
    trend = _clamp(trend, 0.0, W_TREND)

    # --- structure (15): bias / BOS alignment
    structure = 0.0
    bias = str(st.get("bias") or "")
    aligned_bos = bool(st.get("bos_aligned", False))
    choch_against = bool(st.get("choch_against", False))
    if direction is SignalDirection.LONG and bias == "BULLISH":
        structure += 10.0
    elif direction is SignalDirection.SHORT and bias == "BEARISH":
        structure += 10.0
    elif bias == "RANGE":
        structure += 4.0
    if aligned_bos:
        structure += 5.0
    if choch_against:
        structure = max(0.0, structure - 8.0)
    structure = _clamp(structure, 0.0, W_STRUCTURE)

    # --- momentum (15): RSI / MACD / ROC vs direction
    momentum = 0.0
    rsi = _f(ind, "rsi", "rsi_14")
    macd_hist = _f(ind, "macd_hist", "histogram")
    roc = _f(ind, "roc", "roc_12")
    if direction is SignalDirection.LONG:
        if rsi is not None:
            if 50 <= rsi <= 70:
                momentum += 6.0
            elif 40 <= rsi < 50:
                momentum += 3.0
            elif rsi > 70:
                momentum += 2.0  # extended
        if macd_hist is not None and macd_hist > 0:
            momentum += 5.0
        if roc is not None and roc > 0:
            momentum += 4.0
    elif direction is SignalDirection.SHORT:
        if rsi is not None:
            if 30 <= rsi <= 50:
                momentum += 6.0
            elif 50 < rsi <= 60:
                momentum += 3.0
            elif rsi < 30:
                momentum += 2.0
        if macd_hist is not None and macd_hist < 0:
            momentum += 5.0
        if roc is not None and roc < 0:
            momentum += 4.0
    momentum = _clamp(momentum, 0.0, W_MOMENTUM)

    # --- volume (15)
    volume = 0.0
    rel_vol = _f(ind, "relative_volume", "rel_vol", "relative_volume_20")
    vol_confirm = bool(ind.get("volume_confirm", ev.get("volume_confirm", False)))
    if rel_vol is not None:
        if rel_vol >= 1.5:
            volume += 10.0
        elif rel_vol >= 1.2:
            volume += 7.0
        elif rel_vol >= 1.0:
            volume += 4.0
        else:
            volume += 1.0
    if vol_confirm:
        volume += 5.0
    volume = _clamp(volume, 0.0, W_VOLUME)

    # --- S/R (10)
    sr = 0.0
    near_support = bool(st.get("near_support", False))
    near_resistance = bool(st.get("near_resistance", False))
    rejection = bool(st.get("sr_rejection", False))
    if direction is SignalDirection.LONG and near_support:
        sr += 6.0
    if direction is SignalDirection.SHORT and near_resistance:
        sr += 6.0
    if rejection:
        sr += 4.0
    # breakout through level
    if bool(st.get("broke_resistance", False)) and direction is SignalDirection.LONG:
        sr += 5.0
    if bool(st.get("broke_support", False)) and direction is SignalDirection.SHORT:
        sr += 5.0
    sr = _clamp(sr, 0.0, W_SR)

    # --- volatility (10): prefer moderate; extremes penalize unless strategy wants expansion
    volatility = 0.0
    atr_ratio = _f(ind, "atr_pct_ratio", "atr_ratio")
    vol_ok = ind.get("volatility_ok")
    if vol_ok is True:
        volatility += 8.0
    elif vol_ok is False:
        volatility += 1.0
    elif atr_ratio is not None:
        if 0.8 <= atr_ratio <= 1.5:
            volatility += 8.0
        elif atr_ratio < 0.8:
            volatility += 4.0  # contraction - ok for some
        else:
            volatility += 3.0  # elevated
    wants_expansion = bool(ind.get("wants_vol_expansion", False))
    if wants_expansion and atr_ratio is not None and atr_ratio >= 1.25:
        volatility = max(volatility, 9.0)
    volatility = _clamp(volatility, 0.0, W_VOLATILITY)

    # --- MTF (10)
    mtf_score = 0.0
    align = str(mtf.get("alignment") or mtf.get("status") or "")
    if align in ("aligned", "ALIGNED", "full"):
        mtf_score = 10.0
    elif align in ("partial", "PARTIAL"):
        mtf_score = 5.0
    elif align in ("conflict", "CONFLICT", "opposed"):
        mtf_score = 0.0
    else:
        # numeric score if provided
        ms = _f(mtf, "score", "mtf_score")
        if ms is not None:
            mtf_score = _clamp(ms, 0.0, W_MTF)
    mtf_score = _clamp(mtf_score, 0.0, W_MTF)

    # --- liquidity (5)
    liquidity = 0.0
    liq_ok = st.get("liquidity_ok", ind.get("liquidity_ok"))
    if liq_ok is True:
        liquidity = 5.0
    elif liq_ok is False:
        liquidity = 0.0
    else:
        # pool proximity / relative volume proxy
        if rel_vol is not None and rel_vol >= 1.0:
            liquidity = 3.0
        pools = st.get("liquidity_pools_count")
        if isinstance(pools, (int, float)) and pools > 0:
            liquidity = max(liquidity, 2.0)
    liquidity = _clamp(liquidity, 0.0, W_LIQUIDITY)

    return {
        "trend": trend,
        "structure": structure,
        "momentum": momentum,
        "volume": volume,
        "sr": sr,
        "volatility": volatility,
        "mtf": mtf_score,
        "liquidity": liquidity,
    }


def score_signal(
    candidate: SignalCandidate,
    *,
    regime_compatible: bool = True,
    override_components: Mapping[str, float] | None = None,
) -> tuple[SignalCandidate, ScoreBreakdown]:
    """Score a SignalCandidate. NO_SIGNAL → zeros / NO_TRADE."""
    if candidate.status is SignalStatus.NO_SIGNAL:
        zeros = {
            "trend": 0.0,
            "structure": 0.0,
            "momentum": 0.0,
            "volume": 0.0,
            "sr": 0.0,
            "volatility": 0.0,
            "mtf": 0.0,
            "liquidity": 0.0,
        }
        bd = ScoreBreakdown(
            trend=0.0,
            structure=0.0,
            momentum=0.0,
            volume=0.0,
            sr=0.0,
            volatility=0.0,
            mtf=0.0,
            liquidity=0.0,
            total=0.0,
            classification=SignalClassification.NO_TRADE,
            regime_discount_applied=False,
        )
        scored = candidate.with_score(
            components=zeros,
            total=0.0,
            classification=SignalClassification.NO_TRADE,
        )
        return scored, bd

    if override_components is not None:
        comps = {
            "trend": _clamp(float(override_components.get("trend", 0)), 0, W_TREND),
            "structure": _clamp(
                float(override_components.get("structure", 0)), 0, W_STRUCTURE
            ),
            "momentum": _clamp(
                float(override_components.get("momentum", 0)), 0, W_MOMENTUM
            ),
            "volume": _clamp(float(override_components.get("volume", 0)), 0, W_VOLUME),
            "sr": _clamp(float(override_components.get("sr", 0)), 0, W_SR),
            "volatility": _clamp(
                float(override_components.get("volatility", 0)), 0, W_VOLATILITY
            ),
            "mtf": _clamp(float(override_components.get("mtf", 0)), 0, W_MTF),
            "liquidity": _clamp(
                float(override_components.get("liquidity", 0)), 0, W_LIQUIDITY
            ),
        }
    else:
        comps = score_components_from_contexts(
            direction=candidate.direction,
            indicator_context=candidate.indicator_context,
            structure_context=candidate.structure_context,
            mtf_alignment=candidate.mtf_alignment,
            evidence=candidate.evidence,
        )

    total = sum(comps.values())
    discount = False
    if not regime_compatible:
        total = total * REGIME_MISMATCH_FACTOR
        discount = True
    total = _clamp(total, 0.0, 100.0)
    classification = _classify(total)

    bd = ScoreBreakdown(
        trend=comps["trend"],
        structure=comps["structure"],
        momentum=comps["momentum"],
        volume=comps["volume"],
        sr=comps["sr"],
        volatility=comps["volatility"],
        mtf=comps["mtf"],
        liquidity=comps["liquidity"],
        total=total,
        classification=classification,
        regime_discount_applied=discount,
    )
    scored = candidate.with_score(
        components=comps, total=total, classification=classification
    )
    return scored, bd


def is_regime_compatible(strategy_name: str, regime: str | RegimeLabel) -> bool:
    from trading_bot.strategies.regime_manager import REGIME_ALLOWED_STRATEGIES

    try:
        label = regime if isinstance(regime, RegimeLabel) else RegimeLabel(str(regime))
    except ValueError:
        return False
    return strategy_name in REGIME_ALLOWED_STRATEGIES.get(label, frozenset())


__all__ = [
    "OPTIONAL_THRESHOLD",
    "REGIME_MISMATCH_FACTOR",
    "STRONG_THRESHOLD",
    "W_LIQUIDITY",
    "W_MOMENTUM",
    "W_MTF",
    "W_SR",
    "W_STRUCTURE",
    "W_TREND",
    "W_VOLATILITY",
    "W_VOLUME",
    "ScoreBreakdown",
    "is_regime_compatible",
    "score_components_from_contexts",
    "score_signal",
]
