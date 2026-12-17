"""Candle schema validation - accept / reject cases."""

from __future__ import annotations

import math

import pytest

from trading_bot.data.validation import CandleValidationError, validate_candle_schema


def _ok(**overrides):
    base = {
        "open": 100.0,
        "high": 110.0,
        "low": 90.0,
        "close": 105.0,
        "volume": 1.5,
        "time": 1_700_000_000_000,
    }
    base.update(overrides)
    return base


def test_accept_valid_candle() -> None:
    out = validate_candle_schema(_ok())
    assert out["open"] == 100.0
    assert out["high"] == 110.0
    assert out["low"] == 90.0
    assert out["close"] == 105.0
    assert out["volume"] == 1.5
    assert out["open_time"] == 1_700_000_000_000


def test_reject_nan_inf() -> None:
    with pytest.raises(CandleValidationError):
        validate_candle_schema(_ok(open=float("nan")))
    with pytest.raises(CandleValidationError):
        validate_candle_schema(_ok(high=float("inf")))
    with pytest.raises(CandleValidationError):
        validate_candle_schema(_ok(volume=math.nan))


def test_reject_negative_volume() -> None:
    with pytest.raises(CandleValidationError, match="volume"):
        validate_candle_schema(_ok(volume=-0.01))


def test_accept_zero_volume() -> None:
    out = validate_candle_schema(_ok(volume=0))
    assert out["volume"] == 0.0


def test_reject_high_lt_low() -> None:
    with pytest.raises(CandleValidationError, match="high"):
        validate_candle_schema(_ok(high=80.0, low=90.0))


def test_reject_high_below_open_or_close() -> None:
    with pytest.raises(CandleValidationError):
        validate_candle_schema(_ok(high=104.0, open=100.0, close=105.0))


def test_reject_low_above_open_or_close() -> None:
    with pytest.raises(CandleValidationError):
        validate_candle_schema(_ok(low=102.0, open=100.0, close=105.0))


def test_reject_missing_timestamp() -> None:
    raw = _ok()
    del raw["time"]
    with pytest.raises(CandleValidationError, match="timestamp"):
        validate_candle_schema(raw)


def test_reject_non_mapping() -> None:
    with pytest.raises(CandleValidationError):
        validate_candle_schema(None)  # type: ignore[arg-type]
