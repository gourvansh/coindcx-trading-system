# CoinDCX Trading System - Authoritative Architecture

**Status:** Phase 15 DONE (tiny-live; defaults PAPER / ENABLE_LIVE_ORDERS=false / ALLOW_FULL_LIVE=false; Phase 16 NOT started)  
**Authority:** This file is the **only** architecture source of truth. Do not create competing `ARCHITECTURE*.md` at repo root or under `docs/`.  
**Capital model:** Total ₹1,000 · Trading capital ₹500 · Protected floor ₹500 · Configurable `FLOOR_BUFFER` (example operational stop ₹525)  
**Defaults:** `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`  
**Exchange:** CoinDCX official REST + WebSocket only (no scraping) · Spot v1 only · Base `https://api.coindcx.com`  
**Docs:** https://docs.coindcx.com/

> Reality check: ₹1,000 → ₹1,00,000 in 5 days is **not** a strategy target. Optional `TARGET_EQUITY` / `TARGET_DATE` are dashboard labels only. Risk never scales to chase them.

---

## 1. Principles

### Priority hierarchy (non-negotiable)

```
SURVIVAL > RISK > DATA QUALITY > TRADE QUALITY > EXECUTION > PROFIT
```

### Fail-closed defaults

- Prefer no trade over unsafe trade.
- Stale, incomplete, or contradictory data → no new entries.
- Any reconcile mismatch → disable trading until human clears.
- Unknown system state → `SAFE_MODE` or `EMERGENCY_STOP`.
- Live order APIs remain unreachable under defaults. Phase 13 path requires dual enable + live auth SM + all gates (`docs/LIVE_EXECUTION.md`).

### Hard bans

- Martingale / revenge sizing / target-chasing leverage
- AI overriding risk or clearing kill switch
- Secrets in git, logs, LLM prompts, Telegram, or image layers
- Trading on stale market data
- Live orders in Phases 0–12

---

## 2. Capital model and floor buffer

| Concept | Default | Meaning |
|---------|---------|---------|
| Total capital | ₹1,000 | Full account equity baseline at start |
| Protected floor (`PROTECTED_FLOOR`) | ₹500 | Absolute reserve; never intentionally deploy |
| Trading capital | ₹500 | Only this slice is at risk for sizing |
| Floor buffer (`FLOOR_BUFFER`) | ₹25 (example) | Extra cushion above protected floor |
| Operational floor | `PROTECTED_FLOOR + FLOOR_BUFFER` | Example ₹525 - enter capital protection at or below this |

**Rules:**

1. `operational_floor = protected_floor + floor_buffer`
2. If `equity <= operational_floor` → enter `CAPITAL_PROTECTION` (no new risk).
3. If a proposed trade’s estimated post-trade equity would be `<= protected_floor` → **reject** the trade.
4. Resume from capital protection requires **explicit human acknowledgment** (never AI).
5. Buffer is configurable; protected floor remains the hard absolute.

### Capital and profit protection

- Track high-water mark (HWM) of equity.
- Raise a `dynamic_equity_floor` as HWM rises (profit lock-in policy; parameters in `config/capital.yaml`).
- On drawdown from HWM beyond `MAX_TOTAL_DRAWDOWN`, cut risk and prefer `SAFE_MODE`.
- Floor breach path: cancel pending entries → reduce/close per emergency policy → `CAPITAL_PROTECTION` → alert → **manual resume only**.

---

## 3. Modes and live lock

| Mode | Purpose | Live orders |
|------|---------|-------------|
| `BACKTEST` | Historical replay | Never |
| `PAPER` | Simulated fills, real/public data allowed | Never |
| `SHADOW_LIVE` | Intent vs would-fill comparison | Never (no create-order) |
| `LIVE_TINY` | Tiny notional live (Phase 15 DONE) | Dual enable + auth + checklist + tiny caps + all Phase 13 gates |
| `LIVE` | Full live (post-tiny promotion) | Only if `ENABLE_LIVE_ORDERS=true` and all guards clear |

**Live lock helper (fail-closed):** coarse check in `live_orders_allowed`; full Phase 13 gate set in `evaluate_live_gates` / `ExecutionValidator` (see `docs/LIVE_EXECUTION.md`). Minimum:

