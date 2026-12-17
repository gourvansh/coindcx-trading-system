"""risk package - Phase 1 safety primitives + Phase 7 Risk Engine."""

from trading_bot.risk.authority import RiskAuthority, ai_may_mutate_risk
from trading_bot.risk.capital_floor import ProtectedFloorState, default_floor_state
from trading_bot.risk.capital_service import CapitalService
from trading_bot.risk.costs import DEFAULT_COST_MODEL, CostModel
from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState
from trading_bot.risk.engine import RiskEngine, RiskEngineConfig
from trading_bot.risk.gate import RiskGate, TradeApprovalResult
from trading_bot.risk.journal import InMemoryRiskJournal, RiskEvent
from trading_bot.risk.kill_switch import KillSwitch, KillSwitchClearError
from trading_bot.risk.limits import (
    DEFAULT_MAX_CONSECUTIVE_LOSSES,
    should_pause_after_consecutive_losses,
)
from trading_bot.risk.reservation import ExposureReservationBook
from trading_bot.risk.sizing import (
    meets_exchange_min_without_overrisk,
    modeled_risk_for_qty,
    notional_for_qty,
    passes_min_net_edge,
    qty_from_risk,
    reject_if_min_order_overrisk,
    risk_amount_from_equity,
    stop_distance,
)
from trading_bot.risk.state import (
    CapitalRuntimeState,
    ControlFlags,
    DataQualityState,
    MarketConstraints,
    OpenPosition,
    PortfolioState,
)

__all__ = [
    "ProtectedFloorState",
    "default_floor_state",
    "CapitalService",
    "KillSwitch",
    "KillSwitchClearError",
    "RiskGate",
    "TradeApprovalResult",
    "RiskAuthority",
    "ai_may_mutate_risk",
    "DEFAULT_MAX_CONSECUTIVE_LOSSES",
    "should_pause_after_consecutive_losses",
    "meets_exchange_min_without_overrisk",
    "reject_if_min_order_overrisk",
    "passes_min_net_edge",
    "qty_from_risk",
    "risk_amount_from_equity",
    "modeled_risk_for_qty",
    "notional_for_qty",
    "stop_distance",
    "CostModel",
    "DEFAULT_COST_MODEL",
    "RejectionCode",
    "RiskDecision",
    "RiskDecisionState",
    "RiskEngine",
    "RiskEngineConfig",
    "InMemoryRiskJournal",
    "RiskEvent",
    "ExposureReservationBook",
    "CapitalRuntimeState",
    "ControlFlags",
    "DataQualityState",
    "MarketConstraints",
    "OpenPosition",
    "PortfolioState",
]
