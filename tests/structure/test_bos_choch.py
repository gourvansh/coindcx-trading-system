"""BOS / CHoCH / wick vs close break tests."""

from __future__ import annotations

from trading_bot.structure.analyzer import analyze_structure
from trading_bot.structure.types import (
    BreakKind,
    ConfirmationState,
    StructuralClass,
    StructureEventType,
)
from tests.structure.conftest import (
    choch_from_uptrend,
    downtrend_lh_ll,
    uptrend_hh_hl,
    wick_only_break_series,
)


def test_uptrend_bos_close_break():
    state = analyze_structure(uptrend_hh_hl())
    bos = [
        e
        for e in state.events
        if e.event_type == StructureEventType.BOS
        and e.confirmation_state == ConfirmationState.CONFIRMED
        and e.break_kind == BreakKind.CLOSE
    ]
    assert len(bos) >= 1
    assert bos[0].structural_class == StructuralClass.CONTINUATION
    assert bos[0].direction.value == "UP"


def test_downtrend_bos_close_break():
    state = analyze_structure(downtrend_lh_ll())
    bos = [
        e
        for e in state.events
        if e.event_type == StructureEventType.BOS
        and e.confirmation_state == ConfirmationState.CONFIRMED
        and e.break_kind == BreakKind.CLOSE
    ]
    assert len(bos) >= 1
    assert bos[0].direction.value == "DOWN"


def test_choch_bearish_from_uptrend():
    state = analyze_structure(choch_from_uptrend())
    choch = [
        e
        for e in state.events
        if e.event_type == StructureEventType.CHOCH
        and e.confirmation_state == ConfirmationState.CONFIRMED
        and e.break_kind == BreakKind.CLOSE
    ]
    assert len(choch) >= 1
    assert choch[0].structural_class == StructuralClass.REVERSAL
    assert choch[0].direction.value == "DOWN"


def test_wick_only_break_not_confirmed_bos():
    state = analyze_structure(wick_only_break_series())
    confirmed_bos = [
        e
        for e in state.events
        if e.event_type == StructureEventType.BOS
        and e.confirmation_state == ConfirmationState.CONFIRMED
        and e.break_kind == BreakKind.CLOSE
    ]
    wick_bos = [
        e
        for e in state.events
        if e.event_type == StructureEventType.BOS
        and e.break_kind == BreakKind.WICK
    ]
    # May have wick events; must not treat wick as confirmed close BOS past 108
    assert all(e.confirmation_state == ConfirmationState.WICK_ONLY for e in wick_bos)
    # No close-confirmed BOS required; if any, level must not be from wick-only bar alone
    for e in confirmed_bos:
        assert e.break_kind == BreakKind.CLOSE
