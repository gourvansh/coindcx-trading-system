"""Breakout strategy.

Preconditions: consolidating or range envelope; close breaks range high/low;
  relative volume >= 1.2 (volume confirmation required).
Required indicators: ATR, relative_volume; structure range_snapshot / zones.
Compatible regimes: STRONG_BULL/BULL/BEAR/STRONG_BEAR (+ HIGH_VOL only via other mods).
Entry: close beyond break level.
Invalidation: mid of broken range / opposite side of envelope.
Min data: 40 bars.
No volume confirm → NO_SIGNAL.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal
from trading_bot.strategies.regime_manager import REL_VOL_CONFIRM
from trading_bot.strategies.snapshot import build_structure_snapshot

NAME = "breakout"
MIN_BARS = 40


class BreakoutStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        st = build_structure_snapshot(ctx.structure, close=float(snap["close"]))
        close = float(snap["close"])
        rel = snap.get("relative_volume")
        atr = snap.get("atr")
        rh, rl = st.get("range_high"), st.get("range_low")
        if rh is None or rl is None or atr is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing range envelope or ATR",
                data_provenance=ctx.data_provenance, evidence={"gate": "structure"},
            )
        if rel is None or float(rel) < REL_VOL_CONFIRM:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"breakout without volume confirmation (rel_vol={rel})",
                data_provenance=ctx.data_provenance,
                indicator_context=dict(snap), structure_context=st,
                evidence={"gate": "volume", "rel_vol": rel},
            )
        direction = None
        level = None
        if close > float(rh):
            direction = SignalDirection.LONG
            level = float(rh)
        elif close < float(rl):
            direction = SignalDirection.SHORT
            level = float(rl)
        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="price inside range - no breakout",
                data_provenance=ctx.data_provenance, evidence={"gate": "price"},
            )
        atr_f = float(atr)
        if direction is SignalDirection.LONG:
            inv = (float(rl) + float(rh)) / 2.0
            tgt = close + 1.5 * atr_f
            st_extra = {"broke_resistance": True, "volume_confirm": True}
        else:
            inv = (float(rl) + float(rh)) / 2.0
            tgt = close - 1.5 * atr_f
            st_extra = {"broke_support": True, "volume_confirm": True}
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"breakout {direction.value} level={level}",
            structure_extra=st_extra,
            indicator_extra={"volume_confirm": True},
            evidence={"level": level, "rel_vol": rel},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return BreakoutStrategy().evaluate(ctx)

