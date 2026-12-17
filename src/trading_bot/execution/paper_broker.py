"""Phase 9 paper broker - simulated fills only. Never calls CoinDCX create-order.

Future-compatible execution surface: submit / ack / fill / partial / cancel,
entry+exit slip, fees, SL/TP, position/order state.

Differences vs Phase 8 historical execution (paper must NOT be more favorable):
- Phase 8: signal on closed bar T → fill at next-bar open ± adverse slip (1-bar latency).
- Phase 9: same cost rates (BacktestCostModel / Phase 7 CostModel); default entry latency
  is 1 bar at next open ± adverse slip; SL/TP use OHLC with STOP_FIRST ambiguity.
- Phase 9 adds ack / partial / cancel lifecycle; default partial_fraction=1.0 (full fill).
- Paper never invents better prices, lower fees, or zero slip vs Phase 8.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from trading_bot.backtesting.costs import (
    DEFAULT_BACKTEST_COST_MODEL,
    BacktestCostModel,
)
from trading_bot.backtesting.execution import (
    DEFAULT_AMBIGUITY_RULE,
    AmbiguityResolution,
    check_stop_target,
    entry_raw_price,
)
from trading_bot.backtesting.portfolio import OpenBacktestPosition, PortfolioBook
from trading_bot.data.candles import Candle
from trading_bot.execution.idempotency import order_id_from_candidate
from trading_bot.execution.lifecycle import OrderLifecycle, assert_transition
from trading_bot.execution.validator import LiveTradingDisabledError
from trading_bot.risk.decision import RiskDecision, RiskDecisionState
from trading_bot.strategies.base import SignalCandidate
from trading_bot.types import Mode

JournalHook = Callable[[str, Mapping[str, Any]], None]


def _noop_journal(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


@dataclass(slots=True)
class PaperFill:
    order_id: str
    symbol: str
    qty: float
    price: float
    fee: float
    slippage: float
    ts: int
    is_entry: bool
    raw_price: float
    remaining_qty: float = 0.0


@dataclass(slots=True)
class PaperOrder:
    order_id: str
    symbol: str
    strategy_name: str
    strategy_version: str
    direction: str  # LONG | SHORT
    qty: float
    filled_qty: float = 0.0
    lifecycle: OrderLifecycle = OrderLifecycle.CANDIDATE
    candle_timestamp: int = 0
    entry_ref: float | None = None
    stop_ref: float | None = None
    target_ref: float | None = None
    reservation_id: str | None = None
    risk_decision: str = ""
    candidate_ref: str = ""
    avg_fill_price: float | None = None
    entry_fee: float = 0.0
    entry_slippage: float = 0.0
    fills: list[PaperFill] = field(default_factory=list)
    position_trade_id: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def is_long(self) -> bool:
        return self.direction.upper() == "LONG"

    @property
    def remaining_qty(self) -> float:
        return max(0.0, float(self.qty) - float(self.filled_qty))


@dataclass(slots=True)
class PaperBrokerConfig:
    """Paper execution knobs. Defaults align with Phase 8 (not more favorable)."""

    entry_latency_bars: int = 1
    ambiguity: AmbiguityResolution = DEFAULT_AMBIGUITY_RULE
    cost_model: BacktestCostModel = field(
        default_factory=lambda: DEFAULT_BACKTEST_COST_MODEL
    )
    default_partial_fraction: float = 1.0
    mode: Mode = Mode.PAPER


@dataclass(slots=True)
class PaperBroker:
    """Simulated broker. Never invokes exchange create_order / live endpoints."""

    book: PortfolioBook
    config: PaperBrokerConfig = field(default_factory=PaperBrokerConfig)
    journal: JournalHook = field(default=_noop_journal)
    orders: dict[str, PaperOrder] = field(default_factory=dict)
    _pending_entry_bar: dict[str, int] = field(default_factory=dict, repr=False)
    _trade_seq: int = 0
    live_call_attempted: bool = False

    def _paper_guard(self) -> None:
        """Fail closed if runtime is not PAPER or a live client sneaks in."""
        if self.config.mode != Mode.PAPER:
            raise LiveTradingDisabledError(
                f"PaperBroker refuses mode={self.config.mode!r}; PAPER only"
            )
        if getattr(self, "_live_client", None) is not None:
            self.live_call_attempted = True
            raise LiveTradingDisabledError(
                "PaperBroker must never hold a live exchange client"
            )

    def call_live_create_order(self, *args: Any, **kwargs: Any) -> None:
        """Trap for tests - paper path must never reach live create-order."""
        del args, kwargs
        self.live_call_attempted = True
        raise LiveTradingDisabledError(
            "PaperBroker.call_live_create_order is forbidden (Phase 9)"
        )

    def _transition(self, order: PaperOrder, target: OrderLifecycle) -> None:
        assert_transition(order.lifecycle, target)
        prev = order.lifecycle
        order.lifecycle = target
        self.journal(
            "PAPER_LIFECYCLE",
            {
                "order_id": order.order_id,
                "symbol": order.symbol,
                "from": prev.value,
                "to": target.value,
                "filled_qty": order.filled_qty,
                "qty": order.qty,
            },
        )

    def _next_trade_id(self) -> str:
        self._trade_seq += 1
        return f"P{self._trade_seq:06d}"

    # ----- submit / ack / cancel ----------------------------------------

    def submit_from_risk(
        self,
        candidate: SignalCandidate,
        decision: RiskDecision,
        *,
        signal_bar_index: int,
    ) -> PaperOrder:
        """CANDIDATE → RISK_APPROVED → PAPER_ORDER_SUBMITTED (idempotent)."""
        self._paper_guard()
        if not decision.approved or decision.state is not RiskDecisionState.APPROVED:
            raise ValueError("submit_from_risk requires an APPROVED RiskDecision")

        oid = order_id_from_candidate(candidate, side="ENTRY")
        existing = self.orders.get(oid)
        if existing is not None:
            self.journal(
                "PAPER_IDEMPOTENT_HIT",
                {"order_id": oid, "lifecycle": existing.lifecycle.value},
            )
            return existing

        qty = float(decision.approved_qty)
        if qty <= 0:
            raise ValueError("approved_qty must be > 0")

        direction = (
            candidate.direction.value
            if hasattr(candidate.direction, "value")
            else str(candidate.direction)
        )
        order = PaperOrder(
            order_id=oid,
            symbol=str(candidate.symbol),
            strategy_name=str(candidate.strategy_name),
            strategy_version=str(candidate.strategy_version),
            direction=direction,
            qty=qty,
            lifecycle=OrderLifecycle.CANDIDATE,
            candle_timestamp=int(candidate.timestamp),
            entry_ref=candidate.entry_ref,
            stop_ref=candidate.invalidation_ref,
            target_ref=candidate.target_ref,
            reservation_id=decision.reservation_id,
            risk_decision=decision.state.value,
            candidate_ref=decision.candidate_ref or oid,
            meta={"signal_bar_index": int(signal_bar_index)},
        )
        self.orders[oid] = order
        self.journal(
            "PAPER_CANDIDATE",
            {"order_id": oid, "symbol": order.symbol, "qty": qty},
        )
        self._transition(order, OrderLifecycle.RISK_APPROVED)
        self._transition(order, OrderLifecycle.PAPER_ORDER_SUBMITTED)
        self._pending_entry_bar[oid] = int(signal_bar_index)
        return order

    def acknowledge(self, order_id: str) -> PaperOrder:
        self._paper_guard()
        order = self.orders[order_id]
        if order.lifecycle is OrderLifecycle.PAPER_ORDER_SUBMITTED:
            self._transition(order, OrderLifecycle.ACKNOWLEDGED)
        return order

    def cancel(self, order_id: str, *, reason: str = "cancel") -> PaperOrder:
        self._paper_guard()
        order = self.orders[order_id]
        if order.lifecycle in (
            OrderLifecycle.CLOSED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.REJECTED,
            OrderLifecycle.FAILED,
        ):
            return order
        if order.lifecycle in (
            OrderLifecycle.RISK_APPROVED,
            OrderLifecycle.PAPER_ORDER_SUBMITTED,
            OrderLifecycle.ACKNOWLEDGED,
            OrderLifecycle.PARTIAL,
        ):
            self._transition(order, OrderLifecycle.CANCELLED)
            self._pending_entry_bar.pop(order_id, None)
            order.meta["cancel_reason"] = reason
            self.journal("PAPER_CANCEL", {"order_id": order_id, "reason": reason})
            return order
        raise ValueError(f"cannot cancel order in state {order.lifecycle.value}")

    def mark_failed(self, order_id: str, *, reason: str) -> PaperOrder:
        order = self.orders[order_id]
        if order.lifecycle not in (
            OrderLifecycle.CLOSED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.REJECTED,
            OrderLifecycle.FAILED,
        ):
            self._transition(order, OrderLifecycle.FAILED)
            order.meta["fail_reason"] = reason
            self._pending_entry_bar.pop(order_id, None)
        return order

    def mark_rejected(self, order_id: str, *, reason: str) -> PaperOrder:
        order = self.orders[order_id]
        if order.lifecycle in (OrderLifecycle.CANDIDATE, OrderLifecycle.RISK_APPROVED):
            self._transition(order, OrderLifecycle.REJECTED)
        else:
            raise ValueError(f"cannot reject order in state {order.lifecycle.value}")
        order.meta["reject_reason"] = reason
        return order

    # ----- fills ---------------------------------------------------------

    def _apply_entry_fill(
        self,
        order: PaperOrder,
        *,
        bar: Candle,
        fill_qty: float,
        bar_index: int,
    ) -> PaperFill:
        raw = entry_raw_price(bar)
        fill_px, fee, slip = self.config.cost_model.entry_fill(
            raw, fill_qty, is_long=order.is_long
        )
        remaining = max(0.0, order.remaining_qty - float(fill_qty))
        fill = PaperFill(
            order_id=order.order_id,
            symbol=order.symbol,
            qty=float(fill_qty),
            price=float(fill_px),
            fee=float(fee),
            slippage=float(slip),
            ts=int(bar.open_time),
            is_entry=True,
            raw_price=float(raw),
            remaining_qty=remaining,
        )
        prev_qty = float(order.filled_qty)
        new_qty = prev_qty + float(fill_qty)
        if order.avg_fill_price is None or prev_qty <= 0:
            order.avg_fill_price = float(fill_px)
        else:
            order.avg_fill_price = (
                float(order.avg_fill_price) * prev_qty + float(fill_px) * float(fill_qty)
            ) / new_qty
        order.filled_qty = new_qty
        order.entry_fee += float(fee)
        order.entry_slippage += float(slip)
        order.fills.append(fill)
        self.journal(
            "PAPER_FILL",
            {
                "order_id": order.order_id,
                "qty": fill.qty,
                "price": fill.price,
                "fee": fill.fee,
                "slippage": fill.slippage,
                "is_entry": True,
                "bar_index": bar_index,
            },
        )
        return fill

    def try_fill_pending_entries(
        self,
        bar: Candle,
        *,
        bar_index: int,
        symbol: str | None = None,
    ) -> list[PaperFill]:
        """Fill pending entries whose latency has elapsed (next-bar open default)."""
        self._paper_guard()
        latency = max(0, int(self.config.entry_latency_bars))
        out: list[PaperFill] = []
        for oid, signal_idx in list(self._pending_entry_bar.items()):
            order = self.orders[oid]
            if symbol is not None and order.symbol != symbol:
                continue
            if str(bar.pair) != str(order.symbol):
                continue
            if bar_index < int(signal_idx) + latency:
                continue
            if order.lifecycle is OrderLifecycle.PAPER_ORDER_SUBMITTED:
                self.acknowledge(oid)
            if order.lifecycle not in (
                OrderLifecycle.ACKNOWLEDGED,
                OrderLifecycle.PARTIAL,
            ):
                continue

            frac = float(self.config.default_partial_fraction)
            if frac <= 0 or frac > 1:
                raise ValueError("default_partial_fraction must be in (0, 1]")
            fill_qty = order.remaining_qty if frac >= 1.0 else order.remaining_qty * frac
            if fill_qty <= 0:
                self._pending_entry_bar.pop(oid, None)
                continue

            fill = self._apply_entry_fill(
                order, bar=bar, fill_qty=fill_qty, bar_index=bar_index
            )
            out.append(fill)

            if order.remaining_qty <= 1e-12:
                if order.lifecycle is OrderLifecycle.ACKNOWLEDGED:
                    self._transition(order, OrderLifecycle.FILLED)
                elif order.lifecycle is OrderLifecycle.PARTIAL:
                    self._transition(order, OrderLifecycle.FILLED)
                self._open_position_from_order(order, bar_index=bar_index)
                self._pending_entry_bar.pop(oid, None)
            else:
                if order.lifecycle is OrderLifecycle.ACKNOWLEDGED:
                    self._transition(order, OrderLifecycle.PARTIAL)
        return out

    def _open_position_from_order(self, order: PaperOrder, *, bar_index: int) -> None:
        if order.lifecycle is OrderLifecycle.FILLED:
            self._transition(order, OrderLifecycle.POSITION_OPEN)
        stop = (
            float(order.stop_ref)
            if order.stop_ref is not None
            else float(order.avg_fill_price or 0.0)
        )
        target = (
            float(order.target_ref)
            if order.target_ref is not None
            else float(order.avg_fill_price or 0.0)
        )
        trade_id = self._next_trade_id()
        order.position_trade_id = trade_id
        pos = OpenBacktestPosition(
            trade_id=trade_id,
            symbol=order.symbol,
            strategy_name=order.strategy_name,
            strategy_version=order.strategy_version,
            direction=order.direction,
            qty=float(order.filled_qty),
            entry_price=float(order.avg_fill_price or 0.0),
            entry_ts=int(order.fills[-1].ts) if order.fills else int(order.candle_timestamp),
            entry_bar_index=int(bar_index),
            stop=stop,
            target=target,
            entry_fee=float(order.entry_fee),
            entry_slippage=float(order.entry_slippage),
            risk_per_unit=abs(float(order.avg_fill_price or 0.0) - stop),
            reservation_id=order.reservation_id,
            risk_decision=order.risk_decision,
        )
        self.book.open_position(pos)
        self.journal(
            "PAPER_POSITION_OPEN",
            {
                "order_id": order.order_id,
                "trade_id": trade_id,
                "qty": pos.qty,
                "entry_price": pos.entry_price,
            },
        )

    # ----- manage SL/TP --------------------------------------------------

    def manage_open_positions(
        self,
        bar: Candle,
        *,
        symbol: str | None = None,
    ) -> list[str]:
        """Check SL/TP on open paper positions (STOP_FIRST ambiguity)."""
        self._paper_guard()
        closed_ids: list[str] = []
        for pos in list(self.book.positions):
            if symbol is not None and pos.symbol != symbol:
                continue
            if str(bar.pair) != str(pos.symbol):
                continue
            hit = check_stop_target(
                bar,
                is_long=pos.is_long,
                stop=pos.stop,
                target=pos.target,
                ambiguity=self.config.ambiguity,
            )
            if hit.resolved == "NONE" or hit.raw_exit_price is None:
                continue
            order = self._order_for_trade(pos.trade_id)
            if order is not None and order.lifecycle is OrderLifecycle.POSITION_OPEN:
                self._transition(order, OrderLifecycle.CLOSING)
            raw = float(hit.raw_exit_price)
            fill_px, fee, slip = self.config.cost_model.exit_fill(
                raw, pos.qty, is_long=pos.is_long
            )
            reason = "STOP" if hit.resolved == "STOP" else "TARGET"
            if hit.ambiguous:
                reason = "STOP_FIRST_AMBIGUOUS"
            self.book.close_position(
                pos,
                exit_price=fill_px,
                exit_ts=int(bar.open_time),
                exit_fee=fee,
                exit_slippage=slip,
                exit_reason=reason,
                cost_breakdown={
                    "exit_fee": fee,
                    "exit_slippage": slip,
                    "raw_exit": raw,
                    "fill_exit": fill_px,
                },
            )
            if order is not None:
                order.fills.append(
                    PaperFill(
                        order_id=order.order_id,
                        symbol=order.symbol,
                        qty=float(pos.qty),
                        price=float(fill_px),
                        fee=float(fee),
                        slippage=float(slip),
                        ts=int(bar.open_time),
                        is_entry=False,
                        raw_price=raw,
                    )
                )
                if order.lifecycle is OrderLifecycle.CLOSING:
                    self._transition(order, OrderLifecycle.CLOSED)
            closed_ids.append(pos.trade_id)
            self.journal(
                "PAPER_POSITION_CLOSED",
                {
                    "trade_id": pos.trade_id,
                    "reason": reason,
                    "exit_price": fill_px,
                    "fee": fee,
                    "slippage": slip,
                },
            )
        return closed_ids

    def _order_for_trade(self, trade_id: str) -> PaperOrder | None:
        for o in self.orders.values():
            if o.position_trade_id == trade_id:
                return o
        return None

    def open_orders(self) -> list[PaperOrder]:
        terminal = {
            OrderLifecycle.CLOSED,
            OrderLifecycle.CANCELLED,
            OrderLifecycle.REJECTED,
            OrderLifecycle.FAILED,
        }
        return [o for o in self.orders.values() if o.lifecycle not in terminal]

    def snapshot(self) -> dict[str, Any]:
        return {
            "orders": {
                oid: {
                    "order_id": o.order_id,
                    "symbol": o.symbol,
                    "strategy_name": o.strategy_name,
                    "strategy_version": o.strategy_version,
                    "direction": o.direction,
                    "qty": o.qty,
                    "filled_qty": o.filled_qty,
                    "lifecycle": o.lifecycle.value,
                    "candle_timestamp": o.candle_timestamp,
                    "entry_ref": o.entry_ref,
                    "stop_ref": o.stop_ref,
                    "target_ref": o.target_ref,
                    "reservation_id": o.reservation_id,
                    "risk_decision": o.risk_decision,
                    "candidate_ref": o.candidate_ref,
                    "avg_fill_price": o.avg_fill_price,
                    "entry_fee": o.entry_fee,
                    "entry_slippage": o.entry_slippage,
                    "position_trade_id": o.position_trade_id,
                    "meta": dict(o.meta),
                    "fills": [
                        {
                            "order_id": f.order_id,
                            "symbol": f.symbol,
                            "qty": f.qty,
                            "price": f.price,
                            "fee": f.fee,
                            "slippage": f.slippage,
                            "ts": f.ts,
                            "is_entry": f.is_entry,
                            "raw_price": f.raw_price,
                            "remaining_qty": f.remaining_qty,
                        }
                        for f in o.fills
                    ],
                }
                for oid, o in self.orders.items()
            },
            "pending_entry_bar": dict(self._pending_entry_bar),
            "trade_seq": self._trade_seq,
        }

    def restore_snapshot(self, data: Mapping[str, Any]) -> None:
        self.orders.clear()
        self._pending_entry_bar.clear()
        for oid, raw in (data.get("orders") or {}).items():
            fills = [PaperFill(**f) for f in (raw.get("fills") or [])]
            order = PaperOrder(
                order_id=raw["order_id"],
                symbol=raw["symbol"],
                strategy_name=raw["strategy_name"],
                strategy_version=raw["strategy_version"],
                direction=raw["direction"],
                qty=float(raw["qty"]),
                filled_qty=float(raw.get("filled_qty", 0)),
                lifecycle=OrderLifecycle(raw["lifecycle"]),
                candle_timestamp=int(raw.get("candle_timestamp", 0)),
                entry_ref=raw.get("entry_ref"),
                stop_ref=raw.get("stop_ref"),
                target_ref=raw.get("target_ref"),
                reservation_id=raw.get("reservation_id"),
                risk_decision=str(raw.get("risk_decision") or ""),
                candidate_ref=str(raw.get("candidate_ref") or ""),
                avg_fill_price=raw.get("avg_fill_price"),
                entry_fee=float(raw.get("entry_fee") or 0),
                entry_slippage=float(raw.get("entry_slippage") or 0),
                fills=fills,
                position_trade_id=raw.get("position_trade_id"),
                meta=dict(raw.get("meta") or {}),
            )
            self.orders[str(oid)] = order
        self._pending_entry_bar = {
            str(k): int(v) for k, v in (data.get("pending_entry_bar") or {}).items()
        }
        self._trade_seq = int(data.get("trade_seq") or 0)


__all__ = [
    "PaperBroker",
    "PaperBrokerConfig",
    "PaperFill",
    "PaperOrder",
]
