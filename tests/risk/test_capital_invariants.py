"""Capital floor invariants - property and clear checks."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from trading_bot.risk.capital_floor import ProtectedFloorState


@given(
    protected=st.floats(min_value=0.0, max_value=10_000.0, allow_nan=False, allow_infinity=False),
    buffer=st.floats(min_value=0.0, max_value=5_000.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100)
def test_operational_floor_is_sum(protected: float, buffer: float) -> None:
    state = ProtectedFloorState(protected_floor=protected, floor_buffer=buffer)
    assert state.operational_floor == protected + buffer


@given(
    equity=st.floats(min_value=0.0, max_value=20_000.0, allow_nan=False, allow_infinity=False),
    loss=st.floats(min_value=0.0, max_value=20_000.0, allow_nan=False, allow_infinity=False),
    protected=st.just(500.0),
    buffer=st.floats(min_value=0.0, max_value=200.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=150)
def test_breach_iff_post_equity_le_protected(
    equity: float, loss: float, protected: float, buffer: float
) -> None:
    state = ProtectedFloorState(protected_floor=protected, floor_buffer=buffer)
    expected = (equity - loss) <= protected
    assert state.would_breach_floor(equity, loss) is expected


@given(
    equity=st.floats(min_value=0.0, max_value=20_000.0, allow_nan=False, allow_infinity=False),
    protected=st.just(500.0),
    buffer=st.floats(min_value=0.0, max_value=200.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=100)
def test_protection_iff_equity_le_operational(
    equity: float, protected: float, buffer: float
) -> None:
    state = ProtectedFloorState(protected_floor=protected, floor_buffer=buffer)
    assert state.should_enter_capital_protection(equity) is (
        equity <= state.operational_floor
    )


def test_invariant_rejected_trade_never_intends_below_floor() -> None:
    """Sizing gate: if would_breach_floor, trade must not proceed."""
    state = ProtectedFloorState(protected_floor=500.0, floor_buffer=25.0)
    equity = 1000.0
    # Max loss that still keeps post > 500 is just under 500
    assert state.would_breach_floor(equity, 500.0) is True
    assert state.would_breach_floor(equity, 499.0) is False


def test_defaults_match_architecture() -> None:
    state = ProtectedFloorState(protected_floor=500.0, floor_buffer=25.0)
    assert state.protected_floor == 500.0
    assert state.operational_floor == 525.0
