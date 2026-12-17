"""MTF continuation strategy.

Preconditions: higher-TF bias aligned with LTF impulse; regime trend-compatible;
  MTF alignment status aligned/partial (not conflict).
Required indicators: EMA bias, ATR; MTF closed HTF bars only.
Entry: LTF close with HTF continuation.
Invalidation: EMA21.
Min data: 40 bars + at least one closed HTF bar.
Look-ahead: only closed HTF at timestamp.
"""

from __future__ import annotations

from trading_bot.strategies.base import SignalCandidate, SignalDirection, Strategy, StrategyContext, no_signal
from trading_bot.strategies.modules._common import gate_history, gate_regime, make_signal
from trading_bot.strategies.mtf import compute_mtf_alignment

NAME = "mtf_continuation"
MIN_BARS = 40


class MtfContinuationStrategy(Strategy):
    name = NAME

    def evaluate(self, ctx: StrategyContext) -> SignalCandidate:
        if (ns := gate_regime(ctx, NAME)) is not None:
            return ns
        if (ns := gate_history(ctx, NAME, min_bars=MIN_BARS)) is not None:
            return ns
        snap = ctx.snapshot
        ema_bias = snap.get("ema_bias")
        close = float(snap["close"])
        atr = snap.get("atr")
        ema21 = snap.get("ema_21")
        if atr is None or ema21 is None or ema_bias not in ("bull", "bear"):
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="missing trend context for MTF continuation",
                data_provenance=ctx.data_provenance, evidence={"gate": "indicators"},
            )
        direction = SignalDirection.LONG if ema_bias == "bull" else SignalDirection.SHORT
        mtf = compute_mtf_alignment(
            ctx.candles_by_tf,
            primary_tf=ctx.timeframe,
            as_of=ctx.timestamp,
            primary_direction=direction.value,
        )
        if mtf.status == "conflict":
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="HTF disagrees with LTF",
                data_provenance=ctx.data_provenance,
                mtf_alignment=mtf.as_dict(),
                evidence={"gate": "mtf_conflict"},
            )
        if mtf.status == "unavailable":
            return no_signal(
                symbol=ctx.symbol, timeframe=ctx.timeframe, timestamp=ctx.timestamp,
                strategy_name=NAME, regime=ctx.regime_label,
                rationale="no closed HTF bars for MTF",
                data_provenance=ctx.data_provenance,
                mtf_alignment=mtf.as_dict(),
                evidence={"gate": "mtf_unavailable"},
            )
        atr_f = float(atr)
        if direction is SignalDirection.LONG:
            inv = float(ema21)
            tgt = close + 1.5 * atr_f
        else:
            inv = float(ema21)
            tgt = close - 1.5 * atr_f
        sig = make_signal(
            ctx, name=NAME, direction=direction, entry_ref=close,
            invalidation_ref=inv, target_ref=tgt,
            rationale=f"mtf_continuation {direction.value} mtf={mtf.status}",
            evidence={"mtf_status": mtf.status, "htf_bias": dict(mtf.higher_tf_bias)},
        )
        # Override mtf_alignment with directional computation
        from dataclasses import replace
        return replace(sig, mtf_alignment=mtf.as_dict())


def evaluate(ctx: StrategyContext) -> SignalCandidate:
    return MtfContinuationStrategy().evaluate(ctx)

