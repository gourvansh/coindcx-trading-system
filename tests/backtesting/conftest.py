"""Shared fixtures for Phase 8 backtesting tests. No network."""

from __future__ import annotations

from trading_bot.data.candles import Candle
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
        source="native",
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
    entry: float,
    stop: float,
    target: float,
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
        rationale="test fixture",
    )


def loose_risk_engine() -> RiskEngine:
    return RiskEngine(
        config=RiskEngineConfig(
            max_total_exposure=1.0,
            max_open_positions=5,
            trading_capital=500.0,
            max_risk_per_trade=0.02,
        )
    )


def loose_market() -> MarketConstraints:
    return MarketConstraints(min_qty=0.0, min_notional=0.0, qty_step=0.0, known=True)
