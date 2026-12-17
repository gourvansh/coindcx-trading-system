# TINY-LIVE PRE-FLIGHT

**Prepared for:** Gourvansh Raina  
**Measured at:** 2026-09-23 20:20:03 IST (Asia/Calcutta)  
**Host:** Mac (`LIVE_EXECUTION_ENV` planned: `mac`)  
**Code (authoritative):** `.`  
**Mac copy:** `.`  
**Probe:** `scripts/mac_readonly_reconcile_once.py` via `.venv/bin/python` (read-only; `allow_order_writes=False`)  
**Constraints honored:** No authorize / no `acknowledge_checklist` / no live-auth authorize / no `ENABLE_LIVE_ORDERS=true` / no inventing `I_AUTHORIZE_*` / secrets via 0600 env then shredded / **REAL_ORDERS=0**

---

## TINY-LIVE PRE-FLIGHT

```
TINY-LIVE PRE-FLIGHT
Mode: PAPER (current defaults - expect PAPER until armed)
Full LIVE: DISABLED
INR: ₹1000.0
Equity: ₹1000.0
Open orders: 0
Reconciliation: PASS
Capital protection: OFF
Protected floor: ₹500
Operational floor: ₹525
Max order: ₹100
Max open: ₹200
Daily cap: ₹500
Orders/day: 10
Emergency stop: READY
RiskEngine: READY
ExecutionValidator: READY
CoinDCX: READY
Telegram alert: READY (getMe only; no sendMessage this run)
Dashboard control tokens: PRESENT
Authorization: NOT AUTHORIZED
Checklist: NOT VALID
ALLOW_FULL_LIVE: false
REAL_ORDERS_BEFORE_SESSION: 0 (confirm create_order still blocked under current defaults)
LIVE_EXECUTION_ENV planned: mac
Any unexpected deltas vs baseline INR~1000 / open0 / mismatch0 / capital OFF / headroom~475?
  → NO unexpected deltas. Measured: INR ₹1000.0 / open 0 / mismatches 0 / capital protection OFF / headroom ₹475.0
```

---

## Measured detail (Mac read-only)

