"""Telegram alert sender - fail-safe, timeout-bounded, no secret leakage.

Disabled when TELEGRAM_BOT_TOKEN or TELEGRAM_CHAT_ID is absent.
Single-attempt send (no retry spam). Never logs token/chat id values.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Mapping

import httpx

logger = logging.getLogger("trading_bot.alerts.telegram")

DEFAULT_TIMEOUT_SEC = 10.0
DEFAULT_API_BASE = "https://api.telegram.org"


@dataclass(frozen=True, slots=True)
class TelegramSendResult:
    """Non-secret outcome of a Telegram API call."""

    ok: bool
    disabled: bool = False
    status_code: int | None = None
    error: str | None = None
    api_ok: bool | None = None
    message_id: int | None = None
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "disabled": self.disabled,
            "status_code": self.status_code,
            "error": self.error,
            "api_ok": self.api_ok,
            "message_id": self.message_id,
            "description": self.description,
        }


def _redact(text: str, *secrets: str) -> str:
    out = text or ""
    for s in secrets:
        if s and len(s) >= 4:
            out = out.replace(s, "***REDACTED***")
    return out


@dataclass(slots=True)
class TelegramAlerter:
    """Minimal production-safe Telegram Bot API client (sendMessage / getMe)."""

    bot_token: str = ""
    chat_id: str = ""
    timeout_sec: float = DEFAULT_TIMEOUT_SEC
    api_base: str = DEFAULT_API_BASE
    # Injectable transport for tests (httpx MockTransport / Client)
    client: httpx.Client | None = None

    @property
    def enabled(self) -> bool:
        return bool(str(self.bot_token or "").strip()) and bool(
            str(self.chat_id or "").strip()
        )

    def _url(self, method: str) -> str:
        token = str(self.bot_token).strip()
        base = str(self.api_base).rstrip("/")
        return f"{base}/bot{token}/{method}"

    def _owned_client(self) -> tuple[httpx.Client, bool]:
        if self.client is not None:
            return self.client, False
        return (
            httpx.Client(timeout=float(self.timeout_sec)),
            True,
        )

    def get_me(self) -> TelegramSendResult:
        """Validate bot token via getMe. Does not require chat_id."""
        token = str(self.bot_token or "").strip()
        if not token:
            return TelegramSendResult(
                ok=False, disabled=True, error="TELEGRAM_NOT_CONFIGURED"
            )
        client, owned = self._owned_client()
        try:
            # Build URL without logging it (contains token).
            url = f"{str(self.api_base).rstrip('/')}/bot{token}/getMe"
            resp = client.get(url)
            return self._parse_response(resp, expect_message=False)
        except httpx.TimeoutException:
            return TelegramSendResult(ok=False, error="TELEGRAM_TIMEOUT")
        except httpx.HTTPError as exc:
            return TelegramSendResult(
                ok=False, error=f"TELEGRAM_HTTP:{type(exc).__name__}"
            )
        except Exception as exc:  # noqa: BLE001
            return TelegramSendResult(
                ok=False, error=f"TELEGRAM_ERROR:{type(exc).__name__}"
            )
        finally:
            if owned:
                client.close()

    def send_message(
        self,
        text: str,
        *,
        disable_notification: bool = False,
        parse_mode: str | None = None,
    ) -> TelegramSendResult:
        """Send one message. No retries. Fail-closed when not configured."""
        if not self.enabled:
            return TelegramSendResult(
                ok=False, disabled=True, error="TELEGRAM_NOT_CONFIGURED"
            )
        body: dict[str, Any] = {
            "chat_id": str(self.chat_id).strip(),
            "text": str(text),
            "disable_notification": bool(disable_notification),
        }
        if parse_mode:
            body["parse_mode"] = parse_mode

        client, owned = self._owned_client()
        try:
            url = self._url("sendMessage")
            resp = client.post(url, json=body)
            return self._parse_response(resp, expect_message=True)
        except httpx.TimeoutException:
            logger.warning("telegram_send timeout (secrets redacted)")
            return TelegramSendResult(ok=False, error="TELEGRAM_TIMEOUT")
        except httpx.HTTPError as exc:
            logger.warning(
                "telegram_send http_error=%s (secrets redacted)", type(exc).__name__
            )
            return TelegramSendResult(
                ok=False, error=f"TELEGRAM_HTTP:{type(exc).__name__}"
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "telegram_send error=%s (secrets redacted)", type(exc).__name__
            )
            return TelegramSendResult(
                ok=False, error=f"TELEGRAM_ERROR:{type(exc).__name__}"
            )
        finally:
            if owned:
                client.close()

    def _parse_response(
        self, resp: httpx.Response, *, expect_message: bool
    ) -> TelegramSendResult:
        status = int(resp.status_code)
        token = str(self.bot_token or "")
        chat = str(self.chat_id or "")
        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            snippet = _redact((resp.text or "")[:120], token, chat)
            return TelegramSendResult(
                ok=False,
                status_code=status,
                error="TELEGRAM_BAD_JSON",
                description=snippet or None,
            )

        if not isinstance(data, dict):
            return TelegramSendResult(
                ok=False, status_code=status, error="TELEGRAM_UNEXPECTED_PAYLOAD"
            )

        api_ok = bool(data.get("ok"))
        desc = data.get("description")
        desc_s = _redact(str(desc), token, chat) if desc is not None else None
        msg_id = None
        result = data.get("result")
        if expect_message and isinstance(result, dict):
            raw_id = result.get("message_id")
            if isinstance(raw_id, int):
                msg_id = raw_id
            elif raw_id is not None:
                try:
                    msg_id = int(raw_id)
                except (TypeError, ValueError):
                    msg_id = None

        if status == 200 and api_ok:
            return TelegramSendResult(
                ok=True,
                status_code=status,
                api_ok=True,
                message_id=msg_id,
                description=desc_s,
            )

        # Map common Telegram errors to stable codes (no secrets).
        err = "TELEGRAM_API_ERROR"
        low = (desc_s or "").lower()
        if status == 401 or "unauthorized" in low:
            err = "TELEGRAM_UNAUTHORIZED"
        elif status == 400 and ("chat not found" in low or "chat_id" in low):
            err = "TELEGRAM_CHAT_NOT_FOUND"
        elif status == 403 or "forbidden" in low or "bot was blocked" in low:
            err = "TELEGRAM_FORBIDDEN"
        elif status == 429:
            err = "TELEGRAM_RATE_LIMITED"

        return TelegramSendResult(
            ok=False,
            status_code=status,
            api_ok=api_ok,
            error=err,
            description=desc_s,
            message_id=msg_id,
        )


def alerter_from_env(
    *,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    api_base: str = DEFAULT_API_BASE,
    client: httpx.Client | None = None,
) -> TelegramAlerter:
    return TelegramAlerter(
        bot_token=(os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip(),
        chat_id=(os.environ.get("TELEGRAM_CHAT_ID") or "").strip(),
        timeout_sec=timeout_sec,
        api_base=api_base,
        client=client,
    )


def alerter_from_settings(
    settings: Any,
    *,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    api_base: str = DEFAULT_API_BASE,
    client: httpx.Client | None = None,
) -> TelegramAlerter:
    return TelegramAlerter(
        bot_token=str(getattr(settings, "TELEGRAM_BOT_TOKEN", "") or "").strip(),
        chat_id=str(getattr(settings, "TELEGRAM_CHAT_ID", "") or "").strip(),
        timeout_sec=timeout_sec,
        api_base=api_base,
        client=client,
    )


def format_emergency_stop_alert(
    *,
    reason: str,
    actor: str = "dashboard",
    already_active: bool = False,
    mode: str = "PAPER",
) -> str:
    """Human-readable alert body - never includes secrets."""
    idem = " (already active / idempotent)" if already_active else ""
    return (
        "PAPER emergency-stop readiness test / ops alert\n"
        f"Mode: {mode} | live orders: DISABLED | CoinDCX order writes: OFF\n"
        f"Kill switch: ENGAGED{idem}\n"
        f"Actor: {actor}\n"
        f"Reason: {(reason or '').strip() or 'unspecified'}\n"
        "This message confirms Telegram alerting works. No live trading authorized."
    )


def make_emergency_stop_notifier(
    alerter: TelegramAlerter,
    *,
    mode: str = "PAPER",
) -> Any:
    """Return a ControlService.alert_notifier compatible callable."""

    def _notify(event: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        if event != "EMERGENCY_STOP":
            return TelegramSendResult(
                ok=False, disabled=True, error="IGNORED_EVENT"
            ).to_dict()
        text = format_emergency_stop_alert(
            reason=str(payload.get("reason") or ""),
            actor=str(payload.get("actor") or "dashboard"),
            already_active=bool(payload.get("already_active")),
            mode=mode,
        )
        return alerter.send_message(text).to_dict()

    return _notify


__all__ = [
    "DEFAULT_API_BASE",
    "DEFAULT_TIMEOUT_SEC",
    "TelegramAlerter",
    "TelegramSendResult",
    "alerter_from_env",
    "alerter_from_settings",
    "format_emergency_stop_alert",
    "make_emergency_stop_notifier",
]
