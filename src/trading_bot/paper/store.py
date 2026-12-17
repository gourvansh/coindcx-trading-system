"""JSON persistence for paper trading state (Phase 9).

Persists: positions, orders, fills, portfolio, risk-relevant capital fields,
processed candle timestamps, HWM, PnL, consecutive losses, system state.
Restart: load → validate → rebuild → reconcile paper → verify candle stamps.
Corrupt / ambiguous state → fail closed (block new entries).
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping


class PaperStateCorruptError(RuntimeError):
    """Raised when persisted paper state is corrupt or ambiguous."""


@dataclass(slots=True)
class PaperPersistedState:
    version: int = 1
    system_state: str = "STARTING"
    pause_new_entries: bool = False
    entries_blocked_reason: str | None = None
    portfolio: dict[str, Any] = field(default_factory=dict)
    broker: dict[str, Any] = field(default_factory=dict)
    candle_tracker: dict[str, int] = field(default_factory=dict)
    risk: dict[str, Any] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "system_state": self.system_state,
            "pause_new_entries": self.pause_new_entries,
            "entries_blocked_reason": self.entries_blocked_reason,
            "portfolio": dict(self.portfolio),
            "broker": dict(self.broker),
            "candle_tracker": dict(self.candle_tracker),
            "risk": dict(self.risk),
            "meta": dict(self.meta),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "PaperPersistedState":
        if not isinstance(data, Mapping):
            raise PaperStateCorruptError("state root must be a mapping")
        if "version" not in data or "portfolio" not in data or "broker" not in data:
            raise PaperStateCorruptError("missing required state keys")
        try:
            return cls(
                version=int(data["version"]),
                system_state=str(data.get("system_state") or "STARTING"),
                pause_new_entries=bool(data.get("pause_new_entries", False)),
                entries_blocked_reason=data.get("entries_blocked_reason"),
                portfolio=dict(data.get("portfolio") or {}),
                broker=dict(data.get("broker") or {}),
                candle_tracker={str(k): int(v) for k, v in (data.get("candle_tracker") or {}).items()},
                risk=dict(data.get("risk") or {}),
                meta=dict(data.get("meta") or {}),
            )
        except (TypeError, ValueError) as exc:
            raise PaperStateCorruptError(f"invalid state payload: {exc}") from exc


@dataclass(slots=True)
class PaperStateStore:
    """Atomic JSON file store for paper runtime recovery."""

    path: Path
    fail_closed_on_corrupt: bool = True

    def __post_init__(self) -> None:
        self.path = Path(self.path)

    def exists(self) -> bool:
        return self.path.exists()

    def save(self, state: PaperPersistedState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(state.to_dict(), indent=2, sort_keys=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, self.path)

    def load(self) -> PaperPersistedState | None:
        if not self.path.exists():
            return None
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            if self.fail_closed_on_corrupt:
                raise PaperStateCorruptError(f"cannot read paper state: {exc}") from exc
            raise
        return PaperPersistedState.from_dict(raw)

    def validate(self, state: PaperPersistedState) -> None:
        if state.version != 1:
            raise PaperStateCorruptError(f"unsupported state version {state.version}")
        port = state.portfolio
        for key in ("starting_equity", "cash", "protected_floor", "hwm"):
            if key not in port:
                raise PaperStateCorruptError(f"portfolio missing {key}")
            if not isinstance(port[key], (int, float)):
                raise PaperStateCorruptError(f"portfolio.{key} not numeric")
        if float(port["cash"]) < -1e-9:
            raise PaperStateCorruptError("negative cash is ambiguous/corrupt")
        if float(port["hwm"]) + 1e-9 < float(port.get("starting_equity", 0)):
            # HWM below start can be valid after bugs - treat as ambiguous for safety
            if float(port["hwm"]) <= 0:
                raise PaperStateCorruptError("non-positive HWM")
        if "orders" not in state.broker:
            raise PaperStateCorruptError("broker missing orders")


def portfolio_to_dict(book: Any) -> dict[str, Any]:
    positions = []
    for p in book.positions:
        positions.append(
            {
                "trade_id": p.trade_id,
                "symbol": p.symbol,
                "strategy_name": p.strategy_name,
                "strategy_version": p.strategy_version,
                "direction": p.direction,
                "qty": float(p.qty),
                "entry_price": float(p.entry_price),
                "entry_ts": int(p.entry_ts),
                "entry_bar_index": int(p.entry_bar_index),
                "stop": float(p.stop),
                "target": float(p.target),
                "entry_fee": float(p.entry_fee),
                "entry_slippage": float(p.entry_slippage),
                "risk_per_unit": float(p.risk_per_unit),
                "regime": p.regime,
                "score": p.score,
                "reservation_id": p.reservation_id,
                "risk_decision": p.risk_decision,
            }
        )
    return {
        "starting_equity": float(book.starting_equity),
        "protected_floor": float(book.protected_floor),
        "floor_buffer": float(book.floor_buffer),
        "trading_capital": float(book.trading_capital),
        "cash": float(book.cash),
        "realized_pnl": float(book.realized_pnl),
        "total_fees": float(book.total_fees),
        "total_slippage": float(book.total_slippage),
        "hwm": float(book.hwm),
        "daily_realized_pnl": float(book.daily_realized_pnl),
        "weekly_realized_pnl": float(book.weekly_realized_pnl),
        "consecutive_losses": int(book.consecutive_losses),
        "capital_protection_events": int(book.capital_protection_events),
        "kill_events": int(book.kill_events),
        "peak_exposure": float(book.peak_exposure),
        "positions": positions,
        "_day_key": book._day_key,
        "_week_key": book._week_key,
    }


def portfolio_from_dict(data: Mapping[str, Any]) -> Any:
    from trading_bot.backtesting.portfolio import OpenBacktestPosition, PortfolioBook

    book = PortfolioBook(
        starting_equity=float(data["starting_equity"]),
        protected_floor=float(data["protected_floor"]),
        floor_buffer=float(data["floor_buffer"]),
        trading_capital=float(data["trading_capital"]),
        cash=float(data["cash"]),
        realized_pnl=float(data.get("realized_pnl") or 0),
        total_fees=float(data.get("total_fees") or 0),
        total_slippage=float(data.get("total_slippage") or 0),
        hwm=float(data["hwm"]),
        daily_realized_pnl=float(data.get("daily_realized_pnl") or 0),
        weekly_realized_pnl=float(data.get("weekly_realized_pnl") or 0),
        consecutive_losses=int(data.get("consecutive_losses") or 0),
        capital_protection_events=int(data.get("capital_protection_events") or 0),
        kill_events=int(data.get("kill_events") or 0),
        peak_exposure=float(data.get("peak_exposure") or 0),
    )
    book._day_key = data.get("_day_key")
    book._week_key = data.get("_week_key")
    for raw in data.get("positions") or []:
        book.positions.append(
            OpenBacktestPosition(
                trade_id=str(raw["trade_id"]),
                symbol=str(raw["symbol"]),
                strategy_name=str(raw["strategy_name"]),
                strategy_version=str(raw["strategy_version"]),
                direction=str(raw["direction"]),
                qty=float(raw["qty"]),
                entry_price=float(raw["entry_price"]),
                entry_ts=int(raw["entry_ts"]),
                entry_bar_index=int(raw["entry_bar_index"]),
                stop=float(raw["stop"]),
                target=float(raw["target"]),
                entry_fee=float(raw["entry_fee"]),
                entry_slippage=float(raw["entry_slippage"]),
                risk_per_unit=float(raw["risk_per_unit"]),
                regime=str(raw.get("regime") or ""),
                score=raw.get("score"),
                reservation_id=raw.get("reservation_id"),
                risk_decision=str(raw.get("risk_decision") or "APPROVED"),
            )
        )
    return book


__all__ = [
    "PaperPersistedState",
    "PaperStateCorruptError",
    "PaperStateStore",
    "portfolio_from_dict",
    "portfolio_to_dict",
]
