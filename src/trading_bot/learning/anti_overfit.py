"""Anti-overfitting helpers (Phase 12).

NO blind backtest→optimize→repeat until profitable.
Preserve train / validation / untouched test; chronological walk-forward;
never shuffle time series; never use test-period performance to choose
candidate; record evaluated configs and unsuccessful candidates.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


class AntiOverfitError(ValueError):
    """Raised when selection methodology would leak or shuffle."""


@dataclass(slots=True)
class SelectionRecord:
    """Audit trail for candidate selection (train/val only)."""

    methodology: str
    evaluated_configs: list[dict[str, Any]] = field(default_factory=list)
    unsuccessful_candidates: list[dict[str, Any]] = field(default_factory=list)
    selected_config: dict[str, Any] | None = None
    selection_split: str = "train_validation"
    used_test_for_selection: bool = False
    shuffled: bool = False
    chronological: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "methodology": self.methodology,
            "evaluated_configs": list(self.evaluated_configs),
            "unsuccessful_candidates": list(self.unsuccessful_candidates),
            "selected_config": dict(self.selected_config or {}),
            "selection_split": self.selection_split,
            "used_test_for_selection": self.used_test_for_selection,
            "shuffled": self.shuffled,
            "chronological": self.chronological,
        }


def assert_chronological_timestamps(timestamps: Sequence[int]) -> None:
    """Fail if time series is not strictly non-decreasing (no shuffle)."""
    if not timestamps:
        return
    prev = int(timestamps[0])
    for t in timestamps[1:]:
        cur = int(t)
        if cur < prev:
            raise AntiOverfitError("timestamps are not chronological (possible shuffle)")
        prev = cur


def assert_no_test_leakage(
    *,
    selection_metrics_period: str,
    test_period_label: str = "test",
) -> None:
    """Selection must not use test-period performance."""
    label = str(selection_metrics_period).lower().strip()
    if label in {test_period_label, "oos", "out_of_sample", "holdout_test"}:
        raise AntiOverfitError(
            f"test leakage: cannot select candidates using period '{selection_metrics_period}'"
        )


def record_evaluated_config(
    record: SelectionRecord,
    config: Mapping[str, Any],
    *,
    metrics: Mapping[str, Any],
    selected: bool,
    split: str = "validation",
) -> None:
    """Append config to evaluated list; unsuccessful unless selected."""
    assert_no_test_leakage(selection_metrics_period=split)
    row = {"config": dict(config), "metrics": dict(metrics), "split": split, "selected": selected}
    record.evaluated_configs.append(row)
    if selected:
        record.selected_config = dict(config)
    else:
        record.unsuccessful_candidates.append(row)


def forbid_blind_optimize_loop() -> bool:
    """Documented: continuous auto-optimizer loops are not implemented."""
    return False


__all__ = [
    "AntiOverfitError",
    "SelectionRecord",
    "assert_chronological_timestamps",
    "assert_no_test_leakage",
    "forbid_blind_optimize_loop",
    "record_evaluated_config",
]
