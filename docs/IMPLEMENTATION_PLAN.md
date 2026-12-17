# Implementation Plan - CoinDCX Trading System

## Non-negotiables (every phase)

- No live orders until Phase 13+ **and** explicit user enable (`ENABLE_LIVE_ORDERS=true` + `MODE` in `LIVE_TINY`/`LIVE`)
- Default `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`
- ₹500 protected floor always enforced; configurable `FLOOR_BUFFER` for operational stop
- No CoinDCX secrets in git, logs, prompts, CI, Telegram, or Docker layers
- Do not chase aspirational ₹1k→₹1L targets in risk logic
- Hierarchy: `SURVIVAL > RISK > DATA QUALITY > TRADE QUALITY > EXECUTION > PROFIT`
- Prefer no trade over unsafe trade (fail-closed)

## Phase gates

| Phase | Scope | Exit criteria / gate | Live orders? |
|-------|-------|----------------------|--------------|
| **0** | Docs + empty package skeleton + capital floor / kill switch / live-lock helpers + unit tests | Docs review approved; pytest green; STOP for approval before Phase 1 | No |
| **1 (DONE)** | Config hardening, types, FSM wiring, capital model integration | Tests green; MODE=PAPER default | No |
| **2 (DONE)** | CoinDCX read-only client (public + balances + order status) | Mocked tests green; optional Mac/VPS probe (skip if CF-blocked) | No |
| **3 (DONE)** | Candle ingest + freshness | Multi-pair store; stale → no trade; STOP before Phase 4 | No |
| **4 (DONE)** | Indicators | Golden-vector tests; STOP before Phase 5 | No |
| **5 (DONE)** | Market structure | Structure unit tests; STOP before Phase 6 | No |
| **6 (DONE)** | Strategies + scorer + regime | Synthetic signal tests; STOP before Phase 7 | No |
| **7 (DONE)** | Full risk engine + kill switch integration | Floor sim stops trading; RiskDecision + journal; tests green | No |
| **8 (DONE)** | Backtest + walk-forward | Metrics report; no look-ahead; approval granted → Phase 9 | No |
| **9 (DONE)** | Paper trading loop | Journal + daily report; no create-order HTTP | No |
| **10 (DONE)** | Dashboard + emergency stop | Manual kill works; auth required; docs/DASHBOARD.md | No |
| **11 (DONE)** | AI advisory | Structured JSON only; no execution authority; docs/AI_ADVISORY.md | No |
| **12 (DONE)** | Learning proposals | No auto prod rewrite; version + rollback; docs/LEARNING.md | No |
| **13 (DONE)** | Live order path (guarded) | Idempotent + fill verify + reconcile; mock tests; docs/LIVE_EXECUTION.md | Opt-in only (defaults off) |
| **14 (DONE)** | Shadow live | Compare intended vs would-fill; docs/SHADOW_LIVE.md | No real size |
| **15 (DONE)** | Tiny-capital live | Explicit enable + checklist + IP-bound keys; docs/TINY_LIVE.md | Yes, tiny (opt-in) |

## Approval rule

**Phase 15 STOP:** Phase 15 is **DONE** (`docs/TINY_LIVE.md`) - intentional LIVE_TINY with checklist + caps; defaults remain PAPER / ENABLE_LIVE_ORDERS=false / ALLOW_FULL_LIVE=false. **Do not start Phase 16.**

**Phase 14 STOP (historical):** Phase 14 DONE (`docs/SHADOW_LIVE.md`); approval granted → Phase 15 complete.

**Phase 12 STOP (historical):** Phase 12 DONE; approval granted → Phase 13 complete.

**Phase 11 STOP (historical):** Phase 11 DONE; approval granted → Phase 12 complete.

**Phase 10 STOP (historical):** Phase 10 DONE; approval granted → Phase 11 complete.

**Phase 9 STOP (historical):** Phase 9 DONE; approval granted → Phase 10 complete.

**Phase 8 STOP (historical):** Phase 8 DONE; approval granted → Phase 9 complete.

**Phase 7 STOP (historical):** Phase 7 DONE; approval granted → Phase 8 complete.

**Phase 6 STOP (historical):** Phase 6 DONE; approval granted → Phase 7 complete.

**Phase 5 STOP (historical):** Phase 5 DONE; approval granted → Phase 6 complete.

**Phase 4 STOP (historical):** Phase 4 DONE; approval granted → Phase 5 complete.

**Phase 3 STOP (historical):** Phase 3 DONE; approval granted → Phase 4 complete.

**Phase 2 STOP (historical):** Phase 2 DONE; approval granted → Phase 3 complete.

**Phase 1 STOP (historical):** Phase 1 DONE; approval granted → Phase 2 complete.

**Phase 0 STOP (historical):** After Phase 0 landed, wait for human approval before Phase 1 (granted → Phase 1 complete).

**No live by default:** Phases 0–15 hard-disable create-order under defaults. Phase 13 gated path; Phase 14 shadow; Phase 15 intentional LIVE_TINY (opt-in checklist+caps). Phase 16 NOT started.

## Runtime constraint (known)

- Grok Bot VM egress may be Cloudflare-blocked (`403`/`1010`) to CoinDCX
- Verified working path for later phases: Mac or whitelisted VPS with browser-like User-Agent
- Deploy target for live/read probes: Mac or VPS - not the blocked VM
- Phase 0–8 on the box do not require CoinDCX connectivity (tests are mocked / local; live probe is optional Mac/VPS)

## Definition of done per phase

Each phase ends with: tests green, docs updated if behavior changed, no secrets committed, MODE still defaulting to PAPER unless the phase is an explicit live enable with checklist complete.
