"""Runtime state snapshots consumed by RiskEngine.evaluate (Phase 7)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence


@dataclass(frozen=True, slots=True)
class OpenPosition:
    """One open position contributing to exposure / position counts."""

    symbol: str
    qty: float
    entry_price: float
    notional: float
    side: str = "LONG"

    def __post_init__(self) -> None:
        if float(self.qty) < 0 or float(self.notional) < 0:
            raise ValueError("OpenPosition qty/notional must be >= 0")
        if float(self.entry_price) < 0:
            raise ValueError("OpenPosition entry_price must be >= 0")


@dataclass(frozen=True, slots=True)
class PortfolioState:
    """Portfolio snapshot at evaluation time (positions already filled)."""

    positions: tuple[OpenPosition, ...] = ()
    # Optional: caller-reported invalid flag (fail-closed)
    invalid: bool = False

    @property
    def open_count(self) -> int:
        return len(self.positions)

    @property
    def total_exposure(self) -> float:
        return float(sum(float(p.notional) for p in self.positions))


@dataclass(slots=True)
class CapitalRuntimeState:
    """Mutable capital / loss / HWM runtime used by RiskEngine across evaluates.

    ``capital_protection_active`` latches True when equity hits operational floor
    (or dynamic floor). Clearing requires ``human_ack`` via RiskEngine.resume_*.
    Equity rebound alone does NOT clear protection.
    """

    equity: float | None
    trading_capital: float = 500.0
    protected_floor: float = 500.0
    floor_buffer: float = 25.0
    hwm: float = 0.0
    baseline_equity: float = 1000.0
    daily_realized_pnl: float = 0.0  # negative ⇒ loss
    weekly_realized_pnl: float = 0.0
    consecutive_losses: int = 0
    capital_protection_active: bool = False
    # Profit-lock dynamic floor (from capital.yaml profit_protection)
    raise_dynamic_floor_with_hwm: bool = True
    dynamic_floor_fraction_of_hwm_gain: float = 0.25

    def __post_init__(self) -> None:
        if self.equity is not None and self.hwm <= 0:
            self.hwm = float(self.equity)
        elif self.hwm <= 0:
            self.hwm = float(self.baseline_equity)

    @property
    def operational_floor_base(self) -> float:
        return float(self.protected_floor) + float(self.floor_buffer)

    @property
    def dynamic_equity_floor(self) -> float:
        """Lock in a fraction of HWM gains above baseline."""
        if not self.raise_dynamic_floor_with_hwm:
            return self.operational_floor_base
        gain = max(0.0, float(self.hwm) - float(self.baseline_equity))
        locked = float(self.dynamic_floor_fraction_of_hwm_gain) * gain
        return float(self.protected_floor) + locked

    @property
    def operational_floor(self) -> float:
        """Effective floor used for CAPITAL_PROTECTION engagement."""
        return max(self.operational_floor_base, self.dynamic_equity_floor)

    def trading_equity(self) -> float | None:
        """Deployable slice: equity − protected_floor (never negative)."""
        if self.equity is None:
            return None
        return max(0.0, float(self.equity) - float(self.protected_floor))

    def update_hwm(self, equity: float) -> float:
        eq = float(equity)
        if eq > float(self.hwm):
            self.hwm = eq
        return float(self.hwm)

    def drawdown_from_hwm(self) -> float | None:
        if self.equity is None or self.hwm <= 0:
            return None
        return max(0.0, (float(self.hwm) - float(self.equity)) / float(self.hwm))


@dataclass(frozen=True, slots=True)
class DataQualityState:
    """Fail-closed data / reconcile / integrity flags."""

    market_data_healthy: bool = True
    stale: bool = False
    reconciliation_ok: bool = True
    risk_state_corrupt: bool = False
    exchange_constraints_known: bool = True


@dataclass(frozen=True, slots=True)
class MarketConstraints:
    """Exchange min qty / notional / step. Missing → DATA_UNSAFE when required."""

    min_qty: float = 0.0
    min_notional: float = 0.0
    qty_step: float = 0.0  # 0 ⇒ no step rounding
    known: bool = True  # False → treat as missing constraints

    def round_qty_down(self, qty: float) -> float:
        q = float(qty)
        if q <= 0:
            return 0.0
        step = float(self.qty_step)
        if step <= 0:
            return q
        # Floor to step without floating dust flipping reject→approve
        import math

        n = math.floor(q / step + 1e-12)
        return max(0.0, n * step)


@dataclass(frozen=True, slots=True)
class ControlFlags:
    """Control-plane flags mirrored from FSM / kill switch."""

    kill_engaged: bool = False
    emergency_stop: bool = False
    safe_mode: bool = False
    kill_reason: str | None = None


__all__ = [
    "CapitalRuntimeState",
    "ControlFlags",
    "DataQualityState",
    "MarketConstraints",
    "OpenPosition",
    "PortfolioState",
]
