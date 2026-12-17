"""Read-only AI tools registry (Phase 11).

Explicit allow-list. NO tools for create/cancel/modify order/position/risk/kill/live/edit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol


class ToolError(Exception):
    """Tool invocation failure (unsupported / missing context)."""

    def __init__(self, message: str, *, code: str = "UNSUPPORTED_TOOL") -> None:
        super().__init__(message)
        self.code = code


# Canonical allow-list (architecture Phase 11 deliverable)
ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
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
)

# Explicit denylist for regression tests / defense-in-depth
FORBIDDEN_TOOLS: frozenset[str] = frozenset(
    {
        "create_order",
        "cancel_order",
        "modify_order",
        "modify_position",
        "modify_size",
        "modify_stops",
        "modify_targets",
        "set_stop",
        "set_target",
        "change_risk",
        "set_floor",
        "raise_floor",
        "set_hwm",
        "clear_kill",
        "clear_kill_switch",
        "enable_live",
        "enable_live_orders",
        "disable_live",
        "edit_strategy",
        "edit_config",
        "promote_strategy",
        "promote_params",
        "place_order",
        "submit_order",
        "close_position",
        "flatten_all",
        "resume_trading",
        "mutate_risk",
    }
)


class ToolHandler(Protocol):
    def __call__(self, **kwargs: Any) -> Mapping[str, Any]: ...


@dataclass(slots=True)
class ReadOnlyToolRegistry:
    """Registry of read-only tool callables. Refuses forbidden names."""

    _handlers: dict[str, Callable[..., Mapping[str, Any]]] = field(default_factory=dict)

    def register(self, name: str, handler: Callable[..., Mapping[str, Any]]) -> None:
        if name in FORBIDDEN_TOOLS:
            raise ToolError(f"refusing forbidden tool registration: {name}", code="FORBIDDEN_TOOL")
        if name not in ALLOWED_TOOLS:
            raise ToolError(f"tool not in allow-list: {name}", code="UNSUPPORTED_TOOL")
        self._handlers[name] = handler

    def names(self) -> frozenset[str]:
        return frozenset(self._handlers)

    def allowed(self) -> frozenset[str]:
        return ALLOWED_TOOLS

    def forbidden(self) -> frozenset[str]:
        return FORBIDDEN_TOOLS

    def has(self, name: str) -> bool:
        return name in self._handlers

    def call(self, name: str, **kwargs: Any) -> Mapping[str, Any]:
        if name in FORBIDDEN_TOOLS:
            raise ToolError(f"forbidden tool: {name}", code="FORBIDDEN_TOOL")
        if name not in ALLOWED_TOOLS:
            raise ToolError(f"unsupported tool: {name}", code="UNSUPPORTED_TOOL")
        handler = self._handlers.get(name)
        if handler is None:
            raise ToolError(f"tool not registered: {name}", code="UNSUPPORTED_TOOL")
        result = handler(**kwargs)
        if not isinstance(result, Mapping):
            raise ToolError(f"tool {name} must return a mapping", code="TOOL_BAD_RESULT")
        return result

    def assert_no_execution_tools(self) -> None:
        """Safety assertion used by tests / boot checks."""
        overlap = set(self._handlers) & set(FORBIDDEN_TOOLS)
        if overlap:
            raise AssertionError(f"execution tools registered: {sorted(overlap)}")
        unknown = set(self._handlers) - set(ALLOWED_TOOLS)
        if unknown:
            raise AssertionError(f"non-allow-listed tools: {sorted(unknown)}")


def build_default_registry(store: Mapping[str, Any] | None = None) -> ReadOnlyToolRegistry:
    """Wire simple snapshot getters from an in-memory store (tests / dashboard)."""
    data = dict(store or {})
    reg = ReadOnlyToolRegistry()

    def _get(key: str) -> Callable[..., Mapping[str, Any]]:
        def _handler(**_kwargs: Any) -> Mapping[str, Any]:
            val = data.get(key)
            if val is None:
                return {"status": "DATA_UNAVAILABLE", "key": key}
            if isinstance(val, Mapping):
                return dict(val)
            return {"value": val}

        return _handler

    mapping = {
        "get_market_snapshot": "market",
        "get_indicator_snapshot": "indicators",
        "get_structure_snapshot": "structure",
        "get_regime": "regime",
        "get_signal": "signal",
        "get_risk_decision": "risk_decision",
        "get_positions": "portfolio",
        "get_recent_trades": "recent_trades",
        "get_system_health": "system_health",
        "get_backtest_summary": "backtest_summary",
        "get_paper_summary": "paper_summary",
    }
    for tool_name, key in mapping.items():
        reg.register(tool_name, _get(key))
    reg.assert_no_execution_tools()
    return reg


__all__ = [
    "ALLOWED_TOOLS",
    "FORBIDDEN_TOOLS",
    "ReadOnlyToolRegistry",
    "ToolError",
    "build_default_registry",
]
