"""Broker selection - explicit Paper / Shadow / Live; never silent switch.

PAPER → PaperBroker only.
SHADOW_LIVE → ShadowBroker only (intent vs would-fill; never create-order).
LIVE_TINY/LIVE → CoinDCXLiveBroker only when dual enable + auth path prepared.
Failure of live must NOT silently fall back to paper or shadow.
"""

from __future__ import annotations

from typing import Any

from trading_bot.execution.live_broker import CoinDCXLiveBroker, LiveBrokerConfig
from trading_bot.execution.live_authorization import LiveAuthorization
from trading_bot.execution.tiny_live_checklist import TinyLiveChecklist
from trading_bot.execution.paper_broker import PaperBroker, PaperBrokerConfig
from trading_bot.execution.shadow_broker import ShadowBroker, ShadowBrokerConfig
from trading_bot.execution.validator import LiveTradingDisabledError
from trading_bot.types import Mode


def select_broker_kind(settings: Any) -> str:
    mode_raw = getattr(settings, "MODE", Mode.PAPER)
    mode = mode_raw if isinstance(mode_raw, Mode) else Mode.parse(str(mode_raw))
    if mode == Mode.PAPER:
        return "paper"
    if mode == Mode.SHADOW_LIVE:
        return "shadow"
    if mode in (Mode.LIVE_TINY, Mode.LIVE):
        if not bool(getattr(settings, "ENABLE_LIVE_ORDERS", False)):
            raise LiveTradingDisabledError(
                f"MODE={mode.value} but ENABLE_LIVE_ORDERS=false; fail closed"
            )
        return "live"
    raise LiveTradingDisabledError(
        f"MODE={mode.value} has no executable broker (backtest is non-executing)"
    )


def build_paper_broker(**kwargs: Any) -> PaperBroker:
    cfg = kwargs.pop("config", None) or PaperBrokerConfig(mode=Mode.PAPER)
    if cfg.mode != Mode.PAPER:
        raise LiveTradingDisabledError("PaperBrokerConfig.mode must be PAPER")
    return PaperBroker(config=cfg, **kwargs)


def build_shadow_broker(*, settings: Any, **kwargs: Any) -> ShadowBroker:
    kind = select_broker_kind(settings)
    if kind != "shadow":
        raise LiveTradingDisabledError(
            f"build_shadow_broker refused: select_broker_kind={kind!r}"
        )
    cfg = kwargs.pop("config", None) or ShadowBrokerConfig(mode=Mode.SHADOW_LIVE)
    if cfg.mode != Mode.SHADOW_LIVE:
        raise LiveTradingDisabledError("ShadowBrokerConfig.mode must be SHADOW_LIVE")
    return ShadowBroker(settings=settings, config=cfg, **kwargs)


def build_live_broker(
    *,
    exchange: Any,
    settings: Any,
    authorization: LiveAuthorization | None = None,
    tiny_checklist: TinyLiveChecklist | None = None,
    **kwargs: Any,
) -> CoinDCXLiveBroker:
    kind = select_broker_kind(settings)
    if kind != "live":
        raise LiveTradingDisabledError("build_live_broker refused: settings are not live-enabled")
    mode_raw = getattr(settings, "MODE", Mode.LIVE_TINY)
    mode = mode_raw if isinstance(mode_raw, Mode) else Mode.parse(str(mode_raw))
    # MODE=LIVE still requires ALLOW_FULL_LIVE (stricter than tiny).
    if mode is Mode.LIVE and not bool(getattr(settings, "ALLOW_FULL_LIVE", False)):
        raise LiveTradingDisabledError(
            "MODE=LIVE requires ALLOW_FULL_LIVE=true (Phase 15 keeps full LIVE locked)"
        )
    config = kwargs.pop("config", None) or LiveBrokerConfig(
        mode=mode,
        live_execution_env=str(getattr(settings, "LIVE_EXECUTION_ENV", "") or ""),
        max_candidate_age_sec=float(getattr(settings, "MAX_CANDIDATE_AGE_SEC", 120) or 120),
    )
    return CoinDCXLiveBroker(
        exchange=exchange,
        settings=settings,
        authorization=authorization or LiveAuthorization(),
        tiny_checklist=tiny_checklist or TinyLiveChecklist(),
        config=config,
        **kwargs,
    )


def build_broker(*, settings: Any, **kwargs: Any) -> Any:
    """Dispatch by MODE. Live requires exchange= in kwargs."""
    kind = select_broker_kind(settings)
    if kind == "paper":
        return build_paper_broker(**kwargs)
    if kind == "shadow":
        return build_shadow_broker(settings=settings, **kwargs)
    if kind == "live":
        if "exchange" not in kwargs:
            raise LiveTradingDisabledError("build_broker(live) requires exchange=")
        return build_live_broker(settings=settings, **kwargs)
    raise LiveTradingDisabledError(f"unknown broker kind {kind!r}")


__all__ = [
    "build_broker",
    "build_live_broker",
    "build_paper_broker",
    "build_shadow_broker",
    "select_broker_kind",
]
