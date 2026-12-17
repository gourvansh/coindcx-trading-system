# Indicators - Phase 4 conventions (authoritative)

Pure, deterministic technical indicators over validated OHLCV. **No trading
decisions, orders, sizing, regime, AI, or credentials.** All series are
aligned to the input length; warm-up indices are `NaN`. Insufficient history
raises `InsufficientData` - never invent candles or prices.

Look-ahead rule: the value at index `i` uses only `data[0..i]` (or a rolling
window ending at `i`).

Float tolerance for golden tests: absolute `1e-9` unless noted.

---

## Shared types

| Type | Role |
|------|------|
| `IndicatorResult` | `name`, `values` (primary ndarray), optional `series` map, `lookback`, `first_valid_index`, `meta` |
| `InsufficientData` | Raised when `len(input) <` minimum needed for ≥1 finite output |
| Input rejection | NaN/Inf/malformed OHLC → `ValueError` / `CandleValidationError` |

Pipeline (`indicators.pipeline.compute_default_indicators`): validates candles
via `data.validation`, rejects mixed pair/timeframe/source, non-monotonic or
duplicate `open_time`, preserves `source=native|synthetic` without relabeling.

---

## TREND

### EMA (`ema.py`)

- **Definition:** Exponential moving average of closes.
- **Formula:** `α = 2 / (n + 1)`; `EMA[i] = α·close[i] + (1-α)·EMA[i-1]`
- **Seed:** `EMA[n-1] = SMA(close[0..n-1])` (common convention)
- **Lookback / warm-up:** need `n` bars; indices `0..n-2` are NaN
- **Defaults:** helpers for 9 / 21 / 50 / 100 / 200; parameterized `ema(closes, period)`
- **Edge cases:** empty → InsufficientData; NaN/Inf rejected

### SMA (`sma.py`)

- **Definition:** Simple mean of the last `n` closes.
- **Formula:** `SMA[i] = mean(close[i-n+1 .. i])`
- **Lookback / warm-up:** need `n`; indices `0..n-2` NaN
- **Defaults:** 20 / 50 / 100 / 200 helpers

---

## MOMENTUM

### RSI (`rsi.py`) - Wilder

- **Period:** 14 default
- **Deltas:** `δ[i] = close[i+1]-close[i]` for gains/losses
- **First averages:** SMA of first `period` gains and losses (at index `period`)
- **Wilder:** `avg = (prev·(period-1) + current) / period`
- **RSI:** `100 - 100/(1+RS)`, `RS = avg_gain/avg_loss`
- **Edges:** both avg 0 → 50; only loss 0 → 100; only gain 0 → 0
- **Warm-up:** need `period+1` closes; indices `0..period-1` NaN

### MACD (`macd.py`)

- **Defaults:** fast 12, slow 26, signal 9 EMAs on close
- **macd_line** = EMA_fast − EMA_slow (first finite at `slow-1`)
- **signal** = EMA of macd_line, SMA-seeded over first `signal` macd values
- **histogram** = macd_line − signal
- **Need:** `slow + signal - 1` bars for first signal/histogram

### Stoch RSI (`stoch_rsi.py`)

- RSI period 14, stoch period 14, smooth K=3, smooth D=3
- `raw = (RSI - min_RSI) / (max_RSI - min_RSI)` over stoch window; flat → 0.5
- **K** = SMA(raw, 3) × 100; **D** = SMA(K, 3)
- Primary `values` = K; `series["d"]`, `series["raw"]` (raw×100)
- Need: first D at index `rsi_period + stoch_period + smooth_k + smooth_d - 3`

### ROC (`roc.py`)

- Default period 12
- `ROC[i] = (close[i]-close[i-n]) / close[i-n] × 100`
- If `close[i-n]==0` → NaN at `i`
- Need `period+1` bars; warm-up `0..period-1`

---

## VOLATILITY

### ATR (`atr.py`) - Wilder 14

- `TR[0] = high[0]-low[0]`
- `TR[i] = max(h-l, |h-prev_c|, |l-prev_c|)`
- First ATR at `period-1` = mean of first `period` TRs
- Then Wilder: `(prev·(period-1) + TR[i]) / period`
- `series["tr"]` included

### ADX (`adx.py`) - Wilder 14

1. For `i≥1`: +DM / −DM / TR vs previous bar (standard directional rules)
2. First Wilder sums at index `period` over bars `1..period`
3. Subsequent: `s[i] = s[i-1] - s[i-1]/period + x[i]`
4. `+DI/−DI = 100 · s_DM / s_TR`; `DX = 100 · |+DI−−DI| / (+DI+−DI)` (0 if denom 0)
5. First ADX at `2·period-1` = mean of first `period` DX values; then Wilder
- Need `2·period` bars; `series`: `+di`, `-di`, `dx`

### Bollinger (`bollinger.py`)

- Middle = SMA(close, 20)
- **Stdev = population (`ddof=0`)** over the same window - chosen TA convention
- Upper/Lower = middle ± `num_std` × stdev (default `num_std=2`)
- Warm-up: `0..period-2` NaN

---

## VOLUME

### VWAP (`vwap.py`)

- Typical price = `(H+L+C)/3`
- `VWAP[i] = Σ(typical·vol)[0..i] / Σ(vol)[0..i]` from series start (full-series session in tests)
- Cum volume 0 → NaN (equal/zero volume edge)

### OBV (`obv.py`)

- `OBV[0] = volume[0]`
- Close up → +vol; down → −vol; equal → unchanged

### Volume MA / relative volume (`volume.py`)

- Volume MA = SMA(volume, 20 default)
- Relative volume = `volume / volume_ma`; NaN if MA is 0 or warm-up

---

## Initialization / rejection summary

| Condition | Behavior |
|-----------|----------|
| `len < lookback` | `InsufficientData` |
| NaN/Inf in input arrays | `ValueError` |
| Malformed OHLC in pipeline | `CandleValidationError` |
| Duplicate / decreasing timestamps in pipeline | `CandleValidationError` |
| Mixed native/synthetic in one series | `CandleValidationError` |

---

## What this package does **not** do

- No BUY/SELL/LONG/SHORT/ENTRY/EXIT/TP/SL/sizing/scoring language in modules
- Phase 5 market structure: see docs/MARKET_STRUCTURE.md (DONE; no strategies)
- No strategies, regime, AI, paper execution, or create-order
