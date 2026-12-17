"""Golden-vector tests for SMA and EMA."""

from __future__ import annotations

import numpy as np
import pytest

from tests.indicators.conftest import assert_allclose_nan
from tests.indicators.reference.ref_indicators import ref_ema, ref_sma
from trading_bot.indicators.ema import ema, ema_9
from trading_bot.indicators.sma import sma, sma_20
from trading_bot.indicators.types import InsufficientData


# Hand-computed: SMA period 3 on [1,2,3,4,5]
# i=2: 2.0; i=3: 3.0; i=4: 4.0
HAND_SMA_CLOSES = [1.0, 2.0, 3.0, 4.0, 5.0]
HAND_SMA_EXPECTED = [None, None, 2.0, 3.0, 4.0]

# Hand-computed: EMA period 3, α=0.5, seed SMA=2 at i=2
# i=3: 0.5*4+0.5*2=3; i=4: 0.5*5+0.5*3=4
HAND_EMA_EXPECTED = [None, None, 2.0, 3.0, 4.0]


def test_sma_hand_golden() -> None:
    result = sma(HAND_SMA_CLOSES, 3)
    assert_allclose_nan(result.values, HAND_SMA_EXPECTED)
    assert result.first_valid_index == 2
    assert result.lookback == 3


def test_ema_hand_golden() -> None:
    result = ema(HAND_SMA_CLOSES, 3)
    assert_allclose_nan(result.values, HAND_EMA_EXPECTED)
    assert result.meta["alpha"] == pytest.approx(0.5)


def test_sma_matches_reference_longer() -> None:
    closes = [10 + i * 0.5 + ((-1) ** i) * 0.3 for i in range(40)]
    got = sma(closes, 20)
    assert_allclose_nan(got.values, ref_sma(closes, 20))


def test_ema_matches_reference_longer() -> None:
    closes = [100 + i * 0.25 for i in range(50)]
    got = ema(closes, 9)
    assert_allclose_nan(got.values, ref_ema(closes, 9))


def test_sma_insufficient() -> None:
    with pytest.raises(InsufficientData):
        sma([1.0, 2.0], 3)


def test_ema_insufficient() -> None:
    with pytest.raises(InsufficientData):
        ema([1.0], 9)


def test_sma_rejects_nan() -> None:
    with pytest.raises(ValueError, match="NaN|Inf"):
        sma([1.0, float("nan"), 3.0], 2)


def test_ema_rejects_inf() -> None:
    with pytest.raises(ValueError, match="NaN|Inf"):
        ema([1.0, float("inf"), 3.0], 2)


def test_flat_prices_sma_ema() -> None:
    closes = [42.0] * 30
    s = sma(closes, 20)
    e = ema(closes, 9)
    assert s.values[-1] == pytest.approx(42.0)
    assert e.values[-1] == pytest.approx(42.0)


def test_lookahead_sma_mutate_future() -> None:
    closes = [float(i) for i in range(1, 26)]
    base = sma(closes, 5).values.copy()
    mutated = list(closes)
    mutated[-1] = 9999.0
    after = sma(mutated, 5).values
    # Past indices (except last window overlapping end) - index len-2 must equal
    # if the rolling window for that index does not include the last bar.
    for i in range(len(closes) - 5):
        assert base[i] == after[i] or (np.isnan(base[i]) and np.isnan(after[i]))
    # Specifically: value at index n-2 uses closes[n-6 .. n-2] - unchanged
    n = len(closes)
    assert base[n - 2] == pytest.approx(after[n - 2])


def test_helpers_ema9_sma20() -> None:
    closes = list(range(1, 30))
    assert ema_9(closes).lookback == 9
    assert sma_20(closes).lookback == 20
