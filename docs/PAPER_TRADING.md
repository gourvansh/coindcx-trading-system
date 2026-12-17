# Paper Trading - Phase 9 (authoritative)

**Status:** Phase 9 DONE.  
**Phase 10:** Ops dashboard implemented - see `docs/DASHBOARD.md`. **Phase 11 DONE** (`docs/AI_ADVISORY.md`). **STOP:** Do **not** start Phase 12 without approval.  
**Live orders:** still hard-disabled (`MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `create_order` → `LiveTradingDisabledError`).

Module roots: `trading_bot.paper`, `trading_bot.execution.paper_broker`.

## Architecture

```
LIVE MARKET DATA (or injectable feed)
  → validate / freshness (Phase 3 authoritative)
  → indicators → structure → regime → strategies → scoring (Phases 4–6)
  → RiskEngine.evaluate() (Phase 7 - sole approval authority)
  → PaperBroker only (never CoinDCX create-order)
  → PortfolioBook → journal → observability
```

Same signal/risk path as live. Fills are simulated. No second risk ruleset.

## Candle scheduling

- Default: **closed-bar only**. Forming candles are ignored.
- Tracker keys: `(symbol, timeframe) → last processed open_time`.
- One decision cycle per newly closed primary candle.
- Restart must not reprocess the same candle (persisted tracker stamps).
- Duplicate / out-of-order / already-processed bars are skipped.

## MTF as-of

- HTF bars are usable only if **closed** at decision time `T` (`strategies.mtf.closed_htf_candles`).
- Missing required HTF, stale HTF (Phase 3 freshness), delayed HTF, clock skew (future as-of / future HTF open), or synthetic HTF when disallowed → **fail closed** (no new entry).
- Never invent replacement market data on outage.

## Paper execution

`PaperBroker` implements a future-compatible surface: submit, ack, fill, partial fill, cancel, entry/exit slip, fees, SL/TP, order/position state.

Lifecycle:

`CANDIDATE → RISK_APPROVED → PAPER_ORDER_SUBMITTED → ACKNOWLEDGED → PARTIAL|FILLED → POSITION_OPEN → CLOSING → CLOSED`  
(+ `CANCELLED` / `REJECTED` / `FAILED` paths). Every transition is journaled.

### vs Phase 8 historical execution (must not be more favorable)

| Topic | Phase 8 | Phase 9 paper |
|-------|---------|----------------|
| Cost rates | Phase 7 `CostModel` via `BacktestCostModel` | Same rates |
| Entry | Next-bar open ± adverse slip (1-bar latency) | Same default latency/slip |
| SL/TP | OHLC + **STOP_FIRST** ambiguity | Same |
| Partials | Not modeled (full fill) | Optional partials; default fraction=1.0 |
| Ack/cancel | N/A | Explicit lifecycle |

Paper never invents better prices, lower fees, or zero slip relative to Phase 8.

## RiskEngine integration

- Every signal candidate is passed through `RiskEngine.evaluate()`.
- Reject / kill / capital-protection / data-unsafe → **never** submits to the paper broker.
- Approve → paper broker only; reservation commit after submit.
- Kill switch and capital protection remain authoritative and block new entries.
- No parallel risk engine.

## Portfolio + risk state

`PortfolioBook` persists cash, equity, trading equity, floors, HWM, opens, exposure, realized/unrealized, fees, slip, daily/weekly PnL, drawdown, consecutive losses - consistent with RiskEngine snapshots (`to_portfolio_state` / `to_capital_state`).

## Persistence + restart recovery

`PaperStateStore` (atomic JSON) persists: positions, orders/fills, portfolio, risk fields, processed candle stamps, HWM, PnL, consecutive losses, system state.

On restart: load → validate → rebuild book/broker/tracker → reconcile paper orders vs positions → resume only if consistent. Corrupt/ambiguous → `PaperStateCorruptError`, fail closed, block entries.

Never treat real exchange positions as paper without explicit init docs (paper book is independent).

## Idempotency

Deterministic `paper_<sha256>` order id from symbol + strategy/version + candle timestamp + candidate identity (`execution.idempotency`). Duplicate processing of the same candidate returns the existing order and does not create a second one.

## Market-data failures

Timeouts, connection fail, malformed, stale, missing, duplicate, out-of-order, timestamp anomaly, rate limit, outage:

- Phase 3 freshness is authoritative.
- No new entries while unhealthy/stale.
- Journal + alert hooks; open paper positions are preserved (managed on subsequent healthy bars per docs).
- Never synthesize replacement candles.

## Watchdog

`PaperWatchdog` blocks new entries on: stale/unhealthy data, stalled loop, store unavailable, corrupted state, repeated failures, risk engine unavailable. Safety is never disabled to keep running.

## Controls / shutdown

Runtime supports start, stop, graceful shutdown, health, pause-new-entries. Kill switch remains authoritative. Dashboard (Phase 10) is a read/control plane over these backends - see `docs/DASHBOARD.md`.

## Observability / journal

`PaperJournal` records startup/shutdown, MD updates, candle close, strategy eval, signals, risk decisions, paper orders/fills, position/PnL, risk/stale/reconcile/errors. Secrets/keys/tokens are redacted.

## Safety locks (unchanged)

- `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`
- `create_order` / `cancel_order` → `LiveTradingDisabledError`
- Paper broker never calls live order endpoints
- If PAPER runtime reaches `LiveBroker` / live create path → fail closed
- Phase 10 dashboard **DONE**; Phase 11 AI advisory **DONE** (`docs/AI_ADVISORY.md`); Phase 12 **not** started

## Limitations

- Paper fills are not exchange matching-engine reality (queue, latency distribution).
- Default partial fraction is 1.0 (full fill) unless configured otherwise.
- Injectable clock + fake market feed are preferred for unit tests (no network).
- Optional Mac/VPS read-only probe remains optional and must not create orders.
