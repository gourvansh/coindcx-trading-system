"""VWAP reversion strategy.

Preconditions: price stretched from VWAP (>= 0.5% or ATR-based);
  RSI confirms extreme; regime allows mean-revert style.
Required indicators: VWAP, RSI, ATR.
Entry: toward VWAP.
Invalidation: further extension by 0.5*ATR.
Min data: 30 bars.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal

NAME = "vwap_reversion"
MIN_BARS = 30
STRETCH = 0.005  # 0.5%


class VwapReversionStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        vwap = snap.get("vwap")
        rsi = snap.get("rsi")
        atr = snap.get("atr")
        close = float(snap["close"])
        if vwap is None or atr is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing VWAP or ATR", data_provenance=ctx.data_provenance,
                evidence={"gate": "indicators"},
            )
        vwap_f = float(vwap)
        if vwap_f <= 0:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="non-positive VWAP", data_provenance=ctx.data_provenance,
                evidence={"gate": "vwap"},
            )
        dist = (close - vwap_f) / vwap_f
        atr_f = float(atr)
        direction = None
        if dist >= STRETCH and (rsi is None or float(rsi) >= 60):
            direction = SignalDirection.SHORT
        elif dist <= -STRETCH and (rsi is None or float(rsi) <= 40):
            direction = SignalDirection.LONG
        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"insufficient VWAP stretch ({dist:.4f})",
                data_provenance=ctx.data_provenance,
                indicator_context=dict(snap), evidence={"gate": "stretch", "dist": dist},
            )
        if direction is SignalDirection.LONG:
            inv = close - 0.5 * atr_f
            tgt = vwap_f
        else:
            inv = close + 0.5 * atr_f
            tgt = vwap_f
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"vwap_reversion {direction.value} dist={dist:.4f}",
            evidence={"price_vs_vwap": dist, "vwap": vwap_f},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return VwapReversionStrategy().evaluate(ctx)

