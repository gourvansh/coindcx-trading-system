# Live Execution - Phase 13

**Status:** Phase 13 **DONE** (gated live-order *path* implemented).  
**Phase 14 (shadow-live):** **DONE** - see `docs/SHADOW_LIVE.md`.  
**Phase 15 (tiny live trading):** **DONE** - see `docs/TINY_LIVE.md`. Phase 16 NOT started.

> **Phase 13 implements the production live-order path behind multiple independent
> safety gates. It does NOT authorize real trading by default.**
>
> Defaults remain `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`.  
> App start / `docker compose up` must never place a real CoinDCX order.  
> Automated tests use a **mock exchange only** - never production create-order.

---

## 1. Architecture

Authoritative chain:

```
MARKET DATA → VALIDATION → REGIME → STRATEGIES → SCORING
  → RISK ENGINE → EXECUTION VALIDATOR → LIVE GATES → LIVE EXECUTION
```

The live layer receives **only** RiskEngine-`APPROVED` candidates.  
`ExecutionValidator` runs **before** `CoinDCXLiveBroker` and does **not**
re-implement RiskEngine sizing.

| Component | Role |
|-----------|------|
| `PaperBroker` | Simulated fills (MODE=PAPER only). Never holds a live client. |
| `CoinDCXLiveBroker` | Gated live submits via `LiveExchangePort`. |
| `LiveBroker` | Fail-closed shim for legacy call sites. |
| `MockExchange` | Deterministic test double (CI / unit tests). |
| `CoinDCXLiveAdapter` | Maps CoinDCX REST ↔ `LiveOrderRecord` (Mac/VPS only). |
| `LiveAuthorization` | Human auth state machine (separate from `ENABLE_LIVE_ORDERS`). |
| `Reconciler` | LOCAL vs exchange open-order compare; mismatch blocks entry. |
| `CrashRecovery` | Reconstruct exchange truth; uncertain → no blind retry. |

**No silent switch:** PAPER→PaperBroker only; LIVE→LiveBroker only.  
Live failure must **not** silently downgrade to paper.

---

## 2. Authorization state machine

```
DISABLED → ARMED → AUTHORIZED
              ↘ EXPIRED / REVOKED
```

| Transition | Requirements |
|------------|----------------|
| → ARMED | Authenticated operator id (not `ai`/`learning`/`strategy`/`startup`), reason ≥ 8 chars |
| → AUTHORIZED | Same operator, exact confirmation `I_AUTHORIZE_LIVE_TRADING`, TTL |
| → REVOKED | Kill switch / operator / reconcile mismatch |
| → EXPIRED | TTL elapsed **or process restart** |

**Hard rules:**

- AI / learning / strategy / dashboard-read / startup **cannot** enable live.
- Process restart must **not** silently restore `AUTHORIZED` (loads as `EXPIRED`).
- Kill switch engages → revoke/disable live auth; human resume only.

Module: `trading_bot.execution.live_authorization`.

---

## 3. Independent gates (ALL required; any fail → FAIL CLOSED)

1. `MODE` ∈ `{LIVE_TINY, LIVE}`
2. `ENABLE_LIVE_ORDERS == true`
3. Authenticated live credentials available
4. Correct live execution environment (`LIVE_EXECUTION_ENV` ∈ `{mac, vps, mock_test}`)
5. RiskEngine decision `APPROVED`
6. Kill switch inactive
7. Capital protection inactive (+ emergency/safe clear)
8. Market data fresh
9. Reconciliation healthy
10. Account/equity known
11. Candidate not stale (`MAX_CANDIDATE_AGE_SEC`)
12. Idempotency key not already executed
13. Execution params valid (symbol/side/qty/price/type/…)
14. Exchange constraints satisfied (min qty/notional/precision)
15. Explicit live authorization `AUTHORIZED` (separate from enable flag)

Module: `trading_bot.execution.gates` + `ExecutionValidator`.

---

## 4. CoinDCX auth (preserved)

Existing Phase 2 client auth is unchanged:

- HMAC-SHA256 over compact JSON body (`separators=(',', ':')`)
- Headers: `X-AUTH-APIKEY`, `X-AUTH-SIGNATURE`, browser-like `User-Agent`
- Timestamp in body; retries with jitter; rate-limit surface (429)
- Secrets never logged (header/body redaction)

