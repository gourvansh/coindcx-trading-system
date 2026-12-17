"""Position sizing helpers - Phase 0 pure gates (no live trading).

Hard rule: never increase risk merely to satisfy CoinDCX minimum order size.
If the min-order position's modeled risk exceeds MAX_RISK_PER_TRADE → reject.
"""

from __future__ import annotations


def meets_exchange_min_without_overrisk(
    modeled_risk: float,
    max_risk_per_trade: float,
) -> bool:
    """Return True if modeled risk for the sized (min-order) position is allowed.

    Parameters
    ----------
    modeled_risk:
        Absolute risk amount (same units as max_risk_per_trade - typically INR
        rupees of potential loss, or a pre-normalized risk figure). Must be the
        risk implied by satisfying the exchange minimum order size.
    max_risk_per_trade:
        Hard cap (same units as modeled_risk). Config default is often a
        fraction of equity converted to ₹ before calling this helper.

    Returns
    -------
    bool
        True when ``modeled_risk <= max_risk_per_trade`` (trade may proceed
        past this gate). False when accepting the exchange minimum would
        over-risk - caller must REJECT; never inflate the risk budget.
    """
    return float(modeled_risk) <= float(max_risk_per_trade)


def reject_if_min_order_overrisk(
    modeled_risk: float,
    max_risk_per_trade: float,
) -> bool:
    """Return True when the trade must be rejected for min-order over-risk.

    Inverse of :func:`meets_exchange_min_without_overrisk`.
    """
    return not meets_exchange_min_without_overrisk(modeled_risk, max_risk_per_trade)


def passes_min_net_edge(net_edge: float, minimum: float) -> bool:
    """Return True if expected net edge meets the configured minimum.

    Parameters
    ----------
    net_edge:
        Expected net edge **after fees and slippage**, in the same units as
        ``minimum``. With ``MIN_NET_EDGE_R``, both are fractions of risk (R):
        e.g. ``0.2`` means 0.2R.
    minimum:
        Configured threshold (default ``MIN_NET_EDGE_R = 0.2``). Below this
        → NO_TRADE. Do not rely on R:R alone.

    Returns
    -------
    bool
        True when ``net_edge >= minimum``.
    """
    return float(net_edge) >= float(minimum)


def stop_distance(entry: float, stop: float) -> float:
    """Absolute stop distance. Returns 0 if invalid."""
    return abs(float(entry) - float(stop))


def risk_amount_from_equity(trading_equity: float, risk_pct: float) -> float:
    """allowed_risk = trading_equity × risk_pct (MAX_RISK_PER_TRADE)."""
    return max(0.0, float(trading_equity) * float(risk_pct))


def qty_from_risk(allowed_risk: float, entry: float, stop: float) -> float:
    """qty = allowed_risk / |entry − stop|. Never sizes for desired profit.

    Returns 0.0 when stop distance is zero/negative or risk is non-positive.
    """
    dist = stop_distance(entry, stop)
    if dist <= 0.0 or float(allowed_risk) <= 0.0:
        return 0.0
    return float(allowed_risk) / dist


def modeled_risk_for_qty(qty: float, entry: float, stop: float) -> float:
    """Absolute INR risk for a qty given stop distance."""
    return abs(float(qty)) * stop_distance(entry, stop)


def notional_for_qty(qty: float, entry: float) -> float:
    return abs(float(qty)) * abs(float(entry))
