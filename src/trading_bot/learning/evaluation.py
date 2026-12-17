"""Multi-metric proposal evaluation (Phase 12).

Success ≠ higher return alone. Flags return↑ + unacceptable risk↑.
No single hidden optimization score that auto-promotes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    acceptable: bool
    flags: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    metrics_compared: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "acceptable": self.acceptable,
            "flags": list(self.flags),
            "notes": list(self.notes),
            "metrics_compared": dict(self.metrics_compared),
        }


def _f(m: Mapping[str, Any], key: str, default: float | None = None) -> float | None:
    if key not in m or m[key] is None:
        return default
    try:
        return float(m[key])
    except (TypeError, ValueError):
        return default


def _i(m: Mapping[str, Any], key: str, default: int = 0) -> int:
    try:
        return int(m.get(key, default) or default)
    except (TypeError, ValueError):
        return default


def evaluate_candidate_vs_baseline(
    baseline: Mapping[str, Any],
    candidate: Mapping[str, Any],
    *,
    max_dd_worsen_abs: float = 0.05,
    min_trade_count: int = 10,
    require_expectancy_non_negative: bool = True,
) -> EvaluationResult:
    """Compare multi-metric profiles. Does not auto-promote."""
    flags: list[str] = []
    notes: list[str] = []

    b_ret = _f(baseline, "total_net_pnl", 0.0) or 0.0
    c_ret = _f(candidate, "total_net_pnl", 0.0) or 0.0
    b_dd = _f(baseline, "max_drawdown", 0.0) or 0.0
    c_dd = _f(candidate, "max_drawdown", 0.0) or 0.0
    b_exp = _f(baseline, "expectancy_r")
    c_exp = _f(candidate, "expectancy_r")
    b_pf = _f(baseline, "profit_factor")
    c_pf = _f(candidate, "profit_factor")
    c_trades = _i(candidate, "trade_count", _i(candidate, "executed", 0))
    b_trades = _i(baseline, "trade_count", _i(baseline, "executed", 0))

    compared = {
        "baseline_total_net_pnl": b_ret,
        "candidate_total_net_pnl": c_ret,
        "baseline_max_drawdown": b_dd,
        "candidate_max_drawdown": c_dd,
        "baseline_expectancy_r": b_exp,
        "candidate_expectancy_r": c_exp,
        "baseline_profit_factor": b_pf,
        "candidate_profit_factor": c_pf,
        "baseline_trade_count": b_trades,
        "candidate_trade_count": c_trades,
        "baseline_win_rate": _f(baseline, "win_rate"),
        "candidate_win_rate": _f(candidate, "win_rate"),
        "candidate_max_drawdown_duration_bars": _f(candidate, "max_drawdown_duration_bars"),
    }

    if c_trades < min_trade_count:
        flags.append(f"low_trade_count:{c_trades}")

    # Return up + DD worsens beyond tolerance → reject as unacceptable risk
    if c_ret > b_ret and (c_dd - b_dd) > max_dd_worsen_abs:
        flags.append("return_up_risk_up_unacceptable")

    if require_expectancy_non_negative and c_exp is not None and c_exp < 0:
        flags.append("negative_expectancy")

    if c_pf is not None and c_pf < 1.0:
        flags.append("profit_factor_below_1")

    # Cost sensitivity / regime stability hooks
    cost = candidate.get("cost_sensitivity")
    if isinstance(cost, Mapping):
        fragile = cost.get("fragile") or cost.get("breaks_under_higher_costs")
        if fragile:
            flags.append("cost_sensitivity_fragile")
    else:
        notes.append("cost_sensitivity not provided")

    regime = candidate.get("regime_performance")
    if isinstance(regime, Mapping) and regime:
        unstable = 0
        for name, bucket in regime.items():
            if isinstance(bucket, Mapping):
                exp = _f(bucket, "expectancy_r")
                if exp is not None and exp < -0.2:
                    unstable += 1
                    notes.append(f"regime_weak:{name}")
        if unstable >= max(1, len(regime) // 2):
            flags.append("regime_unstable")

    oos = candidate.get("walk_forward_metrics") or candidate.get("oos_metrics")
    if isinstance(oos, Mapping):
        oos_exp = _f(oos, "expectancy_r")
        if oos_exp is not None and b_exp is not None and oos_exp < (b_exp - 0.5):
            flags.append("oos_expectancy_collapse")
    else:
        notes.append("walk_forward/oos metrics not provided")

    paper = candidate.get("paper_metrics")
    if isinstance(paper, Mapping):
        notes.append("paper_metrics_present")
    else:
        notes.append("paper_metrics not provided")

    # Never treat higher return alone as success
    if c_ret > b_ret and not flags:
        notes.append("return_improved_with_acceptable_risk_profile")
    elif c_ret > b_ret and flags:
        notes.append("return_improved_but_flags_present")

    acceptable = "return_up_risk_up_unacceptable" not in flags and "negative_expectancy" not in flags
    # Low trade count / PF flags warn but do not alone hard-fail unless combined with risk
    if "profit_factor_below_1" in flags and c_ret <= b_ret:
        acceptable = False
    if "oos_expectancy_collapse" in flags:
        acceptable = False
    if "cost_sensitivity_fragile" in flags:
        acceptable = False
    if "regime_unstable" in flags:
        acceptable = False

    return EvaluationResult(
        acceptable=acceptable,
        flags=tuple(flags),
        notes=tuple(notes),
        metrics_compared=compared,
    )


__all__ = ["EvaluationResult", "evaluate_candidate_vs_baseline"]
