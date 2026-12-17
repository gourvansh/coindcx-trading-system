"""Orchestrator loop - Phase 1 idle boot preserved; Phase 9 paper runtime entry.

Phase 1: boot FSM to WAITING (no trading).
Phase 9: `run_paper_runtime` wires the paper trading loop (still no live orders).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Mapping, Sequence

from trading_bot.orchestrator.fsm import TradingFSM
from trading_bot.orchestrator.states import SystemState

if TYPE_CHECKING:
    from config.settings import Settings
    from trading_bot.data.candles import Candle
    from trading_bot.paper.runtime import PaperRuntime


def run_phase1_idle_boot(
    settings: "Settings | None" = None,
    fsm: TradingFSM | None = None,
) -> TradingFSM:
    """STARTING → DATA_SYNC → WAITING. No strategies, no paper fills, no orders."""
    if fsm is None:
        if settings is None:
            from config.settings import get_settings

            settings = get_settings()
        fsm = TradingFSM.from_settings(settings)
    if fsm.state == SystemState.STARTING:
        fsm.boot_to_waiting()
    # Explicit: never enable live in Phase 1 / Phase 9 loop
    fsm.enable_live_execution()
    assert fsm.live_execution_enabled is False
    return fsm


def run_once(fsm: TradingFSM) -> SystemState:
    """Single idle tick - evaluate capital; never open positions."""
    fsm.evaluate_capital()
    return fsm.state


def build_paper_runtime(
    settings: "Settings | None" = None,
    *,
    fsm: TradingFSM | None = None,
    state_path: str | None = None,
) -> "PaperRuntime":
    """Construct a Phase 9 PaperRuntime (MODE=PAPER, live execution disabled)."""
    from trading_bot.paper.runtime import PaperRuntime, PaperRuntimeConfig
    from trading_bot.types import Mode

    if settings is None:
        from config.settings import get_settings

        settings = get_settings()
    if fsm is None:
        fsm = run_phase1_idle_boot(settings)
    if fsm.mode != Mode.PAPER:
        raise RuntimeError("build_paper_runtime requires MODE=PAPER")
    if fsm.live_execution_enabled:
        raise RuntimeError("live_execution_enabled must be False")

    cfg = PaperRuntimeConfig(
        starting_equity=float(settings.TOTAL_CAPITAL),
        protected_floor=float(settings.PROTECTED_FLOOR),
        floor_buffer=float(settings.FLOOR_BUFFER),
        trading_capital=float(settings.TRADING_CAPITAL),
        state_path=state_path,
    )
    risk = fsm.risk_engine
    if risk is None:
        from trading_bot.risk.engine import RiskEngine

        risk = RiskEngine.from_settings(settings)
    return PaperRuntime(risk_engine=risk, fsm=fsm, config=cfg)


def run_paper_cycle(
    runtime: "PaperRuntime",
    candles_by_tf: Mapping[str, Sequence["Candle"]],
    *,
    now_ts: int | None = None,
) -> dict:
    """Execute one paper cycle. Never touches live create_order."""
    if not runtime.running:
        runtime.start()
    return runtime.process_cycle(candles_by_tf, now_ts=now_ts)



__all__ = [
    "build_paper_runtime",
    "run_once",
    "run_paper_cycle",
    "run_phase1_idle_boot",
]
