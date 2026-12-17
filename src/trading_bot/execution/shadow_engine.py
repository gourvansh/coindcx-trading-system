"""Phase 14 shadow engine - build intended, estimate would-fill, compare, journal.

NEVER calls CoinDCX create/cancel/edit. Read-only market snapshots only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping

from trading_bot.dashboard.secrets import redact_mapping
from trading_bot.execution.idempotency import shadow_order_id_from_candidate
from trading_bot.execution.shadow_models import (
    IntendedOrder,
    MarketSnapshot,
    ShadowComparison,
    ShadowDailySummary,
    ShadowReport,
    WouldFillEstimate,
)
from trading_bot.risk.costs import DEFAULT_COST_MODEL, CostModel
from trading_bot.risk.decision import RiskDecision, RiskDecisionState

JournalHook = Callable[[str, Mapping[str, Any]], None]


def _noop_journal(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _side_from_candidate(candidate: Any, side: str | None = None) -> str:
    if side is not None:
        return str(side).lower()
    direction = getattr(candidate, "direction", None)
    dir_val = getattr(direction, "value", direction)
    return "buy" if str(dir_val).upper() == "LONG" else "sell"


def build_intended_order(
    candidate: Any,
    decision: RiskDecision,
    *,
    order_type: str = "limit_order",
    side: str | None = None,
    price: float | None = None,
) -> IntendedOrder:
    """Map Risk APPROVED candidate → intended order (no exchange I/O)."""
    if not decision.approved or decision.state is not RiskDecisionState.APPROVED:
        raise ValueError("build_intended_order requires APPROVED RiskDecision")

    qty = float(decision.approved_qty)
    if qty <= 0:
        raise ValueError("approved_qty must be > 0")

    resolved_side = _side_from_candidate(candidate, side)
    entry = price
    if entry is None:
        entry = getattr(decision, "entry_ref", None)
    if entry is None:
        entry = getattr(candidate, "entry_ref", None)
    entry_f = float(entry) if entry is not None else None

    stop = getattr(decision, "stop_ref", None)
    if stop is None:
        stop = getattr(candidate, "invalidation_ref", None)
    target = getattr(decision, "target_ref", None)
    if target is None:
        target = getattr(candidate, "target_ref", None)

    notional = float(getattr(decision, "notional", 0.0) or 0.0)
    if notional <= 0 and entry_f is not None:
        notional = abs(qty * entry_f)

    cid = shadow_order_id_from_candidate(candidate, side="ENTRY")
    return IntendedOrder(
        client_order_id=cid,
        symbol=str(candidate.symbol),
        side=resolved_side,
        order_type=str(order_type),
        qty=qty,
        price=entry_f,
        stop_ref=None if stop is None else float(stop),
        target_ref=None if target is None else float(target),
        candidate_ref=str(getattr(decision, "candidate_ref", "") or ""),
        risk_decision_id=str(decision.state.value),
        reservation_id=getattr(decision, "reservation_id", None),
        notional=notional,
        strategy_name=str(getattr(candidate, "strategy_name", "")),
        strategy_version=str(getattr(candidate, "strategy_version", "")),
        meta={
            "decision_approved": True,
            "risk_amount": float(getattr(decision, "risk_amount", 0.0) or 0.0),
        },
    )


def estimate_would_fill(
    intended: IntendedOrder,
    market: MarketSnapshot,
    *,
    cost_model: CostModel | None = None,
) -> WouldFillEstimate:
    """Estimate fill from public/synthetic book. Never writes to exchange."""
    model = cost_model or DEFAULT_COST_MODEL
    mid = market.resolved_mid()
    bid = float(market.bid) if market.bid is not None else None
    ask = float(market.ask) if market.ask is not None else None
    last = float(market.last) if market.last is not None else None

    is_buy = intended.side.lower() in ("buy", "long", "b")
    slip_rate = float(model.slippage_rate_per_side)
    fee_rate = float(model.fee_rate_per_side)

    if is_buy:
        raw = ask if ask is not None else mid
        available = market.ask_qty
    else:
        raw = bid if bid is not None else mid
        available = market.bid_qty

    if raw is None or float(raw) <= 0:
        return WouldFillEstimate(
            fillable=False,
            estimated_qty=0.0,
            estimated_price=None,
            estimated_fee=0.0,
            estimated_slippage=0.0,
            estimated_notional=0.0,
            reference_mid=mid,
            reference_bid=bid,
            reference_ask=ask,
            reference_last=last,
            model_slippage_rate=slip_rate,
            reject_reason="no_market_price",
            source=market.source,
        )

    raw_f = float(raw)
    if is_buy:
        fill_px = raw_f * (1.0 + slip_rate)
    else:
        fill_px = raw_f * (1.0 - slip_rate)

    qty = float(intended.qty)
    fillable = True
    reject: str | None = None
    fill_qty = qty

    if available is not None and float(available) + 1e-15 < qty:
        fillable = False
        fill_qty = max(0.0, float(available))
        reject = "insufficient_book_qty"

    if intended.order_type.startswith("limit") and intended.price is not None:
        limit_px = float(intended.price)
        if is_buy and fill_px > limit_px * (1.0 + 1e-12):
            fillable = False
            reject = reject or "limit_not_marketable"
            fill_qty = 0.0
        if (not is_buy) and fill_px < limit_px * (1.0 - 1e-12):
            fillable = False
            reject = reject or "limit_not_marketable"
            fill_qty = 0.0

    notional = abs(fill_qty * fill_px) if fill_qty > 0 else 0.0
    fee = notional * fee_rate
    slip_cash = abs(fill_qty) * abs(fill_px - raw_f) if fill_qty > 0 else 0.0

    if fill_qty <= 0:
        fillable = False
        reject = reject or "zero_fill_qty"

    ok = fillable and fill_qty > 0
    return WouldFillEstimate(
        fillable=ok,
        estimated_qty=fill_qty if ok else 0.0,
        estimated_price=fill_px if fill_qty > 0 else None,
        estimated_fee=fee if fill_qty > 0 else 0.0,
        estimated_slippage=slip_cash if fill_qty > 0 else 0.0,
        estimated_notional=notional,
        reference_mid=mid,
        reference_bid=bid,
        reference_ask=ask,
        reference_last=last,
        model_slippage_rate=slip_rate,
        reject_reason=None if ok else reject,
        source=market.source,
    )


def compare_shadow(
    intended: IntendedOrder,
    would_fill: WouldFillEstimate,
) -> ShadowComparison:
    """Compute price / slippage / notional deltas."""
    notes: list[str] = []
    price_delta: float | None = None
    if intended.price is not None and would_fill.estimated_price is not None:
        price_delta = float(would_fill.estimated_price) - float(intended.price)
    elif would_fill.reference_mid is not None and would_fill.estimated_price is not None:
        price_delta = float(would_fill.estimated_price) - float(would_fill.reference_mid)
        notes.append("price_delta_vs_mid")

    notional_delta: float | None = None
    if intended.notional > 0:
        notional_delta = float(would_fill.estimated_notional) - float(intended.notional)

    model_slip_cash = 0.0
    ref = would_fill.reference_mid or intended.price
    if ref is not None and would_fill.model_slippage_rate > 0:
        model_slip_cash = abs(
            float(intended.qty) * float(ref) * float(would_fill.model_slippage_rate)
        )
    slippage_vs_model = float(would_fill.estimated_slippage) - model_slip_cash

    feasible = bool(would_fill.fillable)
    if not feasible and would_fill.reject_reason:
        notes.append(would_fill.reject_reason)

    return ShadowComparison(
        intended=intended,
        would_fill=would_fill,
        price_delta=price_delta,
        slippage_vs_model=slippage_vs_model,
        notional_delta=notional_delta,
        fee_estimate=float(would_fill.estimated_fee),
        feasible=feasible,
        notes=tuple(notes),
    )


@dataclass
class ShadowEngine:
    """Orchestrates intended → would-fill → comparison → journal."""

    cost_model: CostModel = field(default_factory=lambda: DEFAULT_COST_MODEL)
    journal: JournalHook = field(default=_noop_journal)
    reports: list[ShadowReport] = field(default_factory=list)
    _daily: dict[str, ShadowDailySummary] = field(default_factory=dict, repr=False)

    def _journal(self, event: str, payload: Mapping[str, Any]) -> None:
        self.journal(event, redact_mapping(dict(payload)))

    def _day_key(self, ts: str | None = None) -> str:
        if ts:
            return str(ts)[:10]
        return datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def _summary(self, day: str | None = None) -> ShadowDailySummary:
        key = day or self._day_key()
        if key not in self._daily:
            self._daily[key] = ShadowDailySummary(day=key)
        return self._daily[key]

    def run(
        self,
        candidate: Any,
        decision: RiskDecision,
        market: MarketSnapshot,
        *,
        order_type: str = "limit_order",
        side: str | None = None,
        price: float | None = None,
        blocked: bool = False,
        block_reason: str | None = None,
    ) -> ShadowReport:
        """Full shadow path. Does not call create_order under any branch."""
        ts = _utc_now_iso()
        summary = self._summary(self._day_key(ts))
        summary.intents_seen += 1

        if blocked:
            summary.intents_blocked += 1
            if block_reason:
                summary.reject_reasons[block_reason] = (
                    summary.reject_reasons.get(block_reason, 0) + 1
                )
            report = ShadowReport(
                comparison=None,
                recorded=False,
                blocked=True,
                block_reason=block_reason,
                timestamp=ts,
            )
            self.reports.append(report)
            self._journal(
                "SHADOW_BLOCKED",
                {"reason": block_reason, "symbol": getattr(candidate, "symbol", "")},
            )
            return report

        if not decision.approved or decision.state is not RiskDecisionState.APPROVED:
            summary.risk_rejected += 1
            code = getattr(getattr(decision, "rejection_code", None), "value", None)
            report = ShadowReport(
                comparison=None,
                recorded=False,
                blocked=True,
                block_reason=f"risk_not_approved:{code or decision.state.value}",
                timestamp=ts,
            )
            self.reports.append(report)
            self._journal(
                "SHADOW_RISK_REJECTED",
                {
                    "state": decision.state.value,
                    "code": code,
                    "symbol": getattr(candidate, "symbol", ""),
                },
            )
            return report

        intended = build_intended_order(
            candidate, decision, order_type=order_type, side=side, price=price
        )
        would = estimate_would_fill(intended, market, cost_model=self.cost_model)
        comparison = compare_shadow(intended, would)

        summary.intents_recorded += 1
        summary.total_intended_notional += float(intended.notional)
        summary.total_would_notional += float(would.estimated_notional)
        summary.total_fees += float(would.estimated_fee)
        if comparison.feasible:
            summary.fillable += 1
        else:
            summary.not_fillable += 1
            reason = would.reject_reason or "not_fillable"
            summary.reject_reasons[reason] = summary.reject_reasons.get(reason, 0) + 1

        report = ShadowReport(
            comparison=comparison,
            recorded=True,
            blocked=False,
            timestamp=ts,
            client_order_id=intended.client_order_id,
        )
        self.reports.append(report)
        self._journal("SHADOW_COMPARISON", report.to_dict())
        return report

    def daily_summary(self, day: str | None = None) -> ShadowDailySummary:
        return self._summary(day or self._day_key())


__all__ = [
    "ShadowEngine",
    "build_intended_order",
    "compare_shadow",
    "estimate_would_fill",
]
