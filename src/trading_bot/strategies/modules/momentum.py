"""Momentum strategy.

Preconditions: ADX >= 25; MACD histogram and ROC agree; EMA bias agrees.
Required indicators: ADX, MACD histogram, ROC, EMA stack.
Compatible regimes: STRONG_*/BULL/BEAR.
Entry: close with momentum continuation.
Invalidation: EMA21 cross / opposite.
Min data: 40 bars.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal
from trading_bot.strategies.regime_manager import ADX_TREND

NAME = "momentum"
MIN_BARS = 40


class MomentumStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        adx, macd_h, roc, ema_bias = snap.get("adx"), snap.get("macd_hist"), snap.get("roc"), snap.get("ema_bias")
        close = float(snap["close"])
        atr = snap.get("atr")
        ema21 = snap.get("ema_21")
        if adx is None or macd_h is None or roc is None or atr is None or ema21 is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing momentum indicators", data_provenance=ctx.data_provenance,
                evidence={"gate": "indicators"},
            )
        if float(adx) < ADX_TREND:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"weak ADX {adx}", data_provenance=ctx.data_provenance,
                evidence={"gate": "adx"},
            )
        direction = None
        if float(macd_h) > 0 and float(roc) > 0 and ema_bias == "bull":
            direction = SignalDirection.LONG
        elif float(macd_h) < 0 and float(roc) < 0 and ema_bias == "bear":
            direction = SignalDirection.SHORT
        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="momentum components disagree", data_provenance=ctx.data_provenance,
                indicator_context=dict(snap), evidence={"gate": "momentum_align"},
            )
        atr_f = float(atr)
        if direction is SignalDirection.LONG:
            inv = float(ema21)
            tgt = close + 2.0 * atr_f
        else:
            inv = float(ema21)
            tgt = close - 2.0 * atr_f
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"momentum {direction.value} macd_h={float(macd_h):.4f} roc={float(roc):.2f}",
            evidence={"macd_hist": float(macd_h), "roc": float(roc)},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return MomentumStrategy().evaluate(ctx)

