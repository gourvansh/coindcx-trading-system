#!/usr/bin/env python3
"""Optional live read-only CoinDCX probe (operator-run).

Reads COINDCX_API_KEY / COINDCX_API_SECRET ONLY from environment variables.
Never hardcodes credentials. Prints ONLY non-secret summaries.
Exits non-zero on auth failure without dumping headers/signatures.

Usage (from repo root, with PYTHONPATH):
  export COINDCX_API_KEY=...   # optional; public ticker works without
  export COINDCX_API_SECRET=...
  PYTHONPATH=src:. .venv/bin/python scripts/probe_coindcx_readonly.py

Note: Grok Bot VM egress may be Cloudflare-blocked; prefer Mac/VPS.
Do NOT load secrets from files into this script's source - export env yourself.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Allow running as script without install
_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def main() -> int:
    base_url = _env("COINDCX_BASE_URL") or "https://api.coindcx.com"
    api_key = _env("COINDCX_API_KEY")
    api_secret = _env("COINDCX_API_SECRET")
    timeout = float(_env("COINDCX_TIMEOUT_SEC") or "30")
    user_agent = _env("COINDCX_USER_AGENT")  # empty → client default

    # Never print key/secret (even length can be sensitive - only presence).
    print("CoinDCX read-only probe")
    print(f"  base_url={base_url}")
    print(f"  api_key_set={'yes' if bool(api_key) else 'no'}")
    print(f"  api_secret_set={'yes' if bool(api_secret) else 'no'}")

    from trading_bot.exchange.coindcx_client import (
        CoinDCXAuthError,
        CoinDCXClient,
        DEFAULT_USER_AGENT,
    )
    from trading_bot.exchange.portfolio import inr_free, summarize_balances

    kwargs = {
        "base_url": base_url,
        "api_key": api_key,
        "api_secret": api_secret,
        "timeout_sec": timeout,
        "max_retries": 1,
    }
    if user_agent:
        kwargs["user_agent"] = user_agent
    else:
        kwargs["user_agent"] = DEFAULT_USER_AGENT

    client = CoinDCXClient(**kwargs)
    try:
        # Public
        try:
            ticker = client.get_ticker()
            markets = client.get_markets()
            print(f"  ticker_rows={len(ticker)}")
            print(f"  market_count={len(markets)}")
            # Sample one market name only (public)
            if markets:
                print(f"  sample_market={markets[0]}")
        except Exception as exc:
            print(f"  public_error={type(exc).__name__}: {_safe_exc(exc)}", file=sys.stderr)
            return 2

        if not api_key or not api_secret:
            print("  balances=skipped (no credentials in env)")
            return 0

        try:
            balances = client.get_balances()
            summary = summarize_balances(balances)
            free_inr = inr_free(balances)
            print(f"  balance_currency_count={summary['currency_count']}")
            print(f"  balance_non_zero_count={summary['non_zero_count']}")
            # Rounded INR free only - never dump full wallet.
            print(f"  inr_free_rounded={round(free_inr, 2)}")
        except CoinDCXAuthError as exc:
            print(
                f"  auth_failed status={getattr(exc, 'status_code', None)} "
                f"msg={_safe_exc(exc)}",
                file=sys.stderr,
            )
            return 3
        except Exception as exc:
            print(f"  balances_error={type(exc).__name__}: {_safe_exc(exc)}", file=sys.stderr)
            return 4

        return 0
    finally:
        client.close()


def _safe_exc(exc: BaseException) -> str:
    """Stringify exception without echoing env secrets if present."""
    text = str(exc)
    for name in ("COINDCX_API_KEY", "COINDCX_API_SECRET"):
        val = _env(name)
        if val:
            text = text.replace(val, "***REDACTED***")
    # Never include header-like dumps
    lowered = text.lower()
    if "x-auth-signature" in lowered or "x-auth-apikey" in lowered:
        return f"{type(exc).__name__} (redacted)"
    return text[:300]


if __name__ == "__main__":
    raise SystemExit(main())
