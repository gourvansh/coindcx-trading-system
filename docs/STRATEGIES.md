# Strategies & Scorer - Phase 6 conventions (authoritative)

Decision-plane modules emit `SignalCandidate` objects. **No position size,
risk ₹, execution flags, floors, kill switch, or live orders.** High score ≠
execute. Risk Engine (Phase 7+) is authoritative downstream.

Chain: `MARKET DATA → INDICATORS → STRUCTURE → REGIME → STRATEGIES → SCORING → SIGNAL`

---

## SignalCandidate (required fields)

| Field | Notes |
|-------|-------|
| `symbol`, `timeframe`, `timestamp` | From primary series |
| `strategy_name`, `strategy_version` | e.g. `trend_following` / `1.0.0` |
| `regime` | Primary `RegimeLabel` string |
| `direction` | `LONG` / `SHORT` / `FLAT` - **signal side, not an order** |
| `status` | `SIGNAL` or `NO_SIGNAL` |
| `entry_ref`, `invalidation_ref`, `target_ref` | Price references only |
| `structure_context`, `indicator_context` | Inspectable dicts |
| `mtf_alignment` | Closed-HTF-only alignment |
| `score_components`, `total_score` | Filled by scorer |
| `classification` | `STRONG` / `OPTIONAL` / `NO_TRADE` / `UNSCORED` |
| `signal_expiry` | Timestamp hint |
| `data_provenance` | `native` \| `synthetic` (never relabeled) |
| `rationale`, `evidence` | Explainability |

`NO_SIGNAL` when prerequisites fail - **never force a signal because data exists.**

---

## MTF hierarchy

```
1d / 4h  →  1h  →  15m / 5m  →  1m / 3m
```

Only higher-TF candles whose period has **fully closed** at the lower-TF
`as_of` timestamp are used (`open_time + tf_seconds <= as_of`). Mutating a
future HTF bar must not change a past alignment (look-ahead tests enforce this).
Provenance is preserved per TF.

Alignment statuses: `aligned` (10), `partial` (5), `conflict` (0), `unavailable` (0).

---

## Scorer (100 points)

| Component | Max |
|-----------|-----|
| trend | 20 |
| structure | 15 |
| momentum | 15 |
| volume | 15 |
| S/R | 10 |
| volatility | 10 |
| MTF | 10 |
| liquidity | 5 |
| **Total** | **100** |

- Each component is clamped to its max; missing data → **0** for that component
  (never invent).
- `total = sum(components)`; clamp to [0, 100].
- Classification: **≥80 STRONG**, **70–79 OPTIONAL**, **<70 NO_TRADE**.
- Regime mismatch → multiply total by `0.25` (documented discount).
- Classification does **not** bypass risk.

Inspectable type: `ScoreBreakdown` with all 8 named fields + `total` +
`classification` + `regime_discount_applied`.

---

## Modules (10)

### 1. `trend_following`
- **Preconditions:** ADX ≥ 25; EMA stack + structure bias agree
- **Indicators:** ADX, EMA9/21, ATR
- **Structure:** BULLISH/BEARISH bias
- **Regimes:** STRONG_*/BULL/BEAR/WEAK_* (per allow-list)
- **Entry:** close; **Invalidation:** EMA21 side; **Target ref:** 1.5×ATR
- **Min data:** 50 · else NO_SIGNAL

### 2. `breakout`
- **Preconditions:** close beyond range envelope; **rel_vol ≥ 1.2**
- **No volume confirm → NO_SIGNAL** (fixture: breakout without volume)
- **Min data:** 40

### 3. `breakout_retest`
- **Preconditions:** prior BOS/breakout + retest hold near level
- **Min data:** 40

### 4. `mean_reversion`
- **Preconditions:** RSI ≥ 70 / ≤ 30 with BB/SMA stretch
- **Regimes:** SIDEWAYS / WEAK_* / HIGH_VOLATILITY_RANGE
- **Min data:** 30

### 5. `momentum`
- **Preconditions:** ADX ≥ 25; MACD hist + ROC + EMA agree
- **Min data:** 40

### 6. `vwap_reversion`
- **Preconditions:** \|price−VWAP\|/VWAP ≥ 0.5%; RSI side confirm
- **Min data:** 30

### 7. `range_trading`
- **Preconditions:** consolidating / RANGE bias; price at envelope edge
- **Min data:** 30

### 8. `vol_expansion`
- **Preconditions:** ATR% ratio ≥ 1.25; rel_vol ≥ 1.2; impulse bar
- **Min data:** 40

### 9. `sr_rejection`
- **Preconditions:** near S/R zone + rejection wick ≥ 0.25×ATR
- **Min data:** 30

### 10. `mtf_continuation`
- **Preconditions:** EMA bias + HTF closed-bar alignment not `conflict`
- **HTF disagrees with LTF → NO_SIGNAL**
- **Min data:** 40 + ≥1 closed HTF bar

---

## Orchestration

`evaluate_strategies(candles_by_tf, primary_tf=...) → list[SignalCandidate]`

Pure / no I/O: compute indicators → structure → regime → each module → score.

---

## Hard bans (Phase 6)

- No place orders / size positions / override risk / floors / kill switch /
  daily limits / `ENABLE_LIVE_ORDERS`
- No API credentials or network CoinDCX calls in tests
- No AI/LLM for regime or scoring
- No optimizing thresholds against backtest PnL (Phase 8)
- Do not put executable size or risk approval in strategy objects

---

## Limitations

- Targets / invalidations are **references**, not bracket orders.
- Strategies may emit conflicting candidates; scorer classifies each
  independently - no auto-netting in Phase 6.
- Synthetic candles remain labeled `synthetic` end-to-end.
