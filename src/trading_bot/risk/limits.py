"""Risk limit helpers - Phase 0 pure gates (no live trading).

Daily/weekly/DD wiring comes in later phases. Consecutive-loss pause is
implemented here as a documented pure helper with default max = 3.
"""

from __future__ import annotations

# Default matches config/settings.MAX_CONSECUTIVE_LOSSES and capital.yaml.
DEFAULT_MAX_CONSECUTIVE_LOSSES: int = 3


def should_pause_after_consecutive_losses(
    count: int,
    max_allowed: int = DEFAULT_MAX_CONSECUTIVE_LOSSES,
) -> bool:
    """Return True when new entries must pause after a losing streak.

    After the threshold: pause new entries and perform strategy / regime /
    execution review. Never revenge-trade or increase size to recover.

    Parameters
    ----------
    count:
        Number of consecutive closed losses (non-negative integer semantics).
    max_allowed:
        Configurable threshold; default is 3.

    Returns
    -------
    bool
        True when ``count >= max_allowed`` (pause). False when trading may
        continue from this gate's perspective.
    """
    return int(count) >= int(max_allowed)
