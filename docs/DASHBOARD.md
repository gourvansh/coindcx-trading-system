# Dashboard - Phase 10 (ops UI + emergency stop)

**Status:** Phase 10 DONE. MODE=PAPER, ENABLE_LIVE_ORDERS=false.  
**Phase 11:** AI advisory panel available (`docs/AI_ADVISORY.md`). **STOP:** Do **not** start Phase 12 (learning automation) without approval.  
**Live trading:** Not enabled. Dashboard has no create-order / enable-live endpoints.

## Architecture

```
Browser (dashboard/web) ──Bearer+optional X-Control-Token──► FastAPI (trading_bot.dashboard.api)
        │                                                         │
        │ SSE /api/v1/events                                      ├─ StateAggregator (read-only DTOs)
        │                                                         ├─ ControlService (emergency stop / authorized resume)
        │                                                         ├─ AuditLog (JSONL + in-memory)
        └─────────────────────────────────────────────────────────┴─ Authoritative backends:
                                                                      RiskEngine, KillSwitch, TradingFSM,
                                                                      PaperRuntime / PaperBroker / PortfolioBook
```

- Dashboard is an **ops plane** consumer. It does **not** reimplement strategy, scorer, RiskEngine, execution, or portfolio math.
- Frontend never accepts/mutates risk limits, floors, position sizes, or strategy/execution params.
- Secrets (CoinDCX keys, Telegram token, DB password, auth tokens) are never returned in API payloads.

## Auth / authz

| Env var | Purpose |
|---------|---------|
| `DASHBOARD_AUTH_TOKEN` | Required Bearer token for **all** APIs. Empty → `503 AUTH_NOT_CONFIGURED` (fail-closed). |
| `DASHBOARD_CONTROL_TOKEN` | Elevated token (`X-Control-Token`) for emergency-stop / resume. If unset, auth token alone is treated as elevated for local/dev only - set both in any shared host. |
| `DASHBOARD_HOST` / `DASHBOARD_PORT` | Bind hints (default `127.0.0.1:8000`). Prefer localhost / private network. |

Never hardcode tokens. Documented in `.env.example` as empty placeholders only.

## Read APIs (authenticated)

| Method | Path | Aggregate |
|--------|------|-----------|
| GET | `/api/v1/health`, `/api/v1/system` | Runtime, MODE, PAPER/LIVE, live-order lock, FSM, kill (verified only), RiskEngine, PaperBroker, DB, MD/candle freshness, alerts |
| GET | `/api/v1/capital` | Equity, trading equity, floors, HWM, DD, daily/weekly/realized/unrealized PnL |
| GET | `/api/v1/risk` | State, per-trade limit, exposure/max, positions/max, consecutive losses, utilizations, capital-protection, kill-switch (`mutable_via_api=false`) |
| GET | `/api/v1/positions` | Full paper position fields from PortfolioBook |
| GET | `/api/v1/orders` | Paper broker orders + lifecycle metadata |
| GET | `/api/v1/signals` | Candidates **and rejects** with reasons |
| GET | `/api/v1/market` | Tracked pairs only (no fabricated fields); stale flagged |
| GET | `/api/v1/audit` | Operational audit feed |
| GET | `/api/v1/charts` | Equity, drawdown, daily/weekly PnL, exposure, trade outcomes, strategy attribution, regime distribution |
| GET | `/api/v1/snapshot` | Full aggregate bootstrap |
| GET | `/api/v1/control/resume-policy` | Text: resume requires authorized backend action |

Missing / down backends → `STATE_UNVERIFIED` / alerts. **Never** default overall health to OK when kill/FSM/risk are unknown. **Never** show `STOPPED` without verified backend kill state.

## Control APIs (elevated)

### Emergency stop

1. `POST /api/v1/control/emergency-stop/prepare` → `{confirm_token, expires_at, consequences}`  
2. UI confirmation dialog → operator acknowledges consequences + reason  
3. `POST /api/v1/control/emergency-stop` with `{confirm_token, reason, acknowledged:true}`  
4. Flow: authz → consume one-time confirm token → `TradingFSM.engage_kill_switch` / `RiskEngine.engage_kill_switch` → persist kill JSON → audit `EMERGENCY_STOP` → return **verified** kill snapshot  

