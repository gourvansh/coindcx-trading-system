"""Unit tests for shadow engine helpers."""

from __future__ import annotations

import pytest

from trading_bot.execution.shadow_engine import (
    build_intended_order,
    compare_shadow,
    estimate_would_fill,
)
from trading_bot.execution.shadow_models import MarketSnapshot
from trading_bot.risk.costs import DEFAULT_COST_MODEL
from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState


def test_build_intended_requires_approved(candidate, approved_decision) -> None:
    intended = build_intended_order(candidate, approved_decision)
    assert intended.qty == pytest.approx(0.001)
    assert intended.side == "buy"
    assert intended.client_order_id.startswith("shadow_")

    rejected = RiskDecision.reject(
        state=RiskDecisionState.REJECTED,
        code=RejectionCode.RR_TOO_LOW,
        reason="rr",
        symbol=candidate.symbol,
    )
    with pytest.raises(ValueError):
        build_intended_order(candidate, rejected)


def test_estimate_insufficient_book(candidate, approved_decision) -> None:
    intended = build_intended_order(candidate, approved_decision)
    thin = MarketSnapshot(
        symbol=candidate.symbol,
        bid=4_999_000.0,
        ask=4_999_500.0,
        mid=4_999_250.0,
        ask_qty=0.0001,
        bid_qty=0.0001,
        source="synthetic",
    )
    would = estimate_would_fill(intended, thin, cost_model=DEFAULT_COST_MODEL)
    assert would.fillable is False
    assert would.reject_reason in {"insufficient_book_qty", "insufficient_qty"}
    cmp_ = compare_shadow(intended, would)
    assert cmp_.feasible is False
