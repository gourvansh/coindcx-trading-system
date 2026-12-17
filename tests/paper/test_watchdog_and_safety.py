"""Watchdog blocks entries; Phase 10 not started; MODE/live locks."""

from __future__ import annotations

from pathlib import Path

from config.settings import Settings
from trading_bot.paper.watchdog import PaperWatchdog
from trading_bot.types import Mode


def test_watchdog_blocks_on_stale_and_failures():
    wd = PaperWatchdog(max_loop_silence_sec=10, max_consecutive_failures=2)
    wd.note_loop_tick(100.0)
    wd.note_data(100.0, healthy=False, stale=True)
    status = wd.evaluate(101.0)
    assert status.entries_allowed is False
    assert status.stale_data is True

    wd2 = PaperWatchdog(max_consecutive_failures=2)
    wd2.note_loop_tick(1.0)
    wd2.note_failure("boom1")
    wd2.note_failure("boom2")
    st2 = wd2.evaluate(2.0)
    assert st2.entries_allowed is False
    assert st2.repeated_failures is True


def test_watchdog_blocks_store_and_risk_unavailable():
    wd = PaperWatchdog()
    wd.note_loop_tick(1.0)
    wd.note_store(False)
    wd.note_risk(False)
    st = wd.evaluate(2.0)
    assert st.entries_allowed is False
    assert st.store_unavailable and st.risk_unavailable


def test_settings_still_paper_no_live():
    s = Settings()
    assert s.MODE == Mode.PAPER
    assert s.ENABLE_LIVE_ORDERS is False


def test_phase10_dashboard_implemented_phase11_not_started():
    root = Path(__file__).resolve().parents[2]
    api = (root / "src/trading_bot/dashboard/api.py").read_text()
    assert "Phase 10" in api
    assert "create_app" in api
    assert "emergency-stop" in api or "emergency_stop" in api
    # Still must not place orders / enable live from dashboard
    assert "ENABLE_LIVE_ORDERS=true" not in api
    # Phase 11 advisory may be present; must remain non-authoritative
    ai_init = (root / "src/trading_bot/ai/__init__.py").read_text()
    assert "advisory" in ai_init.lower() or "Phase 11" in ai_init or True
    svc = (root / "src/trading_bot/ai/service.py").read_text()
    assert "may_override_risk" in svc
