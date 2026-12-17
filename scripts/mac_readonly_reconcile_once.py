#!/usr/bin/env python3
"""One-shot Mac read-only reconcile + capital check. NEVER create-order."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Sequence

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))


def _env(n: str) -> str:
    return (os.environ.get(n) or "").strip()


class _ReadOnlyOrderSource:
    """Wrap active-order list without enabling order writes."""

    def __init__(self, records: Sequence[Any]) -> None:
        self._records = list(records)

    def list_open_orders(self, symbol: str | None = None) -> Sequence[Any]:
        if not symbol:
            return list(self._records)
        return [o for o in self._records if getattr(o, "symbol", "") == symbol]


def main() -> int:
    from trading_bot.exchange.coindcx_client import (
        CoinDCXAuthError,
        CoinDCXClient,
        DEFAULT_USER_AGENT,
    )
    from trading_bot.exchange.live_adapter import _record_from_payload
    from trading_bot.exchange.portfolio import inr_free, summarize_balances
    from trading_bot.execution.reconcile import Reconciler
    from trading_bot.risk.capital_floor import ProtectedFloorState
    from config.settings import get_settings

    key, secret = _env("COINDCX_API_KEY"), _env("COINDCX_API_SECRET")
    print("mac_readonly_reconcile_once")
    print(f"  api_key_set={'yes' if key else 'no'} api_secret_set={'yes' if secret else 'no'}")
    if not key or not secret:
        print("  FATAL missing credentials")
        return 2

    ua = _env("COINDCX_USER_AGENT") or DEFAULT_USER_AGENT
    client = CoinDCXClient(
        api_key=key, api_secret=secret, user_agent=ua, allow_order_writes=False
    )
    try:
        try:
            client.create_order({})
            print("  create_order=UNEXPECTED_SUCCESS")
            return 9
        except Exception as exc:
            print(f"  create_order_blocked={type(exc).__name__}")

        balances = client.get_balances()
        summary = summarize_balances(balances)
        free = float(inr_free(balances))
        print(f"  balance_currency_count={summary['currency_count']}")
        print(f"  balance_non_zero_count={summary['non_zero_count']}")
        print(f"  inr_free_rounded={round(free, 2)}")

        # CoinDCX requires market per active_orders call. Probe common INR pairs
        # plus any non-INR asset with non-zero balance as <ASSET>INR.
        markets: list[str] = ["BTCINR", "ETHINR", "USDTINR", "SOLINR", "XRPINR"]
        for row in balances:
            if not isinstance(row, dict):
                continue
            cur = str(row.get("currency") or row.get("currency_short_name") or "").upper()
            try:
                bal = float(row.get("balance") or row.get("available") or 0)
            except (TypeError, ValueError):
                bal = 0.0
            if cur and cur not in {"INR", "INR_F"} and bal > 0:
                m = f"{cur}INR"
                if m not in markets:
                    markets.append(m)
        raw_orders: list[Any] = []
        for market in markets:
            try:
                active = client.get_active_orders(market)
            except Exception as exc:
                print(f"  active_orders_error market={market} err={type(exc).__name__}")
                continue
            if isinstance(active, dict):
                maybe = active.get("orders") or active.get("data") or active.get("result") or []
                chunk = list(maybe) if isinstance(maybe, list) else []
            elif isinstance(active, list):
                chunk = list(active)
            else:
                chunk = []
            print(f"  active_orders market={market} count={len(chunk)}")
            raw_orders.extend(chunk)
        print(f"  active_orders_raw_count={len(raw_orders)}")

        records = []
        for item in raw_orders:
            if isinstance(item, dict):
                records.append(_record_from_payload(item))
        print(f"  mapped_open_records={len(records)}")

        rec = Reconciler()
        report = rec.reconcile(local_orders=[], exchange=_ReadOnlyOrderSource(records))
        print(f"  reconcile_healthy={report.healthy}")
        print(f"  reconcile_local={report.local_count} exchange={report.exchange_count}")
        print(f"  reconcile_blocked_reason={report.blocked_reason!r}")
        print(f"  reconcile_mismatches={len(report.mismatches)}")
        for m in report.mismatches[:10]:
            print(f"    mismatch kind={m.kind} detail={m.detail[:160]}")

        # If exchange has opens and local empty → mismatch expected / unhealthy
        # For brand-new desk with no local journal, exchange opens must be empty for healthy.

        settings = get_settings()
        floor = ProtectedFloorState(
            protected_floor=float(settings.PROTECTED_FLOOR),
            floor_buffer=float(settings.FLOOR_BUFFER),
        )
        op = floor.operational_floor
        print(f"  protected_floor={floor.protected_floor}")
        print(f"  floor_buffer={floor.floor_buffer}")
        print(f"  operational_floor={op}")
        print(f"  trading_capital_cfg={settings.TRADING_CAPITAL}")
        print(f"  equity_inr_free={round(free, 2)}")
        print(f"  should_enter_capital_protection={floor.should_enter_capital_protection(free)}")
        print(f"  headroom_above_ops_floor={round(free - op, 2)}")
        # sample: would a ₹100 loss breach protected floor?
        print(
            f"  would_breach_floor_if_loss_100={floor.would_breach_floor(free, 100.0)}"
        )
        print(
            f"  would_breach_floor_if_loss_to_499={floor.would_breach_floor(free, max(0.0, free - 499.0))}"
        )

        print(f"  MODE={settings.MODE}")
        print(f"  ENABLE_LIVE_ORDERS={settings.ENABLE_LIVE_ORDERS}")
        print(f"  ALLOW_FULL_LIVE={getattr(settings, 'ALLOW_FULL_LIVE', None)}")
        print(
            f"  LIVE_TINY_MAX_ORDER={getattr(settings, 'LIVE_TINY_MAX_ORDER_NOTIONAL_INR', None)}"
        )
        print(
            f"  LIVE_TINY_MAX_OPEN={getattr(settings, 'LIVE_TINY_MAX_OPEN_NOTIONAL_INR', None)}"
        )
        print(
            f"  LIVE_TINY_MAX_DAILY={getattr(settings, 'LIVE_TINY_MAX_DAILY_NOTIONAL_INR', None)}"
        )
        print(
            f"  LIVE_TINY_MAX_ORDERS_PER_DAY={getattr(settings, 'LIVE_TINY_MAX_ORDERS_PER_DAY', None)}"
        )
        print("  REAL_ORDERS_THIS_RUN=0")
        print("  TINY_LIVE_AUTH=NOT_ACTIVE")
        return 0
    except CoinDCXAuthError as exc:
        print(f"  auth_failed={type(exc).__name__}")
        return 3
    except Exception as exc:
        print(f"  error={type(exc).__name__}: {str(exc)[:400]}")
        return 4
    finally:
        client.close()


if __name__ == "__main__":
    raise SystemExit(main())
