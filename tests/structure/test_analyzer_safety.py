"""Validation, look-ahead ban, provenance, insufficient data."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from trading_bot.data.candles import Candle
from trading_bot.data.validation import CandleValidationError
from trading_bot.structure.analyzer import analyze_structure
from trading_bot.structure.types import ConfirmationState, StructureEventType
from tests.structure.conftest import make_ohlc, uptrend_hh_hl


def test_insufficient_data_flag():
    candles = make_ohlc([(100, 101, 99, 100)] * 4)
    state = analyze_structure(candles)
    assert state.insufficient_history is True
    assert state.pivots == ()
    assert state.events == ()


def test_duplicate_timestamps_rejected():
    candles = uptrend_hh_hl()
    bad = list(candles)
    # duplicate open_time
    bad[5] = Candle(
        pair=bad[5].pair,
        timeframe=bad[5].timeframe,
        open_time=bad[4].open_time,
        open=bad[5].open,
        high=bad[5].high,
        low=bad[5].low,
        close=bad[5].close,
        volume=bad[5].volume,
        source=bad[5].source,
    )
    with pytest.raises(CandleValidationError, match="duplicate"):
        analyze_structure(bad)


def test_nan_rejected():
    candles = uptrend_hh_hl()
    bad = list(candles)
    bad[3] = Candle(
        pair=bad[3].pair,
        timeframe=bad[3].timeframe,
        open_time=bad[3].open_time,
        open=float("nan"),
        high=bad[3].high,
        low=bad[3].low,
        close=bad[3].close,
        volume=bad[3].volume,
        source=bad[3].source,
    )
    with pytest.raises(CandleValidationError):
        analyze_structure(bad)


def test_inf_rejected():
    candles = uptrend_hh_hl()
    bad = list(candles)
    bad[3] = Candle(
        pair=bad[3].pair,
        timeframe=bad[3].timeframe,
        open_time=bad[3].open_time,
        open=bad[3].open,
        high=float("inf"),
        low=bad[3].low,
        close=bad[3].close,
        volume=bad[3].volume,
        source=bad[3].source,
    )
    with pytest.raises(CandleValidationError):
        analyze_structure(bad)


def test_malformed_ohlc_rejected():
    candles = uptrend_hh_hl()
    bad = list(candles)
    bad[2] = Candle(
        pair=bad[2].pair,
        timeframe=bad[2].timeframe,
        open_time=bad[2].open_time,
        open=100,
        high=90,  # high < low
        low=95,
        close=92,
        volume=10,
        source=bad[2].source,
    )
    with pytest.raises(CandleValidationError):
        analyze_structure(bad)


def test_mixed_source_rejected():
    candles = uptrend_hh_hl()
    bad = list(candles)
    bad[1] = Candle(
        pair=bad[1].pair,
        timeframe=bad[1].timeframe,
        open_time=bad[1].open_time,
        open=bad[1].open,
        high=bad[1].high,
        low=bad[1].low,
        close=bad[1].close,
        volume=bad[1].volume,
        source="synthetic",
    )
    with pytest.raises(CandleValidationError, match="mixed source"):
        analyze_structure(bad)


def test_provenance_preserved_native():
    state = analyze_structure(uptrend_hh_hl())
    assert state.source == "native"
    for p in state.pivots:
        assert p.source == "native"


def test_provenance_preserved_synthetic():
    candles = make_ohlc(
        [(100 + i, 101 + i, 99 + i, 100.5 + i) for i in range(20)],
        source="synthetic",
    )
    # Need proper swing shapes - use uptrend but relabel source
    base = uptrend_hh_hl()
    synth = [
        Candle(
            pair=c.pair,
            timeframe=c.timeframe,
            open_time=c.open_time,
            open=c.open,
            high=c.high,
            low=c.low,
            close=c.close,
            volume=c.volume,
            source="synthetic",
        )
        for c in base
    ]
    state = analyze_structure(synth)
    assert state.source == "synthetic"
    assert all(p.source == "synthetic" for p in state.pivots)


def test_look_ahead_mutation_past_confirmed_unchanged():
    candles = uptrend_hh_hl()
    state1 = analyze_structure(candles)
    confirmed_before = [
        (p.index, p.price, p.kind, p.confirmation_index)
        for p in state1.confirmed_pivots
    ]
    events_before = [
        (e.event_type, e.index, e.level, e.confirmation_state, e.break_kind)
        for e in state1.events
        if e.confirmation_state == ConfirmationState.CONFIRMED
        and e.event_type in (
            StructureEventType.BOS,
            StructureEventType.CHOCH,
        )
    ]

    # Mutate the last candle (future relative to early confirmations)
    mutated = list(candles)
    last = mutated[-1]
    mutated[-1] = Candle(
        pair=last.pair,
        timeframe=last.timeframe,
        open_time=last.open_time,
        open=last.open,
        high=last.high + 500,
        low=last.low,
        close=last.close + 400,
        volume=last.volume,
        source=last.source,
    )
    state2 = analyze_structure(mutated)

    # All pivots whose confirmation_index < last index must be unchanged
    last_i = len(candles) - 1
    for p in state1.confirmed_pivots:
        if p.confirmation_index < last_i:
            match = [
                q
                for q in state2.confirmed_pivots
                if q.index == p.index and q.kind == p.kind
            ]
            assert match, f"missing pivot {p}"
            assert match[0].price == p.price
            assert match[0].confirmation_index == p.confirmation_index

    for e in state1.events:
        if (
            e.confirmation_state == ConfirmationState.CONFIRMED
            and e.confirmation_index < last_i
            and e.event_type in (StructureEventType.BOS, StructureEventType.CHOCH)
        ):
            match = [
                f
                for f in state2.events
                if f.event_type == e.event_type
                and f.index == e.index
                and f.level == e.level
                and f.break_kind == e.break_kind
            ]
            assert match, f"confirmed event vanished after future mutation: {e}"

    assert confirmed_before  # sanity: we had structure
    _ = events_before
    assert not math.isnan(state2.bar_count)


def test_empty_input():
    state = analyze_structure([])
    assert state.insufficient_history is True
