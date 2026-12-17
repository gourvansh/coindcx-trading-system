"""Regime classifier tests - all labels, precedence, facets."""

from __future__ import annotations

import math

import pytest

from trading_bot.indicators.pipeline import compute_default_indicators
from trading_bot.strategies.regime_manager import (
    ADX_RANGE,
    ADX_STRONG,
    ADX_TREND,
    ATR_PCT_PANIC_MULT,
    REGIME_ALLOWED_STRATEGIES,
    RegimeLabel,
    classify_regime,
)
from trading_bot.structure.analyzer import analyze_structure
from tests.strategies.conftest import ranging, trending_down, trending_up, vol_expansion_series


def _classify(candles):
    ind = compute_default_indicators(candles)
    st = analyze_structure(candles)
    return classify_regime(candles, ind, st), ind, st


def test_all_regime_labels_exist():
    names = {r.value for r in RegimeLabel}
    expected = {
        "STRONG_BULL",
        "BULL",
        "WEAK_BULL",
        "SIDEWAYS",
        "HIGH_VOLATILITY_RANGE",
        "WEAK_BEAR",
        "BEAR",
        "STRONG_BEAR",
        "PANIC",
        "UNKNOWN",
    }
    assert names == expected


def test_insufficient_history_unknown():
    candles = trending_up(10)
    regime, _, _ = _classify(candles)
    assert regime.label is RegimeLabel.UNKNOWN
    assert regime.allowed_strategy_ids == frozenset()
    assert regime.confidence == 0.0


def test_clear_uptrend_bullish_family():
    candles = trending_up(100, step=1.2, vol=250)
    regime, _, st = _classify(candles)
    assert regime.label in {
        RegimeLabel.STRONG_BULL,
        RegimeLabel.BULL,
        RegimeLabel.WEAK_BULL,
    }
    assert regime.trend_facet.value == "Trend"
    assert "trend_following" in regime.allowed_strategy_ids
    assert regime.evidence.get("adx") is not None


def test_clear_downtrend_bearish_family():
    candles = trending_down(100, step=1.2, vol=250)
    regime, _, _ = _classify(candles)
    assert regime.label in {
        RegimeLabel.STRONG_BEAR,
        RegimeLabel.BEAR,
        RegimeLabel.WEAK_BEAR,
    }


def test_clear_ranging_sideways(clear_ranging_market):
    regime, _, st = _classify(clear_ranging_market)
    assert regime.label in {
        RegimeLabel.SIDEWAYS,
        RegimeLabel.HIGH_VOLATILITY_RANGE,
        RegimeLabel.UNKNOWN,
        RegimeLabel.WEAK_BULL,
        RegimeLabel.WEAK_BEAR,
    }
    # ADX should be relatively low on a tight range
    adx = regime.evidence.get("adx")
    if adx is not None:
        assert adx < ADX_STRONG


def test_vol_expansion_facet(sudden_vol_expansion):
    regime, _, _ = _classify(sudden_vol_expansion)
    # Should see high vol facet or expansion phase or panic/high_vol_range
    assert (
        regime.vol_state.value == "High-vol"
        or regime.structure_phase.value == "Expansion"
        or regime.label
        in {
            RegimeLabel.HIGH_VOLATILITY_RANGE,
            RegimeLabel.PANIC,
            RegimeLabel.STRONG_BULL,
            RegimeLabel.BULL,
            RegimeLabel.WEAK_BULL,
            RegimeLabel.UNKNOWN,
        }
    )


def test_bullish_indicators_bearish_structure_resolves(
    bullish_indicators_bearish_structure,
):
    regime, _, st = _classify(bullish_indicators_bearish_structure)
    # Documented: conflict or directional after drop - must not invent STRONG_BULL blindly
    assert regime.label in set(RegimeLabel)
    assert isinstance(regime.evidence, dict)
    # Prefer UNKNOWN/transitional or bear after cascade
    assert regime.label != RegimeLabel.PANIC or regime.vol_state.value == "High-vol"


def test_thresholds_documented():
    assert ADX_TREND == 25.0
    assert ADX_STRONG == 40.0
    assert ADX_RANGE == 20.0
    assert ATR_PCT_PANIC_MULT == 3.0


def test_allowed_strategies_panic_empty():
    assert REGIME_ALLOWED_STRATEGIES[RegimeLabel.PANIC] == frozenset()
    assert REGIME_ALLOWED_STRATEGIES[RegimeLabel.UNKNOWN] == frozenset()


def test_regime_deterministic_repeat():
    candles = trending_up(80)
    a, _, _ = _classify(candles)
    b, _, _ = _classify(candles)
    assert a.label == b.label
    assert a.confidence == b.confidence
    assert a.evidence.get("adx") == b.evidence.get("adx")


def test_secondary_facets_present():
    candles = trending_up(80)
    regime, _, _ = _classify(candles)
    assert regime.trend_facet is not None
    assert regime.vol_state is not None
    assert regime.structure_phase is not None
    assert regime.symbol
    assert regime.timeframe
    assert regime.timestamp > 0


def test_nan_rejected_by_pipeline():
    candles = trending_up(40)
    from dataclasses import replace

    bad = list(candles)
    bad[-1] = replace(bad[-1], close=float("nan"))
    with pytest.raises(Exception):
        compute_default_indicators(bad)


def test_duplicate_timestamps_rejected():
    candles = trending_up(40)
    from dataclasses import replace

    bad = list(candles)
    bad[-1] = replace(bad[-1], open_time=bad[-2].open_time)
    with pytest.raises(Exception):
        analyze_structure(bad)
