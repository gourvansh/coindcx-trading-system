"""Candle types, in-memory store, ingest, and OHLCV aggregation (Phase 3)."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Literal, Mapping, Protocol, Sequence, runtime_checkable

from trading_bot.data.validation import CandleValidationError, validate_candle_schema

CandleSource = Literal["native", "synthetic"]

# Architecture MTF list - store supports any of these.
SUPPORTED_TIMEFRAMES: tuple[str, ...] = (
    "1m",
    "3m",
    "5m",
    "15m",
    "30m",
    "1h",
    "4h",
    "1d",
)

NATIVE_TIMEFRAMES: frozenset[str] = frozenset({"1m", "15m", "1h", "1d"})
SYNTHESIZED_TIMEFRAMES: frozenset[str] = frozenset({"3m", "5m", "30m", "4h"})

TIMEFRAME_SECONDS: dict[str, int] = {
    "1m": 60,
    "3m": 180,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
}


@dataclass(frozen=True, slots=True)
class Candle:
    """Typed OHLCV bar."""

    pair: str
    timeframe: str
    open_time: int
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: CandleSource = "native"
    quality_ok: bool = True

    @property
    def is_synthetic(self) -> bool:
        return self.source == "synthetic"


@runtime_checkable
class MarketDataSource(Protocol):
    """Read-only market data source (e.g. CoinDCXClient.get_candles wrapper)."""

    def get_candles(
        self,
        pair: str,
        interval: str,
        *,
        start_time: int | None = None,
        end_time: int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        ...


class CandleStoreProtocol(Protocol):
    """Optional thin store interface (in-memory implements this)."""

    def upsert(self, candle: Candle) -> None: ...

    def get_latest(self, pair: str, timeframe: str) -> Candle | None: ...

    def get_history(
        self, pair: str, timeframe: str, *, limit: int | None = None
    ) -> list[Candle]: ...

    def list_pairs(self) -> list[str]: ...


def candle_from_raw(
    raw: Mapping[str, Any],
    *,
    pair: str,
    timeframe: str,
    source: CandleSource = "native",
    quality_ok: bool | None = None,
) -> Candle:
    """Validate raw mapping and build a Candle."""
    norm = validate_candle_schema(raw)
    tf = str(timeframe).strip().lower()
    if tf not in SUPPORTED_TIMEFRAMES:
        raise CandleValidationError(
            f"unsupported timeframe {timeframe!r}; "
            f"allowed: {', '.join(SUPPORTED_TIMEFRAMES)}"
        )
    src: CandleSource = source
    q_ok = True if quality_ok is None else bool(quality_ok)
    if src == "synthetic":
        # Synthetic bars are explicitly flagged; quality_ok may be False
        # when aggregation coverage is incomplete.
        if quality_ok is None:
            q_ok = True
    return Candle(
        pair=str(pair),
        timeframe=tf,
        open_time=int(norm["open_time"]),
        open=float(norm["open"]),
        high=float(norm["high"]),
        low=float(norm["low"]),
        close=float(norm["close"]),
        volume=float(norm["volume"]),
        source=src,
        quality_ok=q_ok,
    )


@dataclass
class CandleStore:
    """In-memory multi-pair / multi-timeframe candle store."""

    _bars: dict[tuple[str, str], dict[int, Candle]] = field(default_factory=dict)
    max_bars_per_key: int = 5000

    def upsert(self, candle: Candle) -> None:
        key = (candle.pair, candle.timeframe)
        bucket = self._bars.setdefault(key, {})
        bucket[int(candle.open_time)] = candle
        if len(bucket) > self.max_bars_per_key:
            # Drop oldest timestamps
            for ts in sorted(bucket.keys())[: len(bucket) - self.max_bars_per_key]:
                del bucket[ts]

    def get_latest(self, pair: str, timeframe: str) -> Candle | None:
        bucket = self._bars.get((pair, timeframe))
        if not bucket:
            return None
        latest_ts = max(bucket.keys())
        return bucket[latest_ts]

    def get_history(
        self, pair: str, timeframe: str, *, limit: int | None = None
    ) -> list[Candle]:
        bucket = self._bars.get((pair, timeframe))
        if not bucket:
            return []
        ordered = [bucket[ts] for ts in sorted(bucket.keys())]
        if limit is not None and limit >= 0:
            return ordered[-int(limit) :]
        return ordered

    def list_pairs(self) -> list[str]:
        return sorted({pair for pair, _tf in self._bars.keys()})

    def list_keys(self) -> list[tuple[str, str]]:
        return sorted(self._bars.keys())

    def clear(self) -> None:
        self._bars.clear()


@dataclass(frozen=True, slots=True)
class IngestResult:
    accepted: int
    rejected: int
    stored: tuple[Candle, ...] = ()

    @property
    def ok(self) -> bool:
        return self.accepted > 0 and self.rejected == 0


@dataclass
class CandleIngestor:
    """Fetch → validate → store. Rejects bad rows; tracks last_error / last_success."""

    source: MarketDataSource
    store: CandleStore
    default_source: CandleSource = "native"
    last_error: str | None = None
    last_success: float | None = None  # epoch seconds

    def ingest(
        self,
        pair: str,
        timeframe: str,
        *,
        limit: int | None = None,
        start_time: int | None = None,
        end_time: int | None = None,
        source: CandleSource | None = None,
        quality_ok: bool | None = None,
    ) -> IngestResult:
        src: CandleSource = source or self.default_source
        try:
            rows = self.source.get_candles(
                pair,
                timeframe,
                start_time=start_time,
                end_time=end_time,
                limit=limit,
            )
        except Exception as exc:  # noqa: BLE001 - surface as last_error, fail-closed
            self.last_error = f"fetch_failed:{type(exc).__name__}:{exc}"
            return IngestResult(accepted=0, rejected=0, stored=())

        if not isinstance(rows, list):
            self.last_error = "fetch_failed:payload_not_list"
            return IngestResult(accepted=0, rejected=0, stored=())

        accepted = 0
        rejected = 0
        stored: list[Candle] = []
        for row in rows:
            try:
                if not isinstance(row, Mapping):
                    raise CandleValidationError("candle row must be a mapping")
                candle = candle_from_raw(
                    row,
                    pair=pair,
                    timeframe=timeframe,
                    source=src,
                    quality_ok=quality_ok,
                )
                self.store.upsert(candle)
                stored.append(candle)
                accepted += 1
            except CandleValidationError as exc:
                rejected += 1
                self.last_error = str(exc)

        if accepted > 0:
            self.last_success = time.time()
            if rejected == 0:
                # Clear last_error only on fully clean batch
                self.last_error = None
        elif rejected > 0 and self.last_error is None:
            self.last_error = "all_rows_rejected"

        return IngestResult(
            accepted=accepted,
            rejected=rejected,
            stored=tuple(stored),
        )

    def ingest_many(
        self,
        pairs: Sequence[str],
        timeframes: Sequence[str],
        *,
        limit: int | None = None,
    ) -> dict[tuple[str, str], IngestResult]:
        out: dict[tuple[str, str], IngestResult] = {}
        for pair in pairs:
            for tf in timeframes:
                out[(pair, tf)] = self.ingest(pair, tf, limit=limit)
        return out


def _bucket_start_ms(open_time: int, tf_sec: int) -> int:
    """Align open_time (ms or sec) to target TF bucket start, return same unit."""
    if open_time > 1e12:
        # ms
        bucket_ms = tf_sec * 1000
        return (open_time // bucket_ms) * bucket_ms
    bucket = tf_sec
    return (open_time // bucket) * bucket


def aggregate_ohlcv(
    candles: Sequence[Candle],
    target_timeframe: str,
    *,
    pair: str | None = None,
) -> list[Candle]:
    """Simple OHLCV aggregation into a higher timeframe.

    Resulting bars are always ``source=synthetic`` with ``quality_ok`` True
    only when the bucket has at least one source candle (partial coverage still
    marked quality_ok=True for Phase 3 simplicity; empty buckets omitted).
    Never silently labeled native.
    """
    tf = str(target_timeframe).strip().lower()
    if tf not in TIMEFRAME_SECONDS:
        raise CandleValidationError(f"unknown target timeframe {target_timeframe!r}")
    if not candles:
        return []

    tf_sec = TIMEFRAME_SECONDS[tf]
    pair_name = pair or candles[0].pair
    buckets: dict[int, list[Candle]] = {}
    for c in sorted(candles, key=lambda x: x.open_time):
        start = _bucket_start_ms(int(c.open_time), tf_sec)
        buckets.setdefault(start, []).append(c)

    out: list[Candle] = []
    for start in sorted(buckets.keys()):
        group = buckets[start]
        first, last = group[0], group[-1]
        out.append(
            Candle(
                pair=pair_name,
                timeframe=tf,
                open_time=int(start),
                open=float(first.open),
                high=max(float(c.high) for c in group),
                low=min(float(c.low) for c in group),
                close=float(last.close),
                volume=sum(float(c.volume) for c in group),
                source="synthetic",
                quality_ok=True,
            )
        )
    return out


def synthesize_and_store(
    store: CandleStore,
    *,
    pair: str,
    source_timeframe: str,
    target_timeframe: str,
    limit: int | None = None,
) -> list[Candle]:
    """Aggregate lower-TF history into synthetic higher-TF and upsert."""
    history = store.get_history(pair, source_timeframe, limit=limit)
    synthetic = aggregate_ohlcv(history, target_timeframe, pair=pair)
    for c in synthetic:
        store.upsert(c)
    return synthetic


__all__ = [
    "SUPPORTED_TIMEFRAMES",
    "NATIVE_TIMEFRAMES",
    "SYNTHESIZED_TIMEFRAMES",
    "TIMEFRAME_SECONDS",
    "Candle",
    "CandleSource",
    "CandleStore",
    "CandleStoreProtocol",
    "CandleIngestor",
    "IngestResult",
    "MarketDataSource",
    "aggregate_ohlcv",
    "candle_from_raw",
    "synthesize_and_store",
]
