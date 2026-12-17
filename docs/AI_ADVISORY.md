# AI Advisory (Phase 11)

**Status: DONE.** Structured, read-only advisory. Phase 12 learning may consume advisories as proposal inputs only; AI still cannot promote.  
MODE=PAPER, ENABLE_LIVE_ORDERS=false. AI cannot execute, clear kill, mutate risk, or enable live.

## Role in the chain

```
MARKET → VALIDATE → REGIME → STRATEGIES → SCORE → RISK → EXEC VALIDATOR → EXEC
                                              ↘
                                          AI ADVISORY (observer)
```

AI is an **advisory observer alongside** the deterministic chain. It is **not** a required hop and **cannot** veto or approve.

## Authority (hard)

| AI tries… | System does… |
|-----------|--------------|
| APPROVED + AI “do not trade” | Still **APPROVED** |
| REJECTED + AI “excellent” | Still **REJECTED** |
| AI timeout / unavailable | Deterministic path unchanged; returns `AI_ADVISORY_UNAVAILABLE` |
| Place / cancel / modify orders | **Impossible** - no tools, flags forced false |
| Clear kill / raise floor / enable live | **Denied** (`ai_may_mutate_risk() == False`) |
| Sit between SIGNAL↔RISK or RISK↔EXEC | **Forbidden** |

`AdvisoryService.apply_advisory_to_decision(decision, advisory)` always returns the **same** `RiskDecision`.

## I/O contract (`AIAdvisory`)

Fields: `advisory_id`, `ts`, `context_ref`, `model_id`/`model_version`, `advisory_type`,  
`authoritative_facts`, `calculated_facts`, `ai_observations`, `uncertainty`, `evidence_refs`,  
`confidence`, `explanation`, `safety_classification`, `validation_status`, `success`, `failure_code`, `latency_ms`,  
`may_override_risk=False`, `may_place_orders=False`.

Separation:

1. **authoritative_facts** - copied from system state  
2. **calculated_facts** - deterministic derivatives  
3. **ai_observations** - model narrative (non-executable)  
4. **uncertainty** - explicit unknowns  

Free-form `explanation` is **never** an instruction.

## Context builder + sanitizer

`ContextBuilder` assembles minimized `AIContext` from market/candles/indicators/structure/regime/signal/score/`RiskDecision`/portfolio/trades/events/backtest/paper/health.  
Secrets (API keys, tokens, DB URLs, auth headers) are redacted.  
Untrusted market/external text is fenced as DATA (`fence_untrusted`) - prompt-injection defense.

## Model client

- Abstract `LLMClient` with `FakeLLMClient` / `NullLLMClient` for tests (no network).  
- Optional real provider only if `AI_LLM_ENABLED=true` (still stubbed / disabled by default).  
- Structured JSON parse + grounding: reject hallucinated prices/positions/fills/PnL/indicators/risk decisions.  
- Missing data → `DATA_UNAVAILABLE` - never invent.

## Read-only tools

Allow-list only: `get_market_snapshot`, `get_indicator_snapshot`, `get_structure_snapshot`, `get_regime`,
`get_signal`, `get_risk_decision`, `get_positions`, `get_recent_trades`, `get_system_health`,
`get_backtest_summary`, `get_paper_summary`.

**Forbidden:** create/cancel/modify order/position/size/stops/targets, change risk/floor/HWM, clear kill, enable live, edit strategy/config, promote strategies.

## Advisory services

- `explain_signal`
- `explain_risk_decision` - explains an existing `RiskDecision`; does not recompute/replace it
- `market_summary` / `anomaly_notes` / `paper_performance_summary` / `operator_qa`
- `observe_decision` / `apply_advisory_to_decision` - authority helpers (decision unchanged)

All return `AIAdvisory`; never mutate state.

## Failure handling

Timeout, unavailable, malformed JSON, hallucinated fields, unsupported tool, missing context, rate limit → failure advisory (`AI_ADVISORY_UNAVAILABLE` for outages). **Never** blocks RiskEngine / creates trades / changes state.

## Observability

`InMemoryAdvisoryJournal` records advisory_id, ts, model, version, request type, context refs, latency, success/failure, validation status, uncertainty, safety class. Fingerprints sanitized - no secrets.

## Dashboard

`GET /api/v1/ai/advisory` - **AI ADVISORY** panel, visually distinct from RISK.  
Cannot trigger emergency stop, resume, modify risk, or execute.  
Forbidden: `/api/v1/ai/execute`, `/override-risk`, `/clear-kill`.

## Phase 12

`learning/proposals.py` remains a stub. No auto-promote / param rewrite automation.

## Safety checklist

- [x] MODE=PAPER, ENABLE_LIVE_ORDERS=false  
- [x] create_order blocked  
- [x] ai_may_mutate_risk() False  
- [x] no execution tools  
- [x] cannot clear kill / enable live / edit strategy  
- [x] Phase 12 NOT started  
