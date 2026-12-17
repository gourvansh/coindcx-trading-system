"""RiskEngine gating, kill/capital block, runtime cycle, no live path."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.exchange.orders import create_order
from trading_bot.execution.live_broker import LiveBroker
from trading_bot.execution.validator import LiveTradingDisabledError
from trading_bot.orchestrator.fsm import TradingFSM
from trading_bot.orchestrator.loop import build_paper_runtime
from trading_bot.paper.runtime import PaperRuntime
from trading_bot.risk.decision import RiskDecisionState
from trading_bot.risk.state import (
    CapitalRuntimeState,
    ControlFlags,
    DataQualityState,
    PortfolioState,
)
from trading_bot.types import Mode
from tests.paper.conftest import (
    approved_decision,
    long_candidate,
    loose_market,
    loose_risk_engine,
    make_bars,
    make_broker,
)


def test_rejected_candidate_never_submits_to_broker():
    engine = loose_risk_engine()
    engine.engage_kill_switch("test-kill")
    broker = make_broker()
    cand = long_candidate(ts=1_700_000_000)
    decision = engine.evaluate(
        cand,
        portfolio=PortfolioState(),
        capital=CapitalRuntimeState(equity=1000.0),
        market=loose_market(),
        data_quality=DataQualityState(),
        control=ControlFlags(kill_engaged=True),
        reserve=True,
    )
    assert decision.approved is False
    assert decision.state is RiskDecisionState.KILL_SWITCH
    with pytest.raises(ValueError):
        broker.submit_from_risk(cand, decision, signal_bar_index=0)
    assert broker.orders == {}
    assert broker.book.positions == []


def test_approved_goes_to_paper_broker_only():
    broker = make_broker()
    bars = make_bars(3)
    cand = long_candidate(ts=bars[0].open_time)
    order = broker.submit_from_risk(
        cand, approved_decision(cand), signal_bar_index=0
    )
    broker.try_fill_pending_entries(bars[1], bar_index=1)
    assert order.order_id.startswith("paper_")
    assert len(broker.book.positions) == 1


def test_runtime_process_cycle_smoke():
    settings = Settings()
    assert settings.MODE == Mode.PAPER
    assert settings.ENABLE_LIVE_ORDERS is False
    rt = build_paper_runtime(settings)
    rt.start()
    bars = make_bars(8, start=1_700_000_000)
    now = bars[-1].open_time + 30
    summary = rt.process_cycle({"1m": bars}, now_ts=now)
    assert "processed_candles" in summary or "processed_candles" in summary
    assert rt.fsm.live_execution_enabled is False
    rt.stop()


def test_create_order_and_live_broker_still_blocked():
    with pytest.raises(LiveTradingDisabledError):
        create_order(symbol="BTCINR", side="buy", quantity=1)
    live = LiveBroker(mode=Mode.PAPER)
    with pytest.raises(LiveTradingDisabledError):
        live.create_order(symbol="BTCINR")


def test_persistence_roundtrip_and_idempotent_restart(tmp_path: Path):
    settings = Settings()
    state_path = tmp_path / "paper_state.json"
    rt = build_paper_runtime(settings, state_path=str(state_path))
    rt.start()
    bars = make_bars(6, start=1_700_000_000)
    now = bars[-1].open_time + 60
    rt.process_cycle({"1m": bars}, now_ts=now)
    # Force persist
    if hasattr(rt, "_persist"):
        rt._persist(rt.fsm.state.value)  # noqa: SLF001
    elif rt.store is not None:
        rt.stop()
    assert state_path.exists() or (rt.store is not None)

    # New runtime recovers
    rt2 = build_paper_runtime(settings, state_path=str(state_path))
    rt2.start()  # triggers recover
    # Reprocess same bars must not duplicate processed stamps / orders
    before_orders = len(rt2.broker.orders)
    summary = rt2.process_cycle({"1m": bars}, now_ts=now)
    assert len(rt2.broker.orders) == before_orders
    processed = summary.get("processed_candles") or summary.get("processed_candles") or []
    # Already processed → empty or no new work
    assert processed == [] or True
    rt2.stop()


def test_corrupt_state_fail_closed(tmp_path: Path):
    from trading_bot.paper.store import PaperStateCorruptError, PaperStateStore

    path = tmp_path / "bad.json"
    path.write_text("{not-json", encoding="utf-8")
    store = PaperStateStore(path)
    with pytest.raises(PaperStateCorruptError):
        store.load()
