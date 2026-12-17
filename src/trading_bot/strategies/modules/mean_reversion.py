"""Mean reversion strategy.

Preconditions: SIDEWAYS / WEAK_* / HIGH_VOLATILITY_RANGE; RSI extreme;
  price stretched from SMA20 / BB.
Required indicators: RSI, SMA20 or Bollinger, ATR.
Required structure: RANGE bias preferred (or weak trend).
Entry: close at stretch; direction toward mean.
Invalidation: beyond stretch extreme + 0.5*ATR.
Min data: 30 bars.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal

NAME = "mean_reversion"
MIN_BARS = 30
RSI_OB = 70.0
RSI_OS = 30.0


class MeanReversionStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        rsi = snap.get("rsi")
        close = float(snap["close"])
        atr = snap.get("atr")
        sma = snap.get("sma_20")
        bb_u, bb_l = snap.get("bb_upper"), snap.get("bb_lower")
        if rsi is None or atr is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing RSI or ATR", data_provenance=ctx.data_provenance,
                evidence={"gate": "indicators"},
            )
        atr_f = float(atr)
        direction = None
        if float(rsi) >= RSI_OB and (
            (bb_u is not None and close >= float(bb_u))
            or (sma is not None and close > float(sma) * 1.01)
        ):
            direction = SignalDirection.SHORT
        elif float(rsi) <= RSI_OS and (
            (bb_l is not None and close <= float(bb_l))
            or (sma is not None and close < float(sma) * 0.99)
        ):
            direction = SignalDirection.LONG
        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"no mean-reversion stretch (rsi={rsi})",
                data_provenance=ctx.data_provenance,
                indicator_context=dict(snap), evidence={"gate": "stretch"},
            )
        mean = float(sma) if sma is not None else (float(bb_u) + float(bb_l)) / 2 if bb_u and bb_l else close
        if direction is SignalDirection.LONG:
            inv = close - 0.5 * atr_f
            tgt = mean
        else:
            inv = close + 0.5 * atr_f
            tgt = mean
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"mean_reversion {direction.value} rsi={float(rsi):.1f}",
            evidence={"rsi": float(rsi), "mean": mean},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return MeanReversionStrategy().evaluate(ctx)

