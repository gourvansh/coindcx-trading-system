# Learning & Proposals (Phase 12)

**Status: DONE.** Proposal-driven research lifecycle with human promotion gate.  
**Phase 13 (live orders): LOCKED - not started.**

MODE=`PAPER`, `ENABLE_LIVE_ORDERS=false`. Learning never places orders, never enables live, never silently rewrites production strategy/risk/floor/kill.

## Architecture

```
OBSERVE → ANALYZE → PROPOSE → BACKTEST → WALK-FORWARD → PAPER/SHADOW
        → HUMAN REVIEW → APPROVED_FOR_PROMOTION → VERSIONED PROMOTION
```

Every output is a **LearningProposal**, not a production change. Production remains unchanged until explicit human `approve_and_promote(proposal_id, operator_ack=...)`.

Package: `src/trading_bot/learning/`

| Module | Role |
|--------|------|
| `proposals.py` | Machine-readable contract + lifecycle states |
| `evidence.py` | Measurable evidence gates |
| `fingerprint.py` | Deterministic configuration fingerprints |
| `versioning.py` | Immutable strategy versions + active pointer |
| `validation.py` | Adapters to Phase 8 BT/WF + Phase 9 paper |
| `evaluation.py` | Multi-metric compare (not return alone) |
| `anti_overfit.py` | Chronological selection; no test leakage |
| `approval.py` | Human review packet + promotion/rollback |
| `journal.py` | Append-only learning journal (+ paper re-exports) |
| `store.py` | JSON proposal persistence (failed retained) |
| `safety.py` | Hard `learning_may_*` / `ai_may_promote_*` → False |
| `service.py` | Orchestrator |

Persistence roots (testable via `tmp_path`): `var/learning/` (proposals, journal, versions).  
Staging only: `config/candidates/`. Production `config/capital.yaml` / `markets.yaml` are **read-only** to learning.

## Observation

`LearningService.observe` / `hypothesize` append journal entries. No config mutation.

## Proposal contract

Fields include: `proposal_id`, `created_at`, `proposal_type`, `origin`, source/proposed strategy+version, `parameter_changes`, `rationale`, `evidence_references`, `affected_regimes`, `expected_behavior_change`, `risk_implications`, historical evidence, BT/WF/paper gate statuses, `validation_warnings`, `proposal_state`, `human_approval_state`, `configuration_fingerprint`.

**Types:** `STRATEGY_PARAMETER`, `STRATEGY_LOGIC`, `REGIME`, `EXECUTION_QUALITY`, `DATA_QUALITY`, `RISK_OBSERVATION`.

**Origins:** `human-generated` | `AI-generated` | `system-generated`.

**Lifecycle:**

```
DRAFT → BACKTEST_REQUIRED → BACKTEST_PASSED → WALK_FORWARD_REQUIRED
→ WALK_FORWARD_PASSED → PAPER_REQUIRED → PAPER_PASSED → HUMAN_REVIEW
→ APPROVED_FOR_PROMOTION → PROMOTED
```

Failure/rejection: `BACKTEST_FAILED`, `WALK_FORWARD_FAILED`, `PAPER_FAILED`, `REJECTED`, `WITHDRAWN`, `CORRUPT`.

## Evidence

No proposal from AI opinion alone. Required measurable keys: trade_count, expectancy_r, profit_factor, max_drawdown, win_rate, dataset_ref, config_fingerprint. Missing evidence **blocks promotion**. Low sample sizes emit warnings.

## Versioning

Immutable ids e.g. `breakout@1.0.0`. Proposals create **candidate** versions; source versions are never mutated or overwritten. Active pointer is the only promotion effect (plus staging JSON under `config/candidates/`).

## Fingerprinting

`ConfigurationFingerprint` covers strategy version, params, indicators, regime/risk cfg, fee/slippage model, data range, symbols, timeframe, engine version. Same inputs → same digest.

## Backtest / walk-forward / paper

Reuses Phase 8 `BacktestEngine` + `WalkForwardRunner` (chronological; anti-look-ahead intact) and Phase 9 paper metrics via injected runners. **Paper success does not auto-promote.**

## Human approval

`build_human_review_packet` surfaces: what changed, why, evidence, baseline vs candidate, DD, regimes, cost sensitivity, WF, paper, limitations, risk implications, safety flags. Approval requires non-empty `operator_ack`. Hard to approve without seeing diffs.

## Promotion & rollback

`approve_and_promote` only when state is `APPROVED_FOR_PROMOTION`, all gates PASSED, evidence complete, human APPROVED. Updates version registry active pointer + candidate staging file. Never edits risk floor, HWM, kill-switch, live flags, or production YAML.

`rollback(strategy, operator_ack=...)` restores a previous pointer; history preserved; never deletes versions; never AI-triggered.

## Anti-overfitting

- No blind backtest→optimize→repeat loops (`forbid_blind_optimize_loop() → False`)
- Train / validation / untouched test preserved
- Chronological walk-forward; no shuffle
- Never select on test-period metrics
- Record evaluated configs + unsuccessful candidates

## Evaluation

Success ≠ higher return alone. Compares expectancy, PF, DD, DD duration, R, trade count, regime stability, fee/slippage sensitivity, OOS, paper. Flags `return↑ + unacceptable risk↑`. No single hidden score that auto-promotes.

## AI boundaries

| Action | Allowed? |
|--------|----------|
| AI → generate proposal | Yes (labeled `AI-generated`) |
| AI → promote / mutate prod | **No** (`ai_may_promote_proposal() → False`) |
| Learning → modify risk/floor/kill | **No** |
| Learning → enable live / place orders | **No** |

Same evidence + BT/WF/paper + human path for all origins.

## Safety APIs

```python
learning_may_modify_production()  # False
learning_may_modify_risk()        # False
learning_may_enable_live()        # False
learning_may_place_orders()       # False
ai_may_promote_proposal()         # False
```

## Failure handling

Insufficient data, failed BT/WF/paper, unstable results, low trade count, excessive DD, corrupt experiment, missing config → recorded in proposal + journal. Failed proposals are **never silently deleted**.

## What learning must NEVER do automatically

Modify production strategy params, risk limits, protected floor, HWM, kill-switch, sizing, stops, live execution logic; enable live trading; deploy code; edit production config; promote without human approval; bypass BT/WF/paper validation.

## Phase 13

**LOCKED.** Do not implement exchange `create_order` paths here.
