# Risk Engine - Phase 7 (authoritative)

**Status:** Phase 7 DONE. Risk is the **final authority** before execution.  
**STOP:** Phase 8 backtest is DONE. Do **not** start Phase 9 (paper loop) without explicit approval.

Chain: `… → SIGNAL → RISK ENGINE → EXECUTION VALIDATOR → EXECUTION`

- Strategies emit `SignalCandidate` only (no size / risk ₹).
- Scorer classification (`STRONG` / `OPTIONAL`) is **not** permission to trade.
- AI cannot approve trades, clear kill switch, mutate floors, or raise limits.

## Hierarchy

```
SURVIVAL > RISK > DATA QUALITY > TRADE QUALITY > EXECUTION > PROFIT
```

Fail-closed: prefer no trade over unsafe trade.

## Decision contract (`RiskDecision`)

States:

| State | Meaning |
|-------|---------|
| `APPROVED` | All checks passed; sizing fields populated; optional exposure reservation held |
| `REJECTED` | Deterministic business/risk reject (see codes) |
| `CAPITAL_PROTECTION` | Equity ≤ operational floor (or latched); no new entries; human resume |
| `KILL_SWITCH` | Kill engaged; block new entries / risk-increasing actions |
| `DATA_UNSAFE` | Stale/missing/corrupt/reconcile/constraints unknown - never optimistic approve |

Approved fields: `requested_qty`, `approved_qty`, `entry_ref`, `stop_ref`, `risk_amount`, `risk_pct`, `notional`, `remaining_exposure`.  
Rejected fields always include `rejection_code` + `rejection_reason`. **Rounding never turns reject → approve** (`approved_qty=0` on reject).

### Rejection codes

| Code | When |
|------|------|
| `RISK_TOO_HIGH` | Modeled stop risk exceeds `MAX_RISK_PER_TRADE` budget |
| `FLOOR_BREACH` | Post-stop equity ≤ `PROTECTED_FLOOR` (preventive) |
| `DAILY_LOSS_LIMIT` | Daily realized loss ≥ `MAX_DAILY_LOSS` × trading capital |
| `WEEKLY_LOSS_LIMIT` | Weekly realized loss ≥ `MAX_WEEKLY_LOSS` × trading capital |
| `MAX_DRAWDOWN` | Drawdown from HWM ≥ `MAX_TOTAL_DRAWDOWN` |
| `MAX_POSITIONS` | Open (+ reserved) positions would exceed max (default 2) |
| `MAX_EXPOSURE` | Open (+ reserved) notional would exceed max (default 50% trading capital) |
| `EXPOSURE_RESERVATION_CONFLICT` | Concurrent reservation lost the race |
| `RR_TOO_LOW` | R:R after costs < `MIN_RR_AFTER_COSTS` (default 1.5; prefer ≥ 2) |
| `NET_EDGE_TOO_LOW` | Net edge < `MIN_NET_EDGE_R` (default 0.2R) |
| `MIN_ORDER_OVERRISK` | Meeting exchange min would exceed risk budget (`REJECT_MIN_ORDER_OVERRISK`) |
| `MIN_QTY_NOT_MET` / `MIN_NOTIONAL_NOT_MET` | Below exchange mins without allowed upsize |
| `STALE_DATA` | Unhealthy / stale market data |
| `RECONCILIATION_FAILED` | Local vs exchange mismatch |
| `KILL_SWITCH_ACTIVE` | Kill engaged |
| `CONSECUTIVE_LOSSES` | ≥ `MAX_CONSECUTIVE_LOSSES` (default 3) |
| `INVALID_STOP` | Missing/zero/negative stop distance |
| `MISSING_EQUITY` | Equity unavailable |
| `MISSING_TARGET` | No `target_ref` for R:R / edge |
| `MISSING_EXCHANGE_CONSTRAINTS` | Constraints unknown |
| `RISK_STATE_CORRUPT` | Corrupted risk state |
| `INVALID_POSITION_STATE` | Portfolio snapshot invalid |
| `NOT_A_SIGNAL` | Candidate is not `SIGNAL` |
| `ROUNDING_REJECT` | Qty floored to zero by step |
| `EMERGENCY_STOP` / `SAFE_MODE` | Control-plane blocks |
| `CAPITAL_PROTECTION_ACTIVE` | Latched capital protection |

## Sizing formula

```
trading_equity = max(0, equity − PROTECTED_FLOOR)
allowed_risk   = trading_equity × MAX_RISK_PER_TRADE     # default 0.5%
stop_distance  = |entry_ref − invalidation_ref|
qty_raw        = allowed_risk / stop_distance
qty            = floor_to_step(qty_raw)                 # never round up to pass mins
risk_amount    = qty × stop_distance
notional       = qty × |entry_ref|
```

