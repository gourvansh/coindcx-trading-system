"""Tiny-live go-live checklist - fail-closed, restart/TTL safe."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from trading_bot.execution.tiny_live_checklist import (
    TINY_LIVE_CONFIRMATION,
    ChecklistState,
    TinyLiveChecklist,
    TinyLiveChecklistError,
    all_items_acked,
)


def test_incomplete_blocks_valid():
    cl = TinyLiveChecklist()
    ev = cl.evaluate_checklist(items={"mode_live_tiny": True})
    assert ev.complete is False
    assert cl.is_checklist_valid() is False
    assert len(ev.missing) > 0


def test_wrong_confirmation_blocks():
    cl = TinyLiveChecklist()
    with pytest.raises(TinyLiveChecklistError, match="confirmation"):
        cl.acknowledge_checklist(
            operator_id="operator_alice",
            confirmation="I_AUTHORIZE_LIVE_TRADING",  # wrong phrase (live-auth)
            items=all_items_acked(True),
            live_execution_env="mock_test",
            authenticated=True,
        )
    assert cl.is_checklist_valid() is False


def test_ai_operator_blocked():
    cl = TinyLiveChecklist()
    for bad in ("ai", "learning", "strategy", "startup", "system"):
        with pytest.raises(TinyLiveChecklistError):
            cl.acknowledge_checklist(
                operator_id=bad,
                confirmation=TINY_LIVE_CONFIRMATION,
                items=all_items_acked(True),
                live_execution_env="mock_test",
                authenticated=True,
            )


def test_happy_path_valid():
    cl = TinyLiveChecklist(ttl_hours=8.0)
    ev = cl.acknowledge_checklist(
        operator_id="operator_alice",
        confirmation=TINY_LIVE_CONFIRMATION,
        items=all_items_acked(True),
        live_execution_env="mock_test",
        authenticated=True,
    )
    assert ev.complete is True
    assert cl.is_checklist_valid() is True
    assert cl.state is ChecklistState.VALID


def test_ttl_expiry_blocks(monkeypatch):
    cl = TinyLiveChecklist(ttl_hours=1.0)
    cl.acknowledge_checklist(
        operator_id="operator_alice",
        confirmation=TINY_LIVE_CONFIRMATION,
        items=all_items_acked(True),
        live_execution_env="mac",
        authenticated=True,
        ttl_hours=1.0,
    )
    assert cl.is_valid is True
    # Force expiry
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    cl.expires_at = past
    assert cl.is_checklist_valid() is False
    assert cl.state is ChecklistState.EXPIRED


def test_restart_invalidates_valid(tmp_path: Path):
    path = tmp_path / "checklist.json"
    cl = TinyLiveChecklist(ttl_hours=8.0)
    cl.acknowledge_checklist(
        operator_id="operator_alice",
        confirmation=TINY_LIVE_CONFIRMATION,
        items=all_items_acked(True),
        live_execution_env="vps",
        authenticated=True,
    )
    cl.save(path)
    loaded = TinyLiveChecklist.load(path, on_process_start=True)
    assert loaded.state is ChecklistState.EXPIRED
    assert loaded.is_checklist_valid() is False


def test_missing_item_blocks_ack():
    cl = TinyLiveChecklist()
    items = all_items_acked(True)
    del items["floor_ack"]
    with pytest.raises(TinyLiveChecklistError, match="floor_ack"):
        cl.acknowledge_checklist(
            operator_id="operator_alice",
            confirmation=TINY_LIVE_CONFIRMATION,
            items=items,
            live_execution_env="mock_test",
            authenticated=True,
        )
