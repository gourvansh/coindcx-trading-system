"""Shared fixtures for Phase 9 paper tests. No network."""

from __future__ import annotations

from trading_bot.backtesting.portfolio import PortfolioBook
from trading_bot.data.candles import Candle
from trading_bot.execution.paper_broker import PaperBroker, PaperBrokerConfig
from trading_bot.risk.decision import RiskDecision
from trading_bot.risk.engine import RiskEngine, RiskEngineConfig
from trading_bot.risk.state import MarketConstraints
from trading_bot.strategies.base import (
    STRATEGY_VERSION,
    SignalCandidate,
    SignalClassification,
    SignalDirection,
    SignalStatus,
)


def make_candle(
    *,
    pair: str = "BTCINR",
    timeframe: str = "1m",
    open_time: int,
    open: float,
    high: float,
    low: float,
    close: float,
    volume: float = 10.0,
    source: str = "native",
) -> Candle:
    return Candle(
        pair=pair,
        timeframe=timeframe,
        open_time=int(open_time),
        open=float(open),
        high=float(high),
        low=float(low),
        close=float(close),
        volume=float(volume),
        source=source,  # type: ignore[arg-type]
        quality_ok=True,
    )


def make_bars(
    n: int,
    *,
    start: int = 1_700_000_000,
    step: int = 60,
    base: float = 100.0,
    drift: float = 0.5,
    pair: str = "BTCINR",
    timeframe: str = "1m",
) -> list[Candle]:
    out: list[Candle] = []
    p = base
    for i in range(n):
        o = p
        c = p + drift
        h = max(o, c) + 0.2
        l = min(o, c) - 0.2
        out.append(
            make_candle(
                pair=pair,
                timeframe=timeframe,
                open_time=start + i * step,
                open=o,
                high=h,
                low=l,
                close=c,
            )
        )
        p = c
    return out


def long_candidate(
    *,
    ts: int,
    entry: float = 100.0,
    stop: float = 95.0,
    target: float = 110.0,
    symbol: str = "BTCINR",
    strategy_name: str = "trend_following",
    score: float = 90.0,
) -> SignalCandidate:
    return SignalCandidate(
        symbol=symbol,
        timeframe="1m",
        timestamp=int(ts),
        strategy_name=strategy_name,
        strategy_version=STRATEGY_VERSION,
        regime="TREND",
        direction=SignalDirection.LONG,
        status=SignalStatus.SIGNAL,
        entry_ref=float(entry),
        invalidation_ref=float(stop),
        target_ref=float(target),
        classification=SignalClassification.STRONG,
        total_score=float(score),
        rationale="paper test fixture",
    )


def approved_decision(candidate: SignalCandidate, *, qty: float = 1.0) -> RiskDecision:
    return RiskDecision.approve(
        symbol=candidate.symbol,
        candidate_ref=f"{candidate.strategy_name}:{candidate.symbol}:{candidate.timestamp}",
        approved_qty=float(qty),
        requested_qty=float(qty),
        entry_ref=float(candidate.entry_ref or 0),
        stop_ref=float(candidate.invalidation_ref or 0),
        target_ref=float(candidate.target_ref) if candidate.target_ref is not None else None,
        risk_amount=5.0,
        risk_pct=0.005,
        notional=float(qty) * float(candidate.entry_ref or 0),
        remaining_exposure=400.0,
        expected_rr=2.0,
        expected_net_edge_r=0.5,
        stop_distance=abs(float(candidate.entry_ref or 0) - float(candidate.invalidation_ref or 0)),
        equity=1000.0,
        trading_equity=500.0,
        protected_floor=500.0,
        operational_floor=525.0,
        hwm=1000.0,
        current_exposure=0.0,
        reservation_id="res-test",
    )


def make_book() -> PortfolioBook:
    return PortfolioBook(
        starting_equity=1000.0,
        protected_floor=500.0,
        floor_buffer=25.0,
        trading_capital=500.0,
    )


def make_broker(book: PortfolioBook | None = None, **cfg_kwargs: object) -> PaperBroker:
    return PaperBroker(book=book or make_book(), config=PaperBrokerConfig(**cfg_kwargs))  # type: ignore[arg-type]


def loose_risk_engine() -> RiskEngine:
    return RiskEngine(
        config=RiskEngineConfig(
            max_total_exposure=1.0,
            max_open_positions=5,
            trading_capital=500.0,
            max_risk_per_trade=0.05,
            min_rr_after_costs=0.5,
            min_net_edge_r=-1.0,
        )
    )


def loose_market() -> MarketConstraints:
    return MarketConstraints(min_qty=0.0, min_notional=0.0, qty_step=0.0, known=True)
