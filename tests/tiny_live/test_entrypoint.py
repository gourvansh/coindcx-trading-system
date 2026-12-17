"""Phase 15 entrypoint behaviour - defaults OK; LIVE locked; LIVE_TINY boot loud."""

from __future__ import annotations

import pytest


def test_main_paper_defaults_ok(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setenv("MODE", "PAPER")
    monkeypatch.setenv("ENABLE_LIVE_ORDERS", "false")
    monkeypatch.delenv("ALLOW_FULL_LIVE", raising=False)
    from config.settings import get_settings

    get_settings.cache_clear()
    from trading_bot.main import main

    code = main([])
    out = capsys.readouterr().out
    assert code == 0
    assert "Phase 15" in out
    assert "PAPER" in out
    assert "DISABLED" in out
    get_settings.cache_clear()


def test_main_refuses_live_without_allow_full(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MODE", "LIVE")
    monkeypatch.setenv("ENABLE_LIVE_ORDERS", "true")
    monkeypatch.setenv("ALLOW_FULL_LIVE", "false")
    from config.settings import get_settings

    get_settings.cache_clear()
    from trading_bot.main import main

    assert main([]) == 2
    get_settings.cache_clear()


def test_main_refuses_live_tiny_without_enable(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MODE", "LIVE_TINY")
    monkeypatch.setenv("ENABLE_LIVE_ORDERS", "false")
    from config.settings import get_settings

    get_settings.cache_clear()
    from trading_bot.main import main

    assert main([]) == 2
    get_settings.cache_clear()


def test_main_allows_live_tiny_boot_loud(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setenv("MODE", "LIVE_TINY")
    monkeypatch.setenv("ENABLE_LIVE_ORDERS", "true")
    monkeypatch.setenv("LIVE_EXECUTION_ENV", "mock_test")
    monkeypatch.setenv("ALLOW_FULL_LIVE", "false")
    from config.settings import get_settings

    get_settings.cache_clear()
    from trading_bot.main import main

    code = main([])
    captured = capsys.readouterr()
    assert code == 0
    assert "Phase 15" in captured.out
    assert "LIVE_TINY" in captured.out
    assert "checklist" in captured.out.lower() or "CHECKLIST" in captured.out.upper() or "WARNING" in captured.out
    get_settings.cache_clear()


def test_main_does_not_auto_authorize(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setenv("MODE", "LIVE_TINY")
    monkeypatch.setenv("ENABLE_LIVE_ORDERS", "true")
    monkeypatch.setenv("LIVE_EXECUTION_ENV", "mock_test")
    from config.settings import get_settings

    get_settings.cache_clear()
    from trading_bot.main import main

    main([])
    out = capsys.readouterr().out
    assert "NOT auto" in out or "not auto" in out.lower() or "ARMED-FOR-BOOT" in out
    get_settings.cache_clear()
