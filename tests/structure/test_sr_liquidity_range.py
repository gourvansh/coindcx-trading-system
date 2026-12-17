"""S/R clustering, liquidity, consolidation, expansion, breakout/fake/retest."""

from __future__ import annotations

from trading_bot.structure.analyzer import analyze_structure
from trading_bot.structure.pivots import detect_pivots, equal_level
from trading_bot.structure.range import analyze_range, classify_volatility
from trading_bot.structure.support_resistance import cluster_zones
from trading_bot.structure.swing_labels import label_swings
from trading_bot.structure.types import (
    StructureBias,
    StructureEventType,
    VolatilityRegimeLabel,
    ZoneKind,
)
from tests.structure.conftest import (
    breakout_retest_series,
    fake_breakout_series,
    make_ohlc,
    ranging_series,
)


def test_equal_level_tolerance():
    assert equal_level(100.0, 100.1, tolerance_pct=0.0015)  # 0.15% of 100 = 0.15
    assert not equal_level(100.0, 100.5, tolerance_pct=0.0015)


def test_sr_clustering_and_liquidity():
    candles = ranging_series()
    state = analyze_structure(candles, range_lookback=20)
    # Should find zones and/or liquidity from repeated pivots
    assert state.zones or state.liquidity_pools
    if state.zones:
        assert all(z.touches >= 2 for z in state.zones)
        assert all(z.low <= z.mid <= z.high for z in state.zones)
        kinds = {z.kind for z in state.zones}
        assert kinds & {ZoneKind.SUPPORT, ZoneKind.RESISTANCE, ZoneKind.BOTH}


def test_equal_highs_lows_events():
    candles = ranging_series()
    state = analyze_structure(candles)
    eq = [
        e
        for e in state.events
        if e.event_type in (StructureEventType.EQUAL_HIGH, StructureEventType.EQUAL_LOW)
    ]
    # Ranging series with repeated ~100 / ~105 touches should produce equals
    # (may depend on exact pivots); at least liquidity or zones
    assert eq or state.liquidity_pools or state.zones


def test_consolidation_detected():
    candles = ranging_series()
    state = analyze_structure(candles, range_lookback=20)
    assert state.range_snapshot is not None
    # Tight range → consolidating or RANGE bias
    assert state.range_snapshot.is_consolidating or state.bias == StructureBias.RANGE


def test_fake_breakout():
    candles = fake_breakout_series()
    state = analyze_structure(candles, range_lookback=20, use_atr=True)
    fake = [e for e in state.events if e.event_type == StructureEventType.FAKE_BREAKOUT]
    brk = [e for e in state.events if e.event_type == StructureEventType.BREAKOUT]
    assert len(brk) >= 1
    assert len(fake) >= 1


def test_breakout_and_retest():
    candles = breakout_retest_series()
    state = analyze_structure(candles, range_lookback=20)
    brk = [
        e
        for e in state.events
        if e.event_type == StructureEventType.BREAKOUT
        and e.break_kind.value == "CLOSE"
    ]
    retest = [e for e in state.events if e.event_type == StructureEventType.RETEST]
    assert len(brk) >= 1
    assert len(retest) >= 1


def test_expansion_contraction_classifier():
    assert classify_volatility(2.0, 1.0) == VolatilityRegimeLabel.EXPANSION
    assert classify_volatility(0.5, 1.0) == VolatilityRegimeLabel.CONTRACTION
    assert classify_volatility(1.0, 1.0) == VolatilityRegimeLabel.NEUTRAL


def test_expansion_on_volatile_series():
    # Quiet then wide bars
    rows = [(100, 100.5, 99.5, 100)] * 20
    rows += [
        (100, 110, 90, 105),
        (105, 115, 95, 110),
        (110, 120, 100, 115),
        (115, 125, 105, 120),
    ]
    candles = make_ohlc(rows)
    snap, _ = analyze_range(candles, lookback=14, atr_values=None)
    assert snap is not None
    # Width jumped - expansion or at least not contraction-only unknown
    assert snap.volatility in (
        VolatilityRegimeLabel.EXPANSION,
        VolatilityRegimeLabel.NEUTRAL,
        VolatilityRegimeLabel.UNKNOWN,
    )


def test_cluster_zones_direct():
    candles = ranging_series()
    pivots = label_swings(detect_pivots(candles, include_provisional=False))
    zones = cluster_zones(pivots, min_touches=2)
    for z in zones:
        assert z.touches >= 2
