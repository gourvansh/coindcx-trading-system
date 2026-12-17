"""Stale market data blocks new entries via RiskGate / FSM."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.data.candles import Candle, CandleStore
from trading_bot.data.data_quality import (
    NO_NEW_TRADE,
    apply_health_to_gate,
    sync_gate_from_store,
)
from trading_bot.data.freshness import FreshnessPolicy
from trading_bot.data.market_scanner import filter_pairs_requiring_fresh_data
from trading_bot.orchestrator.fsm import TradingFSM
from trading_bot.risk.gate import RiskGate


def test_stale_blocks_risk_gate_entries() -> None:
    settings = Settings.model_validate({})
    assert settings.MARKET_DATA_STALE_BLOCKS_ENTRIES is True
    gate = RiskGate.from_settings(settings)
    assert gate.can_open_new_entries() is True
    gate.market_data_healthy = False
    assert gate.can_open_new_entries() is False
    result = gate.can_approve_trade(
        equity=1000.0,
        estimated_loss=1.0,
        modeled_risk=1.0,
        net_edge_r=0.5,
        max_risk_absolute=5.0,
    )
    assert result.approved is False
    assert NO_NEW_TRADE in result.reasons


def test_stale_blocks_fsm_entries() -> None:
    fsm = TradingFSM.from_settings(Settings.model_validate({}))
    fsm.boot_to_waiting()
    assert fsm.can_open_new_entries() is True
    fsm.set_market_data_health(False)
    assert fsm.can_open_new_entries() is False
    fsm.set_market_data_health(True)
    assert fsm.can_open_new_entries() is True


def test_sync_gate_from_store_stale() -> None:
    settings = Settings.model_validate({})
    gate = RiskGate.from_settings(settings)
    store = CandleStore()
    now = 1_000_000
    store.upsert(
        Candle(
            "B-BTC_INR",
            "1m",
            now - 500,
            1,
            2,
            0.5,
            1.5,
            1,
        )
    )
    health = sync_gate_from_store(
        gate,
        store,
        watched=[("B-BTC_INR", "1m")],
        now=now,
        policy=FreshnessPolicy.from_settings(settings),
    )
    assert health.healthy is False
    assert gate.market_data_healthy is False
    assert gate.can_open_new_entries() is False


def test_blocking_can_be_disabled() -> None:
    gate = RiskGate.from_settings(
        Settings.model_validate({"MARKET_DATA_STALE_BLOCKS_ENTRIES": False})
    )
    gate.market_data_healthy = False
    assert gate.market_data_stale_blocks_entries is False
    assert gate.can_open_new_entries() is True


def test_scanner_excludes_stale_and_missing() -> None:
    store = CandleStore()
    now = 1_000_000
    store.upsert(
        Candle("B-BTC_INR", "1m", now - 10, 1, 2, 0.5, 1.5, 1)
    )
    store.upsert(
        Candle("B-ETH_INR", "1m", now - 500, 1, 2, 0.5, 1.5, 1)
    )
    result = filter_pairs_requiring_fresh_data(
        ["B-BTC_INR", "B-ETH_INR", "B-SOL_INR"],
        store,
        now=now,
        timeframe="1m",
    )
    assert result.eligible == ("B-BTC_INR",)
    assert "B-ETH_INR" in result.excluded_stale
    assert "B-SOL_INR" in result.excluded_missing


def test_apply_health_helper() -> None:
    gate = RiskGate.from_settings(Settings.model_validate({}))
    from trading_bot.data.freshness import MarketDataHealth

    blocked = apply_health_to_gate(
        gate, MarketDataHealth(healthy=False, reasons=("stale",))
    )
    assert blocked is True
    assert gate.can_open_new_entries() is False



def test_create_order_still_disabled() -> None:
    from trading_bot.execution.validator import LiveTradingDisabledError
    from trading_bot.exchange import orders as orders_mod
    from trading_bot.exchange.coindcx_client import CoinDCXClient

    with pytest.raises(LiveTradingDisabledError):
        orders_mod.create_order(
            pair="B-BTC_INR",
            side="buy",
            order_type="market_order",
            total_quantity=0.001,
        )
    client = CoinDCXClient(api_key="x", api_secret="y")
    with pytest.raises(LiveTradingDisabledError):
        client.create_order()
