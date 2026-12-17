"""Candle store, ingest (mocked source), synthetic aggregation."""

from __future__ import annotations

from dataclasses import dataclass, field

from trading_bot.data.candles import (
    Candle,
    CandleIngestor,
    CandleStore,
    aggregate_ohlcv,
    synthesize_and_store,
)


@dataclass
class MockMarketData:
    """In-memory get_candles source - no network."""

    payloads: dict[tuple[str, str], list[dict]] = field(default_factory=dict)
    calls: list[tuple[str, str]] = field(default_factory=list)

    def get_candles(self, pair, interval, *, start_time=None, end_time=None, limit=None):
        self.calls.append((pair, interval))
        rows = list(self.payloads.get((pair, interval), []))
        if limit is not None:
            rows = rows[-int(limit) :]
        return rows


def _bar(ts: int, o=100.0, h=110.0, l=90.0, c=105.0, v=1.0) -> dict:
    return {"time": ts, "open": o, "high": h, "low": l, "close": c, "volume": v}


def test_ingest_multi_pair_multi_tf() -> None:
    now = 1_700_000_000_000
    mock = MockMarketData(
        payloads={
            ("B-BTC_INR", "1m"): [_bar(now - 60_000), _bar(now)],
            ("B-BTC_INR", "15m"): [_bar(now)],
            ("B-ETH_INR", "1m"): [_bar(now, o=200, h=210, l=190, c=205)],
            ("B-ETH_INR", "5m"): [_bar(now, o=200, h=210, l=190, c=205)],
        }
    )
    store = CandleStore()
    ingestor = CandleIngestor(source=mock, store=store)
    results = ingestor.ingest_many(
        ["B-BTC_INR", "B-ETH_INR"], ["1m", "15m", "5m"], limit=10
    )
    assert results[("B-BTC_INR", "1m")].accepted == 2
    assert results[("B-ETH_INR", "1m")].accepted == 1
    assert store.get_latest("B-BTC_INR", "1m") is not None
    assert store.get_latest("B-ETH_INR", "5m") is not None
    assert set(store.list_pairs()) == {"B-BTC_INR", "B-ETH_INR"}
    hist = store.get_history("B-BTC_INR", "1m", limit=1)
    assert len(hist) == 1
    assert hist[0].open_time == now
    assert ingestor.last_success is not None
    assert ingestor.last_error is None
    # No accidental network - only mock calls
    assert len(mock.calls) >= 4


def test_ingest_skips_bad_rows() -> None:
    mock = MockMarketData(
        payloads={
            ("B-BTC_INR", "1m"): [
                _bar(1_700_000_000_000),
                {"time": 1_700_000_060_000, "open": 1, "high": 0.5, "low": 2, "close": 1, "volume": 1},
                _bar(1_700_000_120_000),
            ]
        }
    )
    store = CandleStore()
    ingestor = CandleIngestor(source=mock, store=store)
    result = ingestor.ingest("B-BTC_INR", "1m")
    assert result.accepted == 2
    assert result.rejected == 1
    assert ingestor.last_error is not None


def test_synthetic_aggregation_marks_source() -> None:
    # Align to 3m bucket boundary (180_000 ms)
    base = (1_700_000_000_000 // 180_000) * 180_000
    # three 1m bars → one 3m synthetic
    ones = [
        Candle("B-BTC_INR", "1m", base, 100, 110, 90, 105, 1.0, source="native"),
        Candle("B-BTC_INR", "1m", base + 60_000, 105, 112, 104, 108, 2.0, source="native"),
        Candle("B-BTC_INR", "1m", base + 120_000, 108, 115, 107, 111, 3.0, source="native"),
    ]
    synth = aggregate_ohlcv(ones, "3m")
    assert len(synth) == 1
    bar = synth[0]
    assert bar.source == "synthetic"
    assert bar.is_synthetic is True
    assert bar.timeframe == "3m"
    assert bar.open == 100
    assert bar.high == 115
    assert bar.low == 90
    assert bar.close == 111
    assert bar.volume == 6.0
    assert bar.quality_ok is True


def test_synthesize_and_store() -> None:
    store = CandleStore()
    base = 1_700_000_000_000
    for i in range(5):
        store.upsert(
            Candle(
                "B-BTC_INR",
                "1m",
                base + i * 60_000,
                100 + i,
                110 + i,
                90 + i,
                105 + i,
                1.0,
            )
        )
    out = synthesize_and_store(
        store, pair="B-BTC_INR", source_timeframe="1m", target_timeframe="5m"
    )
    assert out
    assert all(c.source == "synthetic" for c in out)
    latest = store.get_latest("B-BTC_INR", "5m")
    assert latest is not None
    assert latest.source == "synthetic"
