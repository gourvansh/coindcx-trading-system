"""Breakout + retest strategy.

Preconditions: prior breakout/BOS event; price retests broken level; holds.
Required indicators: ATR; structure RETEST or near broken level after BOS.
Compatible regimes: same as breakout family.
Entry: close on successful retest hold.
Invalidation: beyond retest failure (level ± ATR*0.25).
Min data: 40 bars.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal
from trading_bot.strategies.snapshot import build_structure_snapshot

NAME = "breakout_retest"
MIN_BARS = 40


class BreakoutRetestStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        st = build_structure_snapshot(ctx.structure, close=float(snap["close"]))
        close = float(snap["close"])
        atr = snap.get("atr")
        if atr is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing ATR", data_provenance=ctx.data_provenance,
                evidence={"gate": "indicators"},
            )
        atr_f = float(atr)
        has_retest = bool(st.get("has_retest"))
        bos_dir = st.get("last_bos_direction")
        near_res = bool(st.get("near_resistance"))
        near_sup = bool(st.get("near_support"))
        # Retest after bullish break: price near former resistance acting as support
        direction = None
        level = None
        if (has_retest or near_res) and bos_dir == "UP" and close >= float(st.get("nearest_resistance") or close) - atr_f:
            # after UP break, retest resistance from above
            nr = st.get("nearest_resistance")
            if nr is not None and close >= float(nr) - 0.5 * atr_f and close <= float(nr) + 0.25 * atr_f:
                direction = SignalDirection.LONG
                level = float(nr)
            elif has_retest and bos_dir == "UP":
                direction = SignalDirection.LONG
                level = float(nr) if nr is not None else close
        if (has_retest or near_sup) and bos_dir == "DOWN":
            ns_ = st.get("nearest_support")
            if ns_ is not None and close <= float(ns_) + 0.5 * atr_f and close >= float(ns_) - 0.25 * atr_f:
                direction = SignalDirection.SHORT
                level = float(ns_)
            elif has_retest and bos_dir == "DOWN":
                direction = SignalDirection.SHORT
                level = float(ns_) if ns_ is not None else close

        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="no valid breakout retest",
                data_provenance=ctx.data_provenance,
                structure_context=st, evidence={"gate": "retest"},
            )
        if direction is SignalDirection.LONG:
            inv = (level if level is not None else close) - 0.5 * atr_f
            tgt = close + 1.5 * atr_f
        else:
            inv = (level if level is not None else close) + 0.5 * atr_f
            tgt = close - 1.5 * atr_f
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"breakout_retest {direction.value} level={level}",
            evidence={"level": level, "bos_dir": bos_dir, "has_retest": has_retest},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return BreakoutRetestStrategy().evaluate(ctx)

