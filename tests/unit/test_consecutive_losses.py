"""Unit tests for consecutive-loss pause gate (default max = 3)."""

from __future__ import annotations

from config.settings import Settings
from trading_bot.risk.limits import (
    DEFAULT_MAX_CONSECUTIVE_LOSSES,
    should_pause_after_consecutive_losses,
)


def test_default_max_consecutive_losses_is_three() -> None:
    assert DEFAULT_MAX_CONSECUTIVE_LOSSES == 3
    s = Settings.model_validate({})
    assert s.MAX_CONSECUTIVE_LOSSES == 3


def test_pause_at_and_above_threshold() -> None:
    assert should_pause_after_consecutive_losses(3) is True
    assert should_pause_after_consecutive_losses(4) is True
    assert should_pause_after_consecutive_losses(3, max_allowed=3) is True


def test_no_pause_below_threshold() -> None:
    assert should_pause_after_consecutive_losses(0) is False
    assert should_pause_after_consecutive_losses(1) is False
    assert should_pause_after_consecutive_losses(2) is False


def test_custom_max_allowed() -> None:
    assert should_pause_after_consecutive_losses(2, max_allowed=5) is False
    assert should_pause_after_consecutive_losses(5, max_allowed=5) is True


def test_settings_default_used_as_threshold() -> None:
    s = Settings.model_validate({})
    assert should_pause_after_consecutive_losses(
        s.MAX_CONSECUTIVE_LOSSES, max_allowed=s.MAX_CONSECUTIVE_LOSSES
    ) is True
    assert should_pause_after_consecutive_losses(
        s.MAX_CONSECUTIVE_LOSSES - 1, max_allowed=s.MAX_CONSECUTIVE_LOSSES
    ) is False
