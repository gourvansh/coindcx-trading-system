"""Anti-overfitting: chronological WF, no shuffle, no test leakage into selection."""

from __future__ import annotations

import pytest

from trading_bot.backtesting.walk_forward import build_walk_forward_windows
from trading_bot.learning.anti_overfit import (
    AntiOverfitError,
    SelectionRecord,
    assert_chronological_timestamps,
    assert_no_test_leakage,
    forbid_blind_optimize_loop,
    record_evaluated_config,
)


def test_chronological_ok_and_shuffle_rejected():
    assert_chronological_timestamps([1, 2, 3, 3, 4])
    with pytest.raises(AntiOverfitError):
        assert_chronological_timestamps([1, 3, 2])


def test_no_test_leakage_into_selection():
    assert_no_test_leakage(selection_metrics_period="validation")
    assert_no_test_leakage(selection_metrics_period="train")
    with pytest.raises(AntiOverfitError):
        assert_no_test_leakage(selection_metrics_period="test")
    with pytest.raises(AntiOverfitError):
        assert_no_test_leakage(selection_metrics_period="oos")


def test_record_evaluated_preserves_unsuccessful():
    rec = SelectionRecord(methodology="grid-on-val")
    record_evaluated_config(rec, {"lookback": 10}, metrics={"expectancy_r": 0.1}, selected=False)
    record_evaluated_config(rec, {"lookback": 20}, metrics={"expectancy_r": 0.2}, selected=True)
    assert len(rec.evaluated_configs) == 2
    assert len(rec.unsuccessful_candidates) == 1
    assert rec.selected_config == {"lookback": 20}
    with pytest.raises(AntiOverfitError):
        record_evaluated_config(
            rec, {"lookback": 30}, metrics={"expectancy_r": 0.9}, selected=True, split="test"
        )


def test_walk_forward_windows_chronological_no_shuffle():
    ts = list(range(0, 1000, 10))
    windows = build_walk_forward_windows(ts, train_bars=20, validation_bars=10, test_bars=10)
    assert windows
    for w in windows:
        assert w.train_start < w.train_end <= w.validation_start < w.validation_end
        assert w.validation_end <= w.test_start < w.test_end
    # Shuffled input still sorts inside builder - document chronological contract
    shuffled = ts[::-1]
    windows2 = build_walk_forward_windows(shuffled, train_bars=20, validation_bars=10, test_bars=10)
    assert windows2[0].train_start < windows2[0].test_end


def test_no_blind_optimize_loop():
    assert forbid_blind_optimize_loop() is False
