"""Unit tests for exchange-min over-risk and min-net-edge gates."""

from __future__ import annotations

from config.settings import Settings
from trading_bot.risk.sizing import (
    meets_exchange_min_without_overrisk,
    passes_min_net_edge,
    reject_if_min_order_overrisk,
)


def test_meets_exchange_min_when_risk_at_cap() -> None:
    assert meets_exchange_min_without_overrisk(2.5, 2.5) is True
    assert reject_if_min_order_overrisk(2.5, 2.5) is False


def test_rejects_when_min_order_overrisk() -> None:
    # Min order would risk 5 vs max 2.5 → reject; never inflate risk.
    assert meets_exchange_min_without_overrisk(5.0, 2.5) is False
    assert reject_if_min_order_overrisk(5.0, 2.5) is True


def test_allows_when_min_order_under_max_risk() -> None:
    assert meets_exchange_min_without_overrisk(1.0, 2.5) is True
    assert reject_if_min_order_overrisk(1.0, 2.5) is False


def test_settings_reject_min_order_overrisk_default_true() -> None:
    s = Settings.model_validate({})
    assert s.REJECT_MIN_ORDER_OVERRISK is True
    assert s.MAX_RISK_PER_TRADE == 0.005


def test_passes_min_net_edge_at_threshold() -> None:
    assert passes_min_net_edge(0.2, 0.2) is True
    assert passes_min_net_edge(0.25, 0.2) is True


def test_fails_min_net_edge_below_threshold() -> None:
    assert passes_min_net_edge(0.19, 0.2) is False
    assert passes_min_net_edge(0.0, 0.2) is False
    assert passes_min_net_edge(-0.1, 0.2) is False


def test_min_net_edge_r_default_is_point_two() -> None:
    s = Settings.model_validate({})
    assert s.MIN_NET_EDGE_R == 0.2
    assert passes_min_net_edge(0.2, s.MIN_NET_EDGE_R) is True
    assert passes_min_net_edge(0.199, s.MIN_NET_EDGE_R) is False