**Order writes** require `CoinDCXClient(allow_order_writes=True)`.  
Default is `False` - `create_order` / `cancel_order` raise `LiveTradingDisabledError`.  
Module-level `exchange.orders.create_order` remains **always** fail-closed; live
submits go through `CoinDCXLiveBroker.submit_from_risk` only.

---

## 5. Idempotency

- Deterministic `live_*` client order id from symbol/strategy/version/candle/candidate.
- Before retry under uncertainty: **query/reconcile**.
- If uncertain → **FAIL CLOSED** (no blind create retry).
- Store: `IdempotencyStore` (persistable).

---

## 6. Lifecycle & partial fills

Live lifecycle (subset):

```
CANDIDATE → RISK_APPROVED → LIVE_ORDER_SUBMITTED
  → REQUEST_ACCEPTED → ORDER_CONFIRMED → PARTIAL | FILLED
  → CANCELLED | REJECTED | FAILED | UNKNOWN | TIMEOUT
```

**Filled qty is authoritative** (not requested qty).  
Statuses distinguish `REQUEST_ACCEPTED` vs `ORDER_CONFIRMED` vs `FILLED`.  
Persist: exchange id, client id, qtys, avg price, status, timestamps, fees.

---

## 7. Reconciliation

At startup (and before new live risk): compare LOCAL open orders vs exchange.  
Any mismatch → `LIVE ENTRY BLOCKED`, auth revoked as appropriate.  
Unknown-state / kill / capital / auth missing → **NO NEW LIVE RISK**.

---

## 8. Crash recovery

Phases covered: before submit, after send, after accept, before/after persist,
during/after fills, cancel. Always reconstruct exchange truth before new risk.
Never invent fills; never paper-fallback.

---

## 9. Secrets

- Never in git, logs, dashboard, AI prompts, errors, fixtures, images, source.
- Env / OS secrets only; least-privilege key.
- Audit / journal payloads run through `redact_mapping`.

---

## 10. Audit

All live auth transitions, gate failures, create/cancel results, reconcile, and
recovery events are journaled **without credentials**.

---

## 11. Mock exchange

`MockExchange` scenarios: accept / reject / timeout / duplicate / partial /
full fill / cancel / unknown / network fail / rate limit.

**ALL automated live-path tests use the mock. NEVER hit production create-order in CI.**

---

## 12. Ops prerequisites (before any real live - Phase 15+)

1. Mac or whitelisted VPS (Grok Bot VM is Cloudflare-blocked).
2. `MODE=LIVE_TINY`, `ENABLE_LIVE_ORDERS=true`, `LIVE_EXECUTION_ENV=mac|vps`.
3. Human arm + authorize with confirmation phrase (TTL-bound).
4. Startup reconcile healthy; kill clear; capital clear; fresh data; equity known.
5. IP-bound least-privilege API key; secrets in env only.
6. Explicit checklist + Phase 14 shadow comparison (`docs/SHADOW_LIVE.md` DONE; Phase 15 DONE - `docs/TINY_LIVE.md`).

---

## 13. What Phase 13 is / is not

| Is | Is not |
|----|--------|
| Production-shaped gated live path | Default-on live trading |
| Mock-tested create/cancel/fill/reconcile | Default-on trading |
| Human auth SM + audit | Unrestricted MODE=LIVE (needs ALLOW_FULL_LIVE) |
| Fail-closed under defaults | Auto-restore AUTHORIZED on restart |
| Phase 15 tiny-live path (`docs/TINY_LIVE.md`) | Phase 16 / scale-up |


---

## 14. Phase 15 tiny-live (summary)

See **`docs/TINY_LIVE.md`** (authoritative).

- Go-live checklist (`I_AUTHORIZE_TINY_LIVE`) + TTL / restart expiry
- LIVE_TINY notional/order caps (default max order ₹100)
- Entrypoint allows LIVE_TINY+dual-enable boot with loud banner; gates still block submits
- `MODE=LIVE` refused unless `ALLOW_FULL_LIVE=true`
- Defaults still PAPER / ENABLE_LIVE_ORDERS=false
