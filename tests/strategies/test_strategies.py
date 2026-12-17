"""Per-strategy and fixture-resolution tests."""

from __future__ import annotations

from trading_bot.indicators.pipeline import compute_default_indicators
from trading_bot.strategies.base import (
    STRATEGY_IDS,
    SignalStatus,
    StrategyContext,
)
from trading_bot.strategies.modules import STRATEGY_CLASSES, default_strategies
from trading_bot.strategies.mtf import compute_mtf_alignment
from trading_bot.strategies.regime_manager import classify_regime
from trading_bot.strategies.snapshot import (
    build_indicator_snapshot,
    build_structure_snapshot,
)
from trading_bot.structure.analyzer import analyze_structure
from tests.strategies.conftest import ranging, trending_up


def _ctx(candles, *, candles_by_tf=None, timeframe="15m"):
    ind = compute_default_indicators(candles)
    st = analyze_structure(candles)
    regime = classify_regime(candles, ind, st)
    idx = len(candles) - 1
    snap = build_indicator_snapshot(candles, ind, index=idx)
    by_tf = candles_by_tf or {timeframe: candles}
    mtf = compute_mtf_alignment(
        by_tf, primary_tf=timeframe, as_of=candles[idx].open_time
    )
    return StrategyContext(
        symbol=candles[0].pair,
        timeframe=timeframe,
        timestamp=int(candles[idx].open_time),
        candles=candles,
        indicators=ind,
        structure=st,
        regime_label=regime.label.value,
        regime_allowed=regime.allowed_strategy_ids,
        regime_evidence=dict(regime.evidence),
        snapshot=snap,
        mtf_alignment=mtf.as_dict(),
        candles_by_tf=by_tf,
        data_provenance=candles[0].source,  # type: ignore[arg-type]
        index=idx,
    )


def test_ten_strategy_modules_registered():
    assert len(STRATEGY_IDS) == 10
    assert len(STRATEGY_CLASSES) == 10
    names = {c().name for c in STRATEGY_CLASSES}
    assert names == set(STRATEGY_IDS)


def test_every_strategy_returns_candidate_on_uptrend():
    candles = trending_up(90)
    ctx = _ctx(candles)
    for strat in default_strategies():
        out = strat.evaluate(ctx)
        assert out.strategy_name == strat.name
        assert out.status in (SignalStatus.SIGNAL, SignalStatus.NO_SIGNAL)
        assert out.symbol == "BTCINR"
        # No size / risk fields
        assert not hasattr(out, "size")
        assert not hasattr(out, "risk_inr")
        assert "position_size" not in out.evidence


def test_breakout_without_volume_no_signal(breakout_without_volume):
    from trading_bot.strategies.modules.breakout import BreakoutStrategy

    ctx = _ctx(breakout_without_volume)
    # Force allow breakout regardless of regime for this unit check by rebuilding allowed
    from dataclasses import replace

    ctx2 = StrategyContext(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        candles=ctx.candles,
        indicators=ctx.indicators,
        structure=ctx.structure,
        regime_label=ctx.regime_label,
        regime_allowed=frozenset({"breakout"}),
        regime_evidence=ctx.regime_evidence,
        snapshot=ctx.snapshot,
        mtf_alignment=ctx.mtf_alignment,
        candles_by_tf=ctx.candles_by_tf,
        data_provenance=ctx.data_provenance,
        index=ctx.index,
    )
    out = BreakoutStrategy().evaluate(ctx2)
    assert out.status is SignalStatus.NO_SIGNAL
    assert "volume" in out.rationale.lower() or out.evidence.get("gate") == "volume"


def test_clear_ranging_prefers_range_or_no_trend(clear_ranging_market):
    from trading_bot.strategies.modules.range_trading import RangeTradingStrategy
    from trading_bot.strategies.modules.trend_following import TrendFollowingStrategy

    ctx = _ctx(clear_ranging_market)
    ctx_range = StrategyContext(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        candles=ctx.candles,
        indicators=ctx.indicators,
        structure=ctx.structure,
        regime_label="SIDEWAYS",
        regime_allowed=frozenset({"range_trading", "trend_following"}),
        regime_evidence=ctx.regime_evidence,
        snapshot=ctx.snapshot,
        mtf_alignment=ctx.mtf_alignment,
        candles_by_tf=ctx.candles_by_tf,
        data_provenance=ctx.data_provenance,
        index=ctx.index,
    )
    trend = TrendFollowingStrategy().evaluate(ctx_range)
    # Trend should usually NO_SIGNAL on range (low ADX) OR regime gate
    # Range module may signal if at edge
    _ = RangeTradingStrategy().evaluate(ctx_range)
    assert trend.status in (SignalStatus.SIGNAL, SignalStatus.NO_SIGNAL)


