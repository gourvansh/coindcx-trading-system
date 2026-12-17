"""Deterministic configuration fingerprinting (Phase 12).

Same inputs → same fingerprint when data/config identical.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


LEARNING_ENGINE_VERSION = "12.0.0"


def _canon(obj: Any) -> Any:
    if isinstance(obj, Mapping):
        return {str(k): _canon(obj[k]) for k in sorted(obj, key=lambda x: str(x))}
    if isinstance(obj, (list, tuple)):
        return [_canon(x) for x in obj]
    if isinstance(obj, float):
        # Stable float repr avoids -0.0 / tiny drift surprises in keys
        return float(f"{obj:.12g}")
    return obj


def fingerprint_payload(payload: Mapping[str, Any]) -> str:
    """SHA-256 hex (16 chars) over canonical JSON."""
    blob = json.dumps(_canon(dict(payload)), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True, slots=True)
class ConfigurationFingerprint:
    """Fingerprint inputs for a learning experiment / candidate."""

    strategy_version: str
    parameters: Mapping[str, Any] = field(default_factory=dict)
    indicators: Mapping[str, Any] = field(default_factory=dict)
    regime_cfg: Mapping[str, Any] = field(default_factory=dict)
    risk_cfg: Mapping[str, Any] = field(default_factory=dict)
    fee_slippage_model: Mapping[str, Any] = field(default_factory=dict)
    data_range: Mapping[str, Any] = field(default_factory=dict)
    symbols: tuple[str, ...] = ()
    timeframe: str = ""
    engine_version: str = LEARNING_ENGINE_VERSION
    extra: Mapping[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {
            "strategy_version": self.strategy_version,
            "parameters": dict(self.parameters),
            "indicators": dict(self.indicators),
            "regime_cfg": dict(self.regime_cfg),
            "risk_cfg": dict(self.risk_cfg),
            "fee_slippage_model": dict(self.fee_slippage_model),
            "data_range": dict(self.data_range),
            "symbols": list(self.symbols),
            "timeframe": self.timeframe,
            "engine_version": self.engine_version,
            "extra": dict(self.extra),
        }

    def digest(self) -> str:
        return fingerprint_payload(self.to_payload())

    def to_dict(self) -> dict[str, Any]:
        d = self.to_payload()
        d["digest"] = self.digest()
        return d

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "ConfigurationFingerprint":
        symbols = data.get("symbols") or ()
        if isinstance(symbols, str):
            symbols = (symbols,)
        return cls(
            strategy_version=str(data.get("strategy_version") or ""),
            parameters=dict(data.get("parameters") or {}),
            indicators=dict(data.get("indicators") or {}),
            regime_cfg=dict(data.get("regime_cfg") or {}),
            risk_cfg=dict(data.get("risk_cfg") or {}),
            fee_slippage_model=dict(data.get("fee_slippage_model") or {}),
            data_range=dict(data.get("data_range") or {}),
            symbols=tuple(str(s) for s in symbols),
            timeframe=str(data.get("timeframe") or ""),
            engine_version=str(data.get("engine_version") or LEARNING_ENGINE_VERSION),
            extra=dict(data.get("extra") or {}),
        )


__all__ = [
    "LEARNING_ENGINE_VERSION",
    "ConfigurationFingerprint",
    "fingerprint_payload",
]
