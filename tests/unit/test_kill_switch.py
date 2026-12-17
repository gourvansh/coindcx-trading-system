"""Kill switch clear requires human ack."""

from __future__ import annotations

import pytest

from trading_bot.risk.kill_switch import KillSwitch, KillSwitchClearError


def test_engage_and_clear_with_human_ack() -> None:
    ks = KillSwitch()
    assert ks.engaged is False
    ks.engage("manual")
    assert ks.engaged is True
    assert ks.reason == "manual"
    ks.clear(human_ack=True)
    assert ks.engaged is False
    assert ks.reason is None


def test_clear_without_human_ack_raises() -> None:
    ks = KillSwitch()
    ks.engage("fault")
    with pytest.raises(KillSwitchClearError):
        ks.clear()
    with pytest.raises(KillSwitchClearError):
        ks.clear(human_ack=False)
    assert ks.engaged is True
