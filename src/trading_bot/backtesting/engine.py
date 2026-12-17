"""Event-driven backtest engine (Phase 8).

Per closed bar T (no look-ahead):
  candle → validate slice → indicators/structure/regime/strategies/score
        → RiskEngine → simulated fill → portfolio

Hard rules enforced here:
- At T only data available at T (HTF bars only if closed).
- Warm-up bars before signals.
- RiskEngine is authoritative - no parallel risk ruleset.
- Ambiguous OHLC (stop+target same bar) → STOP_FIRST (conservative).
- Entries fill at next-bar open ± adverse slippage (never silent close).
- No create_order / live endpoints / Phase 9 paper loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Mapping, Sequence

from trading_bot.backtesting.costs import (
    DEFAULT_BACKTEST_COST_MODEL,
    BacktestCostModel,
)
from trading_bot.backtesting.execution import (
    DEFAULT_AMBIGUITY_RULE,
    AmbiguityResolution,
    check_stop_target,
    entry_raw_price,
    eod_exit_raw_price,
)
from trading_bot.backtesting.metrics import (
    compute_metrics,
    cost_sensitivity_summary,
    regime_attribution,
    strategy_attribution,
)
from trading_bot.backtesting.models import (
    ENGINE_VERSION,
    BacktestConfig,
    BacktestRun,
    ExitReason,
    RejectedCandidateRecord,
)
from trading_bot.backtesting.portfolio import (
    OpenBacktestPosition,
    PortfolioBook,
    marks_from_candles,
)
from trading_bot.data.candles import Candle
from trading_bot.risk.decision import RiskDecision, RiskDecisionState
from trading_bot.risk.engine import RiskEngine
from trading_bot.risk.state import (
    ControlFlags,
    DataQualityState,
    MarketConstraints,
)
from trading_bot.strategies.base import (
    SignalCandidate,
    SignalClassification,
    SignalStatus,
    Strategy,
)
from trading_bot.strategies.evaluate import evaluate_strategies
from trading_bot.strategies.mtf import closed_htf_candles

CandidateFactory = Callable[
    [Mapping[str, Sequence[Candle]], str, int],
    list[SignalCandidate],
]


_TRADE_SEQ = 0


def _trade_id() -> str:
    """Monotonic ids within a process for reproducible journals."""
    global _TRADE_SEQ
    _TRADE_SEQ += 1
    return f"T{_TRADE_SEQ:06d}"


def _score_ok(classification: SignalClassification, minimum: str) -> bool:
    if classification in (SignalClassification.NO_TRADE, SignalClassification.UNSCORED):
        return False
    if minimum.upper() == "STRONG":
        return classification is SignalClassification.STRONG
    return classification in (
        SignalClassification.STRONG,
        SignalClassification.OPTIONAL,
    )


def _available_as_of(
    candles_by_tf: Mapping[str, Sequence[Candle]],
    *,
    primary_tf: str,
    as_of_ts: int,
    primary_end_index: int,
) -> dict[str, list[Candle]]:
    out: dict[str, list[Candle]] = {}
    primary = list(candles_by_tf.get(primary_tf) or ())
    out[primary_tf] = primary[: primary_end_index + 1]
    for tf, series in candles_by_tf.items():
        if tf == primary_tf:
            continue
        out[tf] = closed_htf_candles(list(series), as_of=as_of_ts)
    return out


@dataclass(slots=True)
class PendingEntry:
    candidate: SignalCandidate
    decision: RiskDecision
    signal_bar_index: int
    regime: str
    score: float | None


@dataclass(slots=True)
class BacktestEngine:
    """Chronological closed-bar replay with RiskEngine + simulated execution."""

    config: BacktestConfig
    risk_engine: RiskEngine | None = None
    cost_model: BacktestCostModel = field(
        default_factory=lambda: DEFAULT_BACKTEST_COST_MODEL
    )
    ambiguity_rule: AmbiguityResolution = DEFAULT_AMBIGUITY_RULE
    market_constraints: MarketConstraints = field(
        default_factory=lambda: MarketConstraints(
            min_qty=0.0, min_notional=0.0, qty_step=0.0, known=True
        )
    )
    data_quality: DataQualityState = field(default_factory=DataQualityState)
    strategies: Sequence[Strategy] | None = None
    candidate_factory: CandidateFactory | None = None

    def __post_init__(self) -> None:
        if self.risk_engine is None:
            self.risk_engine = RiskEngine(
                cost_model=self.cost_model.to_risk_cost_model()
            )

    def run(
        self,
        candles_by_tf: Mapping[str, Sequence[Candle]],
        *,
        symbol: str | None = None,
    ) -> BacktestRun:
        cfg = self.config
        primary_tf = cfg.primary_tf
        primary = list(candles_by_tf.get(primary_tf) or ())
        if not primary:
            raise ValueError(f"no candles for primary_tf={primary_tf!r}")

        if cfg.start_ts is not None:
            primary = [c for c in primary if int(c.open_time) >= int(cfg.start_ts)]
        if cfg.end_ts is not None:
            primary = [c for c in primary if int(c.open_time) <= int(cfg.end_ts)]
        if not primary:
            raise ValueError("no primary candles in configured period")

        series_map: dict[str, Sequence[Candle]] = dict(candles_by_tf)
        series_map[primary_tf] = primary

        pair = symbol or primary[0].pair
        book = PortfolioBook(
            starting_equity=float(cfg.starting_equity),
            protected_floor=float(cfg.protected_floor),
            floor_buffer=float(cfg.floor_buffer),
            trading_capital=float(cfg.trading_capital),
        )

        global _TRADE_SEQ
        _TRADE_SEQ = 0
        rejections: list[RejectedCandidateRecord] = []
        pending: PendingEntry | None = None
        candidates_seen = 0
        approved_count = 0

        latency = max(0, int(cfg.entry_latency_bars))
        warmup = max(0, int(cfg.warmup_bars))

        for i, bar in enumerate(primary):
            ts = int(bar.open_time)
            book.maybe_roll_periods(ts)

            # 1) Manage opens on this bar OHLC before new risk
            self._manage_opens(book, bar, bar_index=i)

            # 2) Fill pending entry at this bar open
            if pending is not None and i >= pending.signal_bar_index + latency:
                self._fill_pending(book, pending, bar, fill_bar_index=i)
                pending = None

            # 3) Equity mark
            marks = marks_from_candles(book.positions, float(bar.close))
            book.record_equity(ts, marks)

            if i < warmup:
                continue
            if pending is not None:
                continue

            available = _available_as_of(
                series_map,
                primary_tf=primary_tf,
                as_of_ts=ts,
                primary_end_index=i,
            )
            for tf in list(available):
                available[tf] = [c for c in available[tf] if c.pair == pair]

            if self.candidate_factory is not None:
                cands = list(self.candidate_factory(available, primary_tf, i))
            else:
                cands = evaluate_strategies(
                    available,
                    primary_tf=primary_tf,
                    strategies=self.strategies,
                    symbol=pair,
                )

            for cand in cands:
                if cand.status is not SignalStatus.SIGNAL:
                    continue
                candidates_seen += 1

                if not _score_ok(cand.classification, cfg.min_score_classification):
                    rejections.append(
                        RejectedCandidateRecord(
                            timestamp=ts,
                            symbol=cand.symbol,
                            strategy_name=cand.strategy_name,
                            strategy_version=cand.strategy_version,
                            rejection_code="SCORE_GATE",
                            rejection_reason=(
                                f"classification {cand.classification.value} "
                                f"below {cfg.min_score_classification}"
                            ),
                            risk_decision="REJECTED",
                            entry_ref=cand.entry_ref,
                            stop_ref=cand.invalidation_ref,
                            target_ref=cand.target_ref,
                            score=cand.total_score,
                            regime=cand.regime,
                            candidate_ref=(
                                f"{cand.strategy_name}:{cand.symbol}:{cand.timestamp}"
                            ),
                        )
                    )
                    continue

                if not cfg.allow_short and cand.direction is not None:
                    if cand.direction.value == "SHORT":
                        continue

                marks = marks_from_candles(book.positions, float(bar.close))
                decision = self.risk_engine.evaluate(
                    cand,
                    portfolio=book.to_portfolio_state(),
                    capital=book.to_capital_state(marks),
                    market=self.market_constraints,
                    data_quality=self.data_quality,
                    control=ControlFlags(
                        kill_engaged=bool(self.risk_engine.kill_switch.is_engaged)
                    ),
                    reserve=True,
                )

                if not decision.approved:
                    code = (
                        decision.rejection_code.value
                        if decision.rejection_code is not None
                        else decision.state.value
                    )
                    rejections.append(
                        RejectedCandidateRecord(
                            timestamp=ts,
                            symbol=cand.symbol,
                            strategy_name=cand.strategy_name,
                            strategy_version=cand.strategy_version,
                            rejection_code=str(code),
                            rejection_reason=decision.rejection_reason
                            or decision.state.value,
                            risk_decision=decision.state.value,
                            entry_ref=cand.entry_ref,
                            stop_ref=cand.invalidation_ref,
                            target_ref=cand.target_ref,
                            score=cand.total_score,
                            regime=cand.regime,
                            candidate_ref=decision.candidate_ref or "",
                        )
                    )
                    if decision.state is RiskDecisionState.CAPITAL_PROTECTION:
                        book.capital_protection_events += 1
                    if decision.state is RiskDecisionState.KILL_SWITCH:
                        book.kill_events += 1
                    continue

                approved_count += 1
                pe = PendingEntry(
                    candidate=cand,
                    decision=decision,
                    signal_bar_index=i,
                    regime=str(cand.regime),
                    score=cand.total_score,
                )
                if latency == 0:
                    # Fixture-only path: fill on same bar open (caller must
                    # ensure the factory does not use this bar's OHLC for the
                    # signal). Production default latency is 1.
                    self._fill_pending(book, pe, bar, fill_bar_index=i)
                else:
                    pending = pe
                break  # at most one new entry attempt per bar

        if pending is not None:
            self.risk_engine.release_reservation(pending.decision)
            pending = None

        if primary:
            last = primary[-1]
            self._liquidate_all(book, last, bar_index=len(primary) - 1)
            book.record_equity(
                int(last.open_time),
                marks_from_candles(book.positions, float(last.close)),
            )

        metrics = compute_metrics(
            book.closed_trades,
            equity_curve=book.equity_curve,
            rejections=rejections,
            candidates=candidates_seen,
            approved=approved_count,
            capital_protection_events=book.capital_protection_events,
            kill_events=book.kill_events,
            peak_exposure=book.peak_exposure,
            trading_capital=float(cfg.trading_capital),
        )
        attributions = {
            "regime": [b.to_dict() for b in regime_attribution(book.closed_trades)],
            "strategy": [b.to_dict() for b in strategy_attribution(book.closed_trades)],
        }
        cost_stats = {
            "total_fees": float(book.total_fees),
            "total_slippage": float(book.total_slippage),
            "fee_rate_per_side": float(self.cost_model.fee_rate_per_side),
            "slippage_rate_per_side": float(self.cost_model.slippage_rate_per_side),
        }
        equity_end = book.equity()
        warnings = list(metrics.warnings)
        warnings.append(
            "Entry fills use next-bar open ± adverse slippage "
            f"(latency={latency} bar(s)); close is never a silent entry fill."
        )
        warnings.append(
            f"Ambiguous OHLC rule: {self.ambiguity_rule.value} (conservative)."
        )

        return BacktestRun(
            run_id=BacktestRun.new_run_id(),
            fingerprint=cfg.fingerprint(),
            period_start=int(primary[0].open_time) if primary else None,
            period_end=int(primary[-1].open_time) if primary else None,
            equity_start=float(cfg.starting_equity),
            equity_end=float(equity_end),
            net_pnl=float(equity_end - cfg.starting_equity),
            max_drawdown=float(metrics.max_drawdown),
            metrics=metrics,
            trades=tuple(book.closed_trades),
            rejections=tuple(rejections),
            equity_curve=tuple(book.equity_curve),
            cost_stats=cost_stats,
            attributions=attributions,
            warnings=tuple(warnings),
            config={
                "fingerprint": cfg.fingerprint(),
                "engine_version": ENGINE_VERSION,
                "primary_tf": cfg.primary_tf,
                "symbols": list(cfg.symbols),
                "fee_rate_per_side": cfg.fee_rate_per_side,
                "slippage_rate_per_side": cfg.slippage_rate_per_side,
                "warmup_bars": cfg.warmup_bars,
                "entry_latency_bars": cfg.entry_latency_bars,
                "ambiguity_rule": self.ambiguity_rule.value,
            },
        )

    # ----- internals -----------------------------------------------------

    def _fill_pending(
        self,
        book: PortfolioBook,
        pending: PendingEntry,
        bar: Candle,
        *,
        fill_bar_index: int,
    ) -> None:
        cand = pending.candidate
        decision = pending.decision
        qty = float(decision.approved_qty)
        if qty <= 0:
            self.risk_engine.release_reservation(decision)
            return
        is_long = cand.direction.value == "LONG"
        raw = entry_raw_price(bar)
        fill, fee, slip = self.cost_model.entry_fill(raw, qty, is_long=is_long)
        stop = (
            float(cand.invalidation_ref)
            if cand.invalidation_ref is not None
            else fill
        )
        target = float(cand.target_ref) if cand.target_ref is not None else fill
        risk_pu = abs(fill - stop)
        pos = OpenBacktestPosition(
            trade_id=_trade_id(),
            symbol=cand.symbol,
            strategy_name=cand.strategy_name,
            strategy_version=cand.strategy_version,
            direction="LONG" if is_long else "SHORT",
            qty=qty,
            entry_price=fill,
            entry_ts=int(bar.open_time),
            entry_bar_index=fill_bar_index,
            stop=stop,
            target=target,
            entry_fee=fee,
            entry_slippage=slip,
            risk_per_unit=risk_pu if risk_pu > 0 else 1e-9,
            regime=pending.regime,
            score=pending.score,
            reservation_id=decision.reservation_id,
            risk_decision=decision.state.value,
        )
        book.open_position(pos)
        self.risk_engine.commit_reservation(decision)

    def _manage_opens(
        self, book: PortfolioBook, bar: Candle, *, bar_index: int
    ) -> None:
        for pos in list(book.positions):
            hit = check_stop_target(
                bar,
                is_long=pos.is_long,
                stop=pos.stop,
                target=pos.target,
                ambiguity=self.ambiguity_rule,
            )
            if hit.resolved == "NONE" or hit.raw_exit_price is None:
                continue
            reason = (
                ExitReason.STOP.value
                if hit.resolved == "STOP"
                else ExitReason.TARGET.value
            )
            self._exit(
                book,
                pos,
                raw_price=float(hit.raw_exit_price),
                exit_ts=int(bar.open_time),
                exit_reason=reason,
                bar_index=bar_index,
            )

    def _exit(
        self,
        book: PortfolioBook,
        pos: OpenBacktestPosition,
        *,
        raw_price: float,
        exit_ts: int,
        exit_reason: str,
        bar_index: int,
    ) -> None:
        fill, fee, slip = self.cost_model.exit_fill(
            raw_price, pos.qty, is_long=pos.is_long
        )
        breakdown = self.cost_model.build_breakdown(
            entry_fee=pos.entry_fee,
            exit_fee=fee,
            entry_slippage=pos.entry_slippage,
            exit_slippage=slip,
        ).to_dict()
        trade = book.close_position(
            pos,
            exit_price=fill,
            exit_ts=exit_ts,
            exit_fee=fee,
            exit_slippage=slip,
            exit_reason=exit_reason,
            cost_breakdown=breakdown,
        )
        hold = max(0, bar_index - int(pos.entry_bar_index))
        book.set_hold_bars(trade.trade_id, hold)

    def _liquidate_all(
        self, book: PortfolioBook, bar: Candle, *, bar_index: int
    ) -> None:
        raw = eod_exit_raw_price(bar)
        for pos in list(book.positions):
            self._exit(
                book,
                pos,
                raw_price=raw,
                exit_ts=int(bar.open_time),
                exit_reason=ExitReason.END_OF_DATA.value,
                bar_index=bar_index,
            )


def run_cost_sensitivity(
    engine: BacktestEngine,
    candles_by_tf: Mapping[str, Sequence[Candle]],
    *,
    fee_mult: float = 2.0,
    slip_mult: float = 2.0,
    symbol: str | None = None,
) -> dict[str, float]:
    """Report-only fee/slippage sensitivity (does not retune strategies)."""
    base = engine.run(candles_by_tf, symbol=symbol)
    fee_cm = BacktestCostModel(
        fee_rate_per_side=engine.cost_model.fee_rate_per_side * fee_mult,
        slippage_rate_per_side=engine.cost_model.slippage_rate_per_side,
    )
    slip_cm = BacktestCostModel(
        fee_rate_per_side=engine.cost_model.fee_rate_per_side,
        slippage_rate_per_side=engine.cost_model.slippage_rate_per_side * slip_mult,
    )
    high_fee = BacktestEngine(
        config=engine.config,
        risk_engine=RiskEngine(cost_model=fee_cm.to_risk_cost_model()),
        cost_model=fee_cm,
        ambiguity_rule=engine.ambiguity_rule,
        market_constraints=engine.market_constraints,
        data_quality=engine.data_quality,
        strategies=engine.strategies,
        candidate_factory=engine.candidate_factory,
    ).run(candles_by_tf, symbol=symbol)
    high_slip = BacktestEngine(
        config=engine.config,
        risk_engine=RiskEngine(cost_model=slip_cm.to_risk_cost_model()),
        cost_model=slip_cm,
        ambiguity_rule=engine.ambiguity_rule,
        market_constraints=engine.market_constraints,
        data_quality=engine.data_quality,
        strategies=engine.strategies,
        candidate_factory=engine.candidate_factory,
    ).run(candles_by_tf, symbol=symbol)
    return cost_sensitivity_summary(base.net_pnl, high_fee.net_pnl, high_slip.net_pnl)


__all__ = [
    "BacktestEngine",
    "PendingEntry",
    "CandidateFactory",
    "run_cost_sensitivity",
]
