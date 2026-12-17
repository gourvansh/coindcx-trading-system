"""Unsafe/fail-closed states, kill switch persist, journal, FSM wiring."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import Settings
from trading_bot.orchestrator.fsm import TradingFSM
from trading_bot.orchestrator.states import SystemState
from trading_bot.risk.authority import RiskAuthority
from trading_bot.risk.decision import RejectionCode, RiskDecisionState
from trading_bot.risk.engine import RiskEngine
from trading_bot.risk.kill_switch import KillSwitch, KillSwitchClearError
from trading_bot.risk.state import (
    CapitalRuntimeState,
    ControlFlags,
    DataQualityState,
    MarketConstraints,
    PortfolioState,
)
from tests.risk.helpers import make_candidate


def _eval(engine, **kw):
    return engine.evaluate(
        make_candidate(),
        portfolio=kw.get("portfolio", PortfolioState()),
        capital=kw.get(
            "capital",
            CapitalRuntimeState(equity=1000.0, hwm=1000.0),
        ),
        market=kw.get("market", MarketConstraints()),
        data_quality=kw.get("data_quality", DataQualityState()),
        control=kw.get("control"),
    )


def test_stale_reconcile_corrupt_constraints(engine: RiskEngine) -> None:
    d = _eval(engine, data_quality=DataQualityState(stale=True))
    assert d.state is RiskDecisionState.DATA_UNSAFE
    assert d.rejection_code is RejectionCode.STALE_DATA

    d2 = _eval(engine, data_quality=DataQualityState(reconciliation_ok=False))
    assert d2.rejection_code is RejectionCode.RECONCILIATION_FAILED

    d3 = _eval(engine, data_quality=DataQualityState(risk_state_corrupt=True))
    assert d3.rejection_code is RejectionCode.RISK_STATE_CORRUPT

    d4 = _eval(engine, market=MarketConstraints(known=False))
    assert d4.rejection_code is RejectionCode.MISSING_EXCHANGE_CONSTRAINTS

    d5 = _eval(engine, data_quality=DataQualityState(exchange_constraints_known=False))
    assert d5.rejection_code is RejectionCode.MISSING_EXCHANGE_CONSTRAINTS


def test_kill_activate_block_persist_human_resume(tmp_path: Path, engine: RiskEngine) -> None:
    path = tmp_path / "kill.json"
    engine.kill_switch_path = str(path)
    alerts: list = []
    engine.alert_hook = lambda e, p: alerts.append((e, dict(p)))

    engine.engage_kill_switch("unit-test-fault")
    assert engine.kill_switch.is_engaged
    assert path.is_file()
    assert alerts and alerts[0][0] == "KILL_SWITCH"

    d = _eval(engine)
    assert d.state is RiskDecisionState.KILL_SWITCH
    assert d.rejection_code is RejectionCode.KILL_SWITCH_ACTIVE

    loaded = KillSwitch.load(path)
    assert loaded.is_engaged is True
    assert loaded.reason == "unit-test-fault"

    with pytest.raises(KillSwitchClearError):
        engine.clear_kill_switch(human_ack=False)
    with pytest.raises(KillSwitchClearError):
        engine.ai_clear_kill_switch()

    engine.clear_kill_switch(human_ack=True)
    assert engine.kill_switch.is_engaged is False
    d2 = _eval(engine)
    assert d2.approved is True


def test_authority_ai_cannot_clear() -> None:
    ks = KillSwitch()
    ks.engage("x")
    auth = RiskAuthority()
    with pytest.raises(KillSwitchClearError):
        auth.reject_ai_clear_kill(ks)
    assert ks.is_engaged


def test_journal_records_decision(engine: RiskEngine) -> None:
    d = _eval(engine)
    assert len(engine.journal) >= 1
    ev = engine.journal.events[-1]
    assert ev.decision == RiskDecisionState.APPROVED.value
    assert ev.symbol == "BTCINR"
    assert ev.risk_amount is not None
    # no secrets
    blob = str(ev.to_dict())
    assert "api_secret" not in blob.lower() or "***REDACTED***" in blob


def test_journal_redacts_secret_keys(engine: RiskEngine) -> None:
    engine.journal.record_control(
        event_type="ALERT",
        decision="TEST",
        reason_code=None,
        reason="x",
        extra={"api_key": "SHOULD_NOT_LEAK", "ok": 1},
    )
    d = engine.journal.events[-1].to_dict()
    assert d["extra"]["api_key"] == "***REDACTED***"
    assert d["extra"]["ok"] == 1


def test_fsm_shares_kill_and_engine() -> None:
    fsm = TradingFSM.from_settings(Settings.model_validate({}))
    assert fsm.risk_engine is not None
    assert fsm.risk_engine.kill_switch is fsm.kill_switch
    fsm.boot_to_waiting()
    fsm.engage_kill_switch("fsm-kill")
    assert fsm.state == SystemState.EMERGENCY_STOP
    assert fsm.kill_switch.is_engaged
    d = fsm.risk_engine.evaluate(
        make_candidate(),
        portfolio=PortfolioState(),
        capital=CapitalRuntimeState(equity=1000.0, hwm=1000.0),
        market=MarketConstraints(),
        data_quality=DataQualityState(),
        control=ControlFlags(kill_engaged=True),
    )
    assert d.state is RiskDecisionState.KILL_SWITCH


def test_fsm_capital_protection_latches_engine() -> None:
    fsm = TradingFSM.from_settings(Settings.model_validate({}))
    fsm.boot_to_waiting()
    fsm.evaluate_capital(525.0)
    assert fsm.state == SystemState.CAPITAL_PROTECTION
    assert fsm.risk_engine is not None
    assert fsm.risk_engine.capital_protection_active is True


def test_emergency_and_safe_mode(engine: RiskEngine) -> None:
    d = _eval(engine, control=ControlFlags(emergency_stop=True))
    assert d.rejection_code is RejectionCode.EMERGENCY_STOP
    d2 = _eval(engine, control=ControlFlags(safe_mode=True))
    assert d2.rejection_code is RejectionCode.SAFE_MODE
