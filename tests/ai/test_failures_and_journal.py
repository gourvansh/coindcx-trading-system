"""Failure modes + journal sanitization."""

from __future__ import annotations

from trading_bot.ai.client import FakeLLMClient, LLMRateLimited, LLMTimeout, LLMUnavailable
from trading_bot.ai.contracts import AI_ADVISORY_UNAVAILABLE, ValidationStatus
from trading_bot.ai.service import AdvisoryService
from trading_bot.dashboard.secrets import assert_no_secrets


def test_malformed_json_failure(fake_llm, advisory_service):
    fake_llm.enqueue("not-json{{{")
    adv = advisory_service.explain_signal({"symbol": "X"})
    assert adv.success is False
    assert adv.validation_status in (
        ValidationStatus.MALFORMED_JSON,
        ValidationStatus.UNAVAILABLE,
    )


def test_rate_limit_failure(fake_llm, advisory_service):
    fake_llm.enqueue(LLMRateLimited())
    adv = advisory_service.market_summary(market={"last_price": 1.0})
    assert adv.success is False
    assert adv.failure_code == AI_ADVISORY_UNAVAILABLE
    assert adv.validation_status is ValidationStatus.RATE_LIMITED


def test_unavailable_failure():
    svc = AdvisoryService(client=FakeLLMClient())
    svc.client.enqueue(LLMUnavailable())
    adv = svc.anomaly_notes(market={"last_price": 1.0})
    assert adv.success is False


def test_journal_records_and_redacts_secrets(advisory_service, fake_llm):
    fake_llm.enqueue({
        "authoritative_facts": {"market": {"last_price": 1.0}},
        "calculated_facts": {},
        "ai_observations": {"summary": "ok"},
        "uncertainty": [],
        "evidence_refs": [],
        "confidence": 0.5,
        "explanation": "ok",
    })
    adv = advisory_service.explain_signal(
        {"symbol": "BTCINR"},
        market={"last_price": 1.0, "api_secret": "SHOULD_NOT_APPEAR"},
    )
    assert len(advisory_service.journal) >= 1
    row = advisory_service.journal.latest()
    assert row["advisory_id"] == adv.advisory_id
    assert_no_secrets(row)
    assert "SHOULD_NOT_APPEAR" not in str(row)


def test_timeout_maps_to_unavailable_code(fake_llm, advisory_service):
    fake_llm.enqueue(LLMTimeout())
    adv = advisory_service.operator_qa("what is exposure?", facts={"portfolio": {"exposure": 0}})
    assert adv.failure_code == AI_ADVISORY_UNAVAILABLE