- `MODE` ∈ {`LIVE_TINY`, `LIVE`}
- `ENABLE_LIVE_ORDERS=true`
- Explicit live authorization `AUTHORIZED` (human SM; not restored on restart)
- Kill switch **not** engaged; capital / emergency / safe clear
- Credentials, live env (`mac`/`vps`/`mock_test`), fresh data, reconcile healthy, equity known
- Candidate freshness, idempotency clear, exchange constraints OK, Risk `APPROVED`

Default config → live **never** allowed. `PAPER` → live **never** allowed.

Promotion is gated, audited, and reversible. Phase 13 path + Phase 14 shadow + Phase 15 tiny-live (`docs/TINY_LIVE.md`) DONE; Phase 16 NOT started.

---

## 4. Six planes

1. **Control plane** - Orchestrator FSM, kill switch, capital protection, emergency stop  
2. **Data plane** - Market ingest → schema/freshness validate → store (Postgres + Redis)  
3. **Decision plane** - Regime → strategies → signal scoring → AI advisory (advisory only; never executes)  
4. **Risk plane (final authority)** - Sizing, floors, DD, exposure, daily/weekly loss, consecutive loss, overtrading  
5. **Execution plane** - Phase 14 shadow-live + Phase 13 gated live + Phase 15 tiny-live checklist/caps; defaults still PAPER  
6. **Ops plane** - Logging, metrics, dashboard, Telegram alerts

```
┌─────────────────────────────────────────────────────────────┐
│  Dashboard (FastAPI + React)  │  Telegram Alerts  │  Kill Switch │
└──────────────────────┬──────────────────────────────────────┘
                       │
┌──────────────────────▼──────────────────────────────────────┐
│                     ORCHESTRATOR (main loop)                  │
│  STARTING → DATA_SYNC → ANALYZING → WAITING → …               │
│  SAFE_MODE / CAPITAL_PROTECTION / EMERGENCY_STOP override all │
└──┬──────────┬──────────┬──────────┬──────────┬──────────────┘
   │          │          │          │          │
   ▼          ▼          ▼          ▼          ▼
 Market    Strategy   AI (2°)    Risk ★    Execution
 Data      Engine     advisor    (FINAL)   + Reconcile
   │          │          │          │          │
   └──────────┴──────────┴────┬─────┴──────────┘
                              ▼
                     PostgreSQL + Redis
                              ▲
                              │
                     CoinDCX Client (isolated)
```

---

## 5. Authority chain (sole decision chain)

The **only** authoritative decision chain is:

```
MARKET DATA → DATA VALIDATION → REGIME → STRATEGIES → SIGNAL SCORING → AI ADVISORY → RISK ENGINE → EXECUTION VALIDATOR → COINDCX
```

No competing hop list is authoritative. Market structure (BOS/CHoCH, S/R, liquidity) is **not** a separate mandatory hop in this chain; it is computed as **input to REGIME and STRATEGIES** (see §10–§11).

**AI remains advisory only.** AI cannot:
- execute or place orders
- bypass the risk engine
- change the protected / operational floor
- clear the kill switch
- raise risk limits or force sizing

**Other gates:**
- Risk can reject any trade (final authority before execution).
- Strategy cannot bypass floor / daily loss / exposure / consecutive-loss / min-net-edge caps.
- Execution validator re-checks live lock + idempotency + full gate set before any create-order call (Phase 13; mock in tests).

---

## 6. Directory map

```
coindcx-trading-system/
  README.md
  docs/
    ARCHITECTURE.md          # THIS FILE - sole architecture authority
    IMPLEMENTATION_PLAN.md
    SECURITY.md
    RUNBOOK.md
  config/
    settings.py
    capital.yaml
    markets.yaml
    logging.yaml
  src/trading_bot/
    main.py
    orchestrator/            # FSM, loop, states
    exchange/                # client, auth, market_data, account, portfolio, orders (read-only; create hard-disabled)
    data/                    # candles, freshness, scanner, websocket
    indicators/
    structure/
    strategies/              # base, regime, scorer, modules/
    ai/                      # advisory only
    risk/                    # floor, sizing, limits, kill_switch
    execution/               # paper/live brokers, reconcile, validator
    backtesting/
    learning/
    database/migrations/
    alerts/
    dashboard/               # Phase 10 FastAPI + static ops UI
    observability/
  tests/{unit,integration,risk,exchange,strategies,backtesting,security}
  Dockerfile
  docker-compose.yml
  pyproject.toml
  .env.example
  .gitignore
```

