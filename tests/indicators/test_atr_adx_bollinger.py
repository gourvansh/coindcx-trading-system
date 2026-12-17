"""Golden-vector tests for ATR, ADX, Bollinger."""

from __future__ import annotations

import numpy as np
import pytest

from tests.indicators.conftest import assert_allclose_nan
from tests.indicators.reference.ref_indicators import ref_atr, ref_bollinger, ref_tr
from trading_bot.indicators.adx import adx
from trading_bot.indicators.atr import atr, true_range
from trading_bot.indicators.bollinger import BB_DDOF, bollinger
from trading_bot.indicators.types import InsufficientData


# Hand TR / ATR period 3
# H=[10,12,11], L=[8,9,8], C=[9,11,10]
# TR0=2; TR1=max(3,|12-9|,|9-9|)=max(3,3,0)=3; TR2=max(3,|11-11|,|8-11|)=max(3,0,3)=3
# ATR at i=2: mean(2,3,3)=8/3
HAND_H = [10.0, 12.0, 11.0, 13.0]
HAND_L = [8.0, 9.0, 8.0, 10.0]
HAND_C = [9.0, 11.0, 10.0, 12.0]


def test_true_range_hand() -> None:
    tr = true_range(HAND_H, HAND_L, HAND_C)
    assert tr[0] == pytest.approx(2.0)
    assert tr[1] == pytest.approx(3.0)
    assert tr[2] == pytest.approx(3.0)
    # TR3 = max(13-10, |13-10|, |10-10|) = max(3,3,0)=3
    assert tr[3] == pytest.approx(3.0)


def test_atr_hand_golden() -> None:
    result = atr(HAND_H, HAND_L, HAND_C, period=3)
    expected = [None, None, 8.0 / 3.0, ((8.0 / 3.0) * 2 + 3.0) / 3.0]
    assert_allclose_nan(result.values, expected)


def test_atr_matches_reference() -> None:
    h = [10 + i * 0.2 + (i % 3) for i in range(40)]
    l = [9 + i * 0.2 for i in range(40)]
    c = [(h[i] + l[i]) / 2 for i in range(40)]
    assert_allclose_nan(atr(h, l, c, 14).values, ref_atr(h, l, c, 14))
    assert_allclose_nan(true_range(h, l, c), ref_tr(h, l, c))


def test_atr_insufficient() -> None:
    with pytest.raises(InsufficientData):
        atr([1, 2], [0.5, 1], [0.8, 1.5], 14)


def test_atr_lookahead() -> None:
    h = [10.0 + i for i in range(20)]
    l = [9.0 + i for i in range(20)]
    c = [9.5 + i for i in range(20)]
    base = atr(h, l, c, 5).values.copy()
    h2 = list(h)
    h2[-1] = 10_000.0
    after = atr(h2, l, c, 5).values
    assert base[-2] == pytest.approx(after[-2])


def test_bollinger_hand_population_stdev() -> None:
    # period 3, ddof=0 on [1,2,3]: mean=2, var=((1-2)^2+(2-2)^2+(3-2)^2)/3=2/3, sd=sqrt(2/3)
    closes = [1.0, 2.0, 3.0, 4.0]
    result = bollinger(closes, period=3, num_std=2.0)
    assert BB_DDOF == 0
    import math

    sd = math.sqrt(2.0 / 3.0)
    assert result.values[2] == pytest.approx(2.0)
    assert result.series["upper"][2] == pytest.approx(2.0 + 2 * sd)
    assert result.series["lower"][2] == pytest.approx(2.0 - 2 * sd)
    # i=3 window [2,3,4] mean=3, var=2/3
    assert result.values[3] == pytest.approx(3.0)


def test_bollinger_matches_reference() -> None:
    closes = [100 + np.sin(i / 2) * 3 for i in range(50)]
    closes_f = [float(x) for x in closes]
    got = bollinger(closes_f, 20, 2.0)
    mid, up, lo = ref_bollinger(closes_f, 20, 2.0, ddof=0)
    assert_allclose_nan(got.values, mid)
    assert_allclose_nan(got.series["upper"], up)
    assert_allclose_nan(got.series["lower"], lo)


def test_bollinger_rejects_sample_ddof_mismatch_documented() -> None:
    """Population (ddof=0) differs from sample (ddof=1) - golden locks ddof=0."""
    closes = [1.0, 2.0, 3.0, 4.0, 5.0]
    got = bollinger(closes, 4, 1.0)
    _m, up_pop, _l = ref_bollinger(closes, 4, 1.0, ddof=0)
    _m2, up_samp, _l2 = ref_bollinger(closes, 4, 1.0, ddof=1)
    assert got.series["upper"][3] == pytest.approx(up_pop[3])  # type: ignore[arg-type]
    assert got.series["upper"][3] != pytest.approx(up_samp[3])  # type: ignore[arg-type]


def test_adx_insufficient() -> None:
    with pytest.raises(InsufficientData):
        adx([1.0] * 20, [0.5] * 20, [0.8] * 20, 14)  # need 28


def test_adx_flat_market_near_zero() -> None:
    # Completely flat OHLC → DM=0, DX=0, ADX=0
    n = 40
    h = [10.0] * n
    l = [10.0] * n
    c = [10.0] * n
    result = adx(h, l, c, 5)
    assert result.first_valid_index == 9  # 2*5-1
    assert result.values[result.first_valid_index] == pytest.approx(0.0)
    assert result.values[-1] == pytest.approx(0.0)


def test_adx_trending_positive() -> None:
    # Strong uptrend: rising highs/lows
    n = 40
    h = [10.0 + i for i in range(n)]
    l = [9.0 + i for i in range(n)]
    c = [9.5 + i for i in range(n)]
    result = adx(h, l, c, 5)
    assert result.first_valid_index is not None
    assert result.values[-1] > 50.0  # strong trend → high ADX
    assert result.series["+di"][-1] > result.series["-di"][-1]


def test_adx_lookahead() -> None:
    n = 35
    h = [10.0 + i * 0.5 for i in range(n)]
    l = [9.0 + i * 0.5 for i in range(n)]
    c = [9.5 + i * 0.5 for i in range(n)]
    base = adx(h, l, c, 5)
    h2 = list(h)
    h2[-1] += 1000
    after = adx(h2, l, c, 5)
    idx = 2 * 5 - 1  # first ADX
    assert base.values[idx] == pytest.approx(after.values[idx])
