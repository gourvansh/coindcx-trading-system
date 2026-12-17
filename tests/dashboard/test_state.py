"""State aggregator unit tests with fakes."""

from __future__ import annotations

from trading_bot.backtesting.portfolio import PortfolioBook
from trading_bot.dashboard.state import DashboardBackends, StateAggregator
from trading_bot.orchestrator.fsm import TradingFSM
from trading_bot.paper.runtime import PaperRuntime, PaperRuntimeConfig
from trading_bot.risk.engine import RiskEngine
from trading_bot.risk.kill_switch import KillSwitch
from config.settings import Settings
from trading_bot.types import Mode


def test_never_default_healthy_on_unknown() -> None:
    agg = StateAggregator(DashboardBackends())
    status = agg.system_status()
    assert status["overall"] == "STATE_UNVERIFIED"
    assert status["kill_switch"]["display"] == "UNKNOWN"
    assert status["kill_switch"]["verified"] is False


def test_kill_engaged_reflected(settings: Settings) -> None:
    ks = KillSwitch()
    ks.engage("test")
    eng = RiskEngine.from_settings(settings, kill_switch=ks)
    fsm = TradingFSM.from_settings(settings)
    fsm.kill_switch = ks
    fsm.risk_engine = eng
    agg = StateAggregator(
        DashboardBackends(
            settings=settings,
            fsm=fsm,
            risk_engine=eng,
            db_ok=True,
            risk_engine_ok=True,
            paper_broker_ok=True,
            reconciliation_ok=True,
        )
    )
    status = agg.system_status()
    assert status["kill_switch"]["display"] == "STOPPED"
    assert any(a["code"] == "KILL_SWITCH" for a in status["alerts"])


def test_capital_from_paper_book(settings: Settings, risk_engine: RiskEngine, fsm: TradingFSM) -> None:
    rt = PaperRuntime(risk_engine=risk_engine, fsm=fsm, config=PaperRuntimeConfig())
    assert rt.book is not None
    rt.book.cash = 900.0
    agg = StateAggregator(
        DashboardBackends(settings=settings, runtime=rt, risk_engine=risk_engine, fsm=fsm)
    )
    cap = agg.capital()
    assert cap["verified"] is True
    assert cap["equity"] == 900.0