- Risk comes from **actual stop distance**, never from desired profit.
- **No martingale / revenge sizing / loosening after losses.**
- If exchange minimum requires larger size whose modeled risk > allowed → **`MIN_ORDER_OVERRISK` reject** (never inflate budget).

## Capital floors

| Concept | Default | Role |
|---------|---------|------|
| `PROTECTED_FLOOR` | ₹500 | Absolute reserve |
| `FLOOR_BUFFER` | ₹25 | Cushion |
| Operational floor (base) | ₹525 | `PROTECTED + BUFFER` |
| HWM | tracked | Peak equity |
| Dynamic equity floor | optional | `PROTECTED + fraction × (HWM − baseline)`; effective operational = max(base, dynamic) |

**Behavior:**

1. If `equity ≤ operational_floor` → enter **`CAPITAL_PROTECTION`**: reject new entries, cancel-pending hook (stub OK), journal + alert; **human resume required**.
2. Equity rebound does **not** auto-resume.
3. Pre-trade: if modeled post-stop equity `equity − risk_amount ≤ PROTECTED_FLOOR` → **`FLOOR_BREACH`**.
4. Floor breach check is a **preventive control**, not a mathematical guarantee versus gaps / fast markets / partial fills.

## Loss limits

| Limit | Default | Action |
|-------|---------|--------|
| Daily loss | 2% of trading capital | Block + alert; human / day reset |
| Weekly loss | 5% of trading capital | Block + alert |
| Total DD from HWM | 10% | Block + alert |
| Consecutive losses | 3 | Block + alert + human review; **no size increase** |

## Cost model (fees + slippage)

Module: `trading_bot.risk.costs.CostModel` (risk plane). Phase 8 `BacktestCostModel` applies the same rates to simulated fills - see `docs/BACKTESTING.md`.

Defaults: `fee_rate_per_side=0.001` (10 bps), `slippage_rate_per_side=0.0005` (5 bps).

```
per_side     = fee_rate + slippage_rate
cost_per_unit = |entry|×per_side + |target|×per_side     # win-path exit at target
cost_r        = cost_per_unit / stop_distance
gross_rr      = |target − entry| / stop_distance
rr_after_costs = gross_rr − cost_r
net_edge_r     = rr_after_costs − 1.0
```

- Require `rr_after_costs ≥ MIN_RR_AFTER_COSTS` (1.5; prefer ≥ 2 documented).
- Require `net_edge_r ≥ MIN_NET_EDGE_R` (0.2R).
- Phase 7 net edge assumes target-hit outcome (no win-rate model yet).

## Exposure reservation

`ExposureReservationBook` serializes concurrent approvals with a process lock:

1. `try_reserve(notional, open_positions, open_exposure, max_*)` atomically checks open **+ pending**.
2. Success → `reservation_id` on `RiskDecision`.
3. Abort → `RiskEngine.release_reservation`; fill reflected → `commit_reservation`.

Two candidates cannot both pass and jointly exceed max positions (2) or max exposure (50% of trading capital).

## Kill switch + FSM

- Hard conditions / operator → `KillSwitch.engage` → FSM `EMERGENCY_STOP` / `HALTED`.
- Blocks new entries and risk-increasing actions via `RiskEngine.evaluate`.
- Persist via `KillSwitch.save` / `load` (JSON; no secrets).
- Clear only with `human_ack=True`. AI → `RiskAuthority.reject_ai_clear_kill` / `RiskEngine.ai_clear_kill_switch` always raises.
- `TradingFSM.from_settings` shares one `KillSwitch` between FSM and `RiskEngine`.

## Risk event journal

`InMemoryRiskJournal` records: timestamp, symbol, candidate ref, decision, reason/code, equity, trading capital, floor, HWM, exposure, risk amount, expected R:R, expected net edge, limits. Secret-like keys in `extra` are redacted. Protocol-shaped for later DB (`risk_events`).

## Limitations

- Preventive floor / stop modeling ≠ protection against gaps, liquidity holes, or exchange outages.
- Net edge is target-conditional, not full expectancy (no win-rate / distribution yet).
- Reservation book is in-process (single worker); multi-process needs shared store (future).
- Pending-entry cancel is a hook/stub until live order path exists (Phase 13+).
- Phase 8 backtest engine is implemented; it must feed this RiskEngine (no parallel ruleset).

## Safety locks (unchanged)

- `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`
- `create_order` / `cancel_order` → `LiveTradingDisabledError`
- No credentials required for Phase 7 tests
