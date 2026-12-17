"""Scorer component and boundary tests."""

from __future__ import annotations

from trading_bot.strategies.base import (
    SignalCandidate,
    SignalClassification,
    SignalDirection,
    SignalStatus,
    STRATEGY_VERSION,
)
from trading_bot.strategies.scorer import (
    OPTIONAL_THRESHOLD,
    REGIME_MISMATCH_FACTOR,
    STRONG_THRESHOLD,
    W_LIQUIDITY,
    W_MOMENTUM,
    W_MTF,
    W_SR,
    W_STRUCTURE,
    W_TREND,
    W_VOLATILITY,
    W_VOLUME,
    ScoreBreakdown,
    score_signal,
)


def _candidate(**kwargs) -> SignalCandidate:
    base = dict(
        symbol="BTCINR",
        timeframe="15m",
        timestamp=1_700_000_000,
        strategy_name="trend_following",
        strategy_version=STRATEGY_VERSION,
        regime="BULL",
        direction=SignalDirection.LONG,
        status=SignalStatus.SIGNAL,
        entry_ref=100.0,
        invalidation_ref=95.0,
        indicator_context={
            "adx": 40,
            "ema_bias": "bull",
            "rsi": 55,
            "macd_hist": 0.5,
            "roc": 1.2,
            "relative_volume": 1.6,
            "volume_confirm": True,
            "atr_pct_ratio": 1.0,
            "volatility_ok": True,
        },
        structure_context={
            "bias": "BULLISH",
            "bos_aligned": True,
            "near_support": True,
            "liquidity_ok": True,
            "liquidity_pools_count": 2,
        },
        mtf_alignment={"alignment": "aligned", "score": 10},
    )
    base.update(kwargs)
    return SignalCandidate(**base)


def test_weights_sum_100():
    assert (
        W_TREND
        + W_STRUCTURE
        + W_MOMENTUM
        + W_VOLUME
        + W_SR
        + W_VOLATILITY
        + W_MTF
        + W_LIQUIDITY
        == 100.0
    )


def test_strong_optional_thresholds():
    assert STRONG_THRESHOLD == 80.0
    assert OPTIONAL_THRESHOLD == 70.0


def test_every_component_named():
    scored, bd = score_signal(_candidate())
    assert isinstance(bd, ScoreBreakdown)
    d = bd.as_dict()
    for k in ("trend", "structure", "momentum", "volume", "sr", "volatility", "mtf", "liquidity"):
        assert k in d
        assert 0 <= d[k] <= 100
    assert scored.total_score == bd.total
    assert 0 <= bd.total <= 100


def test_missing_data_zeros_components():
    c = _candidate(
        indicator_context={},
        structure_context={},
        mtf_alignment={},
    )
    scored, bd = score_signal(c)
    assert bd.trend == 0 or bd.trend >= 0
    assert bd.total >= 0
    # With empty contexts most components are 0
    assert bd.momentum == 0
    assert bd.volume == 0
    assert bd.mtf == 0


def test_boundaries_0_and_100():
    # Force zeros via NO_SIGNAL
    c = _candidate(status=SignalStatus.NO_SIGNAL, direction=SignalDirection.FLAT)
    scored, bd = score_signal(c)
    assert bd.total == 0.0
    assert scored.classification is SignalClassification.NO_TRADE

    # Override all max
    overrides = {
        "trend": 20,
        "structure": 15,
        "momentum": 15,
        "volume": 15,
        "sr": 10,
        "volatility": 10,
        "mtf": 10,
        "liquidity": 5,
    }
    scored2, bd2 = score_signal(_candidate(), override_components=overrides)
    assert bd2.total == 100.0
    assert scored2.classification is SignalClassification.STRONG


def test_classification_bands():
    _, bd80 = score_signal(
        _candidate(),
        override_components={
            "trend": 20,
            "structure": 15,
            "momentum": 15,
            "volume": 15,
            "sr": 10,
            "volatility": 5,
            "mtf": 0,
            "liquidity": 0,
        },
    )
    assert bd80.total == 80
    assert bd80.classification is SignalClassification.STRONG

    _, bd70 = score_signal(
        _candidate(),
        override_components={
            "trend": 20,
            "structure": 15,
            "momentum": 15,
            "volume": 15,
            "sr": 5,
            "volatility": 0,
            "mtf": 0,
            "liquidity": 0,
        },
    )
    assert bd70.total == 70
    assert bd70.classification is SignalClassification.OPTIONAL

    _, bd69 = score_signal(
        _candidate(),
        override_components={
            "trend": 20,
            "structure": 15,
            "momentum": 15,
            "volume": 14,
            "sr": 5,
            "volatility": 0,
            "mtf": 0,
            "liquidity": 0,
        },
    )
    assert bd69.total == 69
    assert bd69.classification is SignalClassification.NO_TRADE


def test_regime_mismatch_discount():
    import pytest

    scored, bd = score_signal(_candidate(), regime_compatible=False)
    scored_ok, bd_ok = score_signal(_candidate(), regime_compatible=True)
    assert bd.regime_discount_applied is True
    assert bd.total == pytest.approx(bd_ok.total * REGIME_MISMATCH_FACTOR)


def test_clamp_overflow_components():
    scored, bd = score_signal(
        _candidate(),
        override_components={"trend": 999, "structure": -5, "momentum": float("nan")},
    )
    assert bd.trend == W_TREND
    assert bd.structure == 0.0
    assert bd.momentum == 0.0
    assert 0 <= bd.total <= 100


def test_deterministic_repeat():
    a, ba = score_signal(_candidate())
    b, bb = score_signal(_candidate())
    assert ba.as_dict() == bb.as_dict()
    assert a.total_score == b.total_score
