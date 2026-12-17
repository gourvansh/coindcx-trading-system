"""Range trading strategy.

Preconditions: consolidating range; SIDEWAYS / HIGH_VOLATILITY_RANGE;
  price near envelope edge.
Required indicators: ATR; structure range_snapshot.
Entry: long near range_low / short near range_high.
Invalidation: beyond envelope by 0.25*ATR.
Min data: 30 bars.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal
from trading_bot.strategies.snapshot import build_structure_snapshot

NAME = "range_trading"
MIN_BARS = 30


class RangeTradingStrategy(Strategy):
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
        rl, rh = st.get("range_low"), st.get("range_high")
        if atr is None or rl is None or rh is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing range or ATR", data_provenance=ctx.data_provenance,
                evidence={"gate": "structure"},
            )
        if not st.get("consolidating") and ctx.structure.bias.value not in ("RANGE",):
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="market not ranging/consolidating",
                data_provenance=ctx.data_provenance, structure_context=st,
                evidence={"gate": "range"},
            )
        atr_f = float(atr)
        rl_f, rh_f = float(rl), float(rh)
        width = rh_f - rl_f
        if width <= 0:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="degenerate range width", data_provenance=ctx.data_provenance,
                evidence={"gate": "width"},
            )
        edge = max(0.15 * width, 0.25 * atr_f)
        direction = None
        if close <= rl_f + edge:
            direction = SignalDirection.LONG
        elif close >= rh_f - edge:
            direction = SignalDirection.SHORT
        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="price mid-range - no edge entry",
                data_provenance=ctx.data_provenance, evidence={"gate": "edge"},
            )
        if direction is SignalDirection.LONG:
            inv = rl_f - 0.25 * atr_f
            tgt = rh_f - edge
            st_extra = {"near_support": True}
        else:
            inv = rh_f + 0.25 * atr_f
            tgt = rl_f + edge
            st_extra = {"near_resistance": True}
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"range_trading {direction.value} [{rl_f:.2f},{rh_f:.2f}]",
            structure_extra=st_extra,
            evidence={"range_low": rl_f, "range_high": rh_f},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return RangeTradingStrategy().evaluate(ctx)