| Check | Result |
|-------|--------|
| `create_order` under defaults | **BLOCKED** - `LiveTradingDisabledError` |
| Balances | currencies 45; non-zero 1; INR free **₹1000.0** |
| Active orders (BTCINR/ETHINR/USDTINR/SOLINR/XRPINR) | all **0** |
| Reconcile | healthy=True; local 0 / exchange 0 / mismatches 0 |
| Capital | protected ₹500; buffer ₹25; ops ₹525; `should_enter_capital_protection=False`; headroom ₹475 |
| Defaults | `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `ALLOW_FULL_LIVE=false`, `LIVE_EXECUTION_ENV=''` |
| `live_orders_allowed` | **False** |
| Live auth | state `DISABLED`; `is_authorized=False` |
| Tiny checklist | state `INCOMPLETE`; `is_checklist_valid=False` |
| Kill switch | disengaged; module constructible |
| RiskEngine | `RiskEngine.from_settings` OK |
| ExecutionValidator | constructible OK |
| FSM idle boot | `WAITING`; `live_execution_enabled=False` |
| Telegram `getMe` | HTTP 200; `api_ok=True` |
| Dashboard tokens (box-secrets) | `DASHBOARD_AUTH_TOKEN` + `DASHBOARD_CONTROL_TOKEN` **PRESENT** (values not printed) |
| REAL_ORDERS this run | **0** |

---

## How to arm (human only - NOT done this run)

Env (Mac):

```bash
export MODE=LIVE_TINY
export ENABLE_LIVE_ORDERS=true
export LIVE_EXECUTION_ENV=mac
export ALLOW_FULL_LIVE=false
# plus COINDCX_* / TELEGRAM_* / DASHBOARD_* from secure store (never commit)
```

Then start process (checklist + live auth are **not** auto-completed on boot):

```bash
cd .
PYTHONPATH=src:. .venv/bin/python -m trading_bot.main
```

Expect Phase 15 loud LIVE_TINY banner; gates still block all submits until checklist VALID **and** live auth AUTHORIZED.

---

## Exact APIs (do not call until explicit human decision)

### 1) Go-live checklist - phrase `I_AUTHORIZE_TINY_LIVE`

- Module: `trading_bot.execution.tiny_live_checklist`
- Constant: `TINY_LIVE_CONFIRMATION = "I_AUTHORIZE_TINY_LIVE"`
- Function: `TinyLiveChecklist.acknowledge_checklist(...)`
- Signature:

```text
acknowledge_checklist(
    *,
    operator_id: str,
    confirmation: str,              # must equal TINY_LIVE_CONFIRMATION exactly
    items: Mapping[str, bool],      # every REQUIRED_CHECKLIST_ITEMS key True
    live_execution_env: str,        # mac | vps | mock_test
    authenticated: bool = True,
    ttl_hours: float | None = None, # default ~8h; restart → EXPIRED
) -> ChecklistEvaluation
```

- Query: `is_checklist_valid()` / `evaluate_checklist()`
- **operator_id rules:** non-empty human id; **forbidden** (case-insensitive):  
  `ai`, `learning`, `strategy`, `system`, `startup`, `system_boot`, `orchestrator`, `dashboard`, `dashboard_read`
- Required item keys:  
  `mode_live_tiny`, `enable_live_orders`, `live_execution_env`, `credentials_present`, `ip_bound_key`, `kill_clear`, `capital_clear`, `equity_known`, `data_freshness`, `reconcile_healthy`, `shadow_reviewed`, `tiny_caps_ack`, `floor_ack`

### 2) Live authorization - phrase `I_AUTHORIZE_LIVE_TRADING`

- Module: `trading_bot.execution.live_authorization`
- Constant: `AUTHORIZE_CONFIRMATION = "I_AUTHORIZE_LIVE_TRADING"`
- Step A - arm:

```text
LiveAuthorization.arm(
    *,
    operator_id: str,
    reason: str,            # >= 8 chars
    authenticated: bool,    # must be True
) -> None
```

- Step B - authorize (same operator as arm):

```text
LiveAuthorization.authorize(
    *,
    operator_id: str,       # must match arm operator_id
    confirmation: str,      # must equal AUTHORIZE_CONFIRMATION exactly
    authenticated: bool,    # must be True
    ttl_sec: int | None = None,  # default LIVE_AUTH_TTL_SEC (900)
) -> None
```

- **operator_id rules (arm):** refuse empty and refuse `ai` / `learning` / `strategy` / `system` / `startup` (lowercase match). Authorize requires identical operator as arm.
- Restart / TTL → AUTHORIZED becomes EXPIRED (never silent restore).

**This pre-flight did not call either API and did not supply either phrase.**

---

## Entry point (observation-first live loop on Mac once authorized)

Existing runtime only - no new infra:

1. Arm env as above (`MODE=LIVE_TINY`, `ENABLE_LIVE_ORDERS=true`, `LIVE_EXECUTION_ENV=mac`, `ALLOW_FULL_LIVE=false`).
2. Entry: **`python -m trading_bot.main`** (`trading_bot.main:main`) on the Mac readiness tree with `.venv/bin/python`.
3. Boot path: Phase 15 banner → `run_phase1_idle_boot` → FSM `WAITING`; **auth/checklist NOT auto-armed**.
4. Live submits (when human has completed checklist + auth) go through existing chain: RiskEngine → ExecutionValidator / live gates → `CoinDCXLiveBroker` (`execution.broker_factory.build_live_broker`) - fail-closed until all gates pass.
5. Paper helper (defaults only): `orchestrator.loop.build_paper_runtime` - requires `MODE=PAPER`; not used for live.

Observation-first meaning under current code: process may boot LIVE_TINY with dual enable, but **gates block creates** until checklist VALID + auth AUTHORIZED + reconcile/kill/capital/freshness/etc. clear. Do not invent a separate live loop binary.

---

## Abort path

1. Engage kill switch / dashboard emergency-stop (`POST /api/v1/control/emergency-stop` with control token) or `KillSwitch.engage(...)`.
2. `LiveAuthorization.revoke(...)`; `TinyLiveChecklist.revoke(...)` or `invalidate(...)`.
3. Set `ENABLE_LIVE_ORDERS=false` and `MODE=PAPER`; keep `ALLOW_FULL_LIVE=false`.
4. Cancel any open live risk if present; re-run read-only reconcile to exchange truth.
5. Do **not** re-enable without a **fresh** checklist + live auth after human review.

See `docs/RUNBOOK.md` (Tiny-live abort) and `docs/TINY_LIVE.md`.

---

## STOP blockers / notes

| Item | Status |
|------|--------|
| Unexpected capital / order / reconcile delta vs baseline | **None** |
| Auth / checklist | Intentionally **NOT** done - human decision required |
| Full LIVE | **DISABLED** (`ALLOW_FULL_LIVE=false`) |
| Live enables left on after this run | **No** - defaults remain PAPER / enable false; Mac `.preflight.env` shredded; box env shredded |
| Prior Telegram `sendMessage` chat issues | Not re-tested this run (getMe-only per brief). Token valid via getMe. |

**End state:** PAPER / ENABLE_LIVE_ORDERS=false / ALLOW_FULL_LIVE=false / Authorization NOT AUTHORIZED / Checklist NOT VALID / REAL_ORDERS=0 / Phase 16 not started.
