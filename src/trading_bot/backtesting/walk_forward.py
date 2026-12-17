"""Chronological walk-forward windows (Phase 8).

Windows advance TRAIN → VALIDATION → TEST with no shuffling and no
optimize-on-test. Parameter selection (if any) uses train/val only;
test metrics are recorded untouched.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from trading_bot.backtesting.engine import BacktestEngine
from trading_bot.backtesting.models import BacktestConfig, BacktestRun
from trading_bot.data.candles import Candle


@dataclass(frozen=True, slots=True)
class WalkForwardWindow:
    """One chronological TRAIN / VALIDATION / TEST slice."""

    index: int
    train_start: int
    train_end: int
    validation_start: int
    validation_end: int
    test_start: int
    test_end: int

    def to_dict(self) -> dict[str, int]:
        return {
            "index": self.index,
            "train_start": self.train_start,
            "train_end": self.train_end,
            "validation_start": self.validation_start,
            "validation_end": self.validation_end,
            "test_start": self.test_start,
            "test_end": self.test_end,
        }


@dataclass(frozen=True, slots=True)
class WalkForwardFoldResult:
    window: WalkForwardWindow
    train: BacktestRun | None
    validation: BacktestRun | None
    test: BacktestRun
    selected_params: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "window": self.window.to_dict(),
            "selected_params": dict(self.selected_params),
            "train": None if self.train is None else self.train.to_dict(),
            "validation": None
            if self.validation is None
            else self.validation.to_dict(),
            "test": self.test.to_dict(),
        }


def build_walk_forward_windows(
    timestamps: Sequence[int],
    *,
    train_bars: int,
    validation_bars: int,
    test_bars: int,
    step_bars: int | None = None,
) -> list[WalkForwardWindow]:
    """Build chronological WF windows over sorted bar timestamps.

    No overlap of test windows when step_bars == test_bars (default).
    Raises if lengths are non-positive or data is too short.
    """
    if train_bars <= 0 or validation_bars <= 0 or test_bars <= 0:
        raise ValueError("train/validation/test bar counts must be > 0")
    step = int(step_bars) if step_bars is not None else int(test_bars)
    if step <= 0:
        raise ValueError("step_bars must be > 0")

    ts = sorted(int(t) for t in timestamps)
    n = len(ts)
    need = train_bars + validation_bars + test_bars
    if n < need:
        return []

    windows: list[WalkForwardWindow] = []
    start = 0
    idx = 0
    while start + need <= n:
        tr_a, tr_b = start, start + train_bars
        va_a, va_b = tr_b, tr_b + validation_bars
        te_a, te_b = va_b, va_b + test_bars
        windows.append(
            WalkForwardWindow(
                index=idx,
                train_start=ts[tr_a],
                train_end=ts[tr_b - 1],
                validation_start=ts[va_a],
                validation_end=ts[va_b - 1],
                test_start=ts[te_a],
                test_end=ts[te_b - 1],
            )
        )
        idx += 1
        start += step
    return windows


ParamSelector = Callable[
    [BacktestEngine, Mapping[str, Sequence[Candle]], WalkForwardWindow],
    Mapping[str, Any],
]


@dataclass(slots=True)
class WalkForwardRunner:
    """Run BacktestEngine across walk-forward folds.

    ``param_selector`` (optional) may inspect train/validation only and return
    params recorded on the fold. The test window is always evaluated with the
    engine as provided after selection - never optimized on test.
    """

    engine: BacktestEngine
    train_bars: int
    validation_bars: int
    test_bars: int
    step_bars: int | None = None
    param_selector: ParamSelector | None = None
    run_train: bool = True
    run_validation: bool = True

    def run(
        self,
        candles_by_tf: Mapping[str, Sequence[Candle]],
        *,
        symbol: str | None = None,
    ) -> list[WalkForwardFoldResult]:
        primary_tf = self.engine.config.primary_tf
        primary = list(candles_by_tf.get(primary_tf) or ())
        if not primary:
            raise ValueError(f"no candles for primary_tf={primary_tf!r}")
        timestamps = [int(c.open_time) for c in primary]
        windows = build_walk_forward_windows(
            timestamps,
            train_bars=self.train_bars,
            validation_bars=self.validation_bars,
            test_bars=self.test_bars,
            step_bars=self.step_bars,
        )
        results: list[WalkForwardFoldResult] = []
        for window in windows:
            selected: Mapping[str, Any] = {}
            if self.param_selector is not None:
                # Selector may only use train/val slices internally.
                selected = dict(
                    self.param_selector(self.engine, candles_by_tf, window)
                )

            train_run = None
            val_run = None
            if self.run_train:
                train_run = self._run_slice(
                    candles_by_tf,
                    start=window.train_start,
                    end=window.train_end,
                    symbol=symbol,
                )
            if self.run_validation:
                val_run = self._run_slice(
                    candles_by_tf,
                    start=window.validation_start,
                    end=window.validation_end,
                    symbol=symbol,
                )
            test_run = self._run_slice(
                candles_by_tf,
                start=window.test_start,
                end=window.test_end,
                symbol=symbol,
            )
            results.append(
                WalkForwardFoldResult(
                    window=window,
                    train=train_run,
                    validation=val_run,
                    test=test_run,
                    selected_params=selected,
                )
            )
        return results

    def _run_slice(
        self,
        candles_by_tf: Mapping[str, Sequence[Candle]],
        *,
        start: int,
        end: int,
        symbol: str | None,
    ) -> BacktestRun:
        cfg = self.engine.config
        sliced_cfg = BacktestConfig(
            symbols=cfg.symbols,
            primary_tf=cfg.primary_tf,
            start_ts=int(start),
            end_ts=int(end),
            starting_equity=cfg.starting_equity,
            protected_floor=cfg.protected_floor,
            floor_buffer=cfg.floor_buffer,
            trading_capital=cfg.trading_capital,
            fee_rate_per_side=cfg.fee_rate_per_side,
            slippage_rate_per_side=cfg.slippage_rate_per_side,
            warmup_bars=cfg.warmup_bars,
            strategy_versions=dict(cfg.strategy_versions),
            risk_config=dict(cfg.risk_config),
            engine_version=cfg.engine_version,
            entry_latency_bars=cfg.entry_latency_bars,
            min_score_classification=cfg.min_score_classification,
            allow_short=cfg.allow_short,
        )
        fold_engine = BacktestEngine(
            config=sliced_cfg,
            risk_engine=None,  # fresh RiskEngine per fold
            cost_model=self.engine.cost_model,
            ambiguity_rule=self.engine.ambiguity_rule,
            market_constraints=self.engine.market_constraints,
            data_quality=self.engine.data_quality,
            strategies=self.engine.strategies,
            candidate_factory=self.engine.candidate_factory,
        )
        return fold_engine.run(candles_by_tf, symbol=symbol)


__all__ = [
    "WalkForwardWindow",
    "WalkForwardFoldResult",
    "WalkForwardRunner",
    "build_walk_forward_windows",
    "ParamSelector",
]
