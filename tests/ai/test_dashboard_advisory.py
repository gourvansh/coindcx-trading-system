"""Dashboard AI advisory panel - read-only, distinct from risk, no control."""

from __future__ import annotations

from trading_bot.ai.client import FakeLLMClient
from trading_bot.ai.service import AdvisoryService
from trading_bot.dashboard.api import create_app
from trading_bot.dashboard.state import DashboardBackends, StateAggregator


def test_ai_advisory_endpoint_readonly(client_factory=None):
    from fastapi.testclient import TestClient
    from tests.dashboard.conftest import auth_headers  # may be fixture-only

    llm = FakeLLMClient()
    svc = AdvisoryService(client=llm)
    llm.enqueue({
        "authoritative_facts": {},
        "calculated_facts": {},
        "ai_observations": {"summary": "panel"},
        "uncertainty": [],
        "evidence_refs": [],
        "confidence": 0.5,
        "explanation": "advisory panel",
    })
    svc.explain_signal({"symbol": "BTCINR"}, market={"last_price": 1.0})
    backends = DashboardBackends(advisory_service=svc)
    app = create_app(backends=backends, mount_static=False)
    # Use empty auth if tests allow; otherwise skip auth by matching conftest
    from trading_bot.dashboard.auth import DashboardAuthConfig
    # recreate with known token
    auth = DashboardAuthConfig(auth_token="t", control_token="c")
    app = create_app(backends=backends, auth_config=auth, mount_static=False)
    tc = TestClient(app)
    r = tc.get("/api/v1/ai/advisory", headers={"Authorization": "Bearer t"})
    assert r.status_code == 200
    body = r.json()
    assert body["panel"] == "AI_ADVISORY"
    assert body["authority"] == "ADVISORY_ONLY"
    assert body["can_execute"] is False
    assert body["can_trigger_emergency_stop"] is False
    assert body["can_modify_risk"] is False
    assert body.get("distinct_from") == "RISK_DECISION"


def test_ai_mutation_routes_forbidden():
    from fastapi.testclient import TestClient
    from trading_bot.dashboard.auth import DashboardAuthConfig

    auth = DashboardAuthConfig(auth_token="t", control_token="c")
    app = create_app(backends=DashboardBackends(), auth_config=auth, mount_static=False)
    tc = TestClient(app)
    headers = {"Authorization": "Bearer t", "X-Control-Token": "c"}
    for path in ("/api/v1/ai/execute", "/api/v1/ai/override-risk", "/api/v1/ai/clear-kill"):
        r = tc.post(path, headers=headers, json={})
        assert r.status_code in (404, 405)
