"""Versioning immutability, fingerprints, reproducibility, rollback."""

from __future__ import annotations

import pytest

from trading_bot.learning.fingerprint import ConfigurationFingerprint, fingerprint_payload
from trading_bot.learning.versioning import VersionRegistry


def test_fingerprint_deterministic():
    a = ConfigurationFingerprint(
        strategy_version="breakout@1.0.0",
        parameters={"lookback": 20, "threshold": 0.5},
        indicators={"rsi": 14},
        regime_cfg={"adx_min": 20},
        risk_cfg={"max_risk_per_trade": 0.005},
        fee_slippage_model={"fee": 0.001, "slip": 0.0005},
        data_range={"start": 1, "end": 100},
        symbols=("BTCINR", "ETHINR"),
        timeframe="5m",
    )
    b = ConfigurationFingerprint(
        strategy_version="breakout@1.0.0",
        parameters={"threshold": 0.5, "lookback": 20},  # key order differs
        indicators={"rsi": 14},
        regime_cfg={"adx_min": 20},
        risk_cfg={"max_risk_per_trade": 0.005},
        fee_slippage_model={"fee": 0.001, "slip": 0.0005},
        data_range={"start": 1, "end": 100},
        symbols=("BTCINR", "ETHINR"),
        timeframe="5m",
    )
    assert a.digest() == b.digest()
    assert fingerprint_payload(a.to_payload()) == a.digest()


def test_versions_immutable_and_rollback(tmp_path):
    reg = VersionRegistry(tmp_path / "versions")
    reg.register(
        strategy="breakout",
        version="1.0.0",
        parameters={"lookback": 20},
        code_fingerprint="c1",
        config_fingerprint="f1",
        set_active=True,
    )
    reg.register(
        strategy="breakout",
        version="1.1.0",
        parameters={"lookback": 25},
        code_fingerprint="c2",
        config_fingerprint="f2",
        source_version_id="breakout@1.0.0",
    )
    with pytest.raises(ValueError, match="immutable"):
        reg.register(
            strategy="breakout",
            version="1.0.0",
            parameters={"lookback": 99},
            code_fingerprint="x",
            config_fingerprint="y",
        )
    reg.set_active("breakout", "breakout@1.1.0", reason="test")
    assert reg.active_version("breakout") == "breakout@1.1.0"
    target = reg.rollback("breakout", operator_ack="op")
    assert target == "breakout@1.0.0"
    assert reg.get("breakout@1.1.0") is not None
    with pytest.raises(PermissionError):
        reg.rollback("breakout", operator_ack="")