- Duplicate stop: **idempotent** (`already_active=true`), still audited.  
- Backend / persist failure: `ok=false`, `state=STATE_UNVERIFIED` - **never** claim stopped without verify.  
- Does **not** delete positions, reset PnL, or change strategy/risk params.

### Resume

Casual one-click resume is **not** offered as default UX. Policy string:

> RESUME REQUIRES AUTHORIZED BACKEND ACTION

Authorized path (matches `KillSwitch.clear(human_ack=True)` / RISK.md):

1. `POST /api/v1/control/resume/prepare`  
2. `POST /api/v1/control/resume` with `{confirm_token, reason, acknowledged:true, human_ack:true}`  
3. Clears kill with human_ack, transitions FSM `EMERGENCY_STOP|HALTED → SAFE_MODE` with human_ack, audits `RESUME`.

No endpoint enables live orders, places CoinDCX orders, or mutates risk limits.

Forbidden stubs return `405 FORBIDDEN`: `/api/v1/orders/create`, `/api/v1/live/enable`, mutating `/api/v1/risk/limits`, `/api/v1/settings/risk`.

## Realtime

- `GET /api/v1/events` - Server-Sent Events (SSE). Auth required (Bearer).  
- Heartbeats ~15s; client reconnects on disconnect; UI marks channel **stale** if quiet.  
- Hub publishes on emergency-stop / resume (`risk`, `health`).  
- Avoid aggressive polling storms; SPA refresh fallback ~15s.

## Audit

`AuditLog` records: timestamp, event_type, actor, severity, reason, symbol, transition, related_ids, redacted extra.  
Emergency stop **always** audited. Optional JSONL path. No secrets in events.

## Frontend (`src/trading_bot/dashboard/web`)

Professional desktop-first ops UI (works on tablet/mobile):

- Clear **PAPER** + **LIVE LOCKED** badges  
- Health hierarchy + kill-switch prominence  
- Capital / risk / positions / orders / signals (incl. rejects) / market freshness / charts / audit  
- Alert banners: `CAPITAL_PROTECTION`, `KILL_SWITCH`, `DATA_STALE`, `RECONCILIATION_FAILURE`, `DATABASE_FAILURE`, `RISK_ENGINE_FAILURE`, `PAPER_BROKER_FAILURE`, repeated failures / outage  
- Emergency stop: big control → consequences dialog → confirm → verified backend state only  
- Resume: labeled authorized action only (not casual)

## Failures

| Condition | API / UI behavior |
|-----------|-------------------|
| Auth token missing/wrong | 401 |
| Auth not configured | 503 `AUTH_NOT_CONFIGURED` |
| Elevated token missing on control | 403 `ELEVATED_AUTH_REQUIRED` |
| Backend down / kill unavailable | `STATE_UNVERIFIED`, never claim STOPPED |
| Confirm token expired/mismatch | 400 |
| DB / RiskEngine / PaperBroker flag false | Critical alert banners |

## Run (local)

```bash
export DASHBOARD_AUTH_TOKEN=...          # required
export DASHBOARD_CONTROL_TOKEN=...       # recommended
PYTHONPATH=src:. .venv/bin/python -c \
  "import uvicorn; from trading_bot.dashboard.api import create_app_from_settings as c; uvicorn.run(c(), host='127.0.0.1', port=8000)"
```

Or inject `DashboardBackends` / `create_app(...)` from the paper runtime process.

## Security notes

See `docs/SECURITY.md`. Bind to localhost; tokens in env only; redact responses; kill/resume elevated + confirmation + audit.

## Limitations

- Charts/equity series empty until paper runtime records equity curve / closed trades.  
- Market/signals feeds are injectable; without a live runtime feed they show verified=false or journal-derived rejects.  
- Single-process EventHub (no Redis fan-out yet).  
- Resume moves to `SAFE_MODE`, not auto WAITING/trading - operator must continue via backend/runbook.  
- Phase 11 AI advisory **DONE** (read-only panel; cannot control kill/risk/exec). Phase 12 **not** started.
