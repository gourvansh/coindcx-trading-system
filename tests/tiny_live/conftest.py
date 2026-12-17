"""Fixtures for Phase 15 tiny-live tests (MockExchange only)."""

from __future__ import annotations

import pytest

from config.settings import Settings
from trading_bot.execution.live_authorization import (
    AUTHORIZE_CONFIRMATION,
    LiveAuthorization,
)
from trading_bot.execution.tiny_live_checklist import (
    TINY_LIVE_CONFIRMATION,
    TinyLiveChecklist,
    all_items_acked,
)
from trading_bot.types import Mode

# Re-export shared execution fixtures via pytest plugin path - import helpers.
from tests.execution.conftest import (  # noqa: F401
    approved_decision,
    candidate,
    live_settings,
    make_broker,
    mock_exchange,
    paper_settings,
    valid_tiny_checklist,
)


@pytest.fixture
def authorized_auth() -> LiveAuthorization:
    auth = LiveAuthorization(ttl_sec=900)
    auth.arm(
        operator_id="operator_alice",
        reason="phase15_tiny_live_test",
        authenticated=True,
    )
    auth.authorize(
        operator_id="operator_alice",
        confirmation=AUTHORIZE_CONFIRMATION,
        authenticated=True,
    )
    return auth