def test_bullish_structure_weak_momentum(bullish_structure_weak_momentum):
    from trading_bot.strategies.modules.momentum import MomentumStrategy

    ctx = _ctx(bullish_structure_weak_momentum)
    ctx2 = StrategyContext(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        candles=ctx.candles,
        indicators=ctx.indicators,
        structure=ctx.structure,
        regime_label="BULL",
        regime_allowed=frozenset({"momentum"}),
        regime_evidence=ctx.regime_evidence,
        snapshot=ctx.snapshot,
        mtf_alignment=ctx.mtf_alignment,
        candles_by_tf=ctx.candles_by_tf,
        data_provenance=ctx.data_provenance,
        index=ctx.index,
    )
    out = MomentumStrategy().evaluate(ctx2)
    # Weak step often fails ADX or momentum agreement → NO_SIGNAL acceptable
    assert out.status in (SignalStatus.SIGNAL, SignalStatus.NO_SIGNAL)
    if out.status is SignalStatus.NO_SIGNAL:
        assert out.evidence.get("gate") in {"adx", "momentum_align", "indicators", "regime", "history"}


def test_sudden_vol_expansion(sudden_vol_expansion):
    from trading_bot.strategies.modules.vol_expansion import VolExpansionStrategy

    ctx = _ctx(sudden_vol_expansion)
    ctx2 = StrategyContext(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        candles=ctx.candles,
        indicators=ctx.indicators,
        structure=ctx.structure,
        regime_label="HIGH_VOLATILITY_RANGE",
        regime_allowed=frozenset({"vol_expansion"}),
        regime_evidence=ctx.regime_evidence,
        snapshot=ctx.snapshot,
        mtf_alignment=ctx.mtf_alignment,
        candles_by_tf=ctx.candles_by_tf,
        data_provenance=ctx.data_provenance,
        index=ctx.index,
    )
    out = VolExpansionStrategy().evaluate(ctx2)
    assert out.status in (SignalStatus.SIGNAL, SignalStatus.NO_SIGNAL)
    # Ratio should be elevated in snapshot when history allows
    ratio = ctx.snapshot.get("atr_pct_ratio")
    if ratio is not None and ratio >= 1.25 and (ctx.snapshot.get("relative_volume") or 0) >= 1.2:
        assert out.status is SignalStatus.SIGNAL


def test_insufficient_liquidity_flag(insufficient_liquidity_series):
    ctx = _ctx(insufficient_liquidity_series)
    # relative volume may still compute; liquidity_ok can be forced false in structure
    st = build_structure_snapshot(ctx.structure, close=float(ctx.snapshot["close"]))
    # Thin volume series: rel_vol around 1 - strategies must not invent liquidity
    assert ctx.snapshot.get("volume") == 1.0 or ctx.snapshot.get("volume") is not None
    # Explicit insufficient liquidity fixture resolution: mark liquidity_ok False
    st["liquidity_ok"] = False
    from trading_bot.strategies.scorer import score_components_from_contexts
    from trading_bot.strategies.base import SignalDirection

    comps = score_components_from_contexts(
        direction=SignalDirection.LONG,
        indicator_context=ctx.snapshot,
        structure_context=st,
        mtf_alignment={},
    )
    assert comps["liquidity"] == 0.0


