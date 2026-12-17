"""Candle schema validation - fail-closed on malformed OHLCV."""

from __future__ import annotations

import math
from typing import Any, Mapping


class ValidationError(ValueError):
    """Base validation error for market data."""


class CandleValidationError(ValidationError):
    """Raised when a candle fails schema / integrity checks."""


def _as_finite_number(value: Any, *, field: str) -> float:
    if value is None:
        raise CandleValidationError(f"candle.{field} is required")
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise CandleValidationError(
            f"candle.{field} must be a finite number, got {value!r}"
        ) from exc
    if not math.isfinite(num):
        raise CandleValidationError(
            f"candle.{field} must be finite (rejected NaN/Inf), got {value!r}"
        )
    return num


def _extract_timestamp(raw: Mapping[str, Any]) -> int:
    for key in ("open_time", "time", "timestamp", "t"):
        if key in raw and raw[key] is not None:
            try:
                ts = int(float(raw[key]))
            except (TypeError, ValueError) as exc:
                raise CandleValidationError(
                    f"candle timestamp {key}={raw[key]!r} is not an integer epoch"
                ) from exc
            if ts <= 0:
                raise CandleValidationError(f"candle timestamp must be > 0, got {ts}")
            return ts
    raise CandleValidationError(
        "candle timestamp missing (expected open_time, time, or timestamp)"
    )


def validate_candle_schema(raw: Mapping[str, Any] | None) -> dict[str, float | int]:
    """Validate OHLCV integrity and return normalized fields.

    Rules:
    - open/high/low/close/volume are finite numbers
    - volume >= 0 (reject negative)
    - high >= low
    - high >= open and high >= close
    - low <= open and low <= close
    - timestamp present
    """
    if raw is None or not isinstance(raw, Mapping):
        raise CandleValidationError("candle payload must be a mapping")

    open_ = _as_finite_number(raw.get("open"), field="open")
    high = _as_finite_number(raw.get("high"), field="high")
    low = _as_finite_number(raw.get("low"), field="low")
    close = _as_finite_number(raw.get("close"), field="close")
    volume = _as_finite_number(raw.get("volume"), field="volume")
    open_time = _extract_timestamp(raw)

    if volume < 0:
        raise CandleValidationError(f"candle.volume must be >= 0, got {volume}")

    if high < low:
        raise CandleValidationError(
            f"candle high ({high}) must be >= low ({low})"
        )
    if high < open_ or high < close:
        raise CandleValidationError(
            f"candle high ({high}) must be >= open ({open_}) and close ({close})"
        )
    if low > open_ or low > close:
        raise CandleValidationError(
            f"candle low ({low}) must be <= open ({open_}) and close ({close})"
        )

    return {
        "open_time": open_time,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }


__all__ = [
    "ValidationError",
    "CandleValidationError",
    "validate_candle_schema",
]
