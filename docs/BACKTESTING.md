# Backtesting - Phase 8 (authoritative)

**Status:** Phase 8 DONE. Event-driven backtest + walk-forward.  
**Phase 8 DONE.** Phase 9 paper runtime - `docs/PAPER_TRADING.md`. Phase 10 dashboard - `docs/DASHBOARD.md`. **Phase 11 DONE.** **STOP before Phase 12** (learning automation) without approval.

Module root: `trading_bot.backtesting`.

## Pipeline

```
Candle (closed bar T)
  → as-of slice (primary[:T], HTF only if closed)
  → indicators → structure → regime → strategies → score
  → RiskEngine (authoritative)
  → simulated fill → portfolio / journal / metrics
```

RiskEngine is the **only** approval authority. High score ≠ execute. No parallel risk ruleset.

## Event model

- Bars are processed in chronological order.
- At time T the engine may only observe data available at T.
- Higher-timeframe candles are included only when **closed** at `as_of` (`strategies.mtf.closed_htf_candles`).
- `warmup_bars` must elapse before candidates are evaluated.
- Deterministic: identical inputs → identical economic results (trade ids are sequential within a run).

## Execution assumptions

| Topic | Convention |
|-------|------------|
| Signal timing | Evaluated on a **closed** bar |
| Entry fill | **Next bar open** ± adverse slippage (`entry_latency_bars`, default 1) |
| Entry never | Silent use of signal-bar **close** |
| Stop / target | Checked on subsequent bars' OHLC |
| Ambiguous OHLC | **STOP_FIRST** - if stop and target both touched in the same bar, assume stop (worse outcome). Never pick the profitable path. |
| End of data | Open positions liquidated at final bar **close**, labeled `END_OF_DATA` |
| Latency | Documented 1-bar signal→fill delay; no intrabar latency model beyond that |
| Partial fills | Not modeled in Phase 8 (full fill at computed price) |

## Fees & slippage

Aligned with Phase 7 `trading_bot.risk.costs.CostModel`:

- Defaults: fee **10 bps**/side, slippage **5 bps**/side (adverse).
- Entry and exit each pay fee + slippage.
- Journal stores gross PnL, fees, slippage, net PnL, and a cost breakdown.
- Sensitivity helper `run_cost_sensitivity` reports baseline vs higher fee vs higher slippage - **report only**, does not retune strategies.

## Portfolio accounting

`PortfolioBook` tracks: starting equity, cash, trading equity, protected/operational floor, HWM, open positions, exposure, realized/unrealized PnL, fees, slippage, daily/weekly realized PnL, drawdown, consecutive losses.

Snapshots feed Phase 7 `RiskEngine` via `to_portfolio_state` / `to_capital_state`. RiskEngine remains authoritative for approvals (floor, daily/weekly, DD, max positions/exposure, RR, net edge, min-order overrisk, stale data, kill, etc.).

## Rejection accounting

Every non-approved candidate is journaled as `RejectedCandidateRecord` with RiskEngine `rejection_code` / reason (or `SCORE_GATE` when classification fails the configured minimum).

## Trade journal fields

`TradeRecord`: trade id, symbol, strategy/version, timestamps, entry/stop/targets, qty, gross/fees/slippage/net, R multiple, hold bars, exit reason, regime, score, risk decision, cost breakdown.

## Metrics

`compute_metrics` reports:

- Returns: total/net/gross, avg trade, avg win/loss
- Trade stats: candidates/approved/rejected/executed, win rate, avg/median R, expectancy, profit factor
- Risk: max DD, DD duration, max consecutive losses, exposure utilization, capital-protection events, kill events
- Sharpe-/Sortino-like only when sample is sufficient (≥30 trades and ≥60 equity points); otherwise withheld with a warning

Regime and strategy attribution are report-only (no param changes).

## Walk-forward

`build_walk_forward_windows` / `WalkForwardRunner`:

- Chronological TRAIN → VALIDATION → TEST windows moving forward
- No shuffle; no optimize-on-test
- If a param selector is supplied, it may use train/val only; test is evaluated untouched
- Each fold records window bounds, params, and metrics

## Reproducibility - `BacktestRun`

Machine-readable contract: run id, config fingerprint (data range, symbols, TF, strategy versions, risk config, fee/slippage, engine version), period, equity start/end, net PnL, DD, trade/risk/rejection/cost stats, attributions, warnings.

## Limitations

- OHLC ambiguity uses a single conservative rule; true intrabar path is unknown.
- No partial fills, no queue model, no exchange latency distribution.
- Net edge / RR gates still use Phase 7 target-conditional cost model.
- Sharpe/Sortino-like are bar-return heuristics, not live performance guarantees.
- Single-process reservation book (same as Phase 7).

## Safety locks (unchanged)

- `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`
- `create_order` / `cancel_order` → `LiveTradingDisabledError`
- Backtest never calls live endpoints or mutates production
- Phase 9 paper orchestration **not** started
