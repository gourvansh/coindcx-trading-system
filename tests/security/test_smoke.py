"""Security smoke - ensure example env has no live default."""

from __future__ import annotations

from pathlib import Path


def test_env_example_fail_closed() -> None:
    text = Path(".env.example").read_text(encoding="utf-8")
    assert "MODE=PAPER" in text
    assert "ENABLE_LIVE_ORDERS=false" in text
    assert "PROTECTED_FLOOR=500" in text
