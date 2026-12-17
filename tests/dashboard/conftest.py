"""Dashboard test fixtures - injectable fakes, no network."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from config.settings import Settings
from trading_bot.dashboard.api import create_app
from trading_bot.dashboard.audit import AuditLog
from trading_bot.dashboard.auth import DashboardAuthConfig
from trading_bot.dashboard.control import ControlService
from trading_bot.dashboard.realtime import EventHub
from trading_bot.dashboard.state import (
    DashboardBackends,
    MarketPairSnapshot,
    SignalSnapshot,
    StateAggregator,
)
from trading_bot.orchestrator.fsm import TradingFSM
from trading_bot.risk.engine import RiskEngine
from trading_bot.risk.kill_switch import KillSwitch
from trading_bot.types import Mode


AUTH = "test-dashboard-token-phase10"
CONTROL = "test-control-token-phase10"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        MODE=Mode.PAPER,
        ENABLE_LIVE_ORDERS=False,
        DASHBOARD_AUTH_TOKEN=AUTH,
        DASHBOARD_CONTROL_TOKEN=CONTROL,
    )


@pytest.fixture
def kill_switch(tmp_path: Path) -> KillSwitch:
    return KillSwitch()


@pytest.fixture
def risk_engine(settings: Settings, kill_switch: KillSwitch, tmp_path: Path) -> RiskEngine:
    eng = RiskEngine.from_settings(settings, kill_switch=kill_switch)
    eng.kill_switch_path = str(tmp_path / "kill.json")
    return eng


@pytest.fixture
def fsm(settings: Settings, risk_engine: RiskEngine, kill_switch: KillSwitch) -> TradingFSM:
    # Share kill switch
    f = TradingFSM.from_settings(settings)
    f.kill_switch = kill_switch
    f.risk_engine = risk_engine
    risk_engine.kill_switch = kill_switch
    f.boot_to_waiting()
    return f


@pytest.fixture
def audit(tmp_path: Path) -> AuditLog:
    return AuditLog(path=tmp_path / "audit.jsonl")


@pytest.fixture
def hub() -> EventHub:
    return EventHub()


@pytest.fixture
def backends(
    settings: Settings,
    fsm: TradingFSM,
    risk_engine: RiskEngine,
    audit: AuditLog,
) -> DashboardBackends:
    return DashboardBackends(
        settings=settings,
        fsm=fsm,
        risk_engine=risk_engine,
        audit=audit,
        db_ok=True,
        risk_engine_ok=True,
        paper_broker_ok=True,
        reconciliation_ok=True,
        market_feed=lambda: [
            MarketPairSnapshot(
                symbol="BTCINR",
                last_price=5000000.0,
                last_candle_ts=1_700_000_000,
                last_md_update_ts=1_700_000_010.0,
                timeframe="1m",
                stale=False,
                source="test",
            )
        ],
        signals_feed=lambda: [
            SignalSnapshot(
                symbol="BTCINR",
                status="REJECTED",
                strategy="trend",
                score=40.0,
                reason="SCORE_BELOW_THRESHOLD",
                rejected=True,
            ),
            SignalSnapshot(
                symbol="ETHINR",
                status="CANDIDATE",
                strategy="breakout",
                score=80.0,
                reason=None,
                rejected=False,
            ),
        ],
    )


@pytest.fixture
def control(
    risk_engine: RiskEngine,
    fsm: TradingFSM,
    audit: AuditLog,
    hub: EventHub,
) -> ControlService:
    return ControlService(
        kill_switch=risk_engine.kill_switch,
        risk_engine=risk_engine,
        fsm=fsm,
        audit=audit,
        hub=hub,
    )


@pytest.fixture
def app(backends: DashboardBackends, control: ControlService, hub: EventHub, audit: AuditLog):
    auth = DashboardAuthConfig(auth_token=AUTH, control_token=CONTROL)
    return create_app(
        backends=backends,
        auth_config=auth,
        control=control,
        hub=hub,
        audit=audit,
        mount_static=True,
    )


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app)


@pytest.fixture
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {AUTH}"}


@pytest.fixture
def elevated_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {AUTH}",
        "X-Control-Token": CONTROL,
    }
