"""Support/resistance rejection strategy.

Preconditions: price near S/R zone; rejection wick / close back inside;
  optional RSI confirm.
Required indicators: ATR, RSI optional; structure zones.
Entry: away from rejected level.
Invalidation: through zone far side.
Min data: 30 bars.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal
from trading_bot.strategies.snapshot import build_structure_snapshot

NAME = "sr_rejection"
MIN_BARS = 30


class SrRejectionStrategy(Strategy):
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
        c = ctx.candles[ctx.index]
        direction = None
        level = None
        # Rejection at resistance: wick above close, near resistance
        if st.get("near_resistance") and c.high > c.close and (c.high - max(c.open, c.close)) >= 0.25 * atr_f:
            direction = SignalDirection.SHORT
            level = st.get("nearest_resistance")
        elif st.get("near_support") and c.low < c.close and (min(c.open, c.close) - c.low) >= 0.25 * atr_f:
            direction = SignalDirection.LONG
            level = st.get("nearest_support")
        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="no S/R rejection pattern",
                data_provenance=ctx.data_provenance, structure_context=st,
                evidence={"gate": "rejection"},
            )
        if direction is SignalDirection.LONG:
            inv = float(level) - 0.5 * atr_f if level is not None else close - atr_f
            tgt = close + 1.5 * atr_f
        else:
            inv = float(level) + 0.5 * atr_f if level is not None else close + atr_f
            tgt = close - 1.5 * atr_f
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"sr_rejection {direction.value} level={level}",
            structure_extra={"sr_rejection": True, "near_support": direction is SignalDirection.LONG,
                             "near_resistance": direction is SignalDirection.SHORT},
            evidence={"level": level},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return SrRejectionStrategy().evaluate(ctx)

