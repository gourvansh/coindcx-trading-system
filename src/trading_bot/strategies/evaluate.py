"""Pure orchestration: candles → indicators → structure → regime → strategies → score.

No I/O, no orders, no risk sizing.
"""

from __future__ import annotations

from typing import Mapping, Sequence

from trading_bot.data.candles import Candle
from trading_bot.indicators.pipeline import compute_default_indicators
from trading_bot.strategies.base import (
    STRATEGY_IDS,
    SignalCandidate,
    Strategy,
    StrategyContext,
)
from trading_bot.strategies.modules import default_strategies
from trading_bot.strategies.mtf import compute_mtf_alignment
from trading_bot.strategies.regime_manager import RegimeState, classify_regime
from trading_bot.strategies.scorer import is_regime_compatible, score_signal
from trading_bot.strategies.snapshot import (
    build_indicator_snapshot,
    build_structure_snapshot,
)
from trading_bot.structure.analyzer import analyze_structure


def evaluate_strategies(
    candles_by_tf: Mapping[str, Sequence[Candle]],
    *,
    primary_tf: str,
    strategies: Sequence[Strategy] | None = None,
    symbol: str | None = None,
) -> list[SignalCandidate]:
    """Run the decision-plane chain for one primary timeframe.

    Returns scored SignalCandidates (including NO_SIGNAL entries for
    transparency). Pure / no I/O.
    """
    primary = list(candles_by_tf.get(primary_tf) or ())
    if not primary:
        return []

    pair = symbol or primary[0].pair
    source = primary[0].source
    # Ensure consistent pair filter
    primary = [c for c in primary if c.pair == pair]
    if not primary:
        return []

    indicators = compute_default_indicators(primary)
    structure = analyze_structure(primary)
    regime: RegimeState = classify_regime(primary, indicators, structure)

    idx = len(primary) - 1
    ts = int(primary[idx].open_time)
    snap = build_indicator_snapshot(primary, indicators, index=idx)
    struct_snap = build_structure_snapshot(structure, close=float(snap["close"]))

    mtf = compute_mtf_alignment(
        candles_by_tf,
        primary_tf=primary_tf,
        as_of=ts,
        primary_direction=None,
    )

    ctx = StrategyContext(
        symbol=pair,
        timeframe=primary_tf,
        timestamp=ts,
        candles=primary,
        indicators=indicators,
        structure=structure,
        regime_label=regime.label.value,
        regime_allowed=regime.allowed_strategy_ids,
        regime_evidence=dict(regime.evidence),
        snapshot=snap,
        mtf_alignment=mtf.as_dict(),
        candles_by_tf=dict(candles_by_tf),
        data_provenance=source,  # type: ignore[arg-type]
        index=idx,
    )

    mods = list(strategies) if strategies is not None else default_strategies()
    out: list[SignalCandidate] = []
    for strat in mods:
        candidate = strat.evaluate(ctx)
        # Recompute MTF with candidate direction when we have a signal
        if candidate.is_signal:
            mtf_dir = compute_mtf_alignment(
                candles_by_tf,
                primary_tf=primary_tf,
                as_of=ts,
                primary_direction=candidate.direction.value,
            )
            # rebuild candidate with updated mtf (frozen → replace via score path)
            from dataclasses import replace

            candidate = replace(candidate, mtf_alignment=mtf_dir.as_dict())

        compatible = is_regime_compatible(strat.name, regime.label)
        scored, _bd = score_signal(candidate, regime_compatible=compatible)
        out.append(scored)

    # Stable order by STRATEGY_IDS then name
    order = {n: i for i, n in enumerate(STRATEGY_IDS)}
    out.sort(key=lambda s: (order.get(s.strategy_name, 99), s.strategy_name))
    return out


__all__ = ["evaluate_strategies"]