---

## 6b. Exchange client (Phase 2)

- Sync `httpx` `CoinDCXClient` against official REST only (`https://api.coindcx.com`).
- Public: ticker, markets, markets_details, candles, orderbook, trades.
- Private READ: balances, active orders, order status, trade history (HMAC-SHA256).
- `create_order` / `cancel_order` / forbidden write paths raise `LiveTradingDisabledError` before any network call.
- Credentials from env/settings only; never logged (signature + secret redacted).
- Optional probe: `scripts/probe_coindcx_readonly.py` (env credentials; non-secret summaries).

## 7. Technology stack

| Layer | Choice |
|-------|--------|
| Language | Python 3.11+ |
| Settings | pydantic-settings |
| API / dashboard backend | FastAPI |
| Frontend | React + Vite (ops UI) |
| DB | PostgreSQL 16 + SQLAlchemy + Alembic |
| Cache | Redis |
| HTTP | httpx |
| TA | pandas / numpy (pure helpers preferred) |
| Tests | pytest, hypothesis |
| Deploy | Docker Compose; production runtime Mac or whitelisted VPS |
| Alerts | Telegram (token from env only) |

---

## 8. CoinDCX client design

- **Hosts:** `https://api.coindcx.com` (public hosts only when documented).
- **Auth (private POST):** JSON body with `timestamp` (ms) → compact `json.dumps(..., separators=(',',':'))` → HMAC-SHA256 hex with API secret → headers `X-AUTH-APIKEY`, `X-AUTH-SIGNATURE`.
- **User-Agent:** browser-like UA required (Cloudflare otherwise returns 1010).
- **Guards:** clock skew check, rate-limit buckets, retries with jitter, circuit breaker, `client_order_id` idempotency.
- **Scope v1:** Spot only (INR/USDT liquid pairs). Margin/futures out of scope.
- **Hard guard:** `orders.create` / cancel / edit raise `LiveTradingDisabledError` unless live lock passes.
- **Secrets:** never logged; redact auth headers in debug dumps.
- **Compliance:** algorithmic trading may require licenses under applicable law - operator responsibility before LIVE.

**Phase 2 (read-only) examples:** ticker, markets, candles, orderbook, trade_history, balances, user info, active orders / status.  
**Phase 13 (execution):** create / cancel / status / fills - only behind live lock + auth SM + gates. Edit not exposed. Phase 14 DONE; Phase 15 DONE (`docs/TINY_LIVE.md`); Phase 16 NOT started.

---

## 9. Market data, MTF, universe

- Ingest: ticker, markets_details, candles, orderbook, trade_history.
- Validate schema + freshness; stale → no new signals.
- **Phase 3 freshness fail-closed:** `FreshnessPolicy` max ages (defaults: 1m→120s, 5m→360s, 15m→900s, 1h→4500s, …); `market_data_healthy` aggregates latest candles for watched pairs. Stale/missing/malformed → `RiskGate.can_open_new_entries() == False` / `NO_NEW_TRADE` when `MARKET_DATA_STALE_BLOCKS_ENTRIES=true` (default). Synthetic higher-TF bars must be marked `source=synthetic` (never silently native).
- Universe scanner: liquidity, spread, volatility, structure; drop illiquid / wide spread; Phase 3 stub also excludes missing/stale candles.
- **MTF hierarchy:** 1d/4h macro → 1h intermediate → 15m/5m structure → 1m/3m entry only if aligned.
- Native CoinDCX candle intervals document `1m,15m,1h,1d`; synthesize `3m/5m/30m/4h` from lower TF where needed and mark quality flags.
- Persistence: `candles`, `markets`; Redis for live ticks / debounce / status flags. Phase 3 uses in-memory `CandleStore` (+ optional store protocol).

---

## 10. TA, structure, candles, volume, regime

- **Indicators:** EMA/SMA, RSI, MACD, ATR, ADX, Bollinger, VWAP, volume metrics - pure functions, golden-vector tested.
- **Structure:** BOS/CHoCH, support/resistance, liquidity pools, HH/HL context.
- **Candles / volume:** OHLCV integrity, gaps, volume confirmation for breakouts.
- **Regime classifier:** `STRONG_BULL`, `BULL`, `WEAK_BULL`, `SIDEWAYS`, `HIGH_VOLATILITY_RANGE`, `WEAK_BEAR`, `BEAR`, `STRONG_BEAR`, `PANIC`, `UNKNOWN`  
  Inputs: ADX, EMA stack, price vs VWAP, ATR%, volume, HTF structure. Regime maps to allowed strategy set.

