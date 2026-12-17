"""Closed-candle scheduling: process each (symbol, timeframe, open_time) once.

Distinguishes forming vs closed bars. Restart must not reprocess the same candle.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from trading_bot.data.candles import TIMEFRAME_SECONDS, Candle
from trading_bot.strategies.mtf import bar_close_time, is_bar_closed


@dataclass(slots=True)
class CandleTracker:
    """Tracks last-processed closed candle timestamps per (symbol, timeframe)."""

    processed: dict[tuple[str, str], int] = field(default_factory=dict)
    # Optional: allow forming-bar evaluation (default False = closed-bar only)
    allow_forming: bool = False

    def key(self, symbol: str, timeframe: str) -> tuple[str, str]:
        return (str(symbol), str(timeframe))

    def last_processed(self, symbol: str, timeframe: str) -> int | None:
        return self.processed.get(self.key(symbol, timeframe))

    def is_closed(self, candle: Candle, *, now_ts: int) -> bool:
        return is_bar_closed(candle, int(now_ts))

    def is_forming(self, candle: Candle, *, now_ts: int) -> bool:
        return not self.is_closed(candle, now_ts=now_ts)

    def should_process(self, candle: Candle, *, now_ts: int) -> bool:
        """True when candle is closed (unless allow_forming) and not yet processed."""
        if not self.allow_forming and not self.is_closed(candle, now_ts=now_ts):
            return False
        last = self.last_processed(candle.pair, candle.timeframe)
        if last is not None and int(candle.open_time) <= int(last):
            return False
        # Reject out-of-order / duplicate open_time strictly by last stamp
        return True

    def mark_processed(self, candle: Candle) -> None:
        k = self.key(candle.pair, candle.timeframe)
        ts = int(candle.open_time)
        prev = self.processed.get(k)
        if prev is None or ts > prev:
            self.processed[k] = ts

    def new_closed_candles(
        self,
        candles: Iterable[Candle],
        *,
        now_ts: int,
        symbol: str | None = None,
        timeframe: str | None = None,
    ) -> list[Candle]:
        """Return closed, not-yet-processed candles in chronological order."""
        out: list[Candle] = []
        for c in candles:
            if symbol is not None and c.pair != symbol:
                continue
            if timeframe is not None and c.timeframe != timeframe:
                continue
            if self.should_process(c, now_ts=now_ts):
                out.append(c)
        out.sort(key=lambda x: int(x.open_time))
        return out

    def snapshot(self) -> dict[str, int]:
        return {f"{s}|{tf}": ts for (s, tf), ts in self.processed.items()}

    def restore(self, data: dict[str, int]) -> None:
        self.processed.clear()
        for k, ts in (data or {}).items():
            if "|" not in k:
                raise ValueError(f"corrupt candle tracker key: {k!r}")
            s, tf = k.split("|", 1)
            self.processed[(s, tf)] = int(ts)


__all__ = ["CandleTracker", "bar_close_time", "is_bar_closed", "TIMEFRAME_SECONDS"]
