"""Read-only tool registry - no execution tools."""

from __future__ import annotations

import pytest

from trading_bot.ai.tools import (
    ALLOWED_TOOLS,
    FORBIDDEN_TOOLS,
    ReadOnlyToolRegistry,
    ToolError,
    build_default_registry,
)

REQUIRED = {
    "get_market_snapshot",
    "get_indicator_snapshot",
    "get_structure_snapshot",
    "get_regime",
    "get_signal",
    "get_risk_decision",
    "get_positions",
    "get_recent_trades",
    "get_system_health",
    "get_backtest_summary",
    "get_paper_summary",
}


def test_allowlist_covers_required():
    assert REQUIRED <= set(ALLOWED_TOOLS)


def test_forbidden_includes_execution_verbs():
    for name in (
        "create_order",
        "cancel_order",
        "enable_live",
        "clear_kill",
        "mutate_risk",
        "edit_strategy",
        "promote_strategy",
    ):
        assert name in FORBIDDEN_TOOLS


def test_cannot_register_forbidden():
    reg = ReadOnlyToolRegistry()
    with pytest.raises(ToolError):
        reg.register("create_order", lambda: {})


def test_default_registry_has_no_execution_tools():
    reg = build_default_registry({"market": {"symbol": "BTCINR", "last_price": 1.0}})
    reg.assert_no_execution_tools()
    assert "get_market_snapshot" in reg.names()
    snap = reg.call("get_market_snapshot")
    assert snap.get("symbol") == "BTCINR" or "last_price" in snap


def test_call_forbidden_raises():
    reg = build_default_registry()
    with pytest.raises(ToolError):
        reg.call("create_order")
