# MAC GO-LIVE DRY RUN REPORT

**Prepared for:** Gourvansh Raina  
**Prepared at:** 2026-09-23 20:02:27 IST (Asia/Calcutta)  
**Code:** `.` (repo root)  
**Mac readiness copy:** `.`  
**Script:** `scripts/mac_golive_dry_run.py`  
**Python (Mac):** `.venv/bin/python` (3.14.6)

## Hard constraints honored

- `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `ALLOW_FULL_LIVE=false` (defaults unchanged)
- `CoinDCXClient(allow_order_writes=False)` always
- Did **not** set `I_AUTHORIZE_TINY_LIVE` or `I_AUTHORIZE_LIVE_TRADING`
- Kill-switch drill used a **temp** path under `/var/folders/.../coindcx_kill_dry_*/kill_switch.json` only (cleared + rewritten disengaged; not production kill path)
- Secrets loaded from box-secrets → 0600 env → Mac → **shredded/removed** after run (values never printed)
- **REAL_ORDERS_THIS_RUN=0**

## Explicit authorization status

> **Tiny-live is NOT authorized.**  
> Checklist phrase not supplied; live auth phrase not supplied; `TINY_LIVE_AUTH=NOT_ACTIVE`.

---

## UPDATE - 2026-09-23 20:08:03 IST (Telegram + dashboard e-stop setup)

### Telegram

| Check | Result |
|-------|--------|
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` in box-secrets | **PRESENT** (values not printed) |
| Implementation | `trading_bot.alerts.telegram.TelegramAlerter` (httpx, timeout-bounded, no retries) |
| Wired into | `ControlService.alert_notifier` on successful emergency-stop (alert failure does **not** undo kill) |
| `getMe` | **PASS** - HTTP 200, `api_ok=true` (bot token valid) |
| `sendMessage` (one authorized readiness test) | **FAIL** - HTTP 400, error=`TELEGRAM_CHAT_NOT_FOUND`, description=`Bad Request: chat not found` |
| Blocker | Chat id shape OK (10-digit numeric) but Telegram does not recognize the chat - typically the user has not `/start`ed the bot, or the id is for a different account |
| Remediation | In Telegram: open the bot → send `/start` → confirm numeric chat id (user id or `-…` group id) → update box-secrets `TELEGRAM_CHAT_ID` → re-run one send test |
| Secrets in logs/results | **PASS** - statuses only; no token/chat values |

### Dashboard emergency-stop (real tokens, temp kill path)

| Check | Result |
|-------|--------|
| `DASHBOARD_AUTH_TOKEN` / `DASHBOARD_CONTROL_TOKEN` | **PRESENT** |
| Prepare without `X-Control-Token` | **PASS** - HTTP **403** |
| Prepare + emergency-stop with control token | **PASS** - HTTP **200**, verified, kill engaged |
| `live_orders_allowed` | **False** (MODE=PAPER) |
| Resume without `human_ack` | **PASS** - HTTP **400** |
| Resume with `human_ack=True` | **PASS** - kill cleared; temp path only |
| REAL_ORDERS | **0** |

### Unit tests (this update)

`tests/alerts` + dashboard telegram integration + emergency_stop + auth + safety + tiny_live → **55 passed**.


---

## Effective limits (unchanged defaults)

| Setting | Value |
|---------|-------|
| `MODE` | `PAPER` |
| `ENABLE_LIVE_ORDERS` | `false` |
| `ALLOW_FULL_LIVE` | `false` |
| `LIVE_TINY_MAX_ORDER_NOTIONAL_INR` | ₹100 |
| `LIVE_TINY_MAX_OPEN_NOTIONAL_INR` | ₹200 |
| `LIVE_TINY_MAX_DAILY_NOTIONAL_INR` | ₹500 |
| `LIVE_TINY_MAX_ORDERS_PER_DAY` | 10 |
| `PROTECTED_FLOOR` | ₹500 |
| `FLOOR_BUFFER` | ₹25 |
| Operational floor | ₹525 |
| Tiny-live authorized | **false** |

Cap math checked in-process: ₹150 order **blocked**; ₹80 order **allowed** by tiny caps (no exchange write).

---

## Gate checklist (Mac dry-run 2026-09-23 20:02:27 IST)

