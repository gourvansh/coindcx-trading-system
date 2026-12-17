"""RiskEngine - Phase 7 authoritative evaluator.

Chain: SIGNAL → RISK ENGINE → EXECUTION VALIDATOR → EXECUTION
Risk is FINAL authority. STRONG ≠ tradable. Fail-closed. No martingale.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Callable, Mapping

from trading_bot.risk.authority import RiskAuthority
from trading_bot.risk.capital_service import CapitalService
from trading_bot.risk.costs import DEFAULT_COST_MODEL, CostModel
from trading_bot.risk.decision import RejectionCode, RiskDecision, RiskDecisionState
from trading_bot.risk.journal import InMemoryRiskJournal
from trading_bot.risk.kill_switch import KillSwitch
from trading_bot.risk.limits import should_pause_after_consecutive_losses
from trading_bot.risk.reservation import ExposureReservationBook
from trading_bot.risk.sizing import (
    modeled_risk_for_qty,
    notional_for_qty,
    qty_from_risk,
    reject_if_min_order_overrisk,
    risk_amount_from_equity,
    stop_distance,
)
from trading_bot.risk.state import (
    CapitalRuntimeState,
    ControlFlags,
    DataQualityState,
    MarketConstraints,
    PortfolioState,
)
from trading_bot.strategies.base import SignalCandidate, SignalStatus

if TYPE_CHECKING:
    from config.settings import Settings

AlertHook = Callable[[str, Mapping[str, Any]], None]


def _noop_alert(_event: str, _payload: Mapping[str, Any]) -> None:
    return None


def _candidate_ref(candidate: SignalCandidate) -> str:
    return (
        f"{candidate.strategy_name}:{candidate.symbol}:{candidate.timeframe}:"
        f"{candidate.timestamp}"
    )


@dataclass(slots=True)
class RiskEngineConfig:
    """Limits + knobs for RiskEngine (mirrors Settings / capital.yaml)."""

    max_risk_per_trade: float = 0.005
    max_daily_loss: float = 0.02
    max_weekly_loss: float = 0.05
    max_total_drawdown: float = 0.10
    max_open_positions: int = 2
    max_total_exposure: float = 0.50  # fraction of trading capital
    min_rr_after_costs: float = 1.5
    min_net_edge_r: float = 0.2
    max_consecutive_losses: int = 3
    reject_min_order_overrisk: bool = True
    protected_floor: float = 500.0
    floor_buffer: float = 25.0
    trading_capital: float = 500.0

    @classmethod
    def from_settings(cls, settings: "Settings") -> "RiskEngineConfig":
        return cls(
            max_risk_per_trade=float(settings.MAX_RISK_PER_TRADE),
            max_daily_loss=float(settings.MAX_DAILY_LOSS),
            max_weekly_loss=float(settings.MAX_WEEKLY_LOSS),
            max_total_drawdown=float(settings.MAX_TOTAL_DRAWDOWN),
            max_open_positions=int(settings.MAX_OPEN_POSITIONS),
            max_total_exposure=float(settings.MAX_TOTAL_EXPOSURE),
            min_rr_after_costs=float(settings.MIN_RR_AFTER_COSTS),
            min_net_edge_r=float(settings.MIN_NET_EDGE_R),
            max_consecutive_losses=int(settings.MAX_CONSECUTIVE_LOSSES),
            reject_min_order_overrisk=bool(settings.REJECT_MIN_ORDER_OVERRISK),
            protected_floor=float(settings.PROTECTED_FLOOR),
            floor_buffer=float(settings.FLOOR_BUFFER),
            trading_capital=float(settings.TRADING_CAPITAL),
        )

    def limits_dict(self) -> dict[str, Any]:
        return {
            "max_risk_per_trade": self.max_risk_per_trade,
            "max_daily_loss": self.max_daily_loss,
            "max_weekly_loss": self.max_weekly_loss,
            "max_total_drawdown": self.max_total_drawdown,
            "max_open_positions": self.max_open_positions,
            "max_total_exposure": self.max_total_exposure,
            "min_rr_after_costs": self.min_rr_after_costs,
            "min_net_edge_r": self.min_net_edge_r,
            "max_consecutive_losses": self.max_consecutive_losses,
            "reject_min_order_overrisk": self.reject_min_order_overrisk,
        }


@dataclass(slots=True)
class RiskEngine:
    """Authoritative pre-trade risk evaluator."""

    config: RiskEngineConfig = field(default_factory=RiskEngineConfig)
    capital_service: CapitalService = field(default_factory=CapitalService.default)
    kill_switch: KillSwitch = field(default_factory=KillSwitch)
    cost_model: CostModel = field(default_factory=lambda: DEFAULT_COST_MODEL)
    journal: InMemoryRiskJournal = field(default_factory=InMemoryRiskJournal)
    reservations: ExposureReservationBook = field(default_factory=ExposureReservationBook)
    authority: RiskAuthority = field(default_factory=RiskAuthority)
    alert_hook: AlertHook = field(default=_noop_alert)
    # Latched capital-protection (also mirrored on CapitalRuntimeState)
    capital_protection_active: bool = False
    # Pending-entry cancel hook (stub OK when no live pending)
    cancel_pending_entries_hook: Callable[[], None] | None = None
    # Optional persistence path for kill switch
    kill_switch_path: str | None = None

    @classmethod
    def from_settings(
        cls,
        settings: "Settings",
        *,
        kill_switch: KillSwitch | None = None,
        cost_model: CostModel | None = None,
    ) -> "RiskEngine":
        capital = CapitalService.from_settings(settings)
        return cls(
            config=RiskEngineConfig.from_settings(settings),
            capital_service=capital,
            kill_switch=kill_switch or KillSwitch(),
            cost_model=cost_model or DEFAULT_COST_MODEL,
        )

    # ----- control plane -------------------------------------------------

    def engage_kill_switch(self, reason: str) -> None:
        self.kill_switch.engage(reason)
        self._persist_kill()
        self.journal.record_control(
            event_type="KILL_SWITCH",
            decision=RiskDecisionState.KILL_SWITCH.value,
            reason_code=RejectionCode.KILL_SWITCH_ACTIVE.value,
            reason=reason,
            floor=self.capital_service.operational_floor,
        )
        self.alert_hook(
            "KILL_SWITCH",
            {"reason": reason, "code": RejectionCode.KILL_SWITCH_ACTIVE.value},
        )

    def clear_kill_switch(self, *, human_ack: bool = False) -> None:
        """Human-only clear. AI path must use authority.reject_ai_clear_kill."""
        self.kill_switch.clear(human_ack=human_ack)
        self._persist_kill()
        self.journal.record_control(
            event_type="RESUME",
            decision="KILL_SWITCH_CLEARED",
            reason_code=None,
            reason="human_ack clear",
        )

    def ai_clear_kill_switch(self) -> None:
        """Always raises - AI cannot clear."""
        self.authority.reject_ai_clear_kill(self.kill_switch)

    def enter_capital_protection(self, *, equity: float | None, reason: str) -> None:
        self.capital_protection_active = True
        if self.cancel_pending_entries_hook is not None:
            self.cancel_pending_entries_hook()
        self.journal.record_control(
            event_type="CAPITAL_PROTECTION",
            decision=RiskDecisionState.CAPITAL_PROTECTION.value,
            reason_code=RejectionCode.CAPITAL_PROTECTION_ACTIVE.value,
            reason=reason,
            equity=equity,
            floor=self.capital_service.operational_floor,
        )
        self.alert_hook(
            "CAPITAL_PROTECTION",
            {
                "reason": reason,
                "equity": equity,
                "code": RejectionCode.CAPITAL_PROTECTION_ACTIVE.value,
            },
        )

    def resume_capital_protection(self, *, human_ack: bool = False) -> None:
        """Explicit human resume only - equity rebound does NOT auto-resume."""
        if not human_ack:
            raise PermissionError(
                "resume_capital_protection requires human_ack=True; no auto-resume"
            )
        self.capital_protection_active = False
        self.journal.record_control(
            event_type="RESUME",
            decision="CAPITAL_PROTECTION_CLEARED",
            reason_code=None,
            reason="human_ack resume",
        )

    def _persist_kill(self) -> None:
        if self.kill_switch_path:
            self.kill_switch.save(self.kill_switch_path)

    # ----- evaluate ------------------------------------------------------

    def evaluate(
        self,
        candidate: SignalCandidate,
        *,
        portfolio: PortfolioState,
        capital: CapitalRuntimeState,
        market: MarketConstraints,
        data_quality: DataQualityState,
        control: ControlFlags | None = None,
        reserve: bool = True,
    ) -> RiskDecision:
        """Run ALL risk checks deterministically; return RiskDecision.

        On APPROVED with ``reserve=True``, exposure is atomically reserved.
        Caller must ``release_reservation`` on abort or ``commit_reservation``
        after the position is reflected in portfolio state.
        """
        control = control or ControlFlags(kill_engaged=self.kill_switch.is_engaged)
        cref = _candidate_ref(candidate)
        symbol = candidate.symbol

        # Sync latched protection onto capital snapshot view
        if self.capital_protection_active:
            capital.capital_protection_active = True

        snap = self._snapshot_fields(capital, portfolio)

        def _reject(
            state: RiskDecisionState,
            code: RejectionCode,
            reason: str,
            **kwargs: Any,
        ) -> RiskDecision:
            payload = {**snap, **kwargs}
            d = RiskDecision.reject(
                state=state,
                code=code,
                reason=reason,
                symbol=symbol,
                candidate_ref=cref,
                entry_ref=candidate.entry_ref,
                stop_ref=candidate.invalidation_ref,
                target_ref=candidate.target_ref,
                **payload,
            )
            self.journal.record_decision(
                d,
                limits=self.config.limits_dict(),
                trading_capital=self.config.trading_capital,
            )
            return d

        # 1) Kill switch
        if control.kill_engaged or self.kill_switch.is_engaged:
            return _reject(
                RiskDecisionState.KILL_SWITCH,
                RejectionCode.KILL_SWITCH_ACTIVE,
                f"kill switch engaged: {control.kill_reason or self.kill_switch.reason or 'active'}",
            )

        if control.emergency_stop:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.EMERGENCY_STOP,
                "emergency stop active - no new entries",
            )

        if control.safe_mode:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.SAFE_MODE,
                "safe mode active - no new entries",
            )

        # 2) Data / integrity fail-closed
        if data_quality.risk_state_corrupt:
            return _reject(
                RiskDecisionState.DATA_UNSAFE,
                RejectionCode.RISK_STATE_CORRUPT,
                "risk state corrupt - fail-closed",
            )
        if not data_quality.reconciliation_ok:
            return _reject(
                RiskDecisionState.DATA_UNSAFE,
                RejectionCode.RECONCILIATION_FAILED,
                "reconciliation failed - trading disabled",
            )
        if data_quality.stale or not data_quality.market_data_healthy:
            return _reject(
                RiskDecisionState.DATA_UNSAFE,
                RejectionCode.STALE_DATA,
                "stale or unhealthy market data - no new entries",
            )
        if not data_quality.exchange_constraints_known or not market.known:
            return _reject(
                RiskDecisionState.DATA_UNSAFE,
                RejectionCode.MISSING_EXCHANGE_CONSTRAINTS,
                "exchange constraints unknown - fail-closed",
            )

        # 3) Equity required
        if capital.equity is None:
            return _reject(
                RiskDecisionState.DATA_UNSAFE,
                RejectionCode.MISSING_EQUITY,
                "equity missing - cannot size or enforce floors",
            )

        equity = float(capital.equity)
        capital.update_hwm(equity)
        snap = self._snapshot_fields(capital, portfolio)

        # 4) Capital protection latch / engage
        if capital.capital_protection_active or self.capital_protection_active:
            return _reject(
                RiskDecisionState.CAPITAL_PROTECTION,
                RejectionCode.CAPITAL_PROTECTION_ACTIVE,
                "capital protection active - human resume required",
                equity=equity,
            )

        if equity <= float(capital.operational_floor):
            self.enter_capital_protection(
                equity=equity,
                reason=(
                    f"equity {equity} <= operational_floor {capital.operational_floor}"
                ),
            )
            capital.capital_protection_active = True
            return _reject(
                RiskDecisionState.CAPITAL_PROTECTION,
                RejectionCode.CAPITAL_PROTECTION_ACTIVE,
                f"equity {equity} <= operational_floor {capital.operational_floor}",
                equity=equity,
                operational_floor=capital.operational_floor,
                hwm=capital.hwm,
            )

        # 5) Portfolio validity
        if portfolio.invalid:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.INVALID_POSITION_STATE,
                "portfolio state invalid",
                **{**snap, "equity": equity},
            )

        # 6) Loss limits (fractions of trading capital / HWM)
        trading_cap = float(self.config.trading_capital)
        daily_loss_frac = max(0.0, -float(capital.daily_realized_pnl)) / trading_cap if trading_cap > 0 else 0.0
        weekly_loss_frac = max(0.0, -float(capital.weekly_realized_pnl)) / trading_cap if trading_cap > 0 else 0.0
        if daily_loss_frac >= float(self.config.max_daily_loss) - 1e-15:
            self.alert_hook("DAILY_LOSS_LIMIT", {"frac": daily_loss_frac})
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.DAILY_LOSS_LIMIT,
                f"daily loss {daily_loss_frac:.4f} >= max {self.config.max_daily_loss}",
                equity=equity,
            )
        if weekly_loss_frac >= float(self.config.max_weekly_loss) - 1e-15:
            self.alert_hook("WEEKLY_LOSS_LIMIT", {"frac": weekly_loss_frac})
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.WEEKLY_LOSS_LIMIT,
                f"weekly loss {weekly_loss_frac:.4f} >= max {self.config.max_weekly_loss}",
                equity=equity,
            )
        dd = capital.drawdown_from_hwm()
        if dd is not None and dd >= float(self.config.max_total_drawdown) - 1e-15:
            self.alert_hook("MAX_DRAWDOWN", {"dd": dd})
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.MAX_DRAWDOWN,
                f"drawdown from HWM {dd:.4f} >= max {self.config.max_total_drawdown}",
                equity=equity,
                hwm=capital.hwm,
            )
        if should_pause_after_consecutive_losses(
            capital.consecutive_losses,
            max_allowed=self.config.max_consecutive_losses,
        ):
            self.alert_hook(
                "CONSECUTIVE_LOSSES",
                {"count": capital.consecutive_losses},
            )
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.CONSECUTIVE_LOSSES,
                f"consecutive losses {capital.consecutive_losses} >= "
                f"{self.config.max_consecutive_losses} - human review; no revenge sizing",
                equity=equity,
            )

        # 7) Candidate must be a real signal with refs
        if candidate.status is not SignalStatus.SIGNAL or not candidate.is_signal:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.NOT_A_SIGNAL,
                "candidate is not a SIGNAL - risk will not invent a trade",
                equity=equity,
            )
        if candidate.entry_ref is None or candidate.invalidation_ref is None:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.INVALID_STOP,
                "missing entry_ref or invalidation_ref (stop)",
                equity=equity,
            )

        entry = float(candidate.entry_ref)
        stop = float(candidate.invalidation_ref)
        dist = stop_distance(entry, stop)
        if dist <= 0.0:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.INVALID_STOP,
                "stop distance is zero or invalid",
                equity=equity,
                stop_distance=dist,
            )

        # 8) Trade quality (qty-independent) - need target
        if candidate.target_ref is None:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.MISSING_TARGET,
                "target_ref required to evaluate R:R and net edge after costs",
                equity=equity,
                stop_distance=dist,
            )
        target = float(candidate.target_ref)
        try:
            stop_dist, _gross_rr, rr_after, net_edge = self.cost_model.evaluate_rr_and_edge(
                entry=entry, stop=stop, target=target
            )
        except ValueError:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.INVALID_STOP,
                "cannot evaluate R:R - invalid stop distance",
                equity=equity,
            )

        if rr_after < float(self.config.min_rr_after_costs) - 1e-12:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.RR_TOO_LOW,
                f"R:R after costs {rr_after:.4f} < min {self.config.min_rr_after_costs}",
                equity=equity,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
            )
        if net_edge < float(self.config.min_net_edge_r) - 1e-12:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.NET_EDGE_TOO_LOW,
                f"net edge {net_edge:.4f}R < min {self.config.min_net_edge_r}R",
                equity=equity,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
            )

        # 9) Max positions (open only; reservation handles races)
        if portfolio.open_count >= int(self.config.max_open_positions):
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.MAX_POSITIONS,
                f"open positions {portfolio.open_count} >= max {self.config.max_open_positions}",
                equity=equity,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
            )

        # 10) Sizing from stop distance
        te = capital.trading_equity()
        assert te is not None
        risk_pct = float(self.config.max_risk_per_trade)
        allowed_risk = risk_amount_from_equity(te, risk_pct)
        raw_qty = qty_from_risk(allowed_risk, entry, stop)
        requested_qty = float(raw_qty)
        qty = market.round_qty_down(raw_qty)

        # Rounding must never turn reject into approve: if rounding zeros qty → reject
        if qty <= 0.0:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.ROUNDING_REJECT,
                "qty rounded to zero - reject (never inflate to meet min)",
                equity=equity,
                requested_qty=requested_qty,
                risk_amount=allowed_risk,
                risk_pct=risk_pct,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
                trading_equity=te,
            )

        risk_amt = modeled_risk_for_qty(qty, entry, stop)
        notion = notional_for_qty(qty, entry)

        # Risk after rounding must still respect cap (never approve overrisk)
        if risk_amt > allowed_risk + 1e-9:
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.RISK_TOO_HIGH,
                f"modeled risk {risk_amt:.6f} > allowed {allowed_risk:.6f}",
                equity=equity,
                requested_qty=requested_qty,
                risk_amount=risk_amt,
                risk_pct=risk_pct,
                notional=notion,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
                trading_equity=te,
            )

        # 11) Post-stop floor breach (preventive - not a math guarantee in fast markets)
        if self.capital_service.would_breach_protected_floor(equity, risk_amt):
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.FLOOR_BREACH,
                (
                    f"modeled post-stop equity {equity - risk_amt:.4f} <= "
                    f"protected_floor {self.config.protected_floor}"
                ),
                equity=equity,
                requested_qty=requested_qty,
                risk_amount=risk_amt,
                risk_pct=risk_pct,
                notional=notion,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
                trading_equity=te,
                protected_floor=self.config.protected_floor,
            )

        # 12) Exchange min qty / notional - never inflate risk
        if qty + 1e-15 < float(market.min_qty):
            # Would need larger qty → check overrisk path
            min_qty = float(market.min_qty)
            min_risk = modeled_risk_for_qty(min_qty, entry, stop)
            if self.config.reject_min_order_overrisk and reject_if_min_order_overrisk(
                min_risk, allowed_risk
            ):
                return _reject(
                    RiskDecisionState.REJECTED,
                    RejectionCode.MIN_ORDER_OVERRISK,
                    (
                        f"exchange min_qty {min_qty} implies risk {min_risk:.6f} > "
                        f"allowed {allowed_risk:.6f}; REJECT_MIN_ORDER_OVERRISK"
                    ),
                    equity=equity,
                    requested_qty=requested_qty,
                    risk_amount=min_risk,
                    risk_pct=risk_pct,
                    notional=notional_for_qty(min_qty, entry),
                    expected_rr=rr_after,
                    expected_net_edge_r=net_edge,
                    stop_distance=stop_dist,
                    trading_equity=te,
                )
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.MIN_QTY_NOT_MET,
                f"qty {qty} < exchange min_qty {market.min_qty}",
                equity=equity,
                requested_qty=requested_qty,
                risk_amount=risk_amt,
                risk_pct=risk_pct,
                notional=notion,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
                trading_equity=te,
            )

        if notion + 1e-15 < float(market.min_notional):
            # Scale qty up only to diagnose overrisk - never approve inflated size
            if entry > 0 and market.min_notional > 0:
                need_qty = float(market.min_notional) / abs(entry)
                need_qty = max(need_qty, float(market.min_qty))
                need_qty = market.round_qty_down(need_qty)
                # If step rounding undershoots min notional, step up one tick for diagnosis
                if market.qty_step > 0 and notional_for_qty(need_qty, entry) < float(market.min_notional):
                    need_qty = need_qty + float(market.qty_step)
                need_risk = modeled_risk_for_qty(need_qty, entry, stop)
                if self.config.reject_min_order_overrisk and reject_if_min_order_overrisk(
                    need_risk, allowed_risk
                ):
                    return _reject(
                        RiskDecisionState.REJECTED,
                        RejectionCode.MIN_ORDER_OVERRISK,
                        (
                            f"exchange min_notional implies risk {need_risk:.6f} > "
                            f"allowed {allowed_risk:.6f}; REJECT_MIN_ORDER_OVERRISK"
                        ),
                        equity=equity,
                        requested_qty=requested_qty,
                        risk_amount=need_risk,
                        risk_pct=risk_pct,
                        notional=notional_for_qty(need_qty, entry),
                        expected_rr=rr_after,
                        expected_net_edge_r=net_edge,
                        stop_distance=stop_dist,
                        trading_equity=te,
                    )
            return _reject(
                RiskDecisionState.REJECTED,
                RejectionCode.MIN_NOTIONAL_NOT_MET,
                f"notional {notion} < exchange min_notional {market.min_notional}",
                equity=equity,
                requested_qty=requested_qty,
                risk_amount=risk_amt,
                risk_pct=risk_pct,
                notional=notion,
                expected_rr=rr_after,
                expected_net_edge_r=net_edge,
                stop_distance=stop_dist,
                trading_equity=te,
            )

        # 13) Exposure cap + atomic reservation
        max_exposure_abs = float(self.config.max_total_exposure) * trading_cap
        open_exposure = float(portfolio.total_exposure)
        remaining_before = max(0.0, max_exposure_abs - open_exposure - self.reservations.pending_exposure())

        if not reserve:
            # Check only (no reserve) - still enforce limits
            if open_exposure + notion > max_exposure_abs + 1e-9:
                return _reject(
                    RiskDecisionState.REJECTED,
                    RejectionCode.MAX_EXPOSURE,
                    f"exposure {open_exposure + notion:.4f} > max {max_exposure_abs:.4f}",
                    equity=equity,
                    requested_qty=requested_qty,
                    risk_amount=risk_amt,
                    risk_pct=risk_pct,
                    notional=notion,
                    remaining_exposure=remaining_before,
                    expected_rr=rr_after,
                    expected_net_edge_r=net_edge,
                    stop_distance=stop_dist,
                    trading_equity=te,
                    current_exposure=open_exposure,
                )
            reservation_id = None
            remaining = max(0.0, max_exposure_abs - open_exposure - notion)
        else:
            ok, reservation_id, remaining, reason = self.reservations.try_reserve(
                symbol=symbol,
                notional=notion,
                open_positions=portfolio.open_count,
                open_exposure=open_exposure,
                max_positions=self.config.max_open_positions,
                max_exposure=max_exposure_abs,
            )
            if not ok:
                code = (
                    RejectionCode.MAX_POSITIONS
                    if reason == "MAX_POSITIONS"
                    else RejectionCode.MAX_EXPOSURE
                    if reason == "MAX_EXPOSURE"
                    else RejectionCode.EXPOSURE_RESERVATION_CONFLICT
                    if reason == "EXPOSURE_RESERVATION_CONFLICT"
                    else RejectionCode.INVALID_POSITION_STATE
                )
                return _reject(
                    RiskDecisionState.REJECTED,
                    code,
                    f"reservation failed: {reason}",
                    equity=equity,
                    requested_qty=requested_qty,
                    risk_amount=risk_amt,
                    risk_pct=risk_pct,
                    notional=notion,
                    remaining_exposure=remaining,
                    expected_rr=rr_after,
                    expected_net_edge_r=net_edge,
                    stop_distance=stop_dist,
                    trading_equity=te,
                    current_exposure=open_exposure,
                )

        decision = RiskDecision.approve(
            symbol=symbol,
            candidate_ref=cref,
            approved_qty=qty,
            requested_qty=requested_qty,
            entry_ref=entry,
            stop_ref=stop,
            target_ref=target,
            risk_amount=risk_amt,
            risk_pct=risk_pct,
            notional=notion,
            remaining_exposure=remaining,
            expected_rr=rr_after,
            expected_net_edge_r=net_edge,
            stop_distance=stop_dist,
            equity=equity,
            trading_equity=te,
            protected_floor=float(capital.protected_floor),
            operational_floor=float(capital.operational_floor),
            hwm=float(capital.hwm),
            current_exposure=open_exposure,
            reservation_id=reservation_id,
        )
        self.journal.record_decision(
            decision,
            limits=self.config.limits_dict(),
            trading_capital=self.config.trading_capital,
        )
        return decision

    def release_reservation(self, decision: RiskDecision) -> None:
        self.reservations.release(decision.reservation_id)

    def commit_reservation(self, decision: RiskDecision) -> None:
        self.reservations.commit(decision.reservation_id)

    @staticmethod
    def _snapshot_fields(
        capital: CapitalRuntimeState,
        portfolio: PortfolioState,
    ) -> dict[str, Any]:
        return {
            "equity": capital.equity,
            "trading_equity": capital.trading_equity(),
            "protected_floor": float(capital.protected_floor),
            "operational_floor": float(capital.operational_floor),
            "hwm": float(capital.hwm),
            "current_exposure": float(portfolio.total_exposure),
            "remaining_exposure": 0.0,
        }


__all__ = ["AlertHook", "RiskEngine", "RiskEngineConfig"]
