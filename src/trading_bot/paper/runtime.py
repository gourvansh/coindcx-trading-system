"""Phase 9 paper trading runtime - closed-bar loop, RiskEngine-gated, paper-only.

Pipeline:
  market data → validate → indicators/structure/regime/strategies → score
  → RiskEngine → paper broker only → portfolio → journal → observability

Controls: start / stop / graceful shutdown / health / pause-new-entries.
Kill switch remains authoritative. Dashboard (Phase 10) reads this runtime; no live orders.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from trading_bot.backtesting.portfolio import PortfolioBook
from trading_bot.data.candles import Candle
from trading_bot.data.freshness import FreshnessPolicy, market_data_healthy
from trading_bot.execution.paper_broker import PaperBroker, PaperBrokerConfig
from trading_bot.orchestrator.fsm import TradingFSM
from trading_bot.orchestrator.states import SystemState
from trading_bot.paper.candle_tracker import CandleTracker
from trading_bot.paper.journal import PaperJournal
from trading_bot.paper.mtf_gate import mtf_asof_gate
from trading_bot.paper.store import (
    PaperPersistedState,
    PaperStateCorruptError,
    PaperStateStore,
    portfolio_from_dict,
    portfolio_to_dict,
)
from trading_bot.paper.watchdog import PaperWatchdog
from trading_bot.risk.decision import RiskDecisionState
from trading_bot.risk.engine import RiskEngine
from trading_bot.risk.state import ControlFlags, DataQualityState, MarketConstraints
from trading_bot.strategies.base import (
    SignalCandidate,
    SignalClassification,
    SignalStatus,
)
from trading_bot.strategies.evaluate import evaluate_strategies
from trading_bot.strategies.mtf import bar_close_time, is_bar_closed
from trading_bot.types import Mode

ClockFn = Callable[[], float]
MarketFeed = Callable[[], Mapping[str, Sequence[Candle]]]


@dataclass(slots=True)
class PaperRuntimeConfig:
    symbols: tuple[str, ...] = ("BTCINR",)
    primary_tf: str = "1m"
    required_htf: tuple[str, ...] = ()
    allow_synthetic_htf: bool = False
    min_classification: SignalClassification = SignalClassification.OPTIONAL
    state_path: str | Path | None = None
    starting_equity: float = 1000.0
    protected_floor: float = 500.0
    floor_buffer: float = 25.0
    trading_capital: float = 500.0
    market: MarketConstraints = field(
        default_factory=lambda: MarketConstraints(
            min_qty=0.0, min_notional=0.0, qty_step=0.0, known=True
        )
    )
    entry_latency_bars: int = 1
    loop_sleep_sec: float = 0.0


@dataclass(slots=True)
class PaperRuntime:
    """Paper trading orchestrator (MODE=PAPER only)."""

    risk_engine: RiskEngine
    fsm: TradingFSM
    config: PaperRuntimeConfig = field(default_factory=PaperRuntimeConfig)
    book: PortfolioBook | None = None
    broker: PaperBroker | None = None
    journal: PaperJournal = field(default_factory=PaperJournal)
    tracker: CandleTracker = field(default_factory=CandleTracker)
    watchdog: PaperWatchdog = field(default_factory=PaperWatchdog)
    store: PaperStateStore | None = None
    clock: ClockFn = field(default=time.time)
    pause_new_entries: bool = False
    running: bool = False
    _stop_requested: bool = False
    _bar_index: dict[tuple[str, str], int] = field(default_factory=dict)
    _entries_blocked_reason: str | None = None
    _corrupt: bool = False

    def __post_init__(self) -> None:
        if self.fsm.mode != Mode.PAPER:
            raise RuntimeError("PaperRuntime requires MODE=PAPER")
        if self.fsm.live_execution_enabled:
            raise RuntimeError("PaperRuntime refuses live_execution_enabled=True")
        if self.book is None:
            self.book = PortfolioBook(
                starting_equity=float(self.config.starting_equity),
                protected_floor=float(self.config.protected_floor),
                floor_buffer=float(self.config.floor_buffer),
                trading_capital=float(self.config.trading_capital),
            )
        if self.broker is None:
            self.broker = PaperBroker(
                book=self.book,
                config=PaperBrokerConfig(entry_latency_bars=int(self.config.entry_latency_bars)),
                journal=self.journal,
            )
        if self.store is None and self.config.state_path is not None:
            self.store = PaperStateStore(Path(self.config.state_path))

    # ----- controls ------------------------------------------------------

    def start(self) -> None:
        self.journal.record("STARTUP", {"mode": "PAPER", "state": self.fsm.state.value})
        if self.store is not None and self.store.exists():
            self.recover()
        elif self.fsm.state == SystemState.STARTING:
            self.fsm.boot_to_waiting()
        self.running = True
        self._stop_requested = False
        self.journal.record("STARTED", {"fsm": self.fsm.state.value})

    def request_stop(self) -> None:
        self._stop_requested = True
        self.journal.record("STOP_REQUESTED", {})

    def stop(self) -> None:
        self._stop_requested = True
        self.running = False
        self._persist(self.fsm.state.value)
        self.journal.record("SHUTDOWN", {"fsm": self.fsm.state.value})

    def set_pause_new_entries(self, paused: bool, *, reason: str = "operator") -> None:
        self.pause_new_entries = bool(paused)
        self.journal.record(
            "PAUSE_NEW_ENTRIES",
            {"paused": self.pause_new_entries, "reason": reason},
        )

    def health(self) -> dict[str, Any]:
        wd = self.watchdog.evaluate(self.clock())
        return {
            "running": self.running,
            "fsm": self.fsm.state.value,
            "pause_new_entries": self.pause_new_entries,
            "entries_blocked_reason": self._entries_blocked_reason,
            "corrupt": self._corrupt,
            "watchdog": {
                "entries_allowed": wd.entries_allowed,
                "reasons": list(wd.reasons),
            },
            "open_positions": len(self.book.positions) if self.book else 0,
            "open_orders": len(self.broker.open_orders()) if self.broker else 0,
            "live_execution_enabled": self.fsm.live_execution_enabled,
            "mode": self.fsm.mode.value,
        }

    def _block_entries(self, reason: str) -> None:
        self._entries_blocked_reason = reason
        self.pause_new_entries = True
        self.journal.record("ENTRIES_BLOCKED", {"reason": reason})

    # ----- persistence ---------------------------------------------------

    def _persist(self, system_state: str | None = None) -> None:
        if self.store is None or self.book is None or self.broker is None:
            return
        try:
            state = PaperPersistedState(
                system_state=system_state or self.fsm.state.value,
                pause_new_entries=self.pause_new_entries,
                entries_blocked_reason=self._entries_blocked_reason,
                portfolio=portfolio_to_dict(self.book),
                broker=self.broker.snapshot(),
                candle_tracker=self.tracker.snapshot(),
                risk={
                    "kill_engaged": bool(self.risk_engine.kill_switch.is_engaged),
                    "capital_protection_active": bool(
                        self.risk_engine.capital_protection_active
                    ),
                    "consecutive_losses": int(self.book.consecutive_losses),
                    "hwm": float(self.book.hwm),
                    "daily_realized_pnl": float(self.book.daily_realized_pnl),
                    "weekly_realized_pnl": float(self.book.weekly_realized_pnl),
                },
                meta={
                    "bar_index": {
                        f"{a}|{b}": i for (a, b), i in self._bar_index.items()
                    }
                },
            )
            self.store.validate(state)
            self.store.save(state)
            self.watchdog.note_store(True)
            self.journal.record("PERSISTED", {"system_state": state.system_state})
        except Exception as exc:  # noqa: BLE001
            self.watchdog.note_store(False)
            self.watchdog.note_failure(f"persist_failed:{type(exc).__name__}")
            self._block_entries(f"persist_failed:{type(exc).__name__}")
            self.journal.record("PERSIST_ERROR", {"error": type(exc).__name__})

    def recover(self) -> None:
        if self.store is None:
            return
        self.journal.record("RECOVERY_START", {})
        try:
            loaded = self.store.load()
            if loaded is None:
                return
            self.store.validate(loaded)
            self.book = portfolio_from_dict(loaded.portfolio)
            assert self.broker is not None
            self.broker.book = self.book
            self.broker.restore_snapshot(loaded.broker)
            self.tracker.restore(loaded.candle_tracker)
            self.pause_new_entries = bool(loaded.pause_new_entries)
            self._entries_blocked_reason = loaded.entries_blocked_reason
            for k, v in (loaded.meta.get("bar_index") or {}).items():
                sym, tf = str(k).split("|", 1)
                self._bar_index[(sym, tf)] = int(v)
            book_ids = {p.trade_id for p in self.book.positions}
            for order in self.broker.orders.values():
                tid = getattr(order, "position_trade_id", None)
                life = getattr(getattr(order, "lifecycle", None), "value", None)
                if tid and life == "POSITION_OPEN" and tid not in book_ids:
                    raise PaperStateCorruptError(
                        f"order {order.order_id} POSITION_OPEN missing book position"
                    )
            self._corrupt = False
            self.watchdog.note_state_corrupt(False)
            self.watchdog.note_store(True)
            if self.fsm.state == SystemState.STARTING:
                self.fsm.boot_to_waiting()
            self.journal.record(
                "RECOVERY_OK", {"positions": len(self.book.positions)}
            )
        except PaperStateCorruptError as exc:
            self._corrupt = True
            self.watchdog.note_state_corrupt(True)
            self._block_entries(f"corrupt_state:{exc}")
            self.journal.record("RECOVERY_CORRUPT", {"error": str(exc)})
            raise
        except Exception as exc:  # noqa: BLE001
            self._corrupt = True
            self.watchdog.note_state_corrupt(True)
            self._block_entries(f"recovery_failed:{type(exc).__name__}")
            self.journal.record("RECOVERY_FAILED", {"error": type(exc).__name__})
            raise PaperStateCorruptError(str(exc)) from exc

    # ----- helpers -------------------------------------------------------

    def _data_quality(
        self,
        candles_by_tf: Mapping[str, Sequence[Candle]],
        *,
        now_ts: int,
    ) -> DataQualityState:
        watched: list[tuple[str, str]] = []
        for sym in self.config.symbols:
            watched.append((sym, self.config.primary_tf))
            for tf in self.config.required_htf:
                watched.append((sym, tf))
        latest: dict[tuple[str, str], Candle] = {}
        for sym, tf in watched:
            series = [c for c in (candles_by_tf.get(tf) or ()) if c.pair == sym]
            if series:
                latest[(sym, tf)] = series[-1]
        health = market_data_healthy(
            latest,
            now=now_ts,
            policy=FreshnessPolicy.default(),
            watched=watched,
        )
        self.fsm.set_market_data_health(health.healthy)
        self.watchdog.note_data(
            float(now_ts), healthy=health.healthy, stale=not health.healthy
        )
        return DataQualityState(
            market_data_healthy=health.healthy,
            stale=not health.healthy,
            reconciliation_ok=not self._corrupt,
            risk_state_corrupt=self._corrupt,
            exchange_constraints_known=bool(self.config.market.known),
        )

    def _classification_ok(self, cand: SignalCandidate) -> bool:
        rank = {
            SignalClassification.NO_TRADE: 0,
            SignalClassification.UNSCORED: 0,
            SignalClassification.OPTIONAL: 1,
            SignalClassification.STRONG: 2,
        }
        return rank.get(cand.classification, 0) >= rank.get(
            self.config.min_classification, 1
        )

    def _can_enter(self, wd_entries_allowed: bool) -> bool:
        if self._corrupt:
            return False
        if self.pause_new_entries:
            return False
        if not wd_entries_allowed:
            return False
        if not self.fsm.can_open_new_entries():
            return False
        if self.risk_engine.kill_switch.is_engaged:
            return False
        if self.risk_engine.capital_protection_active:
            return False
        return True

    # ----- main cycle ----------------------------------------------------

    def process_cycle(
        self,
        candles_by_tf: Mapping[str, Sequence[Candle]],
        *,
        now_ts: int | None = None,
    ) -> dict[str, Any]:
        assert self.book is not None and self.broker is not None
        if self.fsm.live_execution_enabled:
            raise RuntimeError("live_execution_enabled must remain False in paper runtime")

        now = int(now_ts if now_ts is not None else self.clock())
        self.watchdog.note_loop_tick(float(now))
        self.watchdog.note_risk(self.risk_engine is not None)
        wd = self.watchdog.evaluate(float(now))
        if not wd.entries_allowed and not self.pause_new_entries:
            self._block_entries("watchdog:" + ",".join(wd.reasons))

        summary: dict[str, Any] = {
            "managed": [],
            "fills": [],
            "candidates": 0,
            "approved": 0,
            "rejected": 0,
            "processed_candles": [],
            "blocked": not self._can_enter(wd.entries_allowed),
        }

        data_q = self._data_quality(candles_by_tf, now_ts=now)
        self.journal.record(
            "MD_UPDATE",
            {"healthy": data_q.market_data_healthy, "stale": data_q.stale},
        )

        primary_tf = self.config.primary_tf
        primary = list(candles_by_tf.get(primary_tf) or ())

        for sym in self.config.symbols:
            series = [c for c in primary if c.pair == sym]
            if not series:
                continue
            bar = series[-1]
            closed_ids = self.broker.manage_open_positions(bar, symbol=sym)
            summary["managed"].extend(closed_ids)

            key = (sym, primary_tf)
            idx = self._bar_index.get(key, len(series) - 1)
            fills = self.broker.try_fill_pending_entries(
                bar, bar_index=idx, symbol=sym
            )
            summary["fills"].extend([f.order_id for f in fills])

            new_closed = self.tracker.new_closed_candles(
                series, now_ts=now, symbol=sym, timeframe=primary_tf
            )
            for candle in new_closed:
                self.journal.record(
                    "CANDLE_CLOSE",
                    {
                        "symbol": candle.pair,
                        "timeframe": candle.timeframe,
                        "open_time": candle.open_time,
                    },
                )
                as_of = int(bar_close_time(candle.open_time, candle.timeframe))
                sliced = slice_asof(candles_by_tf, as_of=as_of, symbol=sym)
                gate = mtf_asof_gate(
                    sliced,
                    primary_tf=primary_tf,
                    as_of=as_of,
                    now_ts=now,
                    required_htf=self.config.required_htf,
                    allow_synthetic_htf=self.config.allow_synthetic_htf,
                )
                if not gate.ok:
                    self.journal.record(
                        "MTF_FAIL_CLOSED",
                        {
                            "symbol": sym,
                            "reasons": list(gate.reasons),
                            "open_time": candle.open_time,
                        },
                    )
                    self.tracker.mark_processed(candle)
                    summary["processed_candles"].append(candle.open_time)
                    continue

                if not self._can_enter(wd.entries_allowed) or not data_q.market_data_healthy:
                    self.tracker.mark_processed(candle)
                    summary["processed_candles"].append(candle.open_time)
                    self.journal.record(
                        "SKIP_ENTRIES",
                        {
                            "symbol": sym,
                            "reason": self._entries_blocked_reason or "blocked",
                            "open_time": candle.open_time,
                        },
                    )
                    continue

                try:
                    candidates = evaluate_strategies(
                        sliced, primary_tf=primary_tf, symbol=sym
                    )
                except Exception as exc:  # noqa: BLE001
                    self.watchdog.note_failure(f"strategy_eval:{type(exc).__name__}")
                    self.journal.record("STRATEGY_ERROR", {"error": type(exc).__name__})
                    self.tracker.mark_processed(candle)
                    summary["processed_candles"].append(candle.open_time)
                    continue

                self.journal.record(
                    "STRATEGY_EVAL",
                    {
                        "symbol": sym,
                        "n": len(candidates),
                        "open_time": candle.open_time,
                    },
                )
                bar_index = next(
                    (
                        i
                        for i, c in enumerate(series)
                        if int(c.open_time) == int(candle.open_time)
                    ),
                    len(series) - 1,
                )
                self._bar_index[key] = bar_index

                for cand in candidates:
                    if cand.status is not SignalStatus.SIGNAL:
                        continue
                    summary["candidates"] += 1
                    self.journal.record(
                        "SIGNAL",
                        {
                            "symbol": cand.symbol,
                            "strategy": cand.strategy_name,
                            "classification": cand.classification.value,
                            "timestamp": cand.timestamp,
                        },
                    )
                    if not self._classification_ok(cand):
                        summary["rejected"] += 1
                        self.journal.record(
                            "SCORE_GATE",
                            {
                                "symbol": cand.symbol,
                                "classification": cand.classification.value,
                            },
                        )
                        continue

                    marks = {p.symbol: float(candle.close) for p in self.book.positions}
                    marks[sym] = float(candle.close)
                    self.book.maybe_roll_periods(int(candle.open_time))
                    try:
                        decision = self.risk_engine.evaluate(
                            cand,
                            portfolio=self.book.to_portfolio_state(),
                            capital=self.book.to_capital_state(marks),
                            market=self.config.market,
                            data_quality=data_q,
                            control=ControlFlags(
                                kill_engaged=self.risk_engine.kill_switch.is_engaged,
                                emergency_stop=self.fsm.state
                                == SystemState.EMERGENCY_STOP,
                                safe_mode=self.fsm.state == SystemState.SAFE_MODE,
                            ),
                            reserve=True,
                        )
                    except Exception as exc:  # noqa: BLE001
                        self.watchdog.note_risk(False)
                        self.watchdog.note_failure(f"risk_eval:{type(exc).__name__}")
                        self._block_entries("risk_engine_unavailable")
                        self.journal.record("RISK_ERROR", {"error": type(exc).__name__})
                        break

                    self.journal.record(
                        "RISK_DECISION",
                        {
                            "symbol": cand.symbol,
                            "state": decision.state.value,
                            "approved": decision.approved,
                            "code": None
                            if decision.rejection_code is None
                            else decision.rejection_code.value,
                        },
                    )
                    if not decision.approved:
                        summary["rejected"] += 1
                        if decision.state is RiskDecisionState.CAPITAL_PROTECTION:
                            self.fsm.transition(SystemState.CAPITAL_PROTECTION)
                            self._block_entries("capital_protection")
                        if decision.state is RiskDecisionState.KILL_SWITCH:
                            self.fsm.engage_kill_switch(
                                decision.rejection_reason or "kill"
                            )
                            self._block_entries("kill_switch")
                        continue

                    order = self.broker.submit_from_risk(
                        cand, decision, signal_bar_index=bar_index
                    )
                    self.risk_engine.commit_reservation(decision)
                    summary["approved"] += 1
                    self.journal.record(
                        "PAPER_SUBMIT",
                        {
                            "order_id": order.order_id,
                            "lifecycle": order.lifecycle.value,
                        },
                    )
                    break  # one new entry attempt per closed candle

                self.tracker.mark_processed(candle)
                summary["processed_candles"].append(candle.open_time)

        marks = {p.symbol: float(p.entry_price) for p in self.book.positions}
        self.book.record_equity(now, marks)
        self._persist()
        return summary

    def run_forever(self, feed: MarketFeed, *, max_cycles: int | None = None) -> None:
        self.start()
        cycles = 0
        try:
            while self.running and not self._stop_requested:
                candles = feed()
                self.process_cycle(candles)
                cycles += 1
                if max_cycles is not None and cycles >= max_cycles:
                    break
                if self.config.loop_sleep_sec > 0:
                    time.sleep(self.config.loop_sleep_sec)
        finally:
            self.stop()


def slice_asof(
    candles_by_tf: Mapping[str, Sequence[Candle]],
    *,
    as_of: int,
    symbol: str,
) -> dict[str, list[Candle]]:
    """Per-TF candles for symbol that are closed at as_of (no look-ahead)."""
    out: dict[str, list[Candle]] = {}
    for tf, series in candles_by_tf.items():
        kept: list[Candle] = []
        for c in series:
            if c.pair != symbol:
                continue
            if int(c.open_time) > int(as_of):
                continue
            if is_bar_closed(c, int(as_of)):
                kept.append(c)
        out[tf] = kept
    return out


__all__ = ["PaperRuntime", "PaperRuntimeConfig", "slice_asof"]