---

## 11. Strategies, scoring, trade packet

**Modules (each returns `SignalCandidate`):**  
1 Trend following · 2 Breakout · 3 Breakout+retest · 4 Mean reversion · 5 Momentum ·  
6 VWAP reversion · 7 Range · 8 Vol expansion · 9 S/R rejection · 10 MTF continuation

**Scoring (100):** trend 20 · structure 15 · momentum 15 · volume 15 · S/R 10 · vol 10 · MTF 10 · liquidity 5  
Thresholds (configurable): ≥80 strong · 70–79 optional · <70 NO_TRADE

**SignalCandidate (Phase 6) must include:** thesis/rationale, entry_ref, invalidation_ref, optional target_ref, confidence/score, regime, sources/provenance, structure+indicator context. **Size, risk ₹, expected R, RR approval** are added by the Risk Engine (Phase 7+) - not by strategies.

---

## 12. AI advisory limits

**Phase 11 status: DONE.** See [`docs/AI_ADVISORY.md`](AI_ADVISORY.md).

- Secondary opinion only; structured JSON output.
- Must not invent prices or fills; missing data → `DATA_UNAVAILABLE` / `NO_TRADE`.
- Execution path ignores AI size if risk disagrees.
- AI **cannot:** place orders, clear kill switch, raise floors/limits, auto-rewrite production code.
- Improvement engine: propose param diffs → backtest → paper → human/gate promote → versioned params with rollback.

---

## 13. Risk, sizing, stops, fees

**Authoritative Phase 7 detail:** [`docs/RISK.md`](RISK.md) (decision codes, cost model, reservation, floor/kill/resume).


| Parameter | Default | Behavior |
|-----------|---------|----------|
| Protected floor | ₹500 | Absolute |
| Floor buffer | ₹25 | Operational floor = 500+25 |
| Risk per trade (`MAX_RISK_PER_TRADE`) | 0.5% of trading equity | Size from stop distance |
| Daily loss | 2% | Halt new trades |
| Weekly loss | 5% | Halt new trades |
| Total DD from HWM | 10% | SAFE_MODE / cut risk |
| Max open positions | 2 | |
| Max total exposure | 50% of trading capital | |
| Max consecutive losses (`MAX_CONSECUTIVE_LOSSES`) | **3** | Pause new entries; review strategy/regime/execution - never revenge trade or increase size to recover |
| Min R:R | ≥1.5 after fees+slippage (prefer ≥2) | Necessary but **not sufficient** alone |
| Min expected net edge (`MIN_NET_EDGE_R`) | **0.2R** | Net expectancy after fees+slippage, as a fraction of risk (1R). Below threshold → **NO_TRADE** |

**Sizing:** `risk_amount = trading_equity × risk_pct` → `qty = risk_amount / |entry − stop|` → clamp by exposure, liquidity, and **floor invariants**.

**Hard exchange-minimum rule:** If CoinDCX minimum order size would require a position whose **modeled risk exceeds `MAX_RISK_PER_TRADE`**, **REJECT** the trade. Never increase risk merely to satisfy exchange minimum order size. Helper: `risk.sizing.meets_exchange_min_without_overrisk` / `reject_if_min_order_overrisk`.

**Minimum net edge:** Do not rely on R:R alone. Compute expected net edge after fees and slippage; if `net_edge_r < MIN_NET_EDGE_R` → **NO_TRADE**. Helper: `risk.sizing.passes_min_net_edge`. Units: `MIN_NET_EDGE_R` is a **fraction of risk** (0.2 means 0.2R net after costs), not absolute INR.

Fees and slippage are modeled in backtest/paper; live path must use exchange fee schedule estimates.

---

## 14. Protections

