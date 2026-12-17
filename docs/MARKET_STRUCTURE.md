# Market Structure - Phase 5 conventions (authoritative)

Descriptive market-structure detection over validated OHLCV. **No trading
decisions, BUY/SELL/LONG/SHORT sides, signal scoring, position sizing, regime
classification, AI, or order placement.** Structure outputs are labels and
levels for later phases (regime / strategies) - not execution authority.

Look-ahead rule: a **confirmed** event whose `confirmation_index == t` uses
only `candles[0..t]` inclusive. Mutating any candle with index `> t` must not
change that confirmed event.

Float comparison for price equality uses the equal-level tolerance below.
Provenance (`source=native|synthetic`) is copied from input candles and never
relabeled.

---

## Shared parameters (defaults)

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `PIVOT_LEFT` / `PIVOT_RIGHT` | **2** / **2** | Bars on each side required for fractal pivot confirmation |
| `EQUAL_TOLERANCE_PCT` | **0.0015** (0.15%) | Relative tolerance for equal highs/lows |
| `EQUAL_TOLERANCE_ABS` | `0.0` | Optional absolute floor; effective tol = `max(abs, price × pct)` |
| `SR_MIN_TOUCHES` | **2** | Minimum pivot touches to form an S/R zone |
| `SR_CLUSTER_TOLERANCE_PCT` | **0.002** (0.20%) | Cluster merge band (or ATR×0.25 if ATR available and larger) |
| `ZONE_HALF_WIDTH_PCT` | **0.001** | Half-width around cluster centroid; final half-width = `max(that, cluster_tol/2)` |
| `LIQUIDITY_MIN_EQUALS` | **2** | Equal H/L count to mark a liquidity pool |
| `RANGE_LOOKBACK` | **20** | Bars for consolidation / expansion envelope |
| `ATR_PERIOD` | **14** | ATR for range-width / expansion (Phase 4 pure `atr`) |
| `CONSOLIDATION_ATR_MULT` | **2.5** | Envelope width ≤ `mult × ATR` → consolidation |
| `EXPANSION_RATIO` | **1.25** | Current ATR (or envelope) / lookback mean ≥ ratio → expansion |
| `CONTRACTION_RATIO` | **0.75** | ≤ ratio → contraction |
| `FAKEOUT_RECLAIM_BARS` | **3** | Bars after break within which reclaim = fake-breakout |
| `RETEST_TOLERANCE_PCT` | **0.002** | How close price must return to broken level for retest |
| `BOS_CONFIRM_MODE` | **`close`** | Default BOS/CHoCH confirmation: close break (wick recorded separately) |

Insufficient history: return empty collections / `StructureState.insufficient_history=True`;
never invent pivots or prices. Raises `CandleValidationError` / `ValueError` on
malformed / NaN / Inf / duplicate timestamps (same rules as data validation +
monotonic unique `open_time`).

---

## 1. Swing / pivot confirmation

**Definition (fractal, N=2):** Index `i` is a **swing high** candidate when:

```
high[i] > high[i-k]  for all k = 1..PIVOT_LEFT
high[i] > high[i+k]  for all k = 1..PIVOT_RIGHT
```

Swing low: same with `low` and `<`.

**Confirmed vs developing (provisional):**

- A pivot at bar `i` becomes **CONFIRMED** only when bar `i + PIVOT_RIGHT`
  exists. Its `confirmation_index = i + PIVOT_RIGHT` and
  `confirmation_time = candles[confirmation_index].open_time`.
- Before that bar exists, the same fractal shape (looking only at available
  right bars) may be emitted as **PROVISIONAL / DEVELOPING** if left side is
  satisfied and all available right bars (0..remaining) still satisfy the
  inequality. Provisional pivots are **not** used for BOS/CHoCH confirmation.
- Ties: if `high[i] == high[j]` for a neighbor inside the window, `i` is **not**
  a pivot (strict `>` / `<` only).

**Pivot strength:** Integer `strength = PIVOT_LEFT` for a standard confirmed
fractal (both sides fully confirmed). Optional `strength_score` ∈ [0, 1]:

```
strength_score = min(1.0, tip_clearance / max(ATR[i], eps))
```

where `tip_clearance` for a high is `high[i] - max(high[i-L..i+R] except i)`,
and for a low is `min(...)-low[i]`. If ATR unavailable, score = 0.5.

---

## 2. Equal highs / lows

Two swing highs (or lows) are **equal** when:

```
|price_a - price_b| <= max(EQUAL_TOLERANCE_ABS, ref_price × EQUAL_TOLERANCE_PCT)
```

`ref_price = max(price_a, price_b)`. Used for liquidity pools and S/R clustering.

---

## 3. HH / HL / LH / LL classification

Using **confirmed** pivots only, in time order, separately for highs and lows:

| Label | Rule |
|-------|------|
| **HH** | Swing high price > previous confirmed swing high |
| **LH** | Swing high price < previous confirmed swing high |
| **HL** | Swing low price > previous confirmed swing low |
| **LL** | Swing low price < previous confirmed swing low |

First high/low of the series: label `UNKNOWN` (no predecessor). Equal within
tolerance → label `EQH` / `EQL` (equal high / equal low).

These are **structural labels only** - not trade signals.

---

## 4. Wick break vs close break

Against a reference level `L` (e.g. last swing high):

| Kind | Bullish break | Bearish break |
|------|---------------|---------------|
| **Wick** | `high > L` | `low < L` |
| **Close** | `close > L` | `close < L` |

Default for **BOS / CHoCH confirmation** = **close break**. Wick-only breaks
are emitted as events with `break_kind=WICK` and `confirmation_state=PROVISIONAL`
(or a dedicated `WICK_ONLY` flag) and do **not** flip structure bias by themselves.