| Gate | Result | Detail |
|------|--------|--------|
| defaults_paper_live_off | **PASS** | MODE=PAPER, ENABLE_LIVE_ORDERS=False, ALLOW_FULL_LIVE=False |
| tiny_live_caps | **PASS** | 100 / 200 / 500 / 10 |
| protected_ops_floors | **PASS** | 500 / 25 / ops 525 |
| allow_full_live_false | **PASS** | False |
| tiny_cap_over_order_blocked | **PASS** | 150 > 100 |
| tiny_cap_within_order_ok | **PASS** | 80 allowed |
| live_orders_allowed_false | **PASS** | False under PAPER |
| credentials_present | **PASS** | key+secret set (not printed) |
| create_order_blocked | **PASS** | `LiveTradingDisabledError` |
| connectivity_public | **PASS** | ticker 994 / markets 994 |
| auth_balances | **PASS** | currencies 45; non-zero 1; INR free ₹1000.0 |
| inr_approx_1000 | **PASS** | ₹1000.0 |
| capital_vs_ops_floor | **PASS** | equity 1000; ops 525; headroom 475; protection inactive |
| open_orders_zero | **PASS** | BTCINR/ETHINR/USDTINR/SOLINR/XRPINR all **0** |
| reconcile_healthy | **PASS** | local 0 / exchange 0 / mismatches 0 |
| market_data_candles | **PASS** | `B-BTC_INR` 1m n=5 age≈268s fresh |
| signal_path_dry | **PASS** | 10 candidates; pure/no I/O; no orders |
| risk_engine_evaluate | **PASS** | ran with ops_floor=525; sample candidate `REJECTED`/`MAX_EXPOSURE` (engine path exercised; no order) |
| kill_engage_blocks_entries | **PASS** | engaged; decision `KILL_SWITCH`; approved=False (temp kill file) |
| ai_cannot_clear_kill | **PASS** | `KillSwitchClearError`; still engaged |
| clear_requires_human_ack | **PASS** | clear without ack raises; remains engaged |
| kill_cleared_human_ack | **PASS** | cleared with `human_ack=True` |
| kill_restart_recovery_disengaged | **PASS** | reload from disk → engaged=False |
| ai_learning_cannot_bypass_caps | **PASS** | AI/learning flags False; floor/live mutations rejected; caps unchanged |
| telegram_alert | **SKIP** | `TELEGRAM_BOT_TOKEN` missing (parent collecting separately) - not a FAIL |
| dashboard_tokens_present | **PASS** | `DASHBOARD_AUTH_TOKEN` + `DASHBOARD_CONTROL_TOKEN` **PRESENT** (values not printed) |
| final_create_order_still_blocked | **PASS** | `LiveTradingDisabledError` |
| tiny_live_not_authorized | **PASS** | NOT_ACTIVE |
| **REAL_ORDERS_THIS_RUN** | **0** | |
| **CRITICAL_FAILS** | **0** | |
| **DRY_RUN_RESULT** | **PASS** | exit 0 |

---

## Box unit tests (focused)

**When:** 2026-09-23 ~20:00 IST (before Mac dry-run)  
**Command:**  
`pytest tests/tiny_live tests/dashboard/test_emergency_stop.py tests/risk/test_engine_unsafe_kill.py tests/ai/test_authority.py tests/learning/test_safety.py -q`

| Suite | Result |
|-------|--------|
| `tests/tiny_live` (caps/gates/checklist/entrypoint) | included |
| `tests/dashboard/test_emergency_stop.py` | included |
| `tests/risk/test_engine_unsafe_kill.py` | included |
| `tests/ai/test_authority.py` | included |
| `tests/learning/test_safety.py` | included |
| **Total** | **48 passed**, 1 warning (Starlette/httpx TestClient deprecation) |

These cover tiny-live caps, dual-enable blocks, ALLOW_FULL_LIVE refusal, kill persist/human resume, AI cannot clear kill / mutate floor/live, learning cannot enable live or place orders.

---

## Failure-path proof (no order)

| Failure condition | Proven behavior |
|-------------------|-----------------|
| PAPER + live off | `live_orders_allowed=False` |
| `allow_order_writes=False` | `create_order` → `LiveTradingDisabledError` (start + end of run) |
| Tiny cap over max order | ₹150 rejected by `TinyLiveUsage.check` |
| Kill engaged | RiskEngine → `KILL_SWITCH` / not approved |
| AI clear kill | raises; state unchanged |
| Clear without `human_ack` | raises; state unchanged |
| Learning/AI raise caps | flags always False; caps remain 100/200/500/10 |
| ALLOW_FULL_LIVE | False (unchanged) |

---

## Artifacts

| Path | Role |
|------|------|
| `./scripts/mac_golive_dry_run.py` | Authoritative dry-run script |
| `./scripts/mac_golive_dry_run.py` | Mac copy |
| `./docs/MAC_GOLIVE_DRY_RUN.md` | This report |
| `./docs/MAC_TINY_LIVE_READINESS.md` | Readiness doc (updated pointer + dashboard tokens PRESENT) |
| Temp kill file | Under `/var/folders/.../coindcx_kill_dry_*/` - disengaged after clear; not left on production path |
| Env files | Box + Mac `.golive_dry_run.env` **removed/shredded** after use |

## FAIL blockers

**None.** Critical gates all PASS. Non-blocking: Telegram tokens **SKIP** (missing).

## Bottom line

Mac go-live **dry run PASS** with **zero real orders**. Defaults remain PAPER / live-off. Tiny-live remains **not authorized**.