| Protection | Trigger | Action |
|------------|---------|--------|
| Daily loss | ≥ `MAX_DAILY_LOSS` | No new entries until next day / human clear |
| Weekly loss | ≥ `MAX_WEEKLY_LOSS` | No new entries until week reset / human clear |
| Drawdown | ≥ `MAX_TOTAL_DRAWDOWN` from HWM | SAFE_MODE / cut risk |
| Consecutive losses | ≥ `MAX_CONSECUTIVE_LOSSES` (default **3**) | Pause new entries; strategy/regime/execution review; no revenge sizing |
| Abnormal market | Extreme spread/gap/vol / data fail | Halt entries |
| Overtrading | Max trades/day or churn caps | Reject new signals |
| Capital protection | Equity ≤ operational floor | Freeze risk; manual resume |
| Kill switch | Manual / API / critical fault | Freeze; AI cannot clear |
| Reconcile fail | Local vs exchange mismatch | Disable trading |

---

## 15. Execution, idempotency, fills, reconcile, recovery

- Pre-trade checklist: live lock, risk approval, packet completeness, min notional, exposure.
- `client_order_id` for idempotency; duplicate-order guard.
- Fill verification before position mark; partial fills handled explicitly.
- Periodic reconcile of balances, open orders, positions vs exchange.
- Mismatch → trading disabled + alert.
- Crash recovery: rebuild state from exchange **before** enabling strategies.
- Max open orders per market respects exchange limit (e.g. 25).

---

## 16. Paper vs live

| Aspect | PAPER | LIVE_* |
|--------|-------|--------|
| Signals / risk path | Same | Same |
| Fills | `paper_broker` (mid±slippage, fees) | Exchange create-order |
| Journal | `mode=PAPER` | `mode=LIVE_*` |
| Create-order HTTP | **Forbidden** | Only if live lock passes |
| Equity start | Configured paper equity mirroring ₹1000 / ₹500 floor semantics | Real balances |

---

## 17. Backtest, walk-forward, promotion

**Phase 8 status: DONE.** See `docs/BACKTESTING.md` (authoritative).

**Phase 9 status: DONE.** See `docs/PAPER_TRADING.md` (authoritative paper runtime).

- Event-driven bar replay; **no look-ahead**; HTF only if closed; warmup required.
- Simulated fills: next-bar open ± adverse slippage; SL/TP on OHLC; ambiguous bar → **STOP_FIRST**.
- Fees + slippage aligned with Phase 7 `CostModel`; sensitivity is report-only.
- Portfolio state feeds Phase 7 `RiskEngine` (no second ruleset).
- Rejection journal + trade journal + `BacktestRun` fingerprint contract.
- Walk-forward: chronological TRAIN → VALIDATION → TEST; no shuffle / no optimize-on-test.
- Metrics: expectancy, profit factor, max DD, hit rate, R-distribution; Sharpe/Sortino-like only when sample sufficient.
- Promotion path: backtest → paper → shadow → tiny live (human gate) → live.
- Parameter versions stored; rollback required capability.
- Learning proposals never auto-rewrite production strategy code.
- **Phase 10 DONE** - FastAPI ops dashboard + emergency stop (`docs/DASHBOARD.md`).
- **Phase 15 DONE** - Tiny-live (`docs/TINY_LIVE.md`). **Phase 16 NOT started**.
- **Phase 14 DONE** - Shadow-live (`docs/SHADOW_LIVE.md`).
- **Phase 13 DONE** - Gated live path (`docs/LIVE_EXECUTION.md`).
- **Phase 12 DONE** - Learning proposals (`docs/LEARNING.md`).
- **Phase 11 DONE** - AI advisory (`docs/AI_ADVISORY.md`).
- Paper orchestration (Phase 9) is live as `trading_bot.paper` + `execution.paper_broker` - still no create-order HTTP.

---

## 18. Journal, DB, Redis

**PostgreSQL (core):** `accounts`, `balances`, `capital_state` (protected_floor), `markets`, `candles`, `signals`, `strategies` / versions / performance, `orders`, `positions`, `trades`, `risk_events`, `system_events`, `model_decisions`, `daily_reports`, `backtest_runs`, `parameter_versions`.

**Redis:** live prices, rate-limit tokens, debounce keys, system status flags (kill, capital protection, mode).

Migrations via Alembic. Never commit DB dumps containing secrets or PII.

---

## 19. Dashboard states

Orchestrator / UI surfaces at least:

`STARTING`, `DATA_SYNC`, `ANALYZING`, `WAITING`, `ENTERING`, `MANAGING`, `EXITING`, `SAFE_MODE`, `CAPITAL_PROTECTION`, `EMERGENCY_STOP`, `RECONCILING`, `HALTED`

