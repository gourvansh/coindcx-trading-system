"""Backtest metrics, attribution, and sensitivity helpers (Phase 8)."""

from __future__ import annotations

import math
import statistics
from collections import defaultdict
from typing import Mapping, Sequence

from trading_bot.backtesting.models import (
    AttributionBucket,
    MetricsReport,
    RejectedCandidateRecord,
    TradeRecord,
)

# Minimum closed trades before reporting Sharpe-/Sortino-like ratios.
_MIN_TRADES_FOR_RATIO = 30
_MIN_BARS_FOR_RATIO = 60


def _median(xs: Sequence[float]) -> float | None:
    if not xs:
        return None
    return float(statistics.median(xs))


def compute_metrics(
    trades: Sequence[TradeRecord],
    *,
    equity_curve: Sequence[tuple[int, float]] = (),
    rejections: Sequence[RejectedCandidateRecord] = (),
    candidates: int | None = None,
    approved: int | None = None,
    capital_protection_events: int = 0,
    kill_events: int = 0,
    peak_exposure: float = 0.0,
    trading_capital: float = 500.0,
) -> MetricsReport:
    warnings: list[str] = []
    n = len(trades)
    executed = n
    rej = len(rejections)
    cand = candidates if candidates is not None else (executed + rej)
    appr = approved if approved is not None else executed

    gross = float(sum(t.gross_pnl for t in trades))
    fees = float(sum(t.fees for t in trades))
    slip = float(sum(t.slippage for t in trades))
    net = float(sum(t.net_pnl for t in trades))

    wins = [t for t in trades if t.net_pnl > 0]
    losses = [t for t in trades if t.net_pnl < 0]
    flats = [t for t in trades if t.net_pnl == 0]

    win_rate = (len(wins) / n) if n else None
    avg_trade = (net / n) if n else 0.0
    avg_win = (sum(t.net_pnl for t in wins) / len(wins)) if wins else 0.0
    avg_loss = (sum(t.net_pnl for t in losses) / len(losses)) if losses else 0.0

    rs = [float(t.r_multiple) for t in trades]
    avg_r = (sum(rs) / len(rs)) if rs else None
    med_r = _median(rs)
    expectancy_r = avg_r

    gross_wins = sum(t.net_pnl for t in wins)
    gross_losses = abs(sum(t.net_pnl for t in losses))
    if gross_losses > 1e-12:
        profit_factor = gross_wins / gross_losses
    elif gross_wins > 0 and not losses:
        profit_factor = float("inf")
        warnings.append("profit_factor infinite - no losing trades in sample")
    else:
        profit_factor = None

    max_dd, max_dd_dur = _max_drawdown(equity_curve)
    max_cl = _max_consecutive_losses(trades)

    sharpe = None
    sortino = None
    if n < _MIN_TRADES_FOR_RATIO:
        warnings.append(
            f"sharpe/sortino withheld - need >= {_MIN_TRADES_FOR_RATIO} trades "
            f"(have {n})"
        )
    elif len(equity_curve) < _MIN_BARS_FOR_RATIO:
        warnings.append(
            f"sharpe/sortino withheld - need >= {_MIN_BARS_FOR_RATIO} equity points "
            f"(have {len(equity_curve)})"
        )
    else:
        rets = _bar_returns(equity_curve)
        sharpe = _sharpe_like(rets)
        sortino = _sortino_like(rets)
        warnings.append(
            "sharpe_like/sortino_like are bar-return heuristics, not annualized "
            "live performance guarantees"
        )

    if flats:
        warnings.append(f"{len(flats)} flat (zero net) trades in sample")

    return MetricsReport(
        total_net_pnl=net,
        total_gross_pnl=gross,
        total_fees=fees,
        total_slippage=slip,
        avg_trade_net=avg_trade,
        avg_win=avg_win,
        avg_loss=avg_loss,
        candidates=int(cand),
        approved=int(appr),
        rejected=int(rej),
        executed=executed,
        wins=len(wins),
        losses=len(losses),
        win_rate=win_rate,
        avg_r=avg_r,
        median_r=med_r,
        expectancy_r=expectancy_r,
        profit_factor=profit_factor,
        max_drawdown=max_dd,
        max_drawdown_duration_bars=max_dd_dur,
        max_consecutive_losses=max_cl,
        exposure_utilization_peak=(
            peak_exposure / trading_capital if trading_capital > 0 else 0.0
        ),
        capital_protection_events=capital_protection_events,
        kill_events=kill_events,
        sharpe_like=sharpe,
        sortino_like=sortino,
        warnings=tuple(warnings),
    )


