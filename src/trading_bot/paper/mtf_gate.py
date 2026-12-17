"""MTF as-of gate for paper entries (Phase 9).

HTF may be used only if closed/available at T. Missing / stale / delayed HTF,
clock skew (HTF open in the future), or synthetic TF when disallowed → fail closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

from trading_bot.data.candles import Candle
from trading_bot.data.freshness import FreshnessPolicy, is_fresh
from trading_bot.strategies.mtf import TF_RANK, bar_close_time, closed_htf_candles, is_bar_closed


@dataclass(frozen=True, slots=True)
class MTFGateResult:
    ok: bool
    reasons: tuple[str, ...] = ()
    htf_used: tuple[str, ...] = ()


def mtf_asof_gate(
    candles_by_tf: Mapping[str, Sequence[Candle]],
    *,
    primary_tf: str,
    as_of: int,
    now_ts: int,
    required_htf: Sequence[str] = (),
    freshness: FreshnessPolicy | None = None,
    allow_synthetic_htf: bool = False,
    max_clock_skew_sec: int = 2,
) -> MTFGateResult:
    """Fail-closed MTF readiness check at decision time ``as_of``."""
    reasons: list[str] = []
    used: list[str] = []
    pol = freshness or FreshnessPolicy.default()
    primary = list(candles_by_tf.get(primary_tf) or ())
    if not primary:
        return MTFGateResult(ok=False, reasons=("missing_primary_tf",))

    last_primary = primary[-1]
    if not is_bar_closed(last_primary, int(as_of)):
        return MTFGateResult(ok=False, reasons=("primary_forming",))

    if int(as_of) - int(now_ts) > int(max_clock_skew_sec):
        return MTFGateResult(ok=False, reasons=("clock_skew_future_as_of",))

    if required_htf:
        req = list(required_htf)
    else:
        primary_rank = TF_RANK.get(primary_tf, 0)
        req = [tf for tf, rank in TF_RANK.items() if rank > primary_rank]

    for tf in req:
        series = list(candles_by_tf.get(tf) or ())
        if not series:
            if required_htf:
                reasons.append(f"missing_htf:{tf}")
            continue
        closed = closed_htf_candles(series, as_of=int(as_of))
        if not closed:
            reasons.append(f"no_closed_htf:{tf}")
            continue
        htf = closed[-1]
        if int(htf.open_time) > int(as_of):
            reasons.append(f"future_htf:{tf}")
            continue
        close_t = bar_close_time(htf.open_time, htf.timeframe)
        if close_t > int(as_of):
            reasons.append(f"htf_not_closed:{tf}")
            continue
        if str(htf.source) == "synthetic" and not allow_synthetic_htf:
            reasons.append(f"synthetic_htf_disallowed:{tf}")
            continue
        if not is_fresh(htf.open_time, now_ts, pol.max_age_for(tf)):
            reasons.append(f"stale_htf:{tf}")
            continue
        used.append(tf)

    if required_htf and reasons:
        return MTFGateResult(ok=False, reasons=tuple(reasons), htf_used=tuple(used))
    if reasons and not required_htf:
        hard = [r for r in reasons if not r.startswith("missing_htf:")]
        if hard:
            return MTFGateResult(ok=False, reasons=tuple(hard), htf_used=tuple(used))
    return MTFGateResult(ok=True, reasons=tuple(reasons), htf_used=tuple(used))


__all__ = ["MTFGateResult", "mtf_asof_gate"]
