#!/usr/bin/env python3
"""Standalone Mac read-only CoinDCX probe. Creds from JSON path arg only. Never prints secrets."""
from __future__ import annotations
import hashlib, hmac, json, sys, time, urllib.error, urllib.request
from pathlib import Path

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
BASE = "https://api.coindcx.com"

def sign(body: dict, secret: str):
    payload = json.dumps(body, separators=(",", ":"))
    return hmac.new(secret.encode(), payload.encode(), hashlib.sha256).hexdigest(), payload

def http_json(method: str, url: str, headers: dict, data: bytes | None = None):
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read().decode())

def main() -> int:
    if len(sys.argv) < 2:
        print("usage: probe_mac_standalone.py /path/to/creds.json", file=sys.stderr)
        return 2
    creds = json.loads(Path(sys.argv[1]).read_text())
    key = (creds.get("COINDCX_API_KEY") or "").strip()
    secret = (creds.get("COINDCX_API_SECRET") or "").strip()
    print("CoinDCX Phase-2 Mac probe (read-only)")
    print(f"  api_key_set={'yes' if key else 'no'} api_secret_set={'yes' if secret else 'no'}")
    try:
        st, ticker = http_json("GET", f"{BASE}/exchange/ticker", {"User-Agent": UA})
        print(f"  public_ticker_status={st} rows={len(ticker) if isinstance(ticker, list) else 'n/a'}")
    except Exception as e:
        print(f"  public_error={type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if not key or not secret:
        print("  balances=skipped (no creds)")
        return 0
    body = {"timestamp": int(time.time() * 1000)}
    sig, payload = sign(body, secret)
    headers = {
        "Content-Type": "application/json",
        "User-Agent": UA,
        "X-AUTH-APIKEY": key,
        "X-AUTH-SIGNATURE": sig,
    }
    try:
        st, bals = http_json("POST", f"{BASE}/exchange/v1/users/balances", headers, payload.encode())
        inr = 0.0
        nonzero = 0
        if isinstance(bals, list):
            for row in bals:
                if not isinstance(row, dict):
                    continue
                free = float(row.get("balance") or row.get("free") or 0)
                locked = float(row.get("locked_balance") or row.get("locked") or 0)
                if free or locked:
                    nonzero += 1
                cur = (row.get("currency") or row.get("currency_short_name") or "").upper()
                if cur == "INR":
                    inr = free
        print(f"  balances_status={st} nonzero_wallets={nonzero} inr_free_approx={round(inr, 2)}")
        print("  create_order=NOT_CALLED")
        return 0
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:200]
        print(f"  balances_http={e.code} body={body!r}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"  balances_error={type(e).__name__}: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
