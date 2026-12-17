"""Pivot detection and HH/HL/LH/LL labels."""

from __future__ import annotations

import pytest

from trading_bot.structure.pivots import detect_pivots
from trading_bot.structure.swing_labels import label_swings
from trading_bot.structure.types import ConfirmationState, PivotKind, SwingLabel
from tests.structure.conftest import (
    downtrend_lh_ll,
    make_ohlc,
    uptrend_hh_hl,
)


def test_insufficient_history_no_pivots():
    candles = make_ohlc([(100, 101, 99, 100)] * 3)
    assert detect_pivots(candles) == []


def test_uptrend_confirmed_pivots_hh_hl():
    candles = uptrend_hh_hl()
    pivots = detect_pivots(candles, include_provisional=False)
    highs = [p for p in pivots if p.kind == PivotKind.SWING_HIGH]
    lows = [p for p in pivots if p.kind == PivotKind.SWING_LOW]
    assert len(highs) >= 2
    assert len(lows) >= 2
    assert all(p.confirmation_state == ConfirmationState.CONFIRMED for p in pivots)
    # confirmation_index = index + 2
    for p in pivots:
        assert p.confirmation_index == p.index + 2
        assert p.confirmation_time == candles[p.confirmation_index].open_time

    labeled = label_swings(pivots)
    high_labels = [p.label for p in labeled if p.kind == PivotKind.SWING_HIGH]
    low_labels = [p.label for p in labeled if p.kind == PivotKind.SWING_LOW]
    # First is UNKNOWN; subsequent should include HH / HL
    assert SwingLabel.HH in high_labels
    assert SwingLabel.HL in low_labels
    assert SwingLabel.LH not in high_labels or high_labels.count(SwingLabel.LH) == 0


def test_downtrend_lh_ll():
    candles = downtrend_lh_ll()
    pivots = label_swings(detect_pivots(candles, include_provisional=False))
    high_labels = [p.label for p in pivots if p.kind == PivotKind.SWING_HIGH]
    low_labels = [p.label for p in pivots if p.kind == PivotKind.SWING_LOW]
    assert SwingLabel.LH in high_labels
    assert SwingLabel.LL in low_labels


def test_provisional_near_end():
    candles = uptrend_hh_hl()
    # Truncate so last potential pivot lacks full right bars
    short = candles[:16]
    pivots = detect_pivots(short, include_provisional=True)
    prov = [p for p in pivots if p.confirmation_state == ConfirmationState.PROVISIONAL]
    conf = [p for p in pivots if p.confirmation_state == ConfirmationState.CONFIRMED]
    assert len(conf) >= 1
    # provisional allowed only near end
    for p in prov:
        assert p.index >= len(short) - 2


def test_pivot_strength_positive():
    candles = uptrend_hh_hl()
    pivots = detect_pivots(candles, include_provisional=False)
    assert all(p.strength == 2 for p in pivots)
    assert all(0.0 <= p.strength_score <= 1.0 for p in pivots)
