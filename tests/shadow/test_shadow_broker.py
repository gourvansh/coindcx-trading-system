"""Phase 14 shadow-live broker tests - never create-order."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.execution.broker_factory import (
    build_live_broker,
    build_paper_broker,
    build_shadow_broker,
    select_broker_kind,
)
from trading_bot.execution.mock_exchange import MockExchange
from trading_bot.execution.paper_broker import PaperBroker
from trading_bot.execution.shadow_broker import ShadowBroker
from trading_bot.execution.shadow_models import MarketSnapshot
from trading_bot.execution.validator import (
    LiveTradingDisabledError,
    live_orders_allowed,
)
from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState
from trading_bot.types import Mode


def test_defaults_remain_paper_live_off() -> None:
    s = Settings()
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(s) is False


def test_select_broker_kind_shadow(shadow_settings: Settings) -> None:
    assert select_broker_kind(shadow_settings) == "shadow"
    assert live_orders_allowed(shadow_settings) is False


def test_select_broker_kind_paper(paper_settings: Settings) -> None:
    assert select_broker_kind(paper_settings) == "paper"


def test_paper_still_uses_paper_broker(paper_settings: Settings) -> None:
    from trading_bot.backtesting.portfolio import PortfolioBook

    book = PortfolioBook(
        starting_equity=1000.0,
        protected_floor=500.0,
        floor_buffer=25.0,
        trading_capital=500.0,
    )
    broker = build_paper_broker(book=book)
    assert isinstance(broker, PaperBroker)
    assert select_broker_kind(paper_settings) == "paper"


def test_shadow_never_calls_create_order(
    shadow_settings: Settings,
    mock_exchange: MockExchange,
    candidate,
    approved_decision,
    fillable_market: MarketSnapshot,
) -> None:
    broker = build_shadow_broker(settings=shadow_settings, exchange=mock_exchange)
    assert isinstance(broker, ShadowBroker)
    before = mock_exchange.create_calls
    report = broker.submit_from_risk(
        candidate, approved_decision, market=fillable_market
    )
    assert report.recorded is True
    assert report.blocked is False
    assert report.comparison is not None
    assert report.comparison.intended.qty == pytest.approx(0.001)
    assert report.comparison.would_fill is not None
    assert mock_exchange.create_calls == before
    assert broker.create_order_attempts == 0
    with pytest.raises(LiveTradingDisabledError):
        broker.create_order(symbol="BTCINR", side="buy", qty=0.001)
    assert broker.create_order_attempts == 1
    assert mock_exchange.create_calls == before


def test_intended_recorded_when_risk_approved(
    shadow_settings: Settings,
    candidate,
    approved_decision,
    fillable_market: MarketSnapshot,
) -> None:
    broker = build_shadow_broker(settings=shadow_settings)
    report = broker.submit_from_risk(
        candidate, approved_decision, market=fillable_market
    )
    assert report.recorded is True
    assert report.comparison is not None
    intended = report.comparison.intended
    assert intended.symbol == candidate.symbol
    assert intended.candidate_ref == "cand-1"
    assert intended.reservation_id == "res-1"
    assert intended.client_order_id.startswith("shadow_")
    assert report.comparison.would_fill.fillable is True
    assert report.comparison.feasible is True
    assert "price_delta" in report.comparison.to_dict()


def test_risk_rejected_no_intended_submit(
    shadow_settings: Settings,
    candidate,
    fillable_market: MarketSnapshot,
) -> None:
    broker = build_shadow_broker(settings=shadow_settings)
    rejected = RiskDecision.reject(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.RR_TOO_LOW,
        reason="rr",
        symbol=candidate.symbol,
        candidate_ref="cand-x",
    )
    report = broker.submit_from_risk(candidate, rejected, market=fillable_market)
    assert report.recorded is False
    assert report.blocked is True
    assert report.comparison is None
    assert report.block_reason is not None
    assert "risk" in report.block_reason.lower() or "approved" in report.block_reason.lower()


def test_would_fill_and_comparison_fields(
    shadow_settings: Settings,
    candidate,
    approved_decision,
    fillable_market: MarketSnapshot,
) -> None:
    broker = build_shadow_broker(settings=shadow_settings)
    report = broker.submit_from_risk(
        candidate, approved_decision, market=fillable_market
    )
    wf = report.comparison.would_fill  # type: ignore[union-attr]
    assert wf.estimated_price is not None
    assert wf.estimated_fee >= 0
    assert wf.estimated_slippage >= 0
    assert wf.estimated_notional > 0
    assert wf.reference_mid is not None
    cmp_ = report.comparison
    assert cmp_ is not None
    assert cmp_.fee_estimate >= 0
    assert cmp_.price_delta is not None
    summary = broker.daily_summary()
    d = summary.to_dict()
    assert d["intents_recorded"] >= 1
    assert d["fillable"] >= 1
    assert "fillable_rate" in d


def test_kill_switch_blocks_shadow_intents(
    shadow_settings: Settings,
    candidate,
    approved_decision,
    fillable_market: MarketSnapshot,
    mock_exchange: MockExchange,
) -> None:
    broker = build_shadow_broker(settings=shadow_settings, exchange=mock_exchange)
    broker.on_kill_engaged("unit_test_kill")
    report = broker.submit_from_risk(
        candidate, approved_decision, market=fillable_market
    )
    assert report.blocked is True
    assert report.block_reason == "kill_switch"
    assert report.recorded is False
    assert mock_exchange.create_calls == 0


def test_capital_protection_blocks_shadow(
    shadow_settings: Settings,
    candidate,
    approved_decision,
    fillable_market: MarketSnapshot,
) -> None:
    broker = build_shadow_broker(settings=shadow_settings)
    broker.on_capital_protection("floor")
    report = broker.submit_from_risk(
        candidate, approved_decision, market=fillable_market
    )
    assert report.blocked is True
    assert report.block_reason == "capital_protection"


def test_shadow_works_without_live_auth_or_enable(
    shadow_settings: Settings,
    candidate,
    approved_decision,
    fillable_market: MarketSnapshot,
) -> None:
    assert shadow_settings.ENABLE_LIVE_ORDERS is False
    assert live_orders_allowed(shadow_settings) is False
    broker = build_shadow_broker(settings=shadow_settings)
    report = broker.submit_from_risk(
        candidate, approved_decision, market=fillable_market
    )
    assert report.recorded is True


def test_live_path_still_gated(
    paper_settings: Settings,
    live_settings: Settings,
    mock_exchange: MockExchange,
) -> None:
    with pytest.raises(LiveTradingDisabledError):
        build_live_broker(exchange=mock_exchange, settings=paper_settings)
    assert (
        select_broker_kind(Settings(MODE=Mode.SHADOW_LIVE, ENABLE_LIVE_ORDERS=True))
        == "shadow"
    )
    assert live_orders_allowed(
        Settings(MODE=Mode.SHADOW_LIVE, ENABLE_LIVE_ORDERS=True)
    ) is False
    assert select_broker_kind(live_settings) == "live"


def test_allow_order_writes_always_false(shadow_settings: Settings) -> None:
    broker = build_shadow_broker(settings=shadow_settings)
    assert broker.allow_order_writes is False
