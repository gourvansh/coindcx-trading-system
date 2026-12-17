# MAC TINY-LIVE READINESS REPORT

**Prepared for:** Gourvansh Raina  
**Prepared at:** 2026-09-23 ~19:30 IST (Asia/Calcutta)  
**Code:** `.` (repo root)  
**Mac readiness copy:** `.` (created this run)  
**Phase status:** Phase 15 DONE; **Phase 16 NOT STARTED** (no new development this task)  
**Hard constraints honored:** No CoinDCX create/cancel/edit orders; no auto-trading; defaults unchanged (`MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `ALLOW_FULL_LIVE=false`); no fabricated `I_AUTHORIZE_TINY_LIVE` user authorization; secrets never printed.


---

## UPDATE - 2026-09-23 20:08:03 IST (Telegram sender + dashboard e-stop tokens)

- **Dashboard tokens:** **PRESENT** (`DASHBOARD_AUTH_TOKEN`, `DASHBOARD_CONTROL_TOKEN`) - e-stop drill **PASS** (403 without control token; 200 with it; kill cleared via human_ack on temp path).
- **Telegram tokens:** **PRESENT** in box-secrets. Bot token **valid** (`getMe` PASS). One authorized `sendMessage` → **`TELEGRAM_CHAT_NOT_FOUND`** (chat not found). Remediation: user must `/start` the bot (or fix chat id), then re-test.
- **Code:** `src/trading_bot/alerts/telegram.py` + `ControlService.alert_notifier` wiring. Alert failure cannot clear/undo kill.
- **Dry-run pointer:** see [`MAC_GOLIVE_DRY_RUN.md`](MAC_GOLIVE_DRY_RUN.md) UPDATE for this timestamp.
- Defaults unchanged: PAPER / live-off / ALLOW_FULL_LIVE=false; tiny-live **NOT** authorized; REAL_ORDERS=0.

---

## UPDATE - 2026-09-23 ~20:02 IST (Mac go-live dry run)

**Dry-run:** `scripts/mac_golive_dry_run.py` on Mac readiness tree - **PASS** (exit 0), **REAL_ORDERS=0**, tiny-live **NOT authorized**.  
**Full report:** [`docs/MAC_GOLIVE_DRY_RUN.md`](MAC_GOLIVE_DRY_RUN.md)

| Item | Status |
|------|--------|
| Dashboard tokens (box-secrets) | **PRESENT** - `DASHBOARD_AUTH_TOKEN` + `DASHBOARD_CONTROL_TOKEN` (values not printed) |
| Telegram tokens | Still **MISSING** → dry-run marked Telegram **SKIP/WARN** (not FAIL) |
| Kill drill | Temp `/tmp`-style path only; cleared with `human_ack=True`; reload disengaged |
| Defaults | Unchanged PAPER / live-off / ALLOW_FULL_LIVE=false |

---

## UPDATE - 2026-09-23 ~19:55 IST (credential refresh + Mac reconcile)

**What changed:** Fresh CoinDCX API key + secret collected via secure secret cards (never printed). Mac read-only reconcile re-run with `allow_order_writes=false`.

| Check | Result |
|-------|--------|
| Auth balances (Mac) | **PASS** - INR free **₹1000.0** |
| Active orders (BTCINR/ETHINR/USDTINR/SOLINR/XRPINR) | **PASS** - all **0** |
| Reconcile healthy | **PASS** - local 0 / exchange 0 / mismatches 0 |
| Create-order | **BLOCKED** - `LiveTradingDisabledError` |
| Capital vs floor | Equity ₹1000; protected ₹500; ops floor ₹525; headroom ₹475; capital protection **inactive** |
| Defaults | `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `ALLOW_FULL_LIVE=false` |
| Tiny-live auth | **NOT ACTIVE** |
| REAL ORDERS THIS RUN | **0** |

**Primary 401 credential blocker: CLEARED.** Remaining before any tiny-live: human checklist phrase `I_AUTHORIZE_TINY_LIVE` + dual enable + live-auth phrase (only when you explicitly decide). Optional: Telegram + dashboard tokens.

---

## Environment

| Check | Result | Notes |
|-------|--------|-------|
| Mac connected | **PASS** | MacBook Air |
| Python | **PASS** | Mac `Python 3.14.6` (`/opt/homebrew/bin/python3`); requires-python `>=3.11` |
| Repo on Mac | **PASS** | Copied to `.` (tar from box; no inventing architecture). Older docs-only `~/tradebot` left untouched. |
| Git status (Mac copy) | **NOT CONFIGURED** | Copy is **not** a git repo (box scaffold also has **no** `.git`) |
| Dependencies | **PASS** | Mac `.venv` installed project deps (`httpx`, `pydantic-settings`, `pyyaml`, pytest stack, etc.) |
| App startup (defaults) | **PASS** | `python -m trading_bot.main` → Phase 15 banner, `MODE=PAPER`, live DISABLED, exit 0 (box + Mac) |
| Timezone / clock | **PASS** | Mac local IST; `tzname=('IST','IST')`; offset +19800s |
| DNS | **PASS** | `api.coindcx.com` → `104.18.12.22` |
| Postgres | **WARNING / AVAILABLE** | Port `5432` LISTEN via Docker on Mac. App default `DATABASE_URL` is placeholder (`trading:trading@localhost…`). Box-secrets `DATABASE_URL`: **MISSING**. Not used for this readiness probe’s trading loop. |
| Redis | **WARNING / AVAILABLE** | Port `6379` LISTEN via Docker on Mac. Default `REDIS_URL` placeholder. Not required for read-only probes. |
| Telegram | **PARTIAL** | Tokens **PRESENT**; `getMe` PASS; `sendMessage` blocked (`TELEGRAM_CHAT_NOT_FOUND`) - see latest UPDATE |
| Dashboard tokens | **PRESENT** | `DASHBOARD_AUTH_TOKEN` / `DASHBOARD_CONTROL_TOKEN` in box-secrets (values not printed); see dry-run report |

### Static / config audit (box defaults - **unchanged**)

| Setting | Actual default |
|---------|----------------|
| `MODE` | `PAPER` |
| `ENABLE_LIVE_ORDERS` | `false` |
| `ALLOW_FULL_LIVE` | `false` |
| `LIVE_EXECUTION_ENV` | `""` (empty → live gates fail-closed) |
| `LIVE_TINY_MAX_ORDER_NOTIONAL_INR` | `100` |
| `LIVE_TINY_MAX_OPEN_NOTIONAL_INR` | `200` |
| `LIVE_TINY_MAX_DAILY_NOTIONAL_INR` | `500` |
| `LIVE_TINY_MAX_ORDERS_PER_DAY` | `10` |
| `TINY_LIVE_CHECKLIST_TTL_HOURS` | `8` |
| `LIVE_AUTH_TTL_SEC` | `900` |
| Live auth default state | `DISABLED` |
| Kill switch default | disengaged (`engaged=False`) |
| Capital protection default | inactive until equity ≤ operational floor |
| `PROTECTED_FLOOR` | `500` |
| `FLOOR_BUFFER` | `25` |
| Operational floor | `525` (`PROTECTED_FLOOR + FLOOR_BUFFER`) |
| `TOTAL_CAPITAL` / `TRADING_CAPITAL` | `1000` / `500` |
| `MAX_RISK_PER_TRADE` | `0.005` |
| `MAX_DAILY_LOSS` | `0.02` |
| `MAX_WEEKLY_LOSS` | `0.05` |
| `MAX_TOTAL_DRAWDOWN` | `0.10` |
| `MAX_OPEN_POSITIONS` | `2` |
| `MAX_TOTAL_EXPOSURE` | `0.50` |
| `MIN_RR_AFTER_COSTS` | `1.5` |
| `SIGNAL_SCORE_THRESHOLD` | `70` |
| `MAX_CONSECUTIVE_LOSSES` | `3` |
| `MIN_NET_EDGE_R` | `0.2` |
| `REJECT_MIN_ORDER_OVERRISK` | `true` |
| `MAX_CANDIDATE_AGE_SEC` | `120` |
| `MARKET_DATA_STALE_BLOCKS_ENTRIES` | `true` |

Confirmed: defaults remain **PAPER / enable false / allow_full_live false**. No risk limits, floors, kill, or auth gates were modified.

---

## CoinDCX Connectivity

| Check | Result | Notes |
|-------|--------|-------|
| Public ticker / markets (Mac) | **PASS** | HTTP 200; ~994 ticker rows / ~994 markets; sample `DOTINR` |
| Public from box | *not relied on* | Known Cloudflare risk on Grok Bot VM; Mac is the ops target |
| Authenticated REST (Mac) | **PASS** (updated) | Fresh key pair; see UPDATE + Authentication |
| `allow_order_writes` | **PASS** | Probes and client constructed with `False`; create-order blocked |

---

## Authentication

| Check | Result | Notes |
|-------|--------|-------|
| HMAC client path | **PASS** (updated) | Signing + Mac auth balances succeed with fresh key pair |
| Authenticated balances | **PASS** (updated) | INR free **₹1000.0**; non-zero balance currencies = 1 (INR) |
| Credentials presence (box-secrets) | **PRESENT** | Card keys `COINDCX_API_KEY` (len 48), `COINDCX_API_SECRET` (len 64) - values **not** printed; Mac probe used 0600 env then shredded |

**Former 401 blocker CLEARED** after fresh key/secret. **No security weakening applied.** Live order writes remain disabled.

---

## Account Read-Only

| Check | Result | Notes |
|-------|--------|-------|
| INR free / total | **PASS** (updated) | INR free **₹1000.0** (rounded); balance currency count 45; non-zero count 1 |
| Active orders list | **PASS** (updated) | BTCINR/ETHINR/USDTINR/SOLINR/XRPINR all **0**; raw active_orders count 0 |
| Order status query capability | **PASS** | Client read surfaces exercised via balances + per-market active orders |
| Markets / metadata | **PASS (public)** | Public markets list OK; precision/min-notional enforcement covered in gates/validator tests + mock path |
| Clock skew | **NOT CONFIGURED / N/A** | No dedicated server-time endpoint used in probe; Mac IST clock healthy |
| Create-order called | **PASS = NOT CALLED** | Blocked with `LiveTradingDisabledError`; REAL_ORDERS_THIS_RUN=0 |

---

## Reconciliation

| Check | Result | Notes |
|-------|--------|-------|
| Reconciler empty local vs empty exchange | **PASS** | In-process `Reconciler.reconcile` → `healthy=True` |
| Real CoinDCX reconcile | **PASS** (updated) | `mac_readonly_reconcile_once.py` → `reconcile_healthy=True`; local 0 / exchange 0 / mismatches 0; blocked_reason=None |
| Policy | Prefer blocker | Any unexplained mismatch / query failure → fail-closed (by design) |

---

## Capital Protection

| Check | Result | Notes |
|-------|--------|-------|
| Protected floor | **PASS** | ₹500 |
| Trading capital (config) | **PASS** | ₹500 |
| Floor buffer | **PASS** | ₹25 |
| Operational floor | **PASS** | ₹525 |
| Live INR vs floor math | **PASS** (updated) | Equity ₹1000 vs ops floor ₹525; headroom ₹475; `should_enter_capital_protection=False`; ₹100 loss would not breach; loss to ₹499 would |
| RiskEngine floor rejection | **PASS** | Covered by `tests/risk` (capital / unsafe / floor suites) + `ProtectedFloorState.would_breach_floor` / `should_enter_capital_protection` dry-run |

---

## Risk Engine

| Check | Result | Notes |
|-------|--------|-------|
| Authority | **PASS** | Final authority before execution (`trading_bot.risk.engine.RiskEngine`); orchestrator wires `RiskEngine.from_settings` |
| Limits defaults | **PASS** | See static audit table |
| Kill / capital / consecutive-loss / min-edge / overrisk | **PASS** | `tests/risk` + unit gates green |
| AI cannot override | **PASS** | Docs + AI contracts advisory-only |

---

## Execution Validator

| Check | Result | Notes |
|-------|--------|-------|
| Module | **PASS** | `trading_bot.execution.validator` + `gates.evaluate_live_gates` |
| `live_orders_allowed` under defaults | **PASS** | `False` |
| Dual enable + auth + env + reconcile + kill + capital + freshness + idempotency + constraints | **PASS (tests)** | `tests/execution/test_gates_and_validator.py` et al. |

---

## Tiny-Live Caps

| Cap | Default | Status |
|-----|---------|--------|
| `LIVE_TINY_MAX_ORDER_NOTIONAL_INR` | ₹100 | **PASS** |
| `LIVE_TINY_MAX_OPEN_NOTIONAL_INR` | ₹200 | **PASS** |
| `LIVE_TINY_MAX_DAILY_NOTIONAL_INR` | ₹500 | **PASS** |
| `LIVE_TINY_MAX_ORDERS_PER_DAY` | 10 | **PASS** |
| Enforcement | Independent + more-restrictive-wins with other gates | **PASS** (`tiny_live_limits.py`, `tests/tiny_live/test_caps_and_gates.py`) |
| Values changed this task? | **No** | |

---

## Authorization SM

| Check | Result | Notes |
|-------|--------|-------|
| Default | **PASS** | `DISABLED` |
| `DISABLED→ARMED→AUTHORIZED` | **PASS** | In-process dry-run + `tests/execution/test_authorization.py` |
| Forbidden operators (`ai`/`learning`/`strategy`/`startup`) | **PASS** | `LiveAuthError` |
| Unauthenticated arm | **PASS** | refused |
| Wrong confirmation | **PASS** | refused (phrase is `I_AUTHORIZE_LIVE_TRADING`) |
| Restart / load after AUTHORIZED | **PASS** | Loads as non-AUTHORIZED (`EXPIRED` semantics per design/tests) |
| Kill → revoke / block | **PASS** | tests + dry-run revoke |
| Left AUTHORIZED? | **No** | End state `DISABLED` |
| User go-live confirmation | **NOT ACTIVE** | Did **not** treat `I_AUTHORIZE_TINY_LIVE` as user-given |

---

## Emergency Stop

| Check | Result | Notes |
|-------|--------|-------|
| Engage blocks entries | **PASS** | Kill + gates/tests |
| Invalidates live auth | **PASS** | revoke path / tests |
| Persist + reload engaged | **PASS** | `KillSwitch.load(path)` classmethod; `tests/risk/test_engine_unsafe_kill.py` |
| Clear requires `human_ack=True` | **PASS** | `KillSwitchClearError` without human |
| Restart does not auto-clear kill / does not re-enable live auth | **PASS** | Auth AUTHORIZED expires on load; kill persists engaged when loaded correctly |
| Real orders during stop test | **None** | |

---

## Secret Safety

| Item | Status |
|------|--------|
| `COINDCX_API_KEY` (box-secrets) | **PRESENT** (auth PASS on Mac; value not printed) |
| `COINDCX_API_SECRET` (box-secrets) | **PRESENT** (auth PASS on Mac; value not printed) |
| `TELEGRAM_BOT_TOKEN` | **PRESENT** (getMe PASS; value not printed) |
| `TELEGRAM_CHAT_ID` | **PRESENT** but **invalid for send** (`chat not found`) |
| `DATABASE_URL` (box-secrets) | **MISSING** (settings has non-secret placeholder default only) |
| `DASHBOARD_AUTH_TOKEN` | **PRESENT** (value not printed) |
| `DASHBOARD_CONTROL_TOKEN` | **PRESENT** (value not printed) |
| Settings load from env | **PASS** | `pydantic-settings` / `.env` (gitignored) |
| `.env` committed | **PASS** | `.env` absent; `.gitignore` blocks `.env`, secrets, credentials |
| Tracked hardcoded production secrets | **PASS** | No real secrets in src/config. Test fixtures use obvious fakes (`test_key_not_real`, `SUPERSECRETKEY`) - **WARNING**: keep fakes clearly non-prod |
| Probe secret handling | **PASS** | 0600 env/JSON → CopyFromBox → source → probe → delete on Mac + box |

---

## Git/Repository Safety

| Check | Result |
|-------|--------|
| Box `.git` | **NOT CONFIGURED** (no git repo in scaffold) |
| Mac readiness copy `.git` | **NOT CONFIGURED** |
| `.gitignore` secret patterns | **PASS** |
| Secrets in git history | **N/A** (no git) |

---

## Real Orders

| Metric | Value |
|--------|-------|
| REAL COINDCX ORDERS this task | **0** |
| Module `exchange.orders.create_order` | Always fail-closed (`LiveTradingDisabledError`) |
| `CoinDCXClient(allow_order_writes=False).create_order` | `LiveTradingDisabledError` |
| Probes | Read-only only |

---

## Current Mode

**PAPER**

## Live Orders Enabled

**false** (`ENABLE_LIVE_ORDERS=false`)

## Full Live Enabled

**false** (`ALLOW_FULL_LIVE=false`)

## Tiny-Live Authorization

**NOT ACTIVE** (checklist `INCOMPLETE` / invalid; live auth `DISABLED`; no user `I_AUTHORIZE_TINY_LIVE`)

---

## Path Trace (MARKET DATA → COINDCX EXECUTION)

Authoritative chain (`docs/ARCHITECTURE.md` / `docs/LIVE_EXECUTION.md`):

```
MARKET DATA → DATA VALIDATION → REGIME → STRATEGIES → SIGNAL SCORING
  → AI ADVISORY (advisory only) → RISK ENGINE (final authority)
  → EXECUTION VALIDATOR / LIVE GATES → CoinDCXLiveBroker → CoinDCXLiveAdapter / LiveExchangePort
```

| Hop | Modules |
|-----|---------|
| Market data | `trading_bot.data.*`, `exchange.market_data`, `exchange.coindcx_client` |
| Validation / freshness | data freshness policy; `MARKET_DATA_STALE_BLOCKS_ENTRIES` |
| Regime / strategies / scoring | `trading_bot.structure`, `strategies`, regime/scorer |
| AI | `trading_bot.ai.*` - **advisory only**; no execution authority |
| Risk | `trading_bot.risk.engine.RiskEngine` (+ capital_floor, kill_switch, sizing, limits) |
| Execution validator / gates | `execution.validator`, `execution.gates` |
| Tiny checklist / caps | `execution.tiny_live_checklist`, `execution.tiny_live_limits` |
| Live auth | `execution.live_authorization` |
| Broker | `execution.live_broker.CoinDCXLiveBroker`, `broker_factory` (PAPER→PaperBroker only; no silent downgrade) |
| Reconcile / recovery / idempotency | `execution.reconcile`, `recovery`, `idempotency` |
| Exchange adapter | `exchange.live_adapter`, `coindcx_client` (order writes require explicit allow flag; module create always locked) |

**Confirmed:** AI cannot bypass RiskEngine; live submits require dual enable + AUTHORIZED + checklist (LIVE_TINY) + all gates; defaults never place real orders.

---

## Mock Execution

Ran: `pytest tests/execution tests/tiny_live -q` → **55 passed**.  
Also: `tests/risk` + `tests/security` + `tests/unit` → **107 passed**.  
Combined `tests/execution` + `tests/tiny_live` + `tests/risk` → **102 passed**.  
Focused auth/checklist/caps/capital/kill → **41 passed**.

MockExchange coverage (via execution/live_broker/reconcile tests): accept / reject / timeout / duplicate / partial / full fill / cancel / unknown / network / rate-limit surfaces + idempotency (no blind retry under uncertainty) - **PASS**.

---

## BLOCKERS

1. ~~CoinDCX authenticated API FAIL on Mac~~ - **CLEARED** (fresh key/secret; Mac auth + reconcile PASS).
2. **Tiny-live go-live is NOT authorized** (by design). Human must still complete checklist + dual enable + live-auth phrases when ready - not done here.

---

## WARNINGS

1. Postgres/Redis listen on Mac via Docker, but production-grade `DATABASE_URL` / Redis secrets are **not** in box-secrets (placeholders only).
2. Telegram and dashboard control tokens **NOT CONFIGURED** - emergency-stop via dashboard elevated token unavailable until set.
3. Box and Mac readiness tree are **not** git repositories - no commit audit trail in-tree.
4. Test fixtures contain obvious fake key strings; ensure they never become real credentials.
5. Grok Bot VM must not be used for live/authenticated CoinDCX (Cloudflare); Mac/VPS only.
6. ~~Live INR balances unknown~~ - **CLEARED**: INR free ₹1000 vs floor ₹500 / ops ₹525 signed off read-only.

---

## VERIFIED

- Defaults: `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `ALLOW_FULL_LIVE=false`, `live_orders_allowed=False`
- Tiny caps ₹100 / ₹200 / ₹500 / 10/day; checklist TTL 8h; auth TTL 900s
- Protected floor ₹500; buffer ₹25; operational floor ₹525
- Public CoinDCX connectivity from Mac
- Authenticated balances + open-orders + reconcile from Mac (updated)
- Live INR ₹1000 vs floor ₹500 / ops ₹525 (updated)
- Order writes fail-closed; **REAL ORDERS = 0**
- Auth SM + checklist mechanics refuse forbidden operators / wrong phrases; restart expires AUTHORIZED; kill clear needs human
- Reconciler fail-closed on exchange query failure
- Mock execution + risk/unit/security tests green (counts above)
- Mac copy created; secrets files deleted after probe
- Phase 16 not started; no risk/auth/limit weakening

---

## EXACT NEXT HUMAN ACTIONS

1. ~~Fix CoinDCX API credentials~~ - **DONE** (fresh pair in box-secrets; Mac auth PASS).
2. ~~Mac read-only probes + reconcile~~ - **DONE** (INR ₹1000; open orders 0; reconcile healthy; create-order blocked).
3. Optionally configure Telegram + `DASHBOARD_AUTH_TOKEN` / `DASHBOARD_CONTROL_TOKEN` for ops alerts / emergency stop.
4. Only after shadow review (`docs/SHADOW_LIVE.md`) and **explicit human decision**: set `MODE=LIVE_TINY`, `ENABLE_LIVE_ORDERS=true`, `LIVE_EXECUTION_ENV=mac`, keep `ALLOW_FULL_LIVE=false`; complete checklist with exact phrase `I_AUTHORIZE_TINY_LIVE`; arm/authorize live auth with `I_AUTHORIZE_LIVE_TRADING`.
5. **Do not** start Phase 16; **do not** enable full LIVE; abort path remains kill + revoke + checklist invalidate + back to PAPER / enable false.

---

## Artifact paths / provenance

| Artifact | Path |
|----------|------|
| This report | `./docs/MAC_TINY_LIVE_READINESS.md` |
| Mac readiness tree | `.` |
| Mac copy created? | **Yes** |
| Tests run (primary) | `tests/execution` + `tests/tiny_live` = **55 passed**; `tests/risk`+`security`+`unit` = **107 passed** |
| Probe secrets leftover | **None** (Mac + box temp env/JSON deleted) |

**End state:** `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `ALLOW_FULL_LIVE=false`, TINY-LIVE AUTHORIZATION **NOT ACTIVE**, REAL COINDCX ORDERS **0**.

## UPDATE - 2026-09-23 14:43 IST

Telegram `sendMessage` readiness alert: **PASS** (HTTP 200). Bot token + chat id PRESENT (not printed). Dashboard e-stop previously verified. REAL_ORDERS=0. Tiny-live NOT AUTHORIZED.
