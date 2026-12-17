"""AI advisory package - Phase 11.

Read-only structured opinion. Never execution authority.
AI cannot approve/reject trades, place orders, mutate risk, or clear kill.
"""

from __future__ import annotations

from trading_bot.ai.client import (
    FakeLLMClient,
    LLMClient,
    LLMError,
    LLMRateLimited,
    LLMRequest,
    LLMResponse,
    LLMTimeout,
    LLMUnavailable,
    NullLLMClient,
    build_llm_client_from_env as build_llm_client_from_env,
    real_provider_enabled as real_provider_enabled,
)
from trading_bot.ai.context import (
    AIContext,
    ContextBuilder,
    fence_untrusted,
    sanitize_mapping,
    sanitize_value as sanitize_value,
)
from trading_bot.ai.contracts import (
    AI_ADVISORY_UNAVAILABLE,
    DATA_UNAVAILABLE,
    AIAdvisory,
    AdvisoryType,
    ContextRef as ContextRef,
    SafetyClassification,
    ValidationStatus,
)
from trading_bot.ai.decision_engine import RiskAuthority, ai_may_mutate_risk, build_advisory_service, observe_risk_decision
from trading_bot.ai.grounding import (
    GroundingError,
    extract_advisory_fields,
    parse_structured_json,
    validate_against_context,
)
from trading_bot.ai.journal import AdvisoryJournalRecord as AdvisoryJournalRecord, InMemoryAdvisoryJournal
from trading_bot.ai.service import AdvisoryService
from trading_bot.ai.tools import (
    ALLOWED_TOOLS,
    FORBIDDEN_TOOLS,
    ReadOnlyToolRegistry,
    ToolError,
    build_default_registry,
)

__all__ = [
    "AI_ADVISORY_UNAVAILABLE",
    "DATA_UNAVAILABLE",
    "AIAdvisory",
    "AIContext",
    "AdvisoryJournalRecord",
    "AdvisoryService",
    "AdvisoryType",
    "ALLOWED_TOOLS",
    "ContextBuilder",
    "ContextRef",
    "FORBIDDEN_TOOLS",
    "FakeLLMClient",
    "GroundingError",
    "InMemoryAdvisoryJournal",
    "LLMClient",
    "LLMError",
    "LLMRateLimited",
    "LLMRequest",
    "LLMResponse",
    "LLMTimeout",
    "LLMUnavailable",
    "NullLLMClient",
    "ReadOnlyToolRegistry",
    "RiskAuthority",
    "SafetyClassification",
    "ToolError",
    "ValidationStatus",
    "ai_may_mutate_risk",
    "build_advisory_service",
    "build_default_registry",
    "build_llm_client_from_env",
    "extract_advisory_fields",
    "fence_untrusted",
    "observe_risk_decision",
    "parse_structured_json",
    "real_provider_enabled",
    "sanitize_mapping",
    "sanitize_value",
    "validate_against_context",
]
