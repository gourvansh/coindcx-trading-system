# Shadow Live - Phase 14

**Status:** Phase 14 **DONE** (shadow-live path implemented).  
**Phase 15 (tiny live trading):** **DONE** - see `docs/TINY_LIVE.md`. Phase 16 NOT started.

> Shadow-live runs the full decision chain through RiskEngine (and may use
> ExecutionValidator-style checks) then records **intended** vs **would-fill**
> without calling CoinDCX create/cancel/edit order endpoints.
>
> Defaults remain `MODE=PAPER`, `ENABLE_LIVE_ORDERS=false`.  
> Shadow works with `ENABLE_LIVE_ORDERS=false` and without live auth AUTHORIZED.  
> No real orders are placed in CI (synthetic/mock books only).

---

## 1. Architecture

```
MARKET DATA → VALIDATION → REGIME → STRATEGIES → SCORING
  → RISK ENGINE → (optional execution checks)
  → SHADOW ENGINE → IntendedOrder + WouldFillEstimate → ShadowComparison → journal
```

| Component | Role |
|-----------|------|
| `PaperBroker` | Simulated fills (`MODE=PAPER` only). |
| `ShadowBroker` | Records intents + would-fill comparisons (`MODE=SHADOW_LIVE`). Never create-order. |
| `CoinDCXLiveBroker` | Gated live submits (`MODE=LIVE_TINY`/`LIVE` + gates). Unchanged. |
| `ShadowEngine` | Build intended → estimate would-fill → compare → journal / daily summary. |
| `MarketSnapshot` | Public/synthetic book (bid/ask/mid/last/qty). |

**No silent switch:** PAPER↔PaperBroker, SHADOW_LIVE↔ShadowBroker, LIVE*↔LiveBroker only.

---

## 2. Intended vs would-fill

**Intended** (risk-approved execution intent):

- symbol, side, qty, price/refs, stops/targets
- `client_order_id` (`shadow_*` prefix - never sent to exchange)
- risk decision id / reservation id / candidate ref

**Would-fill** (market-derived estimate):

- fillable flag + estimated qty/price/fee/slippage/notional
- reference mid/bid/ask/last
- reject reason when not fillable (thin book, limit not marketable, missing price)

**ShadowComparison / ShadowReport:**

- price_delta, slippage_vs_model, notional_delta, fee_estimate, feasible
- journaled via redacting journal hook (no secrets)

---

## 3. Hard rules

1. **Never** call CoinDCX create/cancel/edit from shadow. Read-only market/account status OK if gated.
2. Shadow works with `ENABLE_LIVE_ORDERS=false` and without live auth AUTHORIZED.
3. PaperBroker stays for `MODE=PAPER`. Shadow is a separate path - no Paper→Live or Shadow→Live silent conversion.
4. LiveBroker create-order remains behind Phase 13 gates; shadow does not bypass them.
5. Kill switch / capital protection block new shadow risk intents (journal as blocked) - fail closed.
6. Secrets never logged.
7. No real orders in CI - use `MockExchange` / synthetic `MarketSnapshot`.

---

## 4. Broker factory

| MODE | Broker |
|------|--------|
| `PAPER` | `PaperBroker` |
| `SHADOW_LIVE` | `ShadowBroker` |
| `LIVE_TINY` / `LIVE` | `CoinDCXLiveBroker` (requires `ENABLE_LIVE_ORDERS=true`; still gated) |

---

## 5. Metrics / daily summary

`ShadowDailySummary` tracks intents seen/recorded/blocked, risk rejects, fillable vs not,
notionals, fees, reject reasons, fillable rate.

---

## 6. What Phase 14 is / is not

| Is | Is not |
|----|--------|
| Intent vs would-fill journaling | Real order placement |
| Works without live enable/auth | Tiny-capital live (Phase 15) |
| Kill/capital fail-closed | Default mode (still PAPER) |
| Mock/synthetic books in tests | Bypass of Phase 13 live gates |

---

## 7. Modules

- `trading_bot.execution.shadow_models`
- `trading_bot.execution.shadow_engine`
- `trading_bot.execution.shadow_broker`
- `trading_bot.execution.broker_factory` (`build_shadow_broker`, `select_broker_kind`)
