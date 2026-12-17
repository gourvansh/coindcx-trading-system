# TINY LIVE SESSION

**Phase:** BEAST continuous LIVE_TINY (24×7)  
**Operator:** gourvansh (human)  
**Host:** Mac (`LIVE_EXECUTION_ENV=mac`) Mac  
**Code:** `.`  
**Script:** `scripts/run_tiny_live_observation_session.py` (double-fork daemon)  
**Companion:** `docs/BEAST_MODE_24X7.md`

## Live session

| Field | Value |
|-------|-------|
| Start (IST) | 2026-09-23 20:55:45 IST |
| PID | `55845` (daemonized; survives agent shell teardown) |
| Mode | continuous `--max-minutes 0 --cycle-sec 30 --no-arm-now` |
| Checklist | `VALID` (human `I_AUTHORIZE_TINY_LIVE`; not re-acked on restart - still VALID) |
| Auth | `AUTHORIZED` (human `I_AUTHORIZE_LIVE_TRADING`) |
| Auth expires (IST) | 2026-09-23 21:10:34 IST |
| Auth expires (UTC) | `2026-09-23T15:40:34.518408+00:00` |
| Entries | **entries_armed** (after TTL → monitor-only `ENTRIES_STOPPED_AUTH_EXPIRED`) |
| Symbols | `BTCINR` (PaperRuntime default; no TRADING_SYMBOLS invent) |
| Stdout log | `var/logs/tiny_live_session_stdout.log` |
| Cycle log | `var/state/session_20260923_205545.jsonl` |
| Telegram BEAST start | `True` |
| ALLOW_FULL_LIVE | **false** |
| Pre-start INR | ₹1000.0 |
| Pre-start open orders | 0 |
| First cycle | FLAT; REAL_ORDERS=0; reason=`no_tradable_signal_stay_flat` |
| Prior session PID 43011 | stopped clean via STOP file; REAL_ORDERS=0 |

### Latest cycle snapshot

```
status=FLAT candidates=0 tradable=0
real_orders=0 entries=entries_armed
reason=no_tradable_signal_stay_flat
```

## Constraints honored

- `MODE=LIVE_TINY`, `ENABLE_LIVE_ORDERS=true`, `ALLOW_FULL_LIVE=false`
- Phrases via checklist/auth APIs only (`I_AUTHORIZE_TINY_LIVE` / `I_AUTHORIZE_LIVE_TRADING`)
- No silent re-auth after TTL; continue monitor+reconcile; Telegram once on expiry
- Fail-closed on kill / capital protection / reconcile unhealthy / crash
- Caps/floor/kill/reconcile/stale/RiskEngine unchanged; no forced trades
- Dedup identical rejected candidates; post-action short cooldown

## Caps / floor (IMMUTABLE)

| Setting | Value |
|---------|-------|
| Max order | ₹100 |
| Max open | ₹200 |
| Daily notional | ₹500 |
| Orders/day | 10 |
| Protected floor | ₹500 |
| Ops floor | ₹525 |

## Target-math note

₹1L / 5 days is **unrealizable** under LIVE_TINY caps (≤₹500 daily notional, ≤10 orders/day, ≤₹100/order).
`target_progress` is logged only - rules are **never** altered to chase it.

## Abort instructions

1. `touch ./var/state/STOP_TINY_LIVE`
2. Or `kill $(cat ./var/state/tiny_live_session.pid)`
3. Emergency: dashboard control e-stop / kill switch
4. After stop: run `scripts/mac_readonly_reconcile_once.py` and confirm INR/open
5. Env file is shredded on clean exit (recreate from box-secrets if needed)

## Notes

- Continuous daemon: `--max-minutes 0` runs until STOP/kill/fatal.
- On auth expiry: status flag `ENTRIES_STOPPED_AUTH_EXPIRED`; no new submits; human must re-auth.
- RiskEngine rejects remain fail-closed (prior session showed `risk_REJECTED` with REAL_ORDERS=0).
