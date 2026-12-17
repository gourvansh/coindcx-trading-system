# Regime Engine - Phase 6 conventions (authoritative)

Deterministic, explainable market-regime classification. **No AI/LLM, no
orders, no sizing, no risk overrides.** Regime maps to an allowed strategy
set; it does **not** authorize execution. Risk (Phase 7+) remains downstream
and authoritative.

Primary labels follow `docs/ARCHITECTURE.md` §10. Secondary facets map the
user-facing tags: Trend / Range / High-vol / Low-vol / Expansion /
Contraction / Transitional.

---

## Primary labels

| Label | Meaning |
|-------|---------|
| `STRONG_BULL` | Strong uptrend (ADX ≥ 40 + stacked bull evidence) |
| `BULL` | Clear uptrend (ADX ≥ 25 + bull evidence) |
| `WEAK_BULL` | Soft bull / early (ADX ≥ 20 with partial evidence) |
| `SIDEWAYS` | Low ADX range |
| `HIGH_VOLATILITY_RANGE` | Elevated ATR% with ranging structure |
| `WEAK_BEAR` / `BEAR` / `STRONG_BEAR` | Bear mirrors of bull path |
| `PANIC` | Extreme ATR% spike + volume surge or abrupt CHoCH vs strong trend |
| `UNKNOWN` | Conflict, missing indicators, or insufficient history |

## Secondary facets (`RegimeState`)

| Field | Values | Meaning |
|-------|--------|---------|
| `trend_facet` | `Trend`, `Range`, `Transitional` | Directional vs range vs unresolved |
| `vol_state` | `High-vol`, `Low-vol`, `Neutral` | ATR% vs rolling median |
| `structure_phase` | `Expansion`, `Contraction`, `Transitional`, `Neutral` | Vol/range phase |

---

## Exact thresholds

| Constant | Value | Role |
|----------|-------|------|
| `ADX_TREND` | **25** | Minimum ADX for clear trend regimes |
| `ADX_STRONG` | **40** | Strong trend |
| `ADX_RANGE` | **20** | Below → range / weak |
| `ATR_PCT_HIGH_MULT` | **1.50** | ATR% / median ≥ → High-vol |
| `ATR_PCT_LOW_MULT` | **0.70** | ≤ → Low-vol |
| `ATR_PCT_EXPANSION_MULT` | **1.25** | Expansion facet |
| `ATR_PCT_CONTRACTION_MULT` | **0.75** | Contraction facet |
| `ATR_PCT_PANIC_MULT` | **3.00** | Panic ATR% spike vs median |
| `ATR_MEDIAN_LOOKBACK` | **50** | Rolling median window for ATR% |
| `REL_VOL_SURGE` | **2.50** | Volume surge (panic companion) |
| `REL_VOL_CONFIRM` | **1.20** | Breakout / expansion volume confirm |
| `MIN_BARS_REGIME` | **30** | Below → `UNKNOWN` |
| EMA stack | EMA9 vs EMA21 + close | `bull` if close > EMA9 > EMA21; `bear` mirror |

`ATR% = 100 * ATR_14 / close`. Median uses finite ATR% values in the lookback.

---

## Precedence (conflicts)

When multiple conditions match, apply **first match**:

1. **Insufficient history** → `UNKNOWN`
2. **PANIC** (ATR% ≥ 3× median **and** (rel_vol ≥ 2.5 **or** CHoCH against prior strong trend))
3. **HIGH_VOLATILITY_RANGE** (ATR% ≥ 1.5× median **and** ranging / ADX < 20)
4. **Directional strength** (bull/bear paths by EMA + structure + DI + VWAP side)
5. **SIDEWAYS** (ADX < 20)
6. **UNKNOWN** (indicator↔structure conflict at ADX ≥ 25, or unresolved)

**Conflict examples → UNKNOWN / Transitional:**

- Bullish indicators (EMA bull, ADX ≥ 25) **and** bearish structure bias
- Bearish DI dominance at ADX ≥ 40 **and** bullish structure

---

## Allowed strategies per regime

| Regime | Allowed strategy ids |
|--------|----------------------|
| `STRONG_BULL` | trend_following, momentum, mtf_continuation, breakout, breakout_retest, vol_expansion |
| `BULL` | trend_following, momentum, mtf_continuation, breakout, breakout_retest, sr_rejection |
| `WEAK_BULL` | trend_following, mtf_continuation, mean_reversion, vwap_reversion, sr_rejection |
| `SIDEWAYS` | range_trading, mean_reversion, vwap_reversion, sr_rejection |
| `HIGH_VOLATILITY_RANGE` | range_trading, vol_expansion, sr_rejection, mean_reversion |
| `WEAK_BEAR` / `BEAR` / `STRONG_BEAR` | bear mirrors of the bull rows above |
| `PANIC` | *(none)* |
| `UNKNOWN` | *(none)* |

Scorer rule: if a strategy still emits a candidate outside the allowed set
(should not happen - modules gate first), total score is multiplied by
`REGIME_MISMATCH_FACTOR = 0.25`.

---

## `RegimeState` fields

`label`, `trend_facet`, `vol_state`, `structure_phase`, `evidence` (dict),
`symbol`, `timeframe`, `timestamp`, `confidence` ∈ [0,1],
`allowed_strategy_ids`, `data_provenance`.

---

## Limitations

- Thresholds are **starting conventions**, not PnL-optimized (Phase 8 owns
  walk-forward tuning). Do not overfit to backtest profit here.
- Single-TF classification; HTF regime blend is deferred (MTF used by
  strategies/scorer, not to override the primary label in Phase 6).
- Panic detection is heuristic (ATR% + volume/CHoCH) - not a full crash model.
- Missing ADX/EMA → fail toward `UNKNOWN` / `SIDEWAYS`, never invent values.
