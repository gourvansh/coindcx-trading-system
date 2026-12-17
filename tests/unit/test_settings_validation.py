"""Configuration validation - fail-closed on dangerous / unknown values."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from config.settings import Settings, load_capital_yaml
from trading_bot.types import Mode


def test_default_mode_is_paper() -> None:
    s = Settings.model_validate({})
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False
    assert s.PROTECTED_FLOOR == 500.0
    assert s.FLOOR_BUFFER == 25.0
    assert s.operational_floor == 525.0
    assert s.MAX_CONSECUTIVE_LOSSES == 3
    assert s.MIN_NET_EDGE_R == 0.2
    assert s.REJECT_MIN_ORDER_OVERRISK is True


def test_unknown_mode_fails() -> None:
    with pytest.raises((ValidationError, ValueError)):
        Settings.model_validate({"MODE": "LIVE_YOLO"})
    with pytest.raises((ValidationError, ValueError)):
        Settings.model_validate({"MODE": "PRODUCTION"})
    # Case-insensitive known modes still parse (not silent coerce to a different mode)
    s = Settings.model_validate({"MODE": "paper"})
    assert s.MODE == Mode.PAPER


def test_invalid_enable_live_orders_fails() -> None:
    with pytest.raises((ValidationError, ValueError)):
        Settings.model_validate({"ENABLE_LIVE_ORDERS": "maybe"})
    with pytest.raises((ValidationError, ValueError)):
        Settings.model_validate({"ENABLE_LIVE_ORDERS": "certainly"})


def test_protected_floor_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"PROTECTED_FLOOR": 0})
    with pytest.raises(ValidationError):
        Settings.model_validate({"PROTECTED_FLOOR": -1})


def test_floor_buffer_non_negative() -> None:
    s = Settings.model_validate({"FLOOR_BUFFER": 0})
    assert s.FLOOR_BUFFER == 0.0
    with pytest.raises(ValidationError):
        Settings.model_validate({"FLOOR_BUFFER": -1})


def test_max_consecutive_losses_ge_one() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate({"MAX_CONSECUTIVE_LOSSES": 0})
    s = Settings.model_validate({"MAX_CONSECUTIVE_LOSSES": 1})
    assert s.MAX_CONSECUTIVE_LOSSES == 1


def test_min_net_edge_r_ge_zero() -> None:
    s = Settings.model_validate({"MIN_NET_EDGE_R": 0})
    assert s.MIN_NET_EDGE_R == 0.0
    with pytest.raises(ValidationError):
        Settings.model_validate({"MIN_NET_EDGE_R": -0.1})


def test_trading_capital_cannot_invade_protected() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate(
            {
                "TOTAL_CAPITAL": 1000,
                "PROTECTED_FLOOR": 500,
                "TRADING_CAPITAL": 600,  # > total - protected
            }
        )


def test_total_must_cover_protected() -> None:
    with pytest.raises(ValidationError):
        Settings.model_validate(
            {
                "TOTAL_CAPITAL": 400,
                "PROTECTED_FLOOR": 500,
                "TRADING_CAPITAL": 100,
            }
        )


def test_capital_yaml_loads_and_matches_defaults() -> None:
    cfg = load_capital_yaml()
    assert cfg.protected_floor == 500
    assert cfg.floor_buffer == 25
    assert cfg.operational_floor == 525
    assert cfg.trading_capital == 500
    assert cfg.total_capital == 1000
    assert cfg.risk.max_consecutive_losses == 3
    assert cfg.risk.min_net_edge_r == 0.2
    assert cfg.risk.reject_min_order_overrisk is True
    state = cfg.to_capital_state()
    assert state.operational_floor == 525.0
