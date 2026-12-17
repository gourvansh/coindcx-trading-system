# CoinDCX Trading System

A fail-closed, paper-first trading system for CoinDCX spot markets. It is built around the idea that protecting capital matters more than any single trade: the default mode is paper trading, live orders are locked behind several explicit gates, and a risk engine has the final say on every trade.

> This is research and engineering software, not financial advice. Trading crypto carries risk of loss. You are responsible for complying with the exchange terms of service before enabling live trading.

## Architecture

```mermaid
flowchart LR
    MD[Market data<br/>candles, freshness checks] --> IND[Indicators]
    IND --> STR[Market structure]
    STR --> REG[Regime detection]
    REG --> ST[Strategies]
    ST --> SC[Scoring]
    SC --> SIG[Signal]
    SIG -. advisory only .-> AI[AI advisory]
    SIG --> RISK[Risk engine<br/>final authority]
    AI -. notes only .-> RISK
    RISK --> EV[Execution validator<br/>and live gates]
    EV --> PB[Paper broker]
    EV --> SB[Shadow broker]
    EV --> LB[Live broker<br/>CoinDCX]
    DASH[Ops dashboard<br/>and emergency stop] --> RISK
    TG[Telegram alerts] --- DASH
```

The decision chain is:

```text
MARKET DATA -> INDICATORS -> STRUCTURE -> REGIME -> STRATEGIES -> SCORING -> SIGNAL -> (AI advisory) -> RISK ENGINE -> EXECUTION VALIDATOR -> COINDCX
```

The AI layer is advisory only. It cannot place orders, bypass risk checks, change the capital floor, clear the kill switch or authorize live trading. A high signal score does not trigger a trade by itself.

Safety priority used throughout the design:

```text
SURVIVAL > RISK > DATA QUALITY > TRADE QUALITY > EXECUTION > PROFIT
```

## Features

- **Modes:** `BACKTEST`, `PAPER` (default), `SHADOW_LIVE`, `LIVE_TINY` and `LIVE`. Defaults are `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false` and `ALLOW_FULL_LIVE=false`.
- **Risk engine:** per-trade risk, daily and weekly loss limits, drawdown limit, open position and exposure limits, minimum reward-to-risk after costs, consecutive-loss pause, and a kill switch.
- **Capital floor:** a protected floor that trading capital must not eat into. After a floor breach or kill switch, the system needs a human acknowledgement to resume.
- **Market data checks:** schema validation and per-timeframe freshness limits. Stale or missing data blocks new entries by default.
- **Indicators and structure:** SMA, EMA, RSI, MACD, ATR, ADX, Bollinger Bands, Stochastic RSI, ROC, OBV, volume and VWAP; pivots, swing labels, support and resistance, break of structure, change of character, liquidity and ranges.
- **Strategies:** trend following, momentum, breakout, breakout retest, mean reversion, range trading, support/resistance rejection, VWAP reversion, volatility expansion and multi-timeframe continuation, combined by a regime manager and scorer.
- **Backtesting:** cost modelling, stop-first handling when stop and target are both touched in one bar, metrics and walk-forward testing.
- **Paper and shadow trading:** a paper broker and runtime, plus a shadow broker that records what would have been sent without placing orders.
- **Gated live path:** live authorization state machine (DISABLED, ARMED, AUTHORIZED) with expiry, a tiny-live checklist with confirmation phrase, and hard notional and order-count caps for `LIVE_TINY`. Idempotent client order IDs, reconciliation and recovery.
- **Learning proposals:** strategy changes are proposed and versioned, and only promoted after human approval.
- **Ops dashboard:** FastAPI dashboard with token authentication, state views, realtime updates and an emergency stop.
- **Telegram alerts:** optional notifications.
- **Tests:** the test suite uses mocks and local data, not the real exchange.

## Tech stack

Python 3.11+, pydantic-settings, FastAPI and uvicorn, SQLAlchemy and Alembic, Redis, httpx, pandas, numpy, PyYAML, pytest and Hypothesis. Docker and docker-compose files are included (Postgres 16 and Redis 7 services).

## Setup

```bash
git clone https://github.com/gourvansh/coindcx-trading-system.git
cd coindcx-trading-system
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # edit locally; never commit .env
```

Main environment variables (all listed in `.env.example`):

| Variable | Purpose |
| --- | --- |
| `MODE` | Trading mode, default `PAPER` |
| `ENABLE_LIVE_ORDERS` | Master live-order switch, default `false` |
| `TOTAL_CAPITAL`, `TRADING_CAPITAL`, `PROTECTED_FLOOR`, `FLOOR_BUFFER` | Capital model |
| `MAX_RISK_PER_TRADE`, `MAX_DAILY_LOSS`, `MAX_WEEKLY_LOSS`, `MAX_TOTAL_DRAWDOWN` | Risk limits |
| `COINDCX_API_KEY`, `COINDCX_API_SECRET` | Exchange credentials, only needed for authenticated calls |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Optional alerts |
| `DASHBOARD_AUTH_TOKEN`, `DASHBOARD_CONTROL_TOKEN` | Dashboard access and emergency-stop control |
| `DATABASE_URL`, `REDIS_URL` | Postgres and Redis connections |

## Usage

Start the entry point. It prints the mode, live-order status and floor values, boots the orchestrator state machine and exits:

```bash
python -m trading_bot.main
```

Run the dashboard:

```bash
uvicorn "trading_bot.dashboard.api:create_app_from_settings" --factory --host 127.0.0.1 --port 8000
```

Optional read-only exchange probe (prints market count and rounded INR balance, never the keys):

```bash
PYTHONPATH=src:. python scripts/probe_coindcx_readonly.py
```

Run the tests:

```bash
python -m pytest tests/ -q
```

With Docker:

```bash
docker compose up --build
```

## Project structure

```text
config/          Settings, capital and market configuration, logging config
docs/            Architecture and per-module design notes, runbook, security notes
scripts/         Read-only probes, go-live dry run, tiny-live observation session
src/trading_bot/
  ai/            Advisory AI layer
  alerts/        Telegram alerts
  backtesting/   Backtest engine, costs, metrics, walk-forward
  dashboard/     FastAPI ops dashboard and web assets
  data/          Candles, validation, freshness, market scanner
  exchange/      CoinDCX client, auth, market data, orders
  execution/     Brokers (paper, shadow, live, mock), gates, idempotency, reconciliation
  indicators/    Technical indicators
  learning/      Learning proposals, evaluation, versioning, approval
  orchestrator/  State machine and main loop
  paper/         Paper trading runtime
  risk/          Risk engine, limits, sizing, kill switch, capital floor
  strategies/    Strategy modules, regime manager, scorer
  structure/     Market structure analysis
tests/           Unit and safety regression tests
Dockerfile, docker-compose.yml
```

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): architecture overview
- [docs/RISK.md](docs/RISK.md): risk engine
- [docs/BACKTESTING.md](docs/BACKTESTING.md), [docs/PAPER_TRADING.md](docs/PAPER_TRADING.md), [docs/SHADOW_LIVE.md](docs/SHADOW_LIVE.md): simulation modes
- [docs/LIVE_EXECUTION.md](docs/LIVE_EXECUTION.md), [docs/TINY_LIVE.md](docs/TINY_LIVE.md): gated live path
- [docs/DASHBOARD.md](docs/DASHBOARD.md), [docs/AI_ADVISORY.md](docs/AI_ADVISORY.md), [docs/LEARNING.md](docs/LEARNING.md)
- [docs/SECURITY.md](docs/SECURITY.md), [docs/RUNBOOK.md](docs/RUNBOOK.md)

## License

[MIT](LICENSE)
