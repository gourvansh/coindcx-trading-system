"""CapitalService - Phase 1 wrapper over ProtectedFloorState for FSM/risk."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from trading_bot.risk.capital_floor import ProtectedFloorState, default_floor_state

if TYPE_CHECKING:
    from config.settings import Settings
    from trading_bot.types import CapitalState


@dataclass(slots=True)
class CapitalService:
    """Operational capital floor checks used by the control plane."""

    floor: ProtectedFloorState

    @classmethod
    def from_settings(cls, settings: "Settings") -> "CapitalService":
        return cls(
            floor=ProtectedFloorState(
                protected_floor=float(settings.PROTECTED_FLOOR),
                floor_buffer=float(settings.FLOOR_BUFFER),
            )
        )

    @classmethod
    def from_capital_state(cls, state: "CapitalState") -> "CapitalService":
        return cls(
            floor=ProtectedFloorState(
                protected_floor=float(state.protected_floor),
                floor_buffer=float(state.floor_buffer),
            )
        )

    @classmethod
    def default(cls) -> "CapitalService":
        return cls(floor=default_floor_state())

    @property
    def protected_floor(self) -> float:
        return float(self.floor.protected_floor)

    @property
    def floor_buffer(self) -> float:
        return float(self.floor.floor_buffer)

    @property
    def operational_floor(self) -> float:
        """operational_floor = protected + buffer."""
        return self.floor.operational_floor

    def should_enter_capital_protection(self, equity: float) -> bool:
        return self.floor.should_enter_capital_protection(equity)

    def would_breach_protected_floor(self, equity: float, estimated_loss: float) -> bool:
        return self.floor.would_breach_floor(equity, estimated_loss)
