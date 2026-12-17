"""Phase 11 AI decision-engine facade - advisory only.

Re-exports risk authority guards and wires AdvisoryService as a
non-authoritative observer. AI never sits between SIGNAL↔RISK or
RISK↔EXEC. Outages must not block the deterministic path.
"""

from __future__ import annotations

from typing import Any

from trading_bot.ai.client import FakeLLMClient, LLMClient, NullLLMClient, build_llm_client_from_env
from trading_bot.ai.contracts import AIAdvisory
from trading_bot.ai.journal import InMemoryAdvisoryJournal
from trading_bot.ai.service import AdvisoryService
from trading_bot.risk.authority import RiskAuthority, ai_may_mutate_risk
from trading_bot.risk.decision import RiskDecision

__all__ = [
    "RiskAuthority",
    "ai_may_mutate_risk",
    "AdvisoryService",
    "build_advisory_service",
    "observe_risk_decision",
]


def build_advisory_service(
    client: LLMClient | None = None,
    *,
    enabled: bool = True,
    journal: InMemoryAdvisoryJournal | None = None,
) -> AdvisoryService:
    """Construct an advisory service. Defaults to Fake/Null from env (no network)."""
    if client is None:
        client = build_llm_client_from_env()
    return AdvisoryService(client=client, enabled=enabled, journal=journal)


def observe_risk_decision(
    service: AdvisoryService | None,
    candidate: Any,
    decision: RiskDecision,
    **kwargs: Any,
) -> tuple[RiskDecision, AIAdvisory | None]:
    """Attach an advisory observation without altering RiskDecision."""
    assert ai_may_mutate_risk() is False
    if service is None:
        return decision, None
    try:
        return service.observe_decision(candidate, decision, **kwargs)
    except Exception:
        return decision, None