def _max_drawdown(
    curve: Sequence[tuple[int, float]],
) -> tuple[float, int]:
    if not curve:
        return 0.0, 0
    peak = curve[0][1]
    max_dd = 0.0
    max_dur = 0
    dur = 0
    for _, eq in curve:
        if eq > peak:
            peak = eq
            dur = 0
        else:
            dur += 1
            if peak > 0:
                dd = (peak - eq) / peak
                if dd > max_dd:
                    max_dd = dd
            if dur > max_dur:
                max_dur = dur
    return float(max_dd), int(max_dur)


def _max_consecutive_losses(trades: Sequence[TradeRecord]) -> int:
    best = 0
    cur = 0
    for t in trades:
        if t.net_pnl < 0:
            cur += 1
            best = max(best, cur)
        else:
            cur = 0
    return best


def _bar_returns(curve: Sequence[tuple[int, float]]) -> list[float]:
    out: list[float] = []
    for i in range(1, len(curve)):
        prev = curve[i - 1][1]
        cur = curve[i][1]
        if prev > 1e-12:
            out.append((cur - prev) / prev)
    return out


def _sharpe_like(rets: Sequence[float]) -> float | None:
    if len(rets) < 2:
        return None
    mu = statistics.mean(rets)
    sd = statistics.pstdev(rets)
    if sd < 1e-15:
        return None
    return float(mu / sd)


def _sortino_like(rets: Sequence[float]) -> float | None:
    if len(rets) < 2:
        return None
    mu = statistics.mean(rets)
    downside = [r for r in rets if r < 0]
    if len(downside) < 1:
        return None
    dd = math.sqrt(sum(r * r for r in downside) / len(rets))
    if dd < 1e-15:
        return None
    return float(mu / dd)


def attribute_by(
    trades: Sequence[TradeRecord], key_fn
) -> list[AttributionBucket]:
    buckets: dict[str, list[TradeRecord]] = defaultdict(list)
    for t in trades:
        buckets[str(key_fn(t))].append(t)
    out: list[AttributionBucket] = []
    for key in sorted(buckets):
        group = buckets[key]
        n = len(group)
        net = sum(t.net_pnl for t in group)
        rs = [t.r_multiple for t in group]
        wins = sum(1 for t in group if t.net_pnl > 0)
        out.append(
            AttributionBucket(
                key=key,
                trades=n,
                net_pnl=float(net),
                avg_r=(sum(rs) / n) if n else None,
                win_rate=(wins / n) if n else None,
            )
        )
    return out


def regime_attribution(trades: Sequence[TradeRecord]) -> list[AttributionBucket]:
    return attribute_by(trades, lambda t: t.regime or "UNKNOWN")


def strategy_attribution(trades: Sequence[TradeRecord]) -> list[AttributionBucket]:
    return attribute_by(trades, lambda t: t.strategy_name or "UNKNOWN")


def cost_sensitivity_summary(
    baseline_net: float,
    higher_fee_net: float,
    higher_slip_net: float,
) -> dict[str, float]:
    """Report-only sensitivity deltas (no retuning)."""
    return {
        "baseline_net_pnl": float(baseline_net),
        "higher_fee_net_pnl": float(higher_fee_net),
        "higher_slippage_net_pnl": float(higher_slip_net),
        "fee_delta": float(higher_fee_net - baseline_net),
        "slippage_delta": float(higher_slip_net - baseline_net),
    }


__all__ = [
    "compute_metrics",
    "regime_attribution",
    "strategy_attribution",
    "attribute_by",
    "cost_sensitivity_summary",
    "_MIN_TRADES_FOR_RATIO",
]
