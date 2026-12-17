"""Paper runtime watchdog (Phase 9).

Detects stale data, stalled loop, DB/store unavailable, corrupted state,
repeated failures, risk engine unavailable → block new entries.
Never disables safety to keep running.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping


@dataclass(slots=True)
class WatchdogStatus:
    entries_allowed: bool = True
    reasons: tuple[str, ...] = ()
    stale_data: bool = False
    loop_stalled: bool = False
    store_unavailable: bool = False
    state_corrupt: bool = False
    repeated_failures: bool = False
    risk_unavailable: bool = False


@dataclass(slots=True)
class PaperWatchdog:
    """Fail-closed health monitor for the paper loop."""

    max_loop_silence_sec: float = 120.0
    max_consecutive_failures: int = 3
    consecutive_failures: int = 0
    last_loop_ts: float | None = None
    last_data_ts: float | None = None
    store_ok: bool = True
    state_corrupt: bool = False
    risk_ok: bool = True
    market_data_healthy: bool = True
    stale: bool = False
    _block_reasons: list[str] = field(default_factory=list)

    def note_loop_tick(self, now_ts: float) -> None:
        self.last_loop_ts = float(now_ts)
        self.consecutive_failures = 0

    def note_data(self, now_ts: float, *, healthy: bool, stale: bool) -> None:
        self.last_data_ts = float(now_ts)
        self.market_data_healthy = bool(healthy)
        self.stale = bool(stale)

    def note_failure(self, reason: str) -> None:
        self.consecutive_failures += 1
        self._block_reasons.append(str(reason))

    def note_store(self, ok: bool) -> None:
        self.store_ok = bool(ok)

    def note_state_corrupt(self, corrupt: bool) -> None:
        self.state_corrupt = bool(corrupt)

    def note_risk(self, ok: bool) -> None:
        self.risk_ok = bool(ok)

    def evaluate(self, now_ts: float) -> WatchdogStatus:
        reasons: list[str] = []
        stale_data = (not self.market_data_healthy) or self.stale
        if stale_data:
            reasons.append("stale_or_unhealthy_market_data")

        loop_stalled = False
        if self.last_loop_ts is not None:
            if float(now_ts) - float(self.last_loop_ts) > float(self.max_loop_silence_sec):
                loop_stalled = True
                reasons.append("loop_stalled")

        store_unavailable = not self.store_ok
        if store_unavailable:
            reasons.append("store_unavailable")

        state_corrupt = self.state_corrupt
        if state_corrupt:
            reasons.append("state_corrupt")

        repeated = self.consecutive_failures >= int(self.max_consecutive_failures)
        if repeated:
            reasons.append("repeated_failures")

        risk_unavailable = not self.risk_ok
        if risk_unavailable:
            reasons.append("risk_engine_unavailable")

        reasons.extend(self._block_reasons[-5:])
        # Deduplicate while preserving order
        seen: set[str] = set()
        uniq: list[str] = []
        for r in reasons:
            if r not in seen:
                seen.add(r)
                uniq.append(r)

        entries_allowed = not uniq  # any reason → block
        return WatchdogStatus(
            entries_allowed=entries_allowed,
            reasons=tuple(uniq),
            stale_data=stale_data,
            loop_stalled=loop_stalled,
            store_unavailable=store_unavailable,
            state_corrupt=state_corrupt,
            repeated_failures=repeated,
            risk_unavailable=risk_unavailable,
        )


__all__ = ["PaperWatchdog", "WatchdogStatus"]
