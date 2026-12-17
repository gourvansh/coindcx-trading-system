"""Deterministic client order ids + live idempotency store (Phase 9 / 13).

Before retry under uncertainty: query/reconcile. If uncertain → FAIL CLOSED.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping


def candidate_identity(candidate: Any) -> str:
    """Stable identity string for a SignalCandidate (or duck-typed equivalent)."""
    parts = [
        str(getattr(candidate, "symbol", "")),
        str(getattr(candidate, "timeframe", "")),
        str(getattr(candidate, "timestamp", "")),
        str(getattr(candidate, "strategy_name", "")),
        str(getattr(candidate, "strategy_version", "")),
        str(getattr(getattr(candidate, "direction", ""), "value", getattr(candidate, "direction", ""))),
        str(getattr(candidate, "entry_ref", "")),
        str(getattr(candidate, "invalidation_ref", "")),
        str(getattr(candidate, "target_ref", "")),
    ]
    return "|".join(parts)


def paper_client_order_id(
    *,
    symbol: str,
    strategy_name: str,
    strategy_version: str,
    candle_timestamp: int,
    candidate_identity_str: str,
    side: str = "ENTRY",
) -> str:
    """Deterministic paper client order id (hex digest, prefixed)."""
    material = "|".join(
        [
            "PAPER",
            str(symbol),
            str(strategy_name),
            str(strategy_version),
            str(int(candle_timestamp)),
            str(side).upper(),
            str(candidate_identity_str),
        ]
    )
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]
    return f"paper_{digest}"


def live_client_order_id(
    *,
    symbol: str,
    strategy_name: str,
    strategy_version: str,
    candle_timestamp: int,
    candidate_identity_str: str,
    side: str = "ENTRY",
) -> str:
    """Deterministic live client order id (CoinDCX-safe prefix)."""
    material = "|".join(
        [
            "LIVE",
            str(symbol),
            str(strategy_name),
            str(strategy_version),
            str(int(candle_timestamp)),
            str(side).upper(),
            str(candidate_identity_str),
        ]
    )
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:28]
    return f"live_{digest}"


def order_id_from_candidate(candidate: Any, *, side: str = "ENTRY") -> str:
    return paper_client_order_id(
        symbol=str(candidate.symbol),
        strategy_name=str(candidate.strategy_name),
        strategy_version=str(candidate.strategy_version),
        candle_timestamp=int(candidate.timestamp),
        candidate_identity_str=candidate_identity(candidate),
        side=side,
    )


def live_order_id_from_candidate(candidate: Any, *, side: str = "ENTRY") -> str:
    return live_client_order_id(
        symbol=str(candidate.symbol),
        strategy_name=str(candidate.strategy_name),
        strategy_version=str(candidate.strategy_version),
        candle_timestamp=int(candidate.timestamp),
        candidate_identity_str=candidate_identity(candidate),
        side=side,
    )


@dataclass
class IdempotencyStore:
    """Tracks client_order_id → execution outcome. Persistable JSON."""

    executed: dict[str, dict[str, Any]] = field(default_factory=dict)
    uncertain: set[str] = field(default_factory=set)

    def already_executed(self, client_order_id: str) -> bool:
        return str(client_order_id) in self.executed

    def is_uncertain(self, client_order_id: str) -> bool:
        return str(client_order_id) in self.uncertain

    def mark_executed(self, client_order_id: str, record: Mapping[str, Any]) -> None:
        cid = str(client_order_id)
        self.executed[cid] = dict(record)
        self.uncertain.discard(cid)

    def mark_uncertain(self, client_order_id: str) -> None:
        self.uncertain.add(str(client_order_id))

    def clear_uncertain(self, client_order_id: str) -> None:
        self.uncertain.discard(str(client_order_id))

    def get(self, client_order_id: str) -> dict[str, Any] | None:
        return self.executed.get(str(client_order_id))

    def to_dict(self) -> dict[str, Any]:
        return {
            "executed": dict(self.executed),
            "uncertain": sorted(self.uncertain),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "IdempotencyStore":
        store = cls()
        store.executed = {str(k): dict(v) for k, v in (data.get("executed") or {}).items()}
        store.uncertain = set(str(x) for x in (data.get("uncertain") or []))
        return store

    def save(self, path: str | Path) -> None:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, sort_keys=True) + "\n", encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "IdempotencyStore":
        p = Path(path)
        if not p.is_file():
            return cls()
        raw = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("idempotency store must be a JSON object")
        return cls.from_dict(raw)




def shadow_client_order_id(
    *,
    symbol: str,
    strategy_name: str,
    strategy_version: str,
    candle_timestamp: int,
    candidate_identity_str: str,
    side: str = "ENTRY",
) -> str:
    """Deterministic shadow client order id (never sent to exchange)."""
    material = "|".join(
        [
            "SHADOW",
            str(symbol),
            str(strategy_name),
            str(strategy_version),
            str(int(candle_timestamp)),
            str(side).upper(),
            str(candidate_identity_str),
        ]
    )
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:28]
    return f"shadow_{digest}"


def shadow_order_id_from_candidate(candidate: Any, *, side: str = "ENTRY") -> str:
    return shadow_client_order_id(
        symbol=str(candidate.symbol),
        strategy_name=str(getattr(candidate, "strategy_name", getattr(candidate, "strategy", ""))),
        strategy_version=str(getattr(candidate, "strategy_version", getattr(candidate, "version", ""))),
        candle_timestamp=int(getattr(candidate, "timestamp", 0) or 0),
        candidate_identity_str=candidate_identity(candidate),
        side=side,
    )

__all__ = [
    "IdempotencyStore",
    "candidate_identity",
    "live_client_order_id",
    "live_order_id_from_candidate",
    "order_id_from_candidate",
    "paper_client_order_id",
    "shadow_client_order_id",
    "shadow_order_id_from_candidate",
]
