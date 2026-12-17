"""RiskGate - Phase 1 pure approval helpers + Phase 3 data-quality gate."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from trading_bot.data.data_quality import MARKET_DATA_UNHEALTHY, NO_NEW_TRADE
from trading_bot.risk.capital_service import CapitalService
from trading_bot.risk.limits import should_pause_after_consecutive_losses
from trading_bot.risk.sizing import (
    passes_min_net_edge,
    reject_if_min_order_overrisk,
)

if TYPE_CHECKING:
    from config.settings import Settings


@dataclass(frozen=True, slots=True)
class TradeApprovalResult:
    """Outcome of RiskGate.can_approve_trade."""

    approved: bool
    reasons: tuple[str, ...] = ()

    @property
    def reject_reasons(self) -> tuple[str, ...]:
        return self.reasons if not self.approved else ()


@dataclass(slots=True)
class RiskGate:
    """Control-plane risk checks used by the FSM (pure functions / local state)."""

    capital: CapitalService
    max_consecutive_losses: int = 3
    max_risk_per_trade: float = 0.005
    min_net_edge_r: float = 0.2
    reject_min_order_overrisk: bool = True
    kill_engaged: bool = False
    capital_protection_active: bool = False
    emergency_stop: bool = False
    consecutive_losses: int = 0
    # Phase 3 - market data quality (fail-closed when stale blocks entries)
    market_data_healthy: bool = True
    market_data_stale_blocks_entries: bool = True

    @classmethod
    def from_settings(
        cls,
        settings: "Settings",
        *,
        capital: CapitalService | None = None,
    ) -> "RiskGate":
        return cls(
            capital=capital or CapitalService.from_settings(settings),
            max_consecutive_losses=int(settings.MAX_CONSECUTIVE_LOSSES),
            max_risk_per_trade=float(settings.MAX_RISK_PER_TRADE),
            min_net_edge_r=float(settings.MIN_NET_EDGE_R),
            reject_min_order_overrisk=bool(settings.REJECT_MIN_ORDER_OVERRISK),
            market_data_stale_blocks_entries=bool(
                settings.MARKET_DATA_STALE_BLOCKS_ENTRIES
            ),
            market_data_healthy=True,
        )

    def can_open_new_entries(self) -> bool:
        """False when kill/protection/emergency/consecutive-loss/stale data."""
        if self.kill_engaged:
            return False
        if self.capital_protection_active or self.emergency_stop:
            return False
        if should_pause_after_consecutive_losses(
            self.consecutive_losses,
            max_allowed=self.max_consecutive_losses,
        ):
            return False
        if self.market_data_stale_blocks_entries and not self.market_data_healthy:
            return False
        return True

    def can_approve_trade(
        self,
        *,
        equity: float,
        estimated_loss: float,
        modeled_risk: float,
        net_edge_r: float,
        max_risk_absolute: float | None = None,
    ) -> TradeApprovalResult:
        """Pure trade approval - returns reject reasons; no exchange I/O."""
        reasons: list[str] = []

        if not self.can_open_new_entries():
            if self.kill_engaged:
                reasons.append("kill_switch_engaged")
            if self.capital_protection_active:
                reasons.append("capital_protection_active")
            if self.emergency_stop:
                reasons.append("emergency_stop")
            if should_pause_after_consecutive_losses(
                self.consecutive_losses,
                max_allowed=self.max_consecutive_losses,
            ):
                reasons.append("consecutive_loss_pause")
            if self.market_data_stale_blocks_entries and not self.market_data_healthy:
                reasons.append(NO_NEW_TRADE)
                reasons.append(MARKET_DATA_UNHEALTHY)

        if self.capital.should_enter_capital_protection(equity):
            reasons.append("equity_at_or_below_operational_floor")

        if self.capital.would_breach_protected_floor(equity, estimated_loss):
            reasons.append("would_breach_protected_floor")

        risk_cap = (
            float(max_risk_absolute)
            if max_risk_absolute is not None
            else float(self.max_risk_per_trade)
        )
        if self.reject_min_order_overrisk and reject_if_min_order_overrisk(
            modeled_risk, risk_cap
        ):
            reasons.append("min_order_overrisk")

        if not passes_min_net_edge(net_edge_r, self.min_net_edge_r):
            reasons.append("min_net_edge_r_not_met")

        # Deduplicate while preserving order
        seen: set[str] = set()
        ordered: list[str] = []
        for r in reasons:
            if r not in seen:
                seen.add(r)
                ordered.append(r)

        if ordered:
            return TradeApprovalResult(approved=False, reasons=tuple(ordered))
        return TradeApprovalResult(approved=True, reasons=())
