"""SSE hub / status - no hanging stream reads in unit tests."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from trading_bot.dashboard.realtime import EventHub


def test_hub_publish_subscribe() -> None:
    hub = EventHub()
    sid, q = hub.subscribe()
    hub.publish("health", {"ok": True})

    async def _get():
        return await asyncio.wait_for(q.get(), timeout=1)

    msg = asyncio.run(_get())
    assert msg["type"] == "health"
    assert msg["payload"]["ok"] is True
    hub.unsubscribe(sid)
    assert hub.subscriber_count == 0


def test_hub_stream_hello_then_cancel() -> None:
    hub = EventHub()

    async def _run() -> str:
        gen = hub.stream(heartbeat_sec=30)
        first = await gen.__anext__()
        await gen.aclose()
        return first

    first = asyncio.run(_run())
    assert "connected" in first
    assert "data:" in first


def test_events_status_endpoint(client: TestClient, auth_headers: dict, hub: EventHub) -> None:
    hub.publish("ping", {})
    r = client.get("/api/v1/events/status", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["sequence"] >= 1
    assert body["last_event_at"]


def test_events_requires_auth(client: TestClient) -> None:
    r = client.get("/api/v1/events")
    assert r.status_code == 401
