"""alerts package - Telegram and other outbound notifications."""

from trading_bot.alerts.telegram import (
    TelegramAlerter,
    TelegramSendResult,
    alerter_from_env,
    alerter_from_settings,
    format_emergency_stop_alert,
    make_emergency_stop_notifier,
)

__all__ = [
    "TelegramAlerter",
    "TelegramSendResult",
    "alerter_from_env",
    "alerter_from_settings",
    "format_emergency_stop_alert",
    "make_emergency_stop_notifier",
]
