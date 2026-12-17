"""Paper broker lifecycle, fees/slip, SL/TP, cancel, idempotency, no live endpoints."""

from __future__ import annotations

import pytest

from trading_bot.execution.idempotency import order_id_from_candidate
from trading_bot.execution.lifecycle import OrderLifecycle
from trading_bot.execution.validator import LiveTradingDisabledError
from trading_bot.exchange.orders import create_order
from tests.paper.conftest import (
    approved_decision,
    long_candidate,
    make_bars,
    make_broker,
    make_candle,
)


def test_submit_ack_fill_position_lifecycle():
    broker = make_broker()
    bars = make_bars(3, start=1_700_000_000)
    cand = long_candidate(ts=bars[0].open_time, entry=bars[0].close)
    order = broker.submit_from_risk(cand, approved_decision(cand), signal_bar_index=0)
    assert order.lifecycle is OrderLifecycle.PAPER_ORDER_SUBMITTED
    fills = broker.try_fill_pending_entries(bars[1], bar_index=1)
    assert fills
    assert order.lifecycle is OrderLifecycle.POSITION_OPEN
    assert len(broker.book.positions) == 1
    assert fills[0].price >= bars[1].open
    assert fills[0].fee > 0
    assert fills[0].slippage >= 0


def test_partial_then_complete():
    broker = make_broker(default_partial_fraction=0.5, entry_latency_bars=1)
    bars = make_bars(5)
    cand = long_candidate(ts=bars[0].open_time)
    order = broker.submit_from_risk(cand, approved_decision(cand), signal_bar_index=0)
    broker.try_fill_pending_entries(bars[1], bar_index=1)
    assert order.lifecycle is OrderLifecycle.PARTIAL
    assert order.filled_qty == pytest.approx(0.5)
    # Remaining fills apply the same fraction of *remaining* qty each bar.
    broker.try_fill_pending_entries(bars[2], bar_index=2)
    assert order.lifecycle is OrderLifecycle.PARTIAL
    assert order.filled_qty == pytest.approx(0.75)
    # Force completion: temporarily use full remainder
    broker.config.default_partial_fraction = 1.0
    broker.try_fill_pending_entries(bars[3], bar_index=3)
    assert order.lifecycle is OrderLifecycle.POSITION_OPEN
    assert order.filled_qty == pytest.approx(1.0)


def test_cancel_before_fill():
    broker = make_broker()
    bars = make_bars(2)
    cand = long_candidate(ts=bars[0].open_time)
    order = broker.submit_from_risk(cand, approved_decision(cand), signal_bar_index=0)
    broker.cancel(order.order_id, reason="test")
    assert order.lifecycle is OrderLifecycle.CANCELLED
    assert broker.try_fill_pending_entries(bars[1], bar_index=1) == []
    assert broker.book.positions == []


def test_sl_tp_stop_first_ambiguity():
    broker = make_broker()
    bars = make_bars(3, base=100.0, drift=0.0)
    cand = long_candidate(ts=bars[0].open_time, entry=100.0, stop=99.0, target=101.0)
    order = broker.submit_from_risk(cand, approved_decision(cand), signal_bar_index=0)
    broker.try_fill_pending_entries(bars[1], bar_index=1)
    assert order.lifecycle is OrderLifecycle.POSITION_OPEN
    amb = make_candle(
        open_time=bars[2].open_time, open=100.0, high=102.0, low=98.0, close=100.0
    )
    closed = broker.manage_open_positions(amb)
    assert closed
    assert order.lifecycle is OrderLifecycle.CLOSED
    assert broker.book.positions == []


def test_idempotent_submit_no_duplicate_order():
    broker = make_broker()
    cand = long_candidate(ts=1_700_000_000)
    dec = approved_decision(cand)
    o1 = broker.submit_from_risk(cand, dec, signal_bar_index=0)
    o2 = broker.submit_from_risk(cand, dec, signal_bar_index=0)
    assert o1.order_id == o2.order_id == order_id_from_candidate(cand)
    assert len(broker.orders) == 1


def test_call_live_create_order_forbidden():
    broker = make_broker()
    with pytest.raises(LiveTradingDisabledError):
        broker.call_live_create_order(symbol="BTCINR")
    with pytest.raises(LiveTradingDisabledError):
        create_order(symbol="BTCINR", side="buy", quantity=1)
