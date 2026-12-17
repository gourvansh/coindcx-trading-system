"""System states - Phase 1 enum from architecture spec."""

from __future__ import annotations

from enum import Enum


class SystemState(str, Enum):
    """Orchestrator / dashboard system states."""

    STARTING = "STARTING"
    DATA_SYNC = "DATA_SYNC"
    ANALYZING = "ANALYZING"
    WAITING = "WAITING"
    ENTERING = "ENTERING"
    MANAGING = "MANAGING"
    EXITING = "EXITING"
    SAFE_MODE = "SAFE_MODE"
    CAPITAL_PROTECTION = "CAPITAL_PROTECTION"
    EMERGENCY_STOP = "EMERGENCY_STOP"
    RECONCILING = "RECONCILING"
    HALTED = "HALTED"


# States that must block new live risk / new entries
BLOCKING_STATES: frozenset[SystemState] = frozenset(
    {
        SystemState.SAFE_MODE,
        SystemState.CAPITAL_PROTECTION,
        SystemState.EMERGENCY_STOP,
        SystemState.HALTED,
        SystemState.RECONCILING,
        SystemState.STARTING,
    }
)

# Terminal / locked states that require human_ack to leave
HUMAN_ACK_REQUIRED_STATES: frozenset[SystemState] = frozenset(
    {
        SystemState.CAPITAL_PROTECTION,
        SystemState.EMERGENCY_STOP,
        SystemState.HALTED,
    }
)

# States that imply active trading lifecycle (Phase 1 FSM never enables live)
TRADING_LIFECYCLE_STATES: frozenset[SystemState] = frozenset(
    {
        SystemState.ENTERING,
        SystemState.MANAGING,
        SystemState.EXITING,
    }
)
