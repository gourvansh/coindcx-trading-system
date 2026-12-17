"""Learning-plane safety locks (Phase 12).

Learning may OBSERVE → ANALYZE → PROPOSE → validate → surface for humans.
It must NEVER silently mutate production strategy/risk/live controls.
"""

from __future__ import annotations


def learning_may_modify_production() -> bool:
    """Learning never mutates production strategy/config. Always False."""
    return False


def learning_may_modify_risk() -> bool:
    """Learning never mutates RiskEngine limits / floor / kill. Always False."""
    return False


def learning_may_enable_live() -> bool:
    """Learning never enables live trading. Always False."""
    return False


def learning_may_place_orders() -> bool:
    """Learning never places orders. Always False."""
    return False


def ai_may_promote_proposal() -> bool:
    """AI may generate proposals but never promote. Always False."""
    return False


def learning_production_config_writable() -> bool:
    """Production config path is read-only to learning code. Always False."""
    return False


__all__ = [
    "ai_may_promote_proposal",
    "learning_may_enable_live",
    "learning_may_modify_production",
    "learning_may_modify_risk",
    "learning_may_place_orders",
    "learning_production_config_writable",
]
