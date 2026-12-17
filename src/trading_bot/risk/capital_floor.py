"""Protected capital floor - Phase 0 pure implementation.

operational_floor = protected_floor + floor_buffer

Rules:
- Equity at/below operational floor → capital protection.
- A trade whose estimated loss would leave equity <= protected_floor → reject.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ProtectedFloorState:
    """Immutable capital floor parameters and checks."""

    protected_floor: float
    floor_buffer: float

    def __post_init__(self) -> None:
        if self.protected_floor < 0:
            raise ValueError("protected_floor must be >= 0")
        if self.floor_buffer < 0:
            raise ValueError("floor_buffer must be >= 0")

    @property
    def operational_floor(self) -> float:
        """Floor at which capital protection engages (protected + buffer)."""
        return float(self.protected_floor) + float(self.floor_buffer)

    def would_breach_floor(self, equity: float, estimated_loss: float) -> bool:
        """Return True if post-trade equity would be <= protected_floor.

        estimated_loss should be >= 0 (loss magnitude). Negative values are
        treated as zero loss for breach checks (gains do not reduce equity).
        """
        loss = max(0.0, float(estimated_loss))
        post_equity = float(equity) - loss
        return post_equity <= float(self.protected_floor)

    def should_enter_capital_protection(self, equity: float) -> bool:
        """Return True if equity is at or below the operational floor."""
        return float(equity) <= self.operational_floor


def default_floor_state(
    protected_floor: float = 500.0,
    floor_buffer: float = 25.0,
) -> ProtectedFloorState:
    """Factory matching project capital defaults."""
    return ProtectedFloorState(
        protected_floor=protected_floor,
        floor_buffer=floor_buffer,
    )