---

## 5. BOS (Break of Structure)

**Bias** from recent swing labels (confirmed only):

- Bullish structure: last meaningful high label is HH **and** last meaningful
  low label is HL (or bias seeded bullish after bullish CHoCH / BOS).
- Bearish structure: LH + LL similarly.

**Bullish BOS:** In bullish (or after bullish CHoCH) structure, a **close**
above the most recent confirmed swing high.
**Bearish BOS:** In bearish structure, a **close** below the most recent
confirmed swing low.

BOS is **continuation** structure (label `CONTINUATION`), not a trade signal.

`event_time` / `confirmation_index` = the bar that closes beyond the level.

---

## 6. CHoCH (Change of Character)

**Bearish CHoCH:** While bias is bullish, a **close** below the most recent
confirmed swing **low** (HL).
**Bullish CHoCH:** While bias is bearish, a **close** above the most recent
confirmed swing **high** (LH).

CHoCH is **reversal** structure (label `REVERSAL`). After CHoCH, bias flips;
subsequent same-direction close breaks of the new extreme are BOS.

Wick-only against the CHoCH level → not confirmatory.

---

## 7. Support / resistance clustering

1. Collect confirmed swing highs → resistance candidates; swing lows → support.
2. Cluster prices within `SR_CLUSTER_TOLERANCE` =
   `max(price × SR_CLUSTER_TOLERANCE_PCT, ATR×0.25 if ATR finite else 0)`.
3. A zone requires `touches >= SR_MIN_TOUCHES`.
4. Zone `mid` = mean of clustered pivot prices; `low = mid - half_width`,
   `high = mid + half_width` where
   `half_width = max(ZONE_HALF_WIDTH_PCT × mid, cluster_tol / 2)`.
5. Zone kind: `SUPPORT`, `RESISTANCE`, or `BOTH` if both high and low pivots
   merge into the same band.

---

## 8. Liquidity zones (descriptive)

Liquidity **pools** = clusters of **equal** confirmed swing highs (sell-side /
stops above) or equal swing lows (buy-side / stops below) with
`count >= LIQUIDITY_MIN_EQUALS`.

Fields: side `ABOVE` (equal highs) / `BELOW` (equal lows), price mid, zone
band, touch count, pivot indices. **Not** a trade signal; descriptive stop-run
style pools only.

---

## 9. Consolidation / range boundaries

Over the last `RANGE_LOOKBACK` bars (need ≥ lookback):

```
envelope_high = max(high[t-L+1 .. t])
envelope_low  = min(low[t-L+1 .. t])
envelope_width = envelope_high - envelope_low
```

**Consolidation** when `envelope_width <= CONSOLIDATION_ATR_MULT × ATR[t] (default mult 2.5)`
(if ATR available); else when `envelope_width <= median(envelope_width over
prior lookback windows) × CONTRACTION_RATIO` fallback.

Range boundaries = `(envelope_low, envelope_high)` while consolidating.

---

## 10. Breakout / fake-breakout / retest

While a consolidation range is active:

- **Breakout (confirmed):** close strictly outside `[envelope_low, envelope_high]`.
- **Wick-only break:** wick outside, close still inside → not confirmed breakout.
- **Fake-breakout:** a confirmed (or wick) break followed within
  `FAKEOUT_RECLAIM_BARS` by a **close back inside** the prior envelope.
- **Retest:** after a confirmed breakout that is **not** faked, price returns
  within `RETEST_TOLERANCE` of the broken boundary and then closes again on
  the breakout side within the next few bars. Emitted as structure event
  `RETEST` (label only).

---

## 11. Expansion / contraction

Compare current ATR (or envelope width) to the mean of the prior
`RANGE_LOOKBACK` ATR values (or widths):

| Class | Condition |
|-------|-----------|
| `EXPANSION` | `current / mean >= EXPANSION_RATIO` |
| `CONTRACTION` | `current / mean <= CONTRACTION_RATIO` |
| `NEUTRAL` | otherwise |

---

## 12. Continuation vs reversal (labels only)

| Classification | Source |
|----------------|--------|
| `CONTINUATION` | Confirmed BOS |
| `REVERSAL` | Confirmed CHoCH |
| `RANGE` | Active consolidation without confirmed directional BOS/CHoCH |
| `UNKNOWN` | Insufficient structure |

No BUY/SELL/LONG/SHORT enums in this package.

---

## 13. Output contracts (machine-readable)

See `trading_bot.structure.types`:

- `Pivot`, `SwingLabel`, `ConfirmationState`, `BreakKind`
- `StructureEvent` (BOS, CHoCH, BREAKOUT, FAKE_BREAKOUT, RETEST, …)
- `Zone` (S/R), `LiquidityPool`
- `RangeSnapshot`, `VolatilityRegimeLabel` (expansion/contraction/neutral)
- `StructureState` - aggregated snapshot at analysis end / per bar
- Provenance on every object: `symbol`, `timeframe`, `timestamp`,
  `source` (`native`|`synthetic`), levels, `confidence` ∈ [0, 1]

---

## 14. Analyzer contract

`structure.analyzer.analyze_structure(candles, **params) -> StructureState`

1. Validates candles (schema, finite OHLC, unique monotonic timestamps,
   consistent pair/timeframe).
2. Detects pivots → labels → BOS/CHoCH → S/R → liquidity → range/breakout.
3. Preserves candle `source`; mixed native+synthetic in one series → reject.
4. No network; pure CPU.

---

## Out of scope (Phase 5)

- Strategies, scoring, regime, AI, risk limit changes, create-order
- Wiring structure into RiskGate or execution
