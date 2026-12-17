"""Explicit fee + slippage cost model for Phase 7 risk quality gates.

Conventions (also documented in docs/RISK.md):
- fee_rate_per_side: fraction of notional charged on entry AND exit (e.g. 0.001 = 10 bps).
- slippage_rate_per_side: estimated adverse price move as fraction of notional per side.
- Round-trip cost fraction ≈ 2 * (fee_rate + slippage_rate).
- R:R and net edge are evaluated in *price-distance / R* space so they are
  qty-independent before sizing (prevents circular approve/reject).

Formulas (long; short mirrors via absolute distances):
  stop_dist   = |entry − stop|
  target_dist = |target − entry|
  cost_per_unit = entry*(fee+slip) + target*(fee+slip)   # win-path exit at target
  cost_r = cost_per_unit / stop_dist
  rr_after_costs = target_dist / stop_dist − cost_r
  net_edge_r = rr_after_costs − 1.0
    (edge above returning 1R if the target is hit; Phase 7 does not apply win-rate)

This module is for the *risk plane*. Phase 8 `BacktestCostModel` reuses these rates for simulated fills.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CostModel:
    """Round-trip fee + slippage model used by RiskEngine trade-quality checks."""

    fee_rate_per_side: float = 0.001
    slippage_rate_per_side: float = 0.0005

    def __post_init__(self) -> None:
        if self.fee_rate_per_side < 0:
            raise ValueError("fee_rate_per_side must be >= 0")
        if self.slippage_rate_per_side < 0:
            raise ValueError("slippage_rate_per_side must be >= 0")

    @property
    def per_side_rate(self) -> float:
        return float(self.fee_rate_per_side) + float(self.slippage_rate_per_side)

    @property
    def round_trip_rate(self) -> float:
        return 2.0 * self.per_side_rate

    def cost_per_unit(self, entry: float, exit_price: float) -> float:
        """Absolute cost in price units for opening at entry and closing at exit."""
        e = abs(float(entry))
        x = abs(float(exit_price))
        return e * self.per_side_rate + x * self.per_side_rate

    def evaluate_rr_and_edge(
        self,
        *,
        entry: float,
        stop: float,
        target: float,
    ) -> tuple[float, float, float, float]:
        """Return (stop_dist, gross_rr, rr_after_costs, net_edge_r).

        Raises ValueError if stop distance is zero/negative.
        """
        stop_dist = abs(float(entry) - float(stop))
        if stop_dist <= 0.0:
            raise ValueError("stop distance must be > 0")
        target_dist = abs(float(target) - float(entry))
        gross_rr = target_dist / stop_dist
        cpu = self.cost_per_unit(entry, target)
        cost_r = cpu / stop_dist
        rr_after = gross_rr - cost_r
        net_edge_r = rr_after - 1.0
        return stop_dist, gross_rr, rr_after, net_edge_r

    def round_trip_cost_amount(self, qty: float, entry: float, exit_price: float) -> float:
        """Absolute INR cost for qty units (entry + exit)."""
        return abs(float(qty)) * self.cost_per_unit(entry, exit_price)


DEFAULT_COST_MODEL = CostModel()


__all__ = ["CostModel", "DEFAULT_COST_MODEL"]
