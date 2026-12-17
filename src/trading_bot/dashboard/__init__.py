"""dashboard package - Phase 10 ops UI + emergency stop."""

from trading_bot.dashboard.api import create_app, create_app_from_settings
from trading_bot.dashboard.audit import AuditLog
from trading_bot.dashboard.auth import DashboardAuthConfig
from trading_bot.dashboard.control import ControlService
from trading_bot.dashboard.realtime import EventHub
from trading_bot.dashboard.state import DashboardBackends, StateAggregator

__all__ = [
    "AuditLog",
    "ControlService",
    "DashboardAuthConfig",
    "DashboardBackends",
    "EventHub",
    "StateAggregator",
    "create_app",
    "create_app_from_settings",
]
