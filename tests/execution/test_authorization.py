"""Live authorization state machine tests."""

from __future__ import annotations

import pytest

from trading_bot.execution.live_authorization import (
    AUTHORIZE_CONFIRMATION,
    LiveAuthError,
    LiveAuthState,
    LiveAuthorization,
)


def test_default_disabled():
    auth = LiveAuthorization()
    assert auth.state is LiveAuthState.DISABLED
    assert auth.is_authorized is False


def test_arm_authorize_happy_path():
    auth = LiveAuthorization(ttl_sec=600)
    auth.arm(operator_id="op1", reason="manual_live_arm_test", authenticated=True)
    assert auth.state is LiveAuthState.ARMED
    auth.authorize(
        operator_id="op1",
        confirmation=AUTHORIZE_CONFIRMATION,
        authenticated=True,
    )
    assert auth.is_authorized is True


def test_arm_requires_auth_and_reason():
    auth = LiveAuthorization()
    with pytest.raises(LiveAuthError):
        auth.arm(operator_id="op1", reason="ok_reason", authenticated=False)
    with pytest.raises(LiveAuthError):
        auth.arm(operator_id="op1", reason="short", authenticated=True)
    with pytest.raises(LiveAuthError):
        auth.arm(operator_id="ai", reason="enough_chars_here", authenticated=True)


def test_authorize_bad_confirmation():
    auth = LiveAuthorization()
    auth.arm(operator_id="op1", reason="enough_chars_here", authenticated=True)
    with pytest.raises(LiveAuthError):
        auth.authorize(operator_id="op1", confirmation="wrong", authenticated=True)


def test_restart_does_not_restore_authorized(tmp_path):
    auth = LiveAuthorization(ttl_sec=900)
    auth.arm(operator_id="op1", reason="enough_chars_here", authenticated=True)
    auth.authorize(
        operator_id="op1",
        confirmation=AUTHORIZE_CONFIRMATION,
        authenticated=True,
    )
    path = tmp_path / "auth.json"
    auth.save(path)
    loaded = LiveAuthorization.load(path, on_process_start=True)
    assert loaded.state is LiveAuthState.EXPIRED
    assert loaded.is_authorized is False


def test_refuse_non_human_enable():
    auth = LiveAuthorization()
    for actor in ("ai", "learning", "strategy", "startup", "dashboard_read"):
        with pytest.raises(LiveAuthError):
            auth.refuse_non_human_enable(actor)


def test_revoke_from_authorized():
    auth = LiveAuthorization()
    auth.arm(operator_id="op1", reason="enough_chars_here", authenticated=True)
    auth.authorize(
        operator_id="op1",
        confirmation=AUTHORIZE_CONFIRMATION,
        authenticated=True,
    )
    auth.revoke(operator_id="kill_switch", reason="kill", authenticated=True)
    assert auth.state is LiveAuthState.REVOKED
    assert auth.is_authorized is False
