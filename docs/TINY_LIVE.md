# Tiny Live - Phase 15

**Status:** Phase 15 **DONE** (intentional tiny-capital live path).  
**Phase 16:** **NOT STARTED** - STOP here.

> Phase 15 makes **intentional** `MODE=LIVE_TINY` operational on top of the Phase 13
> gated path. It does **not** default-on live trading.
>
> Defaults remain `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`, `ALLOW_FULL_LIVE=false`.  
> App start / `docker compose up` with defaults must never place a real CoinDCX order.  
> Automated tests use **MockExchange only** - never production create-order.  
> Grok Bot VM is Cloudflare-blocked; real API only on **Mac / VPS**.

---

## 1. What Phase 15 is / is not

| Is | Is not |
|----|--------|
| Intentional LIVE_TINY path | Default-on live |
| Dual enable + auth SM + **go-live checklist** + **tiny caps** + Phase 13 gates | Unrestricted MODE=LIVE |
| Human confirmation `I_AUTHORIZE_TINY_LIVE` | Auto-arm / auto-checklist on boot |
| Mac/VPS ops + IP-bound least-privilege keys | Live from Grok Bot VM |
| Mock-tested | Phase 16 / scale-up |

`MODE=LIVE` stays **more locked**: entrypoint refuses unless `ALLOW_FULL_LIVE=true`
(default false). Tiny checklist alone does **not** unlock full LIVE.

---

## 2. Dual enable (unchanged, mandatory)

Live submits require **both**:

1. `MODE=LIVE_TINY` (or `MODE=LIVE` + `ALLOW_FULL_LIVE=true`)
2. `ENABLE_LIVE_ORDERS=true`

Plus Phase 13: live auth `AUTHORIZED`, credentials, env, risk APPROVED, kill/capital
clear, freshness, reconcile, equity known, idempotency, params, exchange constraints.

---

## 3. Go-live checklist

Module: `trading_bot.execution.tiny_live_checklist`.

- Confirmation phrase: **`I_AUTHORIZE_TINY_LIVE`**  
  (distinct from live-auth `I_AUTHORIZE_LIVE_TRADING`)
- All required items must be acknowledged (mode, enable flag, env, credentials
  boolean, IP-bound key, kill/capital/equity/freshness/reconcile, shadow review,
  tiny caps, ₹500 floor / no floor override).
- Operator id must be human (not `ai` / `learning` / `strategy` / `startup` / …).
- Persist auditable JSON (optional path); **process restart → VALID becomes EXPIRED**
  (re-ack required). TTL default **8h** (`TINY_LIVE_CHECKLIST_TTL_HOURS`, band ~4–24h).
- Gate: `tiny_live_checklist_valid` required when `MODE=LIVE_TINY`.

API: `evaluate_checklist`, `acknowledge_checklist`, `is_checklist_valid` - fail-closed.

---

## 4. LIVE_TINY hard caps (defaults)

| Knob | Default |
|------|---------|
| `LIVE_TINY_MAX_ORDER_NOTIONAL_INR` | **100** |
| `LIVE_TINY_MAX_OPEN_NOTIONAL_INR` | 200 |
| `LIVE_TINY_MAX_DAILY_NOTIONAL_INR` | 500 |
| `LIVE_TINY_MAX_ORDERS_PER_DAY` | 10 |
| `TINY_LIVE_CHECKLIST_TTL_HOURS` | 8 |
| `ALLOW_FULL_LIVE` | **false** |

Enforced in live gates / validator / broker when `MODE=LIVE_TINY`.  
Sized for ₹500 trading capital / ₹500 protected floor (ops floor ≈ ₹525).

---

## 5. Entrypoint behaviour

| Config | Boot |
|--------|------|
| `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false` | OK (banner Phase 15) |
| `MODE=LIVE_TINY` + `ENABLE_LIVE_ORDERS=true` | OK with **loud WARNING**; checklist+auth **not** auto-completed; gates block submits |
| `MODE=LIVE` without `ALLOW_FULL_LIVE` | **Refuse** (exit 2) |
| `ENABLE_LIVE_ORDERS=true` with non-live MODE | **Refuse** |

Never auto-arm auth or auto-complete checklist on boot.

---

## 6. Mac / VPS ops + IP-bound keys

1. Run only on Mac or whitelisted VPS (not Grok Bot VM).
2. Create CoinDCX API key with **least privilege** and **IP binding** to that host.
3. Secrets only in env / OS secret store - never git, logs, dashboard, AI prompts.
4. Set `LIVE_EXECUTION_ENV=mac` or `vps` (tests use `mock_test`).
5. Complete checklist + arm/authorize live auth with human phrases.
6. Confirm Phase 14 shadow comparison reviewed; kill/capital clear; equity known;
   data fresh; reconcile healthy (re-checked at submit).
7. Keep `ALLOW_FULL_LIVE=false` until an explicit post-tiny promotion decision.

Abort: engage kill switch, revoke auth, invalidate checklist, set
`ENABLE_LIVE_ORDERS=false` / `MODE=PAPER`.

---

## 7. Capital floor

- Protected floor ₹500; floor_buffer → operational floor ≈ ₹525.
- No floor override. Checklist requires explicit floor ack.
- Hierarchy: SURVIVAL > RISK > DATA QUALITY > TRADE QUALITY > EXECUTION > PROFIT.

---

## 8. Related docs

- `docs/LIVE_EXECUTION.md` - Phase 13 gates / auth / broker
- `docs/SHADOW_LIVE.md` - Phase 14 shadow comparison
- `docs/RUNBOOK.md` - go-live / abort steps
- `docs/ARCHITECTURE.md` / `IMPLEMENTATION_PLAN.md` - status lines