Dashboard shows: equity curve, mode, floor status, kill switch, open risk, reject reasons, data freshness. Emergency-stop requires local auth token.

---

## 20. Emergency stop

**Triggers:** manual kill, floor breach, reconcile mismatch, circuit breaker trip, operator API.

**Actions:** set `EMERGENCY_STOP`, cancel entries (live only if enabled), freeze strategies, alert Telegram, persist `risk_events` + `system_events`.

**Resume:** explicit human action + checklist (data healthy, floor clear, mode confirmed, kill cleared with `human_ack=True`).

---

## 21. Telegram

- Events: kill, floor, daily/weekly loss, reconcile fail, emergency stop, daily report summary.
- **Never** send API keys, secrets, full account dump, or raw signed payloads.
- Token only from env / secret store.

---

## 22. Security

See `docs/SECURITY.md`. Summary: secrets via env/OS store only; redact auth headers; least privilege keys; IP bind; paper/live key separation; no secrets in git/logs/AI/Telegram; dashboard auth for kill/emergency; TLS to DB; egress allowlist in prod.

---

## 23. Observability

- Structured JSON logs with correlation id per cycle.
- Audit level for risk/kill events.
- Metrics: equity, open risk, reject reasons, API latency/errors, data freshness.
- Never log secrets or full signed bodies.

---

## 24. Cycle flowchart

Operational cycle follows the sole authority chain (§5). Structure/indicators feed regime and strategies; they are not a separate authority hop.

```
MARKET DATA → DATA VALIDATION → REGIME → STRATEGIES → SIGNAL SCORING
  → AI ADVISORY → RISK ENGINE → EXECUTION VALIDATOR → COINDCX
```

Expanded (same chain):
```
FETCH MARKET DATA → VALIDATE (freshness/schema) → UPDATE STATE
  → REGIME (uses indicators + structure as inputs)
  → STRATEGIES (structure is strategy input, not a chain hop)
  → SIGNAL SCORING (≥ threshold)
  → AI ADVISORY (optional, secondary; cannot execute)
  → RISK ENGINE (sizing, floor, consecutive losses, min net edge, exposure)
  → if SAFE and mode allows: EXECUTION VALIDATOR → COINDCX (Phase 13+ live only)
  → else: WAIT (success - no trade is a valid outcome)
```

**Daily loop:** audit trades → classify → propose → backtest → paper → promote only if stats pass → version + rollback capability.

---

## 25. Absolute rules (1–15)

1. Survival and capital floor beat profit - always.  
2. Default `MODE=PAPER`; default `ENABLE_LIVE_ORDERS=false`.  
3. No live create-order under defaults; Phase 13 requires dual enable + auth SM + all gates; Phase 15 adds checklist + tiny caps; Phase 14 DONE; Phase 16 NOT started.  
4. Protected floor ₹500 is absolute; buffer only raises operational stop.  
5. Risk engine has veto; AI has none.  
6. AI cannot clear kill switch or capital protection.  
7. Stale or invalid data → no new entries.  
8. Reconcile mismatch → trading disabled.  
9. No martingale, revenge sizing, or target-chasing. After `MAX_CONSECUTIVE_LOSSES` (default 3), pause new entries and review - never increase size to recover.  
10. Every trade needs SL, TP, RR after costs, invalidation, and net edge ≥ `MIN_NET_EDGE_R` (R:R alone is insufficient). Never raise risk only to meet CoinDCX min order size.  
11. Secrets never in git, logs, prompts, Telegram, or Docker layers.  
12. Idempotent orders via `client_order_id`; verify fills.  
13. Paper path must never call live create-order endpoints.  
14. Promotion is gated, audited, reversible.  
15. Prefer no trade over unsafe trade (fail-closed).

---

## 26. Environment limitations

- **Grok Bot VM** egress may be **Cloudflare-blocked** (`403` / `1010`) to CoinDCX.
- **Production / probe runtime:** Mac or whitelisted VPS with working egress and optional API-key IP whitelist.
- Do not treat VM Cloudflare failure as proof that CoinDCX is down.
- Integration tests that hit CoinDCX must be skippable when blocked.
- Phase 0–1 on the box: documentation + config/FSM/risk - **no** live API contact required.

---

## Hierarchy reminder

`SURVIVAL > RISK > DATA QUALITY > TRADE QUALITY > EXECUTION > PROFIT`
