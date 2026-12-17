"""Phase 15 entrypoint - banner + optional FSM idle boot.

Defaults (PAPER / ENABLE_LIVE_ORDERS=false): start OK; never place real orders.
LIVE_TINY + ENABLE_LIVE_ORDERS=true: allow process boot with loud banner;
checklist + live auth still required before submits (gates fail-closed).
MODE=LIVE refused at boot unless ALLOW_FULL_LIVE=true (still needs all gates).
Never auto-arm auth or auto-complete checklist on boot.
"""

from __future__ import annotations

import sys


def _banner(
    mode: str,
    enable_live: bool,
    *,
    protected_floor: float,
    floor_buffer: float,
    operational_floor: float,
    allow_full_live: bool = False,
    live_banner_note: str = "",
) -> str:
    live_line = "Live trading: DISABLED"
    if mode == "LIVE_TINY" and enable_live:
        live_line = (
            "Live trading: LIVE_TINY ARMED-FOR-BOOT ONLY - "
            "submits still require valid checklist + AUTHORIZED auth + all gates"
        )
    elif mode == "LIVE" and enable_live and allow_full_live:
        live_line = (
            "Live trading: FULL LIVE BOOT ALLOWED (ALLOW_FULL_LIVE) - "
            "submits still require AUTHORIZED auth + all gates (stricter than tiny)"
        )
    note = f"\n{live_banner_note}" if live_banner_note else ""
    return (
        "============================================================\n"
        "  CoinDCX Trading System - Phase 15\n"
        "  Status: Phase 15 tiny-live DONE; defaults PAPER; live orders DISABLED by default; no Phase 16\n"
        f"  MODE={mode}\n"
        f"  ENABLE_LIVE_ORDERS={enable_live}\n"
        f"  ALLOW_FULL_LIVE={allow_full_live}\n"
        f"  {live_line}\n"
        f"  PROTECTED_FLOOR={protected_floor}\n"
        f"  FLOOR_BUFFER={floor_buffer}\n"
        f"  operational_floor={operational_floor}\n"
        "  Hierarchy: SURVIVAL > RISK > DATA QUALITY > TRADE QUALITY\n"
        "             > EXECUTION > PROFIT\n"
        f"{note}"
        "============================================================\n"
    )


def main(argv: list[str] | None = None) -> int:
    """Print Phase 15 banner; refuse MODE=LIVE without ALLOW_FULL_LIVE."""
    del argv  # unused
    try:
        from config.settings import get_settings

        settings = get_settings()
        mode = settings.MODE.value if hasattr(settings.MODE, "value") else str(settings.MODE)
        enable_live = bool(settings.ENABLE_LIVE_ORDERS)
        allow_full = bool(getattr(settings, "ALLOW_FULL_LIVE", False))
        protected = float(settings.PROTECTED_FLOOR)
        buffer = float(settings.FLOOR_BUFFER)
        op_floor = float(settings.operational_floor)
    except Exception as exc:  # pragma: no cover
        print(f"Phase 15: failed to load settings: {exc}", file=sys.stderr)
        return 1

    # Full LIVE remains locked unless explicit post-tiny promotion flag.
    if mode == "LIVE" and not allow_full:
        print(
            "REFUSING TO START: MODE=LIVE requires ALLOW_FULL_LIVE=true "
            "(Phase 15 enables LIVE_TINY only; full LIVE is post-tiny promotion).\n"
            f"  MODE={mode} ENABLE_LIVE_ORDERS={enable_live} ALLOW_FULL_LIVE={allow_full}\n"
            "  Use MODE=LIVE_TINY for intentional tiny-capital live, or MODE=PAPER.",
            file=sys.stderr,
        )
        return 2

    # LIVE without dual enable is incoherent - refuse.
    if mode in ("LIVE", "LIVE_TINY") and not enable_live:
        print(
            "REFUSING TO START: live MODE requires ENABLE_LIVE_ORDERS=true "
            "(dual enable). Defaults remain PAPER / live-off.\n"
            f"  MODE={mode} ENABLE_LIVE_ORDERS={enable_live}",
            file=sys.stderr,
        )
        return 2

    # ENABLE_LIVE_ORDERS without a live MODE - refuse accidental flag.
    if enable_live and mode not in ("LIVE", "LIVE_TINY"):
        print(
            "REFUSING TO START: ENABLE_LIVE_ORDERS=true only valid with "
            "MODE=LIVE_TINY (or MODE=LIVE + ALLOW_FULL_LIVE).\n"
            f"  MODE={mode} ENABLE_LIVE_ORDERS={enable_live}",
            file=sys.stderr,
        )
        return 2

    live_note = ""
    if mode == "LIVE_TINY" and enable_live:
        live_note = (
            "  WARNING: LIVE_TINY boot allowed - checklist (I_AUTHORIZE_TINY_LIVE) "
            "+ live auth (I_AUTHORIZE_LIVE_TRADING) are NOT auto-completed.\n"
            "  Gates block all submits until checklist valid AND auth AUTHORIZED.\n"
            "  Caps: see LIVE_TINY_MAX_* settings / docs/TINY_LIVE.md.\n"
        )

    sys.stdout.write(
        _banner(
            mode,
            enable_live,
            protected_floor=protected,
            floor_buffer=buffer,
            operational_floor=op_floor,
            allow_full_live=allow_full,
            live_banner_note=live_note,
        )
    )

    # Optional: boot FSM STARTING→WAITING without trading / without auto-auth
    try:
        from trading_bot.orchestrator.loop import run_phase1_idle_boot

        fsm = run_phase1_idle_boot(settings)
        sys.stdout.write(
            f"  FSM: {fsm.state.value} | live_execution_enabled={fsm.live_execution_enabled}\n"
            "  Paper runtime: available via orchestrator.loop.build_paper_runtime\n"
            "  Live path: CoinDCXLiveBroker (gates + checklist + tiny caps; mock in tests)\n"
            "  Auth/checklist: NOT auto-armed on boot\n"
        )
    except Exception as exc:  # pragma: no cover
        print(f"Phase 15: FSM boot failed: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
