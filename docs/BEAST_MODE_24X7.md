# BEAST MODE 24×7 - LIVE_TINY continuous

**Host:** Mac `LIVE_EXECUTION_ENV=mac`  
**Code:** `.`  
**Script:** `scripts/run_tiny_live_observation_session.py`

## Intent

Continuous 24/7 scanning under **LIVE_TINY** caps. Fail-closed. RiskEngine final.
No forced trades, no revenge/martingale, no silent re-auth after TTL.
`ALLOW_FULL_LIVE=false` always.

## Caps (IMMUTABLE)

| Setting | Value |
|---------|-------|
| Max order | ₹100 |
| Max open | ₹200 |
| Daily notional | ₹500 |
| Orders/day | 10 |
| Protected floor | ₹500 |
| Ops floor | ₹525 |
| ALLOW_FULL_LIVE | **false** |

## Target-math note

₹1L in 5 days is **unrealizable** under LIVE_TINY caps (max ~₹500 notional/day,
≤10 orders/day, order ≤₹100). Progress is tracked (`target_progress` in session jsonl)
but **rules are never altered to chase** the target.

## Continuous daemon

```bash
# Prefer after human checklist+auth persisted on disk:
.venv/bin/python -u scripts/run_tiny_live_observation_session.py \
  --max-minutes 0 --cycle-sec 30 --no-arm-now
```

- `--max-minutes 0` = run forever until STOP file / SIGTERM / fatal fail-closed
- `--cycle-sec 30` default (faster rescan; still respect API rate limits)
- On auth expiry: **STOP NEW ENTRIES**, continue monitor+reconcile; Telegram once;
  status flag `ENTRIES_STOPPED_AUTH_EXPIRED`
- Kill / capital protection / reconcile unhealthy → stop new risk, alert, fail-closed
- Dedup identical rejected candidates (symbol+side+strategy+entry bucket)
- After fill/exit/reject: short cooldown then next cycle

## Auth policy

- Human phrases only: `I_AUTHORIZE_TINY_LIVE` / `I_AUTHORIZE_LIVE_TRADING`
- Do **not** silently re-authorize after TTL
- Checklist TTL ~8h; live auth TTL ~900s (`LIVE_AUTH_TTL`)
- After expiry: monitor-only until human re-auth

## Abort

1. `touch var/state/STOP_TINY_LIVE`
2. Or `kill $(cat var/state/tiny_live_session.pid)`
3. Emergency: dashboard e-stop / kill switch
4. After stop: `scripts/mac_readonly_reconcile_once.py`
5. Env shredded on clean exit - recreate from box-secrets if needed

## Session snapshot

| Field | Value |
|-------|-------|
| Start (IST) | 2026-09-23 20:55:45 IST |
| PID | `55845` |
| Auth state | AUTHORIZED → expires **2026-09-23 21:10:34 IST** |
| Entries | entries_armed |
| REAL_ORDERS | 0 (first cycle FLAT) |
| Abort | `touch var/state/STOP_TINY_LIVE` |
