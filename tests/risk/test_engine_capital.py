"""Capital floor / HWM / protection / resume behavior."""

from __future__ import annotations

import pytest

from trading_bot.risk.decision import RejectionCode, RiskDecisionState
from trading_bot.risk.engine import RiskEngine
from trading_bot.risk.state import CapitalRuntimeState, DataQualityState, MarketConstraints, PortfolioState
from tests.risk.helpers import make_candidate


def _eval(engine, capital, **kwargs):
    return engine.evaluate(
        make_candidate(),
        portfolio=kwargs.get("portfolio", PortfolioState()),
        capital=capital,
        market=kwargs.get("market", MarketConstraints()),
        data_quality=kwargs.get("data_quality", DataQualityState()),
    )


def test_approve_above_floor(engine: RiskEngine, capital_ok: CapitalRuntimeState) -> None:
    d = _eval(engine, capital_ok)
    assert d.approved is True
    assert d.state is RiskDecisionState.APPROVED
    assert d.approved_qty > 0
    # trading_equity=500, risk 0.5% → 2.5; stop=1 → qty 2.5
    assert d.risk_amount == pytest.approx(2.5)
    assert d.approved_qty == pytest.approx(2.5)


def test_at_operational_floor_enters_protection(engine: RiskEngine) -> None:
    capital = CapitalRuntimeState(equity=525.0, hwm=1000.0, baseline_equity=1000.0)
    d = _eval(engine, capital)
    assert d.state is RiskDecisionState.CAPITAL_PROTECTION
    assert d.rejection_code is RejectionCode.CAPITAL_PROTECTION_ACTIVE
    assert engine.capital_protection_active is True


def test_below_operational_floor(engine: RiskEngine) -> None:
    capital = CapitalRuntimeState(equity=520.0, hwm=1000.0)
    d = _eval(engine, capital)
    assert d.state is RiskDecisionState.CAPITAL_PROTECTION


def test_no_auto_resume_on_equity_rebound(engine: RiskEngine) -> None:
    capital = CapitalRuntimeState(equity=525.0, hwm=1000.0)
    _eval(engine, capital)
    assert engine.capital_protection_active is True
    # Equity recovers - still blocked until human ack
    capital2 = CapitalRuntimeState(equity=1000.0, hwm=1000.0, capital_protection_active=True)
    engine.capital_protection_active = True
    d = _eval(engine, capital2)
    assert d.state is RiskDecisionState.CAPITAL_PROTECTION
    with pytest.raises(PermissionError):
        engine.resume_capital_protection(human_ack=False)
    engine.resume_capital_protection(human_ack=True)
    d2 = _eval(engine, CapitalRuntimeState(equity=1000.0, hwm=1000.0))
    assert d2.approved is True


def test_post_stop_floor_breach(engine: RiskEngine) -> None:
    # equity 501, protected 500 → trading_equity=1 → risk=0.005
    # Use wide stop so even tiny risk... actually need risk_amount >= equity-floor
    # equity 502.5, trading=2.5, risk=0.0125 - won't breach.
    # Force breach: equity just above operational so protection doesn't latch,
    # but risk would push below protected.
    # operational=525; use equity=526, protected=500.
    # trading_equity=26, allowed_risk=0.13. post-stop=525.87 > 500 - no breach.
    # Need large stop distance relative to... risk_amount is capped at allowed_risk.
    # Floor breach only if equity - risk_amount <= protected.
    # So need equity - allowed_risk <= protected → allowed_risk >= equity - protected = trading_equity
    # But allowed_risk = trading_equity * 0.005 << trading_equity always.
    # So with MAX_RISK_PER_TRADE=0.005, floor breach from sizing alone is rare unless
    # equity is barely above protected (trading_equity small) AND we somehow take more risk.
    # Override config for this test: high risk pct.
    engine.config.max_risk_per_trade = 0.5  # 50% of trading equity
    capital = CapitalRuntimeState(equity=600.0, protected_floor=500.0, floor_buffer=25.0, hwm=1000.0)
    # trading_equity=100, risk=50 → post=550 > 500 - still ok
    # equity=550, trading=50, risk=25 → post=525 > 500
    # equity=530, trading=30, risk=15 → post=515 > 500
    # equity=526, trading=26, risk=13 → post=513 > 500
    # equity=510 - but 510 < operational 525 → CAPITAL_PROTECTION first
    # So raise buffer to 0 for this test via capital state
    capital = CapitalRuntimeState(
        equity=600.0,
        protected_floor=500.0,
        floor_buffer=0.0,
        hwm=600.0,  # avoid MAX_DRAWDOWN masking floor check
        baseline_equity=600.0,
    )
    engine.config.max_risk_per_trade = 1.0  # 100% of trading equity as risk
    # trading=100, risk=100 → post=500 <= protected → FLOOR_BREACH
    d = _eval(engine, capital)
    assert d.rejection_code is RejectionCode.FLOOR_BREACH
    assert d.approved is False


def test_hwm_updates_and_drawdown(engine: RiskEngine) -> None:
    capital = CapitalRuntimeState(equity=900.0, hwm=1000.0, baseline_equity=1000.0)
    # DD = 10% exactly → block
    d = _eval(engine, capital)
    assert d.rejection_code is RejectionCode.MAX_DRAWDOWN


def test_dynamic_floor_raises_with_hwm(engine: RiskEngine) -> None:
    capital = CapitalRuntimeState(
        equity=2000.0,
        hwm=2000.0,
        baseline_equity=1000.0,
        protected_floor=500.0,
        floor_buffer=25.0,
        raise_dynamic_floor_with_hwm=True,
        dynamic_floor_fraction_of_hwm_gain=0.25,
    )
    # gain=1000, locked=250, dynamic_floor=750; operational=max(525,750)=750
    assert capital.operational_floor == pytest.approx(750.0)
    # Wide stop keeps notional small despite large trading_equity
    from tests.risk.helpers import make_candidate
    d = engine.evaluate(
        make_candidate(entry=100.0, stop=90.0, target=130.0),
        portfolio=PortfolioState(),
        capital=capital,
        market=MarketConstraints(),
        data_quality=DataQualityState(),
    )
    assert d.approved is True, d.rejection_code
    # Drop equity to 740 → protection
    capital2 = CapitalRuntimeState(
        equity=740.0,
        hwm=2000.0,
        baseline_equity=1000.0,
        protected_floor=500.0,
        floor_buffer=25.0,
        raise_dynamic_floor_with_hwm=True,
        dynamic_floor_fraction_of_hwm_gain=0.25,
    )
    d2 = _eval(engine, capital2)
    assert d2.state is RiskDecisionState.CAPITAL_PROTECTION


def test_missing_equity(engine: RiskEngine) -> None:
    capital = CapitalRuntimeState(equity=None)
    d = _eval(engine, capital)
    assert d.state is RiskDecisionState.DATA_UNSAFE
    assert d.rejection_code is RejectionCode.MISSING_EQUITY
