"""Typed domain models for Phase 1 configuration and control flags.

Mode and capital/system flag types are the single place for runtime enums
used by settings, FSM, and risk gates. No exchange I/O lives here.
"""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class Mode(str, Enum):
    """Runtime operating mode. Unknown values must fail validation."""

    BACKTEST = "BACKTEST"
    PAPER = "PAPER"
    SHADOW_LIVE = "SHADOW_LIVE"
    LIVE_TINY = "LIVE_TINY"
    LIVE = "LIVE"

    @classmethod
    def parse(cls, value: Any) -> "Mode":
        if isinstance(value, cls):
            return value
        if value is None:
            raise ValueError("MODE is required; unknown/empty MODE is rejected")
        text = str(value).strip().upper()
        try:
            return cls(text)
        except ValueError as exc:
            allowed = ", ".join(m.value for m in cls)
            raise ValueError(
                f"Invalid MODE={value!r}; allowed: {allowed}. "
                "Refusing silent coerce to LIVE."
            ) from exc

    @property
    def is_live(self) -> bool:
        return self in (Mode.LIVE_TINY, Mode.LIVE)


class CapitalState(BaseModel):
    """Immutable snapshot of capital allocation (INR)."""

    model_config = {"frozen": True}

    total_capital: float = Field(..., gt=0)
    trading_capital: float = Field(..., gt=0)
    protected_floor: float = Field(..., gt=0)
    floor_buffer: float = Field(..., ge=0)

    @property
    def operational_floor(self) -> float:
        return float(self.protected_floor) + float(self.floor_buffer)

    @model_validator(mode="after")
    def _capital_invariants(self) -> "CapitalState":
        # TOTAL covers protected reserve; trading slice must not invade it.
        if self.total_capital + 1e-9 < self.protected_floor:
            raise ValueError(
                "TOTAL_CAPITAL must be >= PROTECTED_FLOOR "
                f"({self.total_capital} < {self.protected_floor})"
            )
        max_trading = self.total_capital - self.protected_floor
        if self.trading_capital > max_trading + 1e-6:
            raise ValueError(
                "TRADING_CAPITAL must be <= TOTAL_CAPITAL - PROTECTED_FLOOR "
                f"({self.trading_capital} > {max_trading}); "
                "protected reserve must not be intentionally deployed"
            )
        return self


class SystemFlags(BaseModel):
    """Control-plane flags that gate live execution (fail-closed defaults)."""

    model_config = {"frozen": True}

    mode: Mode = Mode.PAPER
    enable_live_orders: bool = False
    kill_engaged: bool = False
    capital_protection: bool = False
    emergency_stop: bool = False
    safe_mode: bool = False
    human_ack_resume: bool = False

    @property
    def live_execution_permitted_by_flags(self) -> bool:
        """Pure flag check - still subject to validator.live_orders_allowed."""
        if self.mode not in (Mode.LIVE_TINY, Mode.LIVE):
            return False
        if not self.enable_live_orders:
            return False
        if self.kill_engaged or self.capital_protection:
            return False
        if self.emergency_stop or self.safe_mode:
            return False
        return True


class RiskLimitsConfig(BaseModel):
    """Risk limit knobs loaded from settings / capital.yaml."""

    model_config = {"frozen": True}

    max_risk_per_trade: float = Field(0.005, gt=0)
    max_daily_loss: float = Field(0.02, gt=0)
    max_weekly_loss: float = Field(0.05, gt=0)
    max_total_drawdown: float = Field(0.10, gt=0)
    max_open_positions: int = Field(2, ge=1)
    max_total_exposure: float = Field(0.50, gt=0, le=1.0)
    min_rr_after_costs: float = Field(1.5, gt=0)
    signal_score_threshold: float = Field(70.0, ge=0)
    max_consecutive_losses: int = Field(3, ge=1)
    min_net_edge_r: float = Field(0.2, ge=0)
    reject_min_order_overrisk: bool = True


class CapitalConfig(BaseModel):
    """Typed capital.yaml document."""

    model_config = {"frozen": True}

    total_capital: float = Field(1000.0, gt=0)
    trading_capital: float = Field(500.0, gt=0)
    protected_floor: float = Field(500.0, gt=0)
    floor_buffer: float = Field(25.0, ge=0)
    risk: RiskLimitsConfig = Field(default_factory=RiskLimitsConfig)

    @property
    def operational_floor(self) -> float:
        return float(self.protected_floor) + float(self.floor_buffer)

    @model_validator(mode="after")
    def _invariants(self) -> "CapitalConfig":
        CapitalState(
            total_capital=self.total_capital,
            trading_capital=self.trading_capital,
            protected_floor=self.protected_floor,
            floor_buffer=self.floor_buffer,
        )
        return self

    def to_capital_state(self) -> CapitalState:
        return CapitalState(
            total_capital=self.total_capital,
            trading_capital=self.trading_capital,
            protected_floor=self.protected_floor,
            floor_buffer=self.floor_buffer,
        )


def parse_strict_bool(value: Any, *, field_name: str = "bool") -> bool:
    """Parse bool fail-closed: unknown/ambiguous values raise ValueError."""
    if isinstance(value, bool):
        return value
    if value is None:
        raise ValueError(f"{field_name}: null is invalid; use true/false")
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    s = str(value).strip().lower()
    if s in {"1", "true", "yes", "on"}:
        return True
    if s in {"0", "false", "no", "off"}:
        return False
    raise ValueError(
        f"{field_name}: invalid boolean {value!r}; "
        "expected true/false/1/0/yes/no/on/off"
    )
