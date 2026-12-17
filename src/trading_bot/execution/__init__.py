"""execution package - Phase 9 paper + Phase 13 gated live + Phase 14 shadow + Phase 15 tiny-live."""

from trading_bot.execution.broker_factory import (
    build_broker,
    build_live_broker,
    build_paper_broker,
    build_shadow_broker,
    select_broker_kind,
)
from trading_bot.execution.live_authorization import (
    AUTHORIZE_CONFIRMATION,
    LiveAuthError,
    LiveAuthState,
    LiveAuthorization,
)
from trading_bot.execution.tiny_live_checklist import (
    TINY_LIVE_CONFIRMATION,
    TinyLiveChecklist,
    TinyLiveChecklistError,
    all_items_acked,
)
from trading_bot.execution.tiny_live_limits import TinyLiveLimits, TinyLiveUsage
from trading_bot.execution.live_broker import CoinDCXLiveBroker, LiveBroker, get_live_broker
from trading_bot.execution.mock_exchange import MockExchange, MockScenario
from trading_bot.execution.paper_broker import PaperBroker, PaperBrokerConfig
from trading_bot.execution.shadow_broker import ShadowBroker, ShadowBrokerConfig
from trading_bot.execution.shadow_engine import (
    ShadowEngine,
    build_intended_order,
    compare_shadow,
    estimate_would_fill,
)
from trading_bot.execution.shadow_models import (
    IntendedOrder,
    MarketSnapshot,
    ShadowComparison,
    ShadowDailySummary,
    ShadowReport,
    WouldFillEstimate,
)
from trading_bot.execution.validator import (
    ExecutionValidationError,
    ExecutionValidator,
    LiveTradingDisabledError,
    assert_no_live_orders_in_paper,
    live_orders_allowed,
)

__all__ = [
    "AUTHORIZE_CONFIRMATION",
    "TINY_LIVE_CONFIRMATION",
    "CoinDCXLiveBroker",
    "ExecutionValidationError",
    "ExecutionValidator",
    "IntendedOrder",
    "LiveAuthError",
    "LiveAuthState",
    "LiveAuthorization",
    "LiveBroker",
    "LiveTradingDisabledError",
    "MarketSnapshot",
    "MockExchange",
    "MockScenario",
    "PaperBroker",
    "PaperBrokerConfig",
    "ShadowBroker",
    "ShadowBrokerConfig",
    "ShadowComparison",
    "ShadowDailySummary",
    "ShadowEngine",
    "ShadowReport",
    "TinyLiveChecklist",
    "TinyLiveChecklistError",
    "TinyLiveLimits",
    "TinyLiveUsage",
    "all_items_acked",
    "WouldFillEstimate",
    "assert_no_live_orders_in_paper",
    "build_broker",
    "build_intended_order",
    "build_live_broker",
    "build_paper_broker",
    "build_shadow_broker",
    "compare_shadow",
    "estimate_would_fill",
    "get_live_broker",
    "live_orders_allowed",
    "select_broker_kind",
]
