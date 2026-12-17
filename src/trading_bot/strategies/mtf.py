"""Multi-timeframe alignment helpers (Phase 6).

Hierarchy: 1d/4h → 1h → 15m/5m → 1m/3m
Only higher-TF candles that are *closed* at the lower-TF timestamp are used.
Provenance (native|synthetic) is preserved and never relabeled.

Look-ahead rule: mutating any HTF bar that closes after ``as_of`` must not
change alignment computed at ``as_of``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Mapping, Sequence

from trading_bot.data.candles import TIMEFRAME_SECONDS, Candle

AlignmentStatus = Literal["aligned", "partial", "conflict", "unavailable"]

# Rank: higher number = higher TF
TF_RANK: dict[str, int] = {
    "1m": 1,
    "3m": 2,
    "5m": 3,
    "15m": 4,
    "30m": 5,
    "1h": 6,
    "4h": 7,
    "1d": 8,
}

# Macro → intermediate → structure → entry
MTF_HIERARCHY: tuple[tuple[str, ...], ...] = (
    ("1d", "4h"),
    ("1h",),
    ("15m", "5m"),
    ("1m", "3m"),
)


@dataclass(frozen=True, slots=True)
class MTFAlignment:
    status: AlignmentStatus
    score: float  # 0..10
    primary_tf: str
    as_of: int
    higher_tf_bias: Mapping[str, str]
    evidence: Mapping[str, object]
    provenance: Mapping[str, str]

    def as_dict(self) -> dict[str, object]:
        return {
            "alignment": self.status,
            "status": self.status,
            "score": self.score,
            "mtf_score": self.score,
            "primary_tf": self.primary_tf,
            "as_of": self.as_of,
            "higher_tf_bias": dict(self.higher_tf_bias),
            "evidence": dict(self.evidence),
            "provenance": dict(self.provenance),
        }


def bar_close_time(open_time: int, timeframe: str) -> int:
    """Exclusive close epoch for a bar (open_time + duration)."""
    sec = TIMEFRAME_SECONDS.get(timeframe)
    if sec is None:
        raise ValueError(f"unknown timeframe: {timeframe!r}")
    return int(open_time) + int(sec)


def is_bar_closed(candle: Candle, as_of: int) -> bool:
    """True when the candle's period has fully elapsed at ``as_of``."""
    return bar_close_time(candle.open_time, candle.timeframe) <= int(as_of)


def closed_htf_candles(
    candles: Sequence[Candle],
    *,
    as_of: int,
) -> list[Candle]:
    """Return HTF candles closed at or before ``as_of`` (no look-ahead)."""
    return [c for c in candles if is_bar_closed(c, as_of)]


def latest_closed(
    candles: Sequence[Candle],
    *,
    as_of: int,
) -> Candle | None:
    closed = closed_htf_candles(candles, as_of=as_of)
    if not closed:
        return None
    return closed[-1]


def _simple_bias(candles: Sequence[Candle], lookback: int = 5) -> str:
    """Crude closed-bar bias: rising/falling closes. Not a trade signal."""
    if len(candles) < lookback:
        return "unknown"
    window = candles[-lookback:]
    first = float(window[0].close)
    last = float(window[-1].close)
    if first <= 0:
        return "unknown"
    chg = (last - first) / first
    if chg > 0.002:
        return "bull"
    if chg < -0.002:
        return "bear"
    return "range"


def compute_mtf_alignment(
    candles_by_tf: Mapping[str, Sequence[Candle]],
    *,
    primary_tf: str,
    as_of: int,
    primary_direction: str | None = None,
) -> MTFAlignment:
    """Align higher TFs to ``as_of`` using only closed bars.

    ``primary_direction`` is optional 'LONG'/'SHORT'/'bull'/'bear' for conflict checks.
    """
    primary_rank = TF_RANK.get(primary_tf, 0)
    biases: dict[str, str] = {}
    provenance: dict[str, str] = {}
    evidence: dict[str, object] = {}

    wanted_dir = None
    if primary_direction:
        d = primary_direction.upper()
        if d in ("LONG", "BULL"):
            wanted_dir = "bull"
        elif d in ("SHORT", "BEAR"):
            wanted_dir = "bear"

    higher_tfs = [
        tf
        for tf, rank in TF_RANK.items()
        if rank > primary_rank and tf in candles_by_tf
    ]
    higher_tfs.sort(key=lambda t: TF_RANK[t])

    if not higher_tfs:
        return MTFAlignment(
            status="unavailable",
            score=0.0,
            primary_tf=primary_tf,
            as_of=int(as_of),
            higher_tf_bias={},
            evidence={"reason": "no_higher_tf"},
            provenance={},
        )

    agree = 0
    disagree = 0
    available = 0
    for tf in higher_tfs:
        series = candles_by_tf.get(tf) or ()
        closed = closed_htf_candles(series, as_of=as_of)
        if not closed:
            evidence[tf] = "no_closed_bars"
            continue
        last = closed[-1]
        provenance[tf] = last.source
        bias = _simple_bias(closed)
        biases[tf] = bias
        evidence[tf] = {
            "bias": bias,
            "last_open_time": last.open_time,
            "close_time": bar_close_time(last.open_time, tf),
            "source": last.source,
            "closed_count": len(closed),
        }
        available += 1
        if wanted_dir is None:
            continue
        if bias == wanted_dir:
            agree += 1
        elif bias in ("bull", "bear") and bias != wanted_dir:
            disagree += 1
        # range = neutral

    if available == 0:
        status: AlignmentStatus = "unavailable"
        score = 0.0
    elif wanted_dir is None:
        # structural availability only
        status = "partial"
        score = 5.0
    elif disagree > 0 and agree == 0:
        status = "conflict"
        score = 0.0
    elif disagree > 0 and agree > 0:
        status = "partial"
        score = 5.0
    elif agree > 0 and disagree == 0:
        status = "aligned"
        score = 10.0 if agree >= max(1, available // 2) else 7.0
    else:
        status = "partial"
        score = 4.0

    return MTFAlignment(
        status=status,
        score=float(score),
        primary_tf=primary_tf,
        as_of=int(as_of),
        higher_tf_bias=biases,
        evidence=evidence,
        provenance=provenance,
    )


__all__ = [
    "MTF_HIERARCHY",
    "TF_RANK",
    "MTFAlignment",
    "bar_close_time",
    "closed_htf_candles",
    "compute_mtf_alignment",
    "is_bar_closed",
    "latest_closed",
]
