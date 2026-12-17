"""Golden-vector tests for RSI, MACD, ROC, Stoch RSI."""

from __future__ import annotations

import numpy as np
import pytest

from tests.indicators.conftest import assert_allclose_nan
from tests.indicators.reference.ref_indicators import ref_macd, ref_roc, ref_rsi
from trading_bot.indicators.macd import macd
from trading_bot.indicators.roc import roc
from trading_bot.indicators.rsi import rsi
from trading_bot.indicators.stoch_rsi import stoch_rsi
from trading_bot.indicators.types import InsufficientData


# RSI period 2 on [10, 12, 11, 13, 12]
# deltas: +2,-1,+2,-1
# at i=2: avg_g=1, avg_l=0.5 → RS=2 → RSI = 100 - 100/3 = 66.666...
# at i=3: avg_g=(1+2)/2=1.5, avg_l=(0.5+0)/2=0.25 → RS=6 → 100-100/7 ≈ 85.7142857
# at i=4: avg_g=(1.5+0)/2=0.75, avg_l=(0.25+1)/2=0.625 → RS=1.2 → 100-100/2.2 ≈ 54.5454545
HAND_RSI_CLOSES = [10.0, 12.0, 11.0, 13.0, 12.0]
HAND_RSI_EXPECTED = [
    None,
    None,
    100.0 - 100.0 / 3.0,
    100.0 - 100.0 / 7.0,
    100.0 - 100.0 / 2.2,
]


def test_rsi_hand_golden() -> None:
    result = rsi(HAND_RSI_CLOSES, 2)
    assert_allclose_nan(result.values, HAND_RSI_EXPECTED)


def test_rsi_matches_reference() -> None:
    closes = [50.0 + ((-1) ** i) * (i % 5) + i * 0.1 for i in range(40)]
    got = rsi(closes, 14)
    assert_allclose_nan(got.values, ref_rsi(closes, 14))


def test_rsi_flat_is_50() -> None:
    closes = [100.0] * 20
    result = rsi(closes, 14)
    assert result.values[-1] == pytest.approx(50.0)


def test_rsi_insufficient() -> None:
    with pytest.raises(InsufficientData):
        rsi([1.0] * 14, 14)  # need 15


def test_rsi_rejects_nan() -> None:
    with pytest.raises(ValueError):
        rsi([1.0, float("nan")] + [1.0] * 20, 14)


# ROC period 2: [10, 11, 12, 9]
# i=2: (12-10)/10*100=20; i=3: (9-11)/11*100 ≈ -18.181818
HAND_ROC = [10.0, 11.0, 12.0, 9.0]
HAND_ROC_EXP = [None, None, 20.0, (9.0 - 11.0) / 11.0 * 100.0]


def test_roc_hand_golden() -> None:
    assert_allclose_nan(roc(HAND_ROC, 2).values, HAND_ROC_EXP)


def test_roc_zero_base_nan() -> None:
    closes = [0.0, 1.0, 2.0]
    result = roc(closes, 1)
    assert np.isnan(result.values[1])  # base close[0]==0
    assert result.values[2] == pytest.approx(100.0)


def test_roc_matches_reference() -> None:
    closes = [100.0 + i for i in range(30)]
    assert_allclose_nan(roc(closes, 12).values, ref_roc(closes, 12))


def test_macd_matches_reference() -> None:
    closes = [100.0 + np.sin(i / 3.0) * 5 + i * 0.2 for i in range(60)]
    closes_f = [float(x) for x in closes]
    got = macd(closes_f)
    ref_m, ref_s, ref_h = ref_macd(closes_f)
    assert_allclose_nan(got.values, ref_m)
    assert_allclose_nan(got.series["signal"], ref_s)
    assert_allclose_nan(got.series["histogram"], ref_h)


def test_macd_insufficient() -> None:
    with pytest.raises(InsufficientData):
        macd(list(range(30)))  # need 26+9-1=34


def test_macd_lookahead() -> None:
    closes = [100.0 + i * 0.5 for i in range(50)]
    base = macd(closes)
    mutated = list(closes)
    mutated[-1] = closes[-1] * 2
    after = macd(mutated)
    # First signal index = 25 + 9 - 1 = 33; check early finite macd unchanged
    for i in range(33):
        a, b = base.values[i], after.values[i]
        if np.isnan(a) and np.isnan(b):
            continue
        assert a == pytest.approx(b)


def test_stoch_rsi_insufficient() -> None:
    # need rsi14 + stoch14 + k3 + d3 - 3 = 14+14+3+3-3 = 31? 
    # first_d = 14 + 14 - 1 + 3 - 1 + 3 - 1 = 14+13+2+2 = 31 → need 32
    with pytest.raises(InsufficientData):
        stoch_rsi(list(range(20)))


def test_stoch_rsi_flat_window() -> None:
    closes = [100.0] * 40
    result = stoch_rsi(closes)
    # Flat RSI=50 → raw 0.5 → K=50; D lags smooth_d bars behind K
    assert result.first_valid_index is not None
    assert result.values[result.first_valid_index] == pytest.approx(50.0)
    d = result.series["d"]
    d_idx = int(np.where(np.isfinite(d))[0][0])
    assert d[d_idx] == pytest.approx(50.0)


def test_stoch_rsi_finite_after_warmup() -> None:
    rng = np.random.default_rng(0)
    closes = (100 + np.cumsum(rng.normal(0, 1, 80))).tolist()
    result = stoch_rsi(closes)
    assert result.first_valid_index is not None
    assert np.isfinite(result.values[result.first_valid_index])
    assert 0.0 <= result.values[-1] <= 100.0
