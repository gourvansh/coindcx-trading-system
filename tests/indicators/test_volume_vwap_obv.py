"""Golden-vector tests for VWAP, OBV, volume MA / relative volume."""

from __future__ import annotations

import numpy as np
import pytest

from tests.indicators.conftest import assert_allclose_nan
from tests.indicators.reference.ref_indicators import ref_obv, ref_vwap
from trading_bot.indicators.obv import obv
from trading_bot.indicators.types import InsufficientData
from trading_bot.indicators.volume import relative_volume, volume_ma
from trading_bot.indicators.vwap import vwap


# Hand VWAP
# bars: H/L/C/V
# (10,8,9,100): typ=9, pv=900, vwap=9
# (12,10,11,100): typ=11, cum_pv=2000, cum_v=200, vwap=10
HAND_H = [10.0, 12.0]
HAND_L = [8.0, 10.0]
HAND_C = [9.0, 11.0]
HAND_V = [100.0, 100.0]
HAND_VWAP = [9.0, 10.0]


def test_vwap_hand_golden() -> None:
    result = vwap(HAND_H, HAND_L, HAND_C, HAND_V)
    assert_allclose_nan(result.values, HAND_VWAP)


def test_vwap_zero_volume_nan() -> None:
    result = vwap([10], [8], [9], [0.0])
    assert np.isnan(result.values[0])


def test_vwap_equal_volume_matches_ref() -> None:
    h = [10, 11, 12, 13]
    l = [8, 9, 10, 11]
    c = [9, 10, 11, 12]
    v = [50.0, 50.0, 50.0, 50.0]
    assert_allclose_nan(vwap(h, l, c, v).values, ref_vwap(h, l, c, v))


def test_obv_hand_golden() -> None:
    # closes 10,11,10,10 volumes 5,3,2,4
    # OBV: 5; 5+3=8; 8-2=6; 6 (unchanged)=6
    closes = [10.0, 11.0, 10.0, 10.0]
    vols = [5.0, 3.0, 2.0, 4.0]
    result = obv(closes, vols)
    assert_allclose_nan(result.values, [5.0, 8.0, 6.0, 6.0])
    assert_allclose_nan(result.values, ref_obv(closes, vols))


def test_volume_ma_hand() -> None:
    vols = [1.0, 2.0, 3.0, 4.0, 5.0]
    result = volume_ma(vols, 3)
    assert_allclose_nan(result.values, [None, None, 2.0, 3.0, 4.0])


def test_relative_volume() -> None:
    vols = [10.0] * 19 + [20.0]
    result = relative_volume(vols, 20)
    # MA at last = (10*19+20)/20 = 210/20 = 10.5; rel = 20/10.5
    assert result.values[-1] == pytest.approx(20.0 / 10.5)


def test_relative_volume_zero_ma_nan() -> None:
    vols = [0.0] * 20
    result = relative_volume(vols, 20)
    assert np.isnan(result.values[-1])


def test_volume_insufficient() -> None:
    with pytest.raises(InsufficientData):
        volume_ma([1.0] * 5, 20)
