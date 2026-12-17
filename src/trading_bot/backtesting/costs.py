"""Backtest fill cost application - aligned with Phase 7 CostModel (docs/RISK.md).

Phase 7 CostModel is authoritative for rate defaults and R:R/edge math.
This module applies those same rates to simulated fills and records a
gross / fee / slippage / net breakdown for the journal and metrics.
"""

from __future__ import annotations

from dataclasses import dataclass

from trading_bot.backtesting.models import CostBreakdown
from trading_bot.risk.costs import DEFAULT_COST_MODEL, CostModel


@dataclass(frozen=True, slots=True)
class BacktestCostModel:
    """Apply Phase-7-aligned fees + slippage to simulated entry/exit fills.

    Rates default to ``DEFAULT_COST_MODEL`` (fee 10 bps / side, slip 5 bps / side).
    Slippage is modeled as an *adverse* price move (worsens entry and exit).
    Fees are charged on notional at the fill price (pre-fee).
    """

    fee_rate_per_side: float = DEFAULT_COST_MODEL.fee_rate_per_side
    slippage_rate_per_side: float = DEFAULT_COST_MODEL.slippage_rate_per_side

    def __post_init__(self) -> None:
        if self.fee_rate_per_side < 0:
            raise ValueError("fee_rate_per_side must be >= 0")
        if self.slippage_rate_per_side < 0:
            raise ValueError("slippage_rate_per_side must be >= 0")

    @classmethod
    def from_risk_cost_model(cls, model: CostModel | None = None) -> "BacktestCostModel":
        m = model or DEFAULT_COST_MODEL
        return cls(
            fee_rate_per_side=float(m.fee_rate_per_side),
            slippage_rate_per_side=float(m.slippage_rate_per_side),
        )

    def to_risk_cost_model(self) -> CostModel:
        return CostModel(
            fee_rate_per_side=self.fee_rate_per_side,
            slippage_rate_per_side=self.slippage_rate_per_side,
        )

    def apply_entry_slippage(self, raw_price: float, *, is_long: bool) -> float:
        """Adverse slippage on entry: long pays up, short sells down."""
        p = float(raw_price)
        slip = self.slippage_rate_per_side
        if is_long:
            return p * (1.0 + slip)
        return p * (1.0 - slip)

    def apply_exit_slippage(self, raw_price: float, *, is_long: bool) -> float:
        """Adverse slippage on exit: long sells down, short buys up."""
        p = float(raw_price)
        slip = self.slippage_rate_per_side
        if is_long:
            return p * (1.0 - slip)
        return p * (1.0 + slip)

    def fee_amount(self, qty: float, fill_price: float) -> float:
        return abs(float(qty)) * abs(float(fill_price)) * float(self.fee_rate_per_side)

    def slippage_amount(
        self, qty: float, raw_price: float, fill_price: float
    ) -> float:
        """Cash impact of slippage (always >= 0)."""
        return abs(float(qty)) * abs(float(fill_price) - float(raw_price))

    def entry_fill(
        self, raw_price: float, qty: float, *, is_long: bool
    ) -> tuple[float, float, float]:
        """Return (fill_price, fee, slippage_cash)."""
        fill = self.apply_entry_slippage(raw_price, is_long=is_long)
        fee = self.fee_amount(qty, fill)
        slip = self.slippage_amount(qty, raw_price, fill)
        return fill, fee, slip

    def exit_fill(
        self, raw_price: float, qty: float, *, is_long: bool
    ) -> tuple[float, float, float]:
        """Return (fill_price, fee, slippage_cash)."""
        fill = self.apply_exit_slippage(raw_price, is_long=is_long)
        fee = self.fee_amount(qty, fill)
        slip = self.slippage_amount(qty, raw_price, fill)
        return fill, fee, slip

    def build_breakdown(
        self,
        *,
        entry_fee: float,
        exit_fee: float,
        entry_slippage: float,
        exit_slippage: float,
    ) -> CostBreakdown:
        return CostBreakdown(
            entry_fee=float(entry_fee),
            exit_fee=float(exit_fee),
            entry_slippage=float(entry_slippage),
            exit_slippage=float(exit_slippage),
        )


DEFAULT_BACKTEST_COST_MODEL = BacktestCostModel.from_risk_cost_model()


__all__ = [
    "BacktestCostModel",
    "DEFAULT_BACKTEST_COST_MODEL",
]
