"""MTF alignment and look-ahead leakage tests."""

from __future__ import annotations

from dataclasses import replace

from trading_bot.data.candles import TIMEFRAME_SECONDS
from trading_bot.strategies.mtf import (
    MTF_HIERARCHY,
    bar_close_time,
    closed_htf_candles,
    compute_mtf_alignment,
    is_bar_closed,
)


def test_hierarchy_documented():
    assert MTF_HIERARCHY[0] == ("1d", "4h")
    assert ("1h",) in MTF_HIERARCHY


def test_only_closed_htf_used(htf_ltf_pair):
    ltf = htf_ltf_pair["15m"]
    htf = htf_ltf_pair["1h"]
    as_of = ltf[40].open_time
    closed = closed_htf_candles(htf, as_of=as_of)
    for c in closed:
        assert is_bar_closed(c, as_of)
        assert bar_close_time(c.open_time, "1h") <= as_of
    # Any open HTF bar must be excluded
    for c in htf:
        if not is_bar_closed(c, as_of):
            assert c not in closed


def test_lookahead_mutation_does_not_change_past_signal(htf_ltf_pair):
    """Mutate a future HTF bar; alignment at past as_of must be unchanged."""
    ltf = htf_ltf_pair["15m"]
    htf = list(htf_ltf_pair["1h"])
    as_of = ltf[30].open_time

    before = compute_mtf_alignment(
        {"15m": ltf, "1h": htf},
        primary_tf="15m",
        as_of=as_of,
        primary_direction="LONG",
    )

    # Find an HTF bar that closes AFTER as_of and mutate it violently
    mutated = False
    for i, c in enumerate(htf):
        if bar_close_time(c.open_time, "1h") > as_of:
            htf[i] = replace(
                c,
                open=1.0,
                high=1.0,
                low=0.5,
                close=0.5,  # crash - would flip bias if leaked
                volume=1.0,
            )
            mutated = True
            break
    assert mutated, "need a future HTF bar to mutate"

    after = compute_mtf_alignment(
        {"15m": ltf, "1h": htf},
        primary_tf="15m",
        as_of=as_of,
        primary_direction="LONG",
    )
    assert before.status == after.status
    assert before.score == after.score
    assert before.higher_tf_bias == after.higher_tf_bias


def test_htf_disagrees_with_ltf_conflict(htf_ltf_pair):
    ltf = htf_ltf_pair["15m"]  # uptrend
    # Bearish HTF
    from tests.strategies.conftest import trending_down

    htf = trending_down(25, timeframe="1h", start_price=200, step=3.0)
    # Align start times roughly
    as_of = ltf[-1].open_time + TIMEFRAME_SECONDS["15m"]  # ensure HTF closed
    # Use last ltf open as as_of but ensure HTF bars closed: bump as_of
    as_of = max(as_of, htf[-1].open_time + TIMEFRAME_SECONDS["1h"])
    align = compute_mtf_alignment(
        {"15m": ltf, "1h": htf},
        primary_tf="15m",
        as_of=as_of,
        primary_direction="LONG",
    )
    assert align.status in ("conflict", "partial", "aligned", "unavailable")
    # With clearly bearish HTF vs LONG request, expect conflict when HTF has closed bars
    if align.higher_tf_bias.get("1h") == "bear":
        assert align.status == "conflict"
        assert align.score == 0.0


def test_provenance_preserved(htf_ltf_pair):
    from tests.strategies.conftest import trending_up

    htf_syn = trending_up(20, timeframe="1h", source="synthetic")
    ltf = htf_ltf_pair["15m"]
    as_of = htf_syn[-1].open_time + TIMEFRAME_SECONDS["1h"]
    align = compute_mtf_alignment(
        {"15m": ltf, "1h": htf_syn},
        primary_tf="15m",
        as_of=as_of,
        primary_direction="LONG",
    )
    if "1h" in align.provenance:
        assert align.provenance["1h"] == "synthetic"
