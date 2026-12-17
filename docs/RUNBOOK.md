# Runbook - CoinDCX Trading System

Phase 0 note: entrypoint only prints a banner and exits. Paper loop arrives in later phases. Commands below are the intended ops surface.

## Prerequisites

- Python 3.11+
- Copy `.env.example` → `.env` and fill **local** placeholders only (never commit `.env`)
- Confirm `MODE=PAPER` and `ENABLE_LIVE_ORDERS=false`
- Postgres + Redis via Docker Compose when the paper loop exists
- Runtime for CoinDCX probes: Mac or whitelisted VPS (Grok Bot VM may be Cloudflare-blocked)

## Dashboard (Phase 10)

Set `DASHBOARD_AUTH_TOKEN` (required) and prefer `DASHBOARD_CONTROL_TOKEN` for emergency stop.
See `docs/DASHBOARD.md`. Bind to `127.0.0.1`. Never expose without auth.

```bash
export DASHBOARD_AUTH_TOKEN=...
export DASHBOARD_CONTROL_TOKEN=...
PYTHONPATH=src:. .venv/bin/python -c "import uvicorn; from trading_bot.dashboard import create_app_from_settings as c; uvicorn.run(c(), host='127.0.0.1', port=8000)"
```

## Start paper (intended; Phase 9+)

```bash
cp .env.example .env   # once; edit locally
# Ensure MODE=PAPER and ENABLE_LIVE_ORDERS=false
docker compose up -d postgres redis
# later: docker compose up bot dashboard
# or: python -m trading_bot.main
```

Phase 0:

```bash
cd .
PYTHONPATH=src python -m trading_bot.main
# Expect Phase 0 / PAPER / live disabled banner; exit 0
```

## Stop paper

```bash
# Graceful: SIGTERM to bot process / docker compose stop bot
docker compose stop bot
# Or Ctrl+C on foreground process
```

## Kill switch

1. Engage via dashboard elevated control (`POST /api/v1/control/emergency-stop` with confirm token), operator API, or process path that calls `KillSwitch.engage(reason)` / `TradingFSM.engage_kill_switch`.
2. Effect: no new risk; freeze strategies; alert.
3. **Clear only with human ack:** `clear(human_ack=True)`. AI / automated advisors must not clear.
4. Persist event to `risk_events` / `system_events` (when DB wired).

## Consecutive-loss pause (default 3)

1. When consecutive closed losses reach `MAX_CONSECUTIVE_LOSSES` (default **3**), pause **new entries**.
2. Perform strategy / regime / execution review before resuming.
3. Never revenge-trade or increase size to recover.
4. Exchange min-order: if satisfying CoinDCX minimum would exceed `MAX_RISK_PER_TRADE`, reject the trade.

## Capital protection resume

1. Confirm equity and floor: protected floor ₹500, operational floor = floor + buffer.
2. Confirm no open unmanaged risk (or managed per emergency policy).
3. Confirm data freshness healthy.
4. Confirm mode still intended (`PAPER` unless explicitly promoting).
5. Human clears capital-protection state with explicit acknowledgment.
6. Do **not** auto-resume on equity bounce alone without checklist.

## Reconcile failure

1. Trading disabled immediately on local vs exchange mismatch.
2. Do not place new orders (paper later phases: freeze paper entries too if policy says so).
3. Capture mismatch details in logs (**redact secrets**).
4. Rebuild view from exchange (read-only) when client available.
5. Human clears after root cause fixed.

## Cloudflare / Mac runtime notes

- Grok Bot VM may receive Cloudflare `403` / `1010` to CoinDCX - not treated as exchange outage proof.
- Use Mac or VPS with working egress and browser-like `User-Agent` for API probes.
- IP-whitelist the runtime host on the CoinDCX API key dashboard.
- Integration tests that call CoinDCX must skip cleanly when blocked.
- Phase 0 does **not** contact CoinDCX.

## Emergency stop

1. Trigger: dashboard / API / critical fault / floor breach policy.
2. State → `EMERGENCY_STOP`; cancel entries if live enabled; alert Telegram.
3. Resume only via human checklist (data, floor, mode, kill cleared with `human_ack=True`).

## Verify live is disabled

```bash
# Defaults must keep live off
grep -E 'MODE|ENABLE_LIVE_ORDERS' .env.example
PYTHONPATH=src python -c "from trading_bot.execution.validator import live_orders_allowed; from config.settings import get_settings; print(live_orders_allowed(get_settings()))"
# Expect: False
```


## Tiny-live go-live (Phase 15 - Mac/VPS only)

**Defaults stay PAPER / live-off.** Do this only after explicit human decision.

1. Confirm runtime is **Mac or IP-whitelisted VPS** (not Grok Bot VM).
2. Create/use **least-privilege, IP-bound** CoinDCX API key; secrets in env only.
3. Review Phase 14 shadow comparison (`docs/SHADOW_LIVE.md`).
4. Set `MODE=LIVE_TINY`, `ENABLE_LIVE_ORDERS=true`, `LIVE_EXECUTION_ENV=mac|vps`.
   Keep `ALLOW_FULL_LIVE=false`.
5. Start process - expect Phase 15 loud banner; **auth + checklist are NOT auto-completed**.
6. Acknowledge go-live checklist with phrase `I_AUTHORIZE_TINY_LIVE` (all items).
7. Arm + authorize live auth with phrase `I_AUTHORIZE_LIVE_TRADING` (TTL-bound).
8. Confirm kill clear, capital clear, equity known, data fresh, reconcile healthy.
9. Respect LIVE_TINY caps (default max order ₹100). Protected floor ₹500 - no override.
10. All CI/tests remain MockExchange-only.

### Tiny-live abort

1. Engage kill switch / emergency stop.
2. Revoke live authorization; invalidate checklist.
3. Set `ENABLE_LIVE_ORDERS=false` and `MODE=PAPER`.
4. Cancel open live risk if any; reconcile to exchange truth.
5. Do **not** re-enable without a fresh checklist + auth after review.

See `docs/TINY_LIVE.md`.
