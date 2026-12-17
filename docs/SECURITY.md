# Security - CoinDCX Trading System

## Secrets

- Store secrets only in environment variables, OS secret store, or a vault (e.g. 1Password).
- Placeholders live in `.env.example` only. Real values go in local `.env` (gitignored) or host secrets.
- Relevant names (never commit values): `COINDCX_API_KEY`, `COINDCX_API_SECRET`, `TELEGRAM_BOT_TOKEN`, `DATABASE_URL`, `DASHBOARD_AUTH_TOKEN`, `DASHBOARD_CONTROL_TOKEN`.
- Prefer separate API keys for paper/read vs live when CoinDCX allows.
- Rotate credentials after any suspected leak; revoke unused keys.

## Redaction

- Never log API secrets, raw HMAC inputs with secret, or `X-AUTH-*` header values.
- Redact secrets from exception messages, debug dumps, crash reports, and Telegram payloads.
- Structured logs may record `api_key_fingerprint` (e.g. last 4 chars) - never the full key.
- Do not paste `.env` or `box-secrets` into chat, tickets, or LLM prompts.

## Least privilege

- CoinDCX keys: minimum permissions required for the current phase (read-only until Phase 13+).
- Database users: app role without DDL in production if migrations run separately.
- Dashboard kill / emergency-stop endpoints require `DASHBOARD_AUTH_TOKEN` (Bearer) plus elevated `DASHBOARD_CONTROL_TOKEN` (`X-Control-Token`) when set; confirmation token + audit required. See `docs/DASHBOARD.md`.
- Network: egress allowlist in production; bind dashboard to localhost or private network unless explicitly exposed behind auth.

## IP bind

- Bind CoinDCX API keys to the runtime host IP (Mac or whitelisted VPS).
- Do not bind production keys to shared/blocked VMs.
- Re-bind when changing VPS addresses.

## Never put secrets in

| Sink | Rule |
|------|------|
| Git | `.env`, key files, dumps with credentials - blocked by `.gitignore`; review PRs |
| Logs | Redact auth headers and secret fields |
| AI / LLM prompts | No keys, signed bodies, or full account dumps |
| Telegram | No secrets; event summaries only |
| Docker images | No `ENV` with real secrets; use runtime `env_file` / secrets |
| CI | Use masked secrets; never echo them |

## Trading safety (security-adjacent)

- Reconciliation failure disables trading.
- Kill switch clear requires explicit `human_ack=True`; AI cannot clear.
- Live orders require dual enable; default config never allows live.
- Crash recovery rebuilds state from exchange before enabling strategies (when live path exists).
- If exchange minimum order size would push modeled risk above `MAX_RISK_PER_TRADE`, **reject** - never inflate risk to meet min size.
- After `MAX_CONSECUTIVE_LOSSES` (default 3), pause new entries; no revenge sizing.
- Trades below `MIN_NET_EDGE_R` (net edge after fees/slippage) are `NO_TRADE`.

## Incident response (summary)

1. Engage kill switch / emergency stop.  
2. Rotate exposed credentials.  
3. Revoke CoinDCX key if needed.  
4. Audit logs for unauthorized calls (without printing secrets).  
5. Resume only after human checklist.
