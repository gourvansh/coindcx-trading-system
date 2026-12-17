"""Trend following strategy.

Preconditions: regime allows trend_following; ADX >= 25; EMA stack aligned;
  structure bias agrees with EMA direction.
Required indicators: ADX, EMA9, EMA21, ATR.
Required structure: bias BULLISH/BEARISH (not UNKNOWN); optional recent BOS.
Compatible regimes: STRONG_BULL/BULL/WEAK_BULL (long) and bear mirrors.
Entry: close in direction of trend (ref = close).
Invalidation: opposite side of EMA21 (or recent swing).
Exit/target ref: 1.5 * ATR beyond entry (reference only - not sized).
Min data: 50 bars.
Failure → NO_SIGNAL (never force).
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal, require_keys
from trading_bot.strategies.regime_manager import ADX_TREND

NAME = "trend_following"
MIN_BARS = 50


class TrendFollowingStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        missing = require_keys(snap, "adx", "ema_9", "ema_21", "atr", "close")
        if missing:
            from trading_bot.strategies.base import no_signal
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"missing indicator: {missing}",
                data_provenance=ctx.data_provenance,
                evidence={"gate": "indicators", "missing": missing},
            )
        adx = float(snap["adx"])
        if adx < ADX_TREND:
            from trading_bot.strategies.base import no_signal
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"ADX {adx:.2f} < {ADX_TREND} (no trend)",
                data_provenance=ctx.data_provenance,
                indicator_context=dict(snap),
                evidence={"gate": "adx"},
            )
        ema_bias = snap.get("ema_bias")
        bias = ctx.structure.bias.value
        close = float(snap["close"])
        ema21 = float(snap["ema_21"])
        atr = float(snap["atr"])

        direction = None
        if ema_bias == "bull" and bias in ("BULLISH", "RANGE"):
            if bias == "RANGE" and adx < 30:
                direction = None
            elif ema_bias == "bull" and bias == "BULLISH":
                direction = SignalDirection.LONG
            elif ema_bias == "bull" and bias == "RANGE" and adx >= 30:
                direction = SignalDirection.LONG
        if ema_bias == "bear" and bias == "BEARISH":
            direction = SignalDirection.SHORT

        if direction is None:
            from trading_bot.strategies.base import no_signal
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"EMA bias {ema_bias} incompatible with structure {bias}",
                data_provenance=ctx.data_provenance,
                indicator_context=dict(snap),
                structure_context={"bias": bias},
                evidence={"gate": "alignment"},
            )

        if direction is SignalDirection.LONG:
            inv = min(ema21, close - atr)
            tgt = close + 1.5 * atr
        else:
            inv = max(ema21, close + atr)
            tgt = close - 1.5 * atr

        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"trend_following {direction.value} ADX={adx:.1f} ema={ema_bias}",
            evidence={"adx": adx, "ema_bias": ema_bias, "structure_bias": bias},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return TrendFollowingStrategy().evaluate(ctx)

