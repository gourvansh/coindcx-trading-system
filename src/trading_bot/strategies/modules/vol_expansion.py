"""Volatility expansion strategy.

Preconditions: ATR% ratio >= 1.25 (expansion); directional close impulse;
  relative volume elevated.
Required indicators: ATR (ratio), relative_volume, EMA bias.
Compatible regimes: STRONG_* / HIGH_VOLATILITY_RANGE.
Entry: with expansion direction.
Invalidation: mid of prior bar range / 1*ATR against.
Min data: 40 bars.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal
from trading_bot.strategies.regime_manager import ATR_PCT_EXPANSION_MULT, REL_VOL_CONFIRM

NAME = "vol_expansion"
MIN_BARS = 40


class VolExpansionStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        ratio = snap.get("atr_pct_ratio")
        rel = snap.get("relative_volume")
        close = float(snap["close"])
        atr = snap.get("atr")
        ema_bias = snap.get("ema_bias")
        if ratio is None or atr is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing ATR ratio", data_provenance=ctx.data_provenance,
                evidence={"gate": "indicators"},
            )
        if float(ratio) < ATR_PCT_EXPANSION_MULT:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale=f"no vol expansion (ratio={ratio})",
                data_provenance=ctx.data_provenance, evidence={"gate": "expansion"},
            )
        if rel is None or float(rel) < REL_VOL_CONFIRM:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="expansion without volume", data_provenance=ctx.data_provenance,
                evidence={"gate": "volume"},
            )
        # Direction from last bar impulse
        c = ctx.candles[ctx.index]
        direction = None
        if c.close > c.open and ema_bias in ("bull", "mixed"):
            direction = SignalDirection.LONG
        elif c.close < c.open and ema_bias in ("bear", "mixed"):
            direction = SignalDirection.SHORT
        if direction is None:
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="expansion bar direction unclear",
                data_provenance=ctx.data_provenance, evidence={"gate": "direction"},
            )
        atr_f = float(atr)
        if direction is SignalDirection.LONG:
            inv = close - atr_f
            tgt = close + 2.0 * atr_f
        else:
            inv = close + atr_f
            tgt = close - 2.0 * atr_f
        return make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"vol_expansion {direction.value} ratio={float(ratio):.2f}",
            indicator_extra={"wants_vol_expansion": True, "volume_confirm": True},
            evidence={"atr_pct_ratio": float(ratio), "rel_vol": float(rel)},
        )


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return VolExpansionStrategy().evaluate(ctx)

