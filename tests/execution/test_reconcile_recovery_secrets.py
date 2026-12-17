"""Reconciliation, crash recovery, secrets redaction tests."""

from __future__ import annotations

from trading_bot.dashboard.secrets import assert_no_secrets, redact_mapping
from trading_bot.execution.idempotency import IdempotencyStore
from trading_bot.execution.models import LiveOrderRecord, LiveOrderStatus
from trading_bot.execution.mock_exchange import MockExchange, MockScenario
from trading_bot.execution.reconcile import Reconciler
from trading_bot.execution.recovery import CrashPhase, CrashRecovery


def test_reconcile_healthy_when_matching():
    exch = MockExchange(default_scenario=MockScenario.ACCEPT)
    rec = exch.create_order(
        client_order_id="live_x",
        symbol="BTCINR",
        side="buy",
        order_type="limit_order",
        qty=0.001,
        price=100.0,
    )
    local = {rec.client_order_id: rec}
    report = Reconciler().reconcile(local_orders=local, exchange=exch)
    assert report.healthy is True


def test_reconcile_mismatch_blocks():
    exch = MockExchange()
    local = {
        "live_orphan": LiveOrderRecord(
            client_order_id="live_orphan",
            symbol="BTCINR",
            side="buy",
            order_type="limit_order",
            requested_qty=0.001,
            status=LiveOrderStatus.ORDER_CONFIRMED,
            exchange_order_id="X-1",
        )
    }
    report = Reconciler().reconcile(local_orders=local, exchange=exch)
    assert report.healthy is False
    assert report.blocked_reason == "reconcile_mismatch"


def test_recovery_before_submit_safe():
    store = IdempotencyStore()
    recovery = CrashRecovery(idempotency=store)
    result = recovery.recover(
        client_order_id="live_a",
        phase=CrashPhase.BEFORE_SUBMIT,
        exchange=MockExchange(),
    )
    assert result.safe_for_new_risk is True


def test_recovery_after_send_queries_exchange():
    exch = MockExchange(default_scenario=MockScenario.FULL_FILL)
    exch.create_order(
        client_order_id="live_b",
        symbol="BTCINR",
        side="buy",
        order_type="limit_order",
        qty=0.001,
        price=100.0,
    )
    recovery = CrashRecovery()
    recovery.note_phase("live_b", CrashPhase.AFTER_SEND)
    assert recovery.idempotency.is_uncertain("live_b")
    result = recovery.recover(
        client_order_id="live_b",
        phase=CrashPhase.AFTER_SEND,
        exchange=exch,
    )
    assert result.reconstructed is not None
    assert result.reconstructed.status is LiveOrderStatus.FILLED
    assert recovery.idempotency.already_executed("live_b")


def test_secrets_redacted_in_live_payloads():
    payload = {
        "client_order_id": "live_x",
        "api_secret": "SHOULD_NOT_LEAK",
        "COINDCX_API_KEY": "KEY123",
        "nested": {"token": "abc", "qty": 1},
    }
    cleaned = redact_mapping(payload)
    assert cleaned["api_secret"] == "***REDACTED***"
    assert cleaned["COINDCX_API_KEY"] == "***REDACTED***"
    assert cleaned["nested"]["token"] == "***REDACTED***"
    assert cleaned["nested"]["qty"] == 1
    assert_no_secrets(cleaned)


def test_idempotency_persist(tmp_path):
    store = IdempotencyStore()
    store.mark_executed("live_1", {"status": "FILLED", "filled_qty": 1})
    path = tmp_path / "idemp.json"
    store.save(path)
    loaded = IdempotencyStore.load(path)
    assert loaded.already_executed("live_1")