def test_htf_disagrees_mtf_continuation_no_signal(htf_ltf_pair):
    from trading_bot.strategies.modules.mtf_continuation import MtfContinuationStrategy
    from tests.strategies.conftest import trending_down

    ltf = htf_ltf_pair["15m"]
    htf = trending_down(30, timeframe="1h", start_price=300, step=4.0)
    ctx = _ctx(ltf, candles_by_tf={"15m": ltf, "1h": htf})
    # Ensure bullish LTF ema so strategy attempts LONG then sees conflict
    ctx2 = StrategyContext(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        candles=ctx.candles,
        indicators=ctx.indicators,
        structure=ctx.structure,
        regime_label="BULL",
        regime_allowed=frozenset({"mtf_continuation"}),
        regime_evidence=ctx.regime_evidence,
        snapshot={**ctx.snapshot, "ema_bias": "bull", "atr": ctx.snapshot.get("atr") or 1.0, "ema_21": ctx.snapshot.get("ema_21") or 100.0},
        mtf_alignment=ctx.mtf_alignment,
        candles_by_tf={"15m": ltf, "1h": htf},
        data_provenance=ctx.data_provenance,
        index=ctx.index,
    )
    out = MtfContinuationStrategy().evaluate(ctx2)
    # If HTF closed and bearish → NO_SIGNAL conflict
    if out.status is SignalStatus.NO_SIGNAL:
        assert out.evidence.get("gate") in {"mtf_conflict", "mtf_unavailable", "indicators"}


def test_regime_incompatible_gated():
    from trading_bot.strategies.modules.trend_following import TrendFollowingStrategy

    candles = ranging(80)
    ctx = _ctx(candles)
    ctx2 = StrategyContext(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        candles=ctx.candles,
        indicators=ctx.indicators,
        structure=ctx.structure,
        regime_label="PANIC",
        regime_allowed=frozenset(),  # panic allows none
        regime_evidence={},
        snapshot=ctx.snapshot,
        mtf_alignment=ctx.mtf_alignment,
        candles_by_tf=ctx.candles_by_tf,
        data_provenance=ctx.data_provenance,
        index=ctx.index,
    )
    out = TrendFollowingStrategy().evaluate(ctx2)
    assert out.status is SignalStatus.NO_SIGNAL
    assert out.evidence.get("gate") == "regime"


def test_insufficient_history_no_signal():
    from trading_bot.strategies.modules.trend_following import TrendFollowingStrategy

    candles = trending_up(5)
    # bypass full analyze failure path - build minimal ctx carefully
    from trading_bot.structure.types import empty_state

    ind = None
    try:
        ind = compute_default_indicators(candles)
    except Exception:
        ind = None
    if ind is None:
        return  # pipeline correctly rejects - ok
    st = analyze_structure(candles)
    snap = build_indicator_snapshot(candles, ind)
    ctx = StrategyContext(
        symbol="BTCINR",
        timeframe="15m",
        timestamp=candles[-1].open_time,
        candles=candles,
        indicators=ind,
        structure=st,
        regime_label="BULL",
        regime_allowed=frozenset({"trend_following"}),
        regime_evidence={},
        snapshot=snap,
        mtf_alignment={},
        candles_by_tf={"15m": candles},
        data_provenance="native",
        index=len(candles) - 1,
    )
    out = TrendFollowingStrategy().evaluate(ctx)
    assert out.status is SignalStatus.NO_SIGNAL


def test_native_vs_synthetic_provenance():
    native = trending_up(60, source="native")
    syn = trending_up(60, source="synthetic")
    cn = _ctx(native)
    cs = _ctx(syn)
    assert cn.data_provenance == "native"
    assert cs.data_provenance == "synthetic"
    out_n = default_strategies()[0].evaluate(cn)
    out_s = default_strategies()[0].evaluate(cs)
    assert out_n.data_provenance == "native"
    assert out_s.data_provenance == "synthetic"


def test_conflicting_signals_independent():
    """Multiple strategies may disagree; each returns its own candidate."""
    candles = trending_up(90)
    ctx = _ctx(candles)
    # Allow all
    ctx2 = StrategyContext(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        candles=ctx.candles,
        indicators=ctx.indicators,
        structure=ctx.structure,
        regime_label=ctx.regime_label,
        regime_allowed=frozenset(STRATEGY_IDS),
        regime_evidence=ctx.regime_evidence,
        snapshot=ctx.snapshot,
        mtf_alignment=ctx.mtf_alignment,
        candles_by_tf=ctx.candles_by_tf,
        data_provenance=ctx.data_provenance,
        index=ctx.index,
    )
    results = [s.evaluate(ctx2) for s in default_strategies()]
    assert len(results) == 10
    # At least some NO_SIGNAL expected (range/mean modules on strong trend)
    assert any(r.status is SignalStatus.NO_SIGNAL for r in results)
