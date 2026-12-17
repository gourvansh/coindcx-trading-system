"""Backtest portfolio accounting - feeds Phase 7 RiskEngine state (no parallel rules)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable

from trading_bot.backtesting.models import TradeRecord
from trading_bot.risk.state import CapitalRuntimeState, OpenPosition, PortfolioState


@dataclass(slots=True)
class OpenBacktestPosition:
    """One simulated open position managed by the backtest engine."""

    trade_id: str
    symbol: str
    strategy_name: str
    strategy_version: str
    direction: str  # LONG | SHORT
    qty: float
    entry_price: float
    entry_ts: int
    entry_bar_index: int
    stop: float
    target: float
    entry_fee: float
    entry_slippage: float
    risk_per_unit: float  # |entry - stop| at fill
    regime: str = ""
    score: float | None = None
    reservation_id: str | None = None
    risk_decision: str = "APPROVED"

    @property
    def is_long(self) -> bool:
        return self.direction.upper() == "LONG"

    @property
    def notional(self) -> float:
        return abs(float(self.qty) * float(self.entry_price))

    def unrealized_pnl(self, mark: float) -> float:
        q = float(self.qty)
        if self.is_long:
            return q * (float(mark) - float(self.entry_price))
        return q * (float(self.entry_price) - float(mark))


@dataclass(slots=True)
class PortfolioBook:
    """Cash + open positions + HWM / daily-weekly PnL for RiskEngine snapshots."""

    starting_equity: float
    protected_floor: float
    floor_buffer: float
    trading_capital: float
    cash: float = 0.0
    positions: list[OpenBacktestPosition] = field(default_factory=list)
    realized_pnl: float = 0.0
    total_fees: float = 0.0
    total_slippage: float = 0.0
    hwm: float = 0.0
    daily_realized_pnl: float = 0.0
    weekly_realized_pnl: float = 0.0
    consecutive_losses: int = 0
    capital_protection_events: int = 0
    kill_events: int = 0
    closed_trades: list[TradeRecord] = field(default_factory=list)
    equity_curve: list[tuple[int, float]] = field(default_factory=list)
    peak_exposure: float = 0.0
    _day_key: int | None = None
    _week_key: int | None = None

    def __post_init__(self) -> None:
        if self.cash == 0.0:
            self.cash = float(self.starting_equity)
        if self.hwm <= 0:
            self.hwm = float(self.starting_equity)

    @property
    def operational_floor(self) -> float:
        return float(self.protected_floor) + float(self.floor_buffer)

    def exposure(self) -> float:
        return float(sum(p.notional for p in self.positions))

    def unrealized(self, marks: dict[str, float] | None = None) -> float:
        marks = marks or {}
        total = 0.0
        for p in self.positions:
            mark = marks.get(p.symbol, p.entry_price)
            total += p.unrealized_pnl(mark)
        return total

    def equity(self, marks: dict[str, float] | None = None) -> float:
        return float(self.cash) + self.unrealized(marks)

    def trading_equity(self, marks: dict[str, float] | None = None) -> float:
        return max(0.0, self.equity(marks) - float(self.protected_floor))

    def drawdown(self, marks: dict[str, float] | None = None) -> float:
        eq = self.equity(marks)
        if self.hwm <= 0:
            return 0.0
        return max(0.0, (self.hwm - eq) / self.hwm)

    def update_hwm(self, marks: dict[str, float] | None = None) -> None:
        eq = self.equity(marks)
        if eq > self.hwm:
            self.hwm = eq
        exp = self.exposure()
        if exp > self.peak_exposure:
            self.peak_exposure = exp

    def record_equity(self, ts: int, marks: dict[str, float] | None = None) -> None:
        self.update_hwm(marks)
        self.equity_curve.append((int(ts), float(self.equity(marks))))

    def maybe_roll_periods(self, ts: int) -> None:
        """Reset daily/weekly realized PnL buckets on UTC day/week boundaries."""
        day = int(ts) // 86400
        week = day // 7
        if self._day_key is None:
            self._day_key = day
            self._week_key = week
            return
        if day != self._day_key:
            self.daily_realized_pnl = 0.0
            self._day_key = day
        if week != self._week_key:
            self.weekly_realized_pnl = 0.0
            self._week_key = week

    def to_portfolio_state(self) -> PortfolioState:
        opens = tuple(
            OpenPosition(
                symbol=p.symbol,
                qty=float(p.qty),
                entry_price=float(p.entry_price),
                notional=float(p.notional),
                side="LONG" if p.is_long else "SHORT",
            )
            for p in self.positions
        )
        return PortfolioState(positions=opens)

    def to_capital_state(self, marks: dict[str, float] | None = None) -> CapitalRuntimeState:
        eq = self.equity(marks)
        return CapitalRuntimeState(
            equity=eq,
            trading_capital=float(self.trading_capital),
            protected_floor=float(self.protected_floor),
            floor_buffer=float(self.floor_buffer),
            hwm=float(self.hwm),
            baseline_equity=float(self.starting_equity),
            daily_realized_pnl=float(self.daily_realized_pnl),
            weekly_realized_pnl=float(self.weekly_realized_pnl),
            consecutive_losses=int(self.consecutive_losses),
        )

    def open_position(self, pos: OpenBacktestPosition) -> None:
        cost = float(pos.notional) + float(pos.entry_fee)
        self.cash -= cost
        self.total_fees += float(pos.entry_fee)
        self.total_slippage += float(pos.entry_slippage)
        self.positions.append(pos)
        self.update_hwm({pos.symbol: pos.entry_price})

    def close_position(
        self,
        pos: OpenBacktestPosition,
        *,
        exit_price: float,
        exit_ts: int,
        exit_fee: float,
        exit_slippage: float,
        exit_reason: str,
        cost_breakdown: dict[str, float],
    ) -> TradeRecord:
        if pos.is_long:
            gross = float(pos.qty) * (float(exit_price) - float(pos.entry_price))
        else:
            gross = float(pos.qty) * (float(pos.entry_price) - float(exit_price))

        fees = float(pos.entry_fee) + float(exit_fee)
        slip = float(pos.entry_slippage) + float(exit_slippage)
        # Fill-to-fill gross already embeds slippage; net = gross - fees.
        # Slippage is reported separately (informational / sensitivity).
        net = gross - fees

        self.cash += float(pos.notional) + gross - float(exit_fee)
        self.total_fees += float(exit_fee)
        self.total_slippage += float(exit_slippage)
        self.realized_pnl += net
        self.daily_realized_pnl += net
        self.weekly_realized_pnl += net

        if net < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0

        risk_unit = float(pos.risk_per_unit) * float(pos.qty)
        r_mult = (net / risk_unit) if risk_unit > 1e-12 else 0.0

        trade = TradeRecord(
            trade_id=pos.trade_id,
            symbol=pos.symbol,
            strategy_name=pos.strategy_name,
            strategy_version=pos.strategy_version,
            direction=pos.direction,
            entry_ts=pos.entry_ts,
            exit_ts=int(exit_ts),
            entry_price=float(pos.entry_price),
            exit_price=float(exit_price),
            stop_ref=float(pos.stop),
            target_ref=float(pos.target),
            qty=float(pos.qty),
            gross_pnl=float(gross),
            fees=float(fees),
            slippage=float(slip),
            net_pnl=float(net),
            r_multiple=float(r_mult),
            hold_bars=0,
            exit_reason=str(exit_reason),
            regime=pos.regime,
            score=pos.score,
            risk_decision=pos.risk_decision,
            cost_breakdown=dict(cost_breakdown),
        )
        self.positions = [p for p in self.positions if p.trade_id != pos.trade_id]
        self.closed_trades.append(trade)
        self.update_hwm({pos.symbol: float(exit_price)})
        return trade

    def set_hold_bars(self, trade_id: str, bars: int) -> None:
        for i, t in enumerate(self.closed_trades):
            if t.trade_id == trade_id:
                self.closed_trades[i] = replace(t, hold_bars=int(bars))
                return


def marks_from_candles(
    positions: Iterable[OpenBacktestPosition], candle_close: float
) -> dict[str, float]:
    return {p.symbol: float(candle_close) for p in positions}


__all__ = [
    "OpenBacktestPosition",
    "PortfolioBook",
    "marks_from_candles",
]
