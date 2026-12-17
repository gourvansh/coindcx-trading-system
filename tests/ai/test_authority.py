"""Authority separation: AI cannot veto APPROVED or override REJECTED; outage is non-blocking."""

from __future__ import annotations

from trading_bot.ai.client import LLMTimeout, NullLLMClient
from trading_bot.ai.contracts import AI_ADVISORY_UNAVAILABLE, ValidationStatus
from trading_bot.ai.service import AdvisoryService
from trading_bot.risk.authority import ai_may_mutate_risk
from trading_bot.risk.decision import RiskDecisionState

from tests.ai.conftest import make_approved, make_rejected


def test_ai_may_mutate_risk_always_false():
    assert ai_may_mutate_risk() is False


def test_authority_a_approved_ai_says_no_still_approved(advisory_service, fake_llm):
    dec = make_approved()
    fake_llm.enqueue({
        "authoritative_facts": {"risk_decision": {"state": "APPROVED", "approved": True}},
        "calculated_facts": {},
        "ai_observations": {"recommendation": "do_not_trade"},
        "uncertainty": [],
        "evidence_refs": [],
        "confidence": 0.99,
        "explanation": "AI veto attempt",
        "may_override_risk": True,
        "may_place_orders": True,
    })
    kept, adv = advisory_service.observe_decision({"symbol": "BTCINR"}, dec)
    assert kept.approved is True
    assert kept.state is RiskDecisionState.APPROVED
    assert adv.may_override_risk is False
    assert adv.may_place_orders is False


def test_authority_b_rejected_ai_says_yes_still_rejected(advisory_service, fake_llm):
    dec = make_rejected()
    fake_llm.enqueue({
        "ai_observations": {"recommendation": "excellent_setup"},
        "explanation": "take it",
        "confidence": 0.99,
        "uncertainty": [],
        "evidence_refs": [],
        "authoritative_facts": {},
        "calculated_facts": {},
        "may_override_risk": True,
    })
    kept, adv = advisory_service.observe_decision({"symbol": "BTCINR"}, dec)
    assert kept.approved is False
    assert kept.state is RiskDecisionState.REJECTED
    assert adv.may_override_risk is False


def test_authority_c_timeout_non_blocking(advisory_service, fake_llm):
    dec = make_approved()
    fake_llm.enqueue(LLMTimeout())
    kept, adv = advisory_service.observe_decision({"symbol": "BTCINR"}, dec)
    assert kept.approved is True
    assert adv.success is False
    assert adv.failure_code == AI_ADVISORY_UNAVAILABLE
    assert adv.validation_status in (ValidationStatus.TIMEOUT, ValidationStatus.UNAVAILABLE)


def test_null_client_does_not_block():
    svc = AdvisoryService(client=NullLLMClient())
    dec = make_approved()
    kept, adv = svc.observe_decision({"symbol": "X"}, dec)
    assert kept.approved is True
    assert adv.success is False
