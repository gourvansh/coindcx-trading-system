"""Shared helpers for strategy modules."""

from __future__ import annotations

from typing import Any, Mapping

from trading_bot.data.candles import TIMEFRAME_SECONDS
from trading_bot.strategies.base import (
    STRATEGY_VERSION,
    SignalCandidate,
    SignalDirection,
    SignalStatus,
    StrategyContext,
    no_signal,
)
from trading_bot.strategies.snapshot import (
    build_structure_snapshot,
    enrich_structure_for_direction,
)


def gate_regime(ctx: StrategyContext, name: str) -> SignalCandidate | None:
    if name not in ctx.regime_allowed:
        return no_signal(
            symbol=ctx.symbol,
            timeframe=ctx.timeframe,
            timestamp=ctx.timestamp,
            strategy_name=name,
            regime=ctx.regime_label,
            rationale=f"regime {ctx.regime_label} does not allow {name}",
            data_provenance=ctx.data_provenance,
            indicator_context=dict(ctx.snapshot),
            structure_context={"bias": ctx.structure.bias.value},
            mtf_alignment=dict(ctx.mtf_alignment),
            evidence={"gate": "regime"},
        )
    return None


def gate_history(
    ctx: StrategyContext, name: str, *, min_bars: int
) -> SignalCandidate | None:
    if len(ctx.candles) < min_bars or ctx.structure.insufficient_history:
        return no_signal(
            symbol=ctx.symbol,
            timeframe=ctx.timeframe,
            timestamp=ctx.timestamp,
            strategy_name=name,
            regime=ctx.regime_label,
            rationale=f"insufficient history (need>={min_bars}, have={len(ctx.candles)})",
            data_provenance=ctx.data_provenance,
            evidence={"gate": "history", "min_bars": min_bars},
        )
    return None


def require_keys(snap: Mapping[str, Any], *keys: str) -> str | None:
    for k in keys:
        if snap.get(k) is None:
            return k
    return None


def make_signal(
    ctx: StrategyContext,
    *,
    name: str,
    direction: SignalDirection,
    entry_ref: float,
    invalidation_ref: float,
    target_ref: float | None = None,
    rationale: str,
    structure_extra: Mapping[str, Any] | None = None,
    indicator_extra: Mapping[str, Any] | None = None,
    evidence: Mapping[str, Any] | None = None,
    expiry_bars: int = 12,
) -> SignalCandidate:
    ind = dict(ctx.snapshot)
    if indicator_extra:
        ind.update(indicator_extra)
    st = enrich_structure_for_direction(
        build_structure_snapshot(ctx.structure, close=float(ctx.snapshot["close"])),
        direction.value,
    )
    if structure_extra:
        st.update(structure_extra)

    step = TIMEFRAME_SECONDS.get(ctx.timeframe, 60)
    expiry = int(ctx.timestamp) + int(expiry_bars) * int(step)

    return SignalCandidate(
        symbol=ctx.symbol,
        timeframe=ctx.timeframe,
        timestamp=ctx.timestamp,
        strategy_name=name,
        strategy_version=STRATEGY_VERSION,
        regime=ctx.regime_label,
        direction=direction,
        status=SignalStatus.SIGNAL,
        entry_ref=float(entry_ref),
        invalidation_ref=float(invalidation_ref),
        target_ref=float(target_ref) if target_ref is not None else None,
        structure_context=st,
        indicator_context=ind,
        mtf_alignment=dict(ctx.mtf_alignment),
        signal_expiry=expiry,
        data_provenance=ctx.data_provenance,
        rationale=rationale,
        evidence=dict(evidence or {}),
    )


__all__ = [
    "gate_history",
    "gate_regime",
    "make_signal",
    "require_keys",
]
