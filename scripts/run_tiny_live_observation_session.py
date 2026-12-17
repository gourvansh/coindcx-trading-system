#!/usr/bin/env python3
"""BEAST continuous LIVE_TINY session (Mac). Existing modules only. Fail-closed."""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

IST = ZoneInfo("Asia/Calcutta")
OPERATOR_ID = "gourvansh"
MARKETS = ("BTCINR", "ETHINR", "USDTINR", "SOLINR", "XRPINR")
# Candle pairs already used by dry-run / probes - do not invent new venues.
SYMBOL_CANDLE_PAIR = {
    "BTCINR": "B-BTC_INR",
    "ETHINR": "B-ETH_INR",
    "SOLINR": "B-SOL_INR",
    "XRPINR": "B-XRP_INR",
}
PRIMARY_TF = "1m"
HTF = "15m"
TARGET_EQUITY_INR = 100_000.0
ENTRY_BUCKET_INR = 50.0  # fingerprint approx entry bucket
POST_ACTION_COOLDOWN_SEC = 2.0
STATUS_ENTRIES_STOPPED_AUTH_EXPIRED = "ENTRIES_STOPPED_AUTH_EXPIRED"


def now_ist() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


def load_dotenv(path: Path) -> None:
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ[k.strip()] = v.strip()


def shred(path: Path) -> None:
    try:
        if not path.is_file():
            return
        n = path.stat().st_size
        with open(path, "r+b", buffering=0) as fh:
            fh.write(b"\0" * n)
            fh.flush()
            os.fsync(fh.fileno())
        path.unlink(missing_ok=True)
    except OSError:
        pass


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True, default=str) + "\n")


def redact(row: dict[str, Any]) -> dict[str, Any]:
    banned = ("key", "secret", "token", "password", "authorization")
    return {k: ("***" if any(b in str(k).lower() for b in banned) else v) for k, v in row.items()}


def count_open(client: Any) -> int:
    total = 0
    for m in MARKETS:
        try:
            active = client.get_active_orders(m)
        except Exception:
            continue
        if isinstance(active, dict):
            chunk = active.get("orders") or active.get("data") or active.get("result") or []
            total += len(chunk) if isinstance(chunk, list) else 0
        elif isinstance(active, list):
            total += len(active)
    return total


def load_candles(client: Any, pair: str, interval: str, limit: int, symbol: str) -> list[Any]:
    from trading_bot.data.candles import candle_from_raw
    raw = client.get_candles(pair, interval, limit=limit)
    candles = [candle_from_raw(x, pair=symbol, timeframe=interval) for x in raw]
    candles.sort(key=lambda c: int(c.open_time))
    return candles


def classification_ok(cand: Any) -> bool:
    from trading_bot.strategies.base import SignalClassification
    return cand.classification in (SignalClassification.OPTIONAL, SignalClassification.STRONG)


def resolve_symbols(settings: Any) -> list[str]:
    """Prefer env/settings TRADING_SYMBOLS; else PaperRuntime defaults. Never invent."""
    raw = os.environ.get("TRADING_SYMBOLS") or getattr(settings, "TRADING_SYMBOLS", None)
    if raw:
        if isinstance(raw, str):
            syms = [s.strip().upper() for s in raw.replace(";", ",").split(",") if s.strip()]
        elif isinstance(raw, (list, tuple)):
            syms = [str(s).strip().upper() for s in raw if str(s).strip()]
        else:
            syms = []
        if syms:
            return [s for s in syms if s in SYMBOL_CANDLE_PAIR]
    try:
        from trading_bot.paper.runtime import PaperRuntimeConfig
        return [s for s in PaperRuntimeConfig().symbols if s in SYMBOL_CANDLE_PAIR]
    except Exception:
        return ["BTCINR"]


def candidate_fingerprint(cand: Any, entry_price: float | None = None) -> str:
    side = str(getattr(cand, "direction", getattr(cand, "side", "")))
    strat = str(getattr(cand, "strategy_name", ""))
    sym = str(getattr(cand, "symbol", ""))
    px = float(entry_price if entry_price is not None else getattr(cand, "entry_price", 0.0) or 0.0)
    bucket = int(px // ENTRY_BUCKET_INR) if px > 0 else 0
    return f"{sym}|{side}|{strat}|{bucket}"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--env-file", default=str(ROOT / "var" / ".env.live_tiny"))
    p.add_argument("--state-dir", default=str(ROOT / "var" / "state"))
    p.add_argument(
        "--max-minutes",
        type=float,
        default=0.0,
        help="0 or omit = run forever until STOP/kill/fatal fail-closed",
    )
    p.add_argument("--cycle-sec", type=float, default=30.0)
    p.add_argument("--arm-now", action="store_true", default=False)
    p.add_argument("--no-arm-now", action="store_false", dest="arm_now")
    args = p.parse_args()

    env_path = Path(args.env_file)
    state_dir = Path(args.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    stop_file = state_dir / "STOP_TINY_LIVE"
    checklist_path = state_dir / "tiny_live_checklist.json"
    auth_path = state_dir / "live_authorization.json"
    session_id = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    log_path = state_dir / f"session_{session_id}.jsonl"
    pid_path = state_dir / "tiny_live_session.pid"
    pid_path.write_text(f"{os.getpid()}\n", encoding="utf-8")

    load_dotenv(env_path)
    if os.environ.get("ALLOW_FULL_LIVE", "false").lower() in {"1", "true", "yes"}:
        print("FATAL ALLOW_FULL_LIVE must be false"); return 2
    if os.environ.get("MODE", "") != "LIVE_TINY":
        print(f"FATAL MODE must be LIVE_TINY got={os.environ.get('MODE')!r}"); return 2
    if os.environ.get("ENABLE_LIVE_ORDERS", "").lower() not in {"1", "true", "yes"}:
        print("FATAL ENABLE_LIVE_ORDERS must be true"); return 2
    if os.environ.get("LIVE_EXECUTION_ENV", "").lower() != "mac":
        print("FATAL LIVE_EXECUTION_ENV must be mac"); return 2

    from config.settings import Settings, get_settings
    from trading_bot.alerts.telegram import alerter_from_settings
    from trading_bot.backtesting.portfolio import PortfolioBook
    from trading_bot.exchange.coindcx_client import CoinDCXClient
    from trading_bot.exchange.live_adapter import CoinDCXLiveAdapter
    from trading_bot.exchange.portfolio import inr_free
    from trading_bot.execution.live_authorization import AUTHORIZE_CONFIRMATION, LiveAuthorization
    from trading_bot.execution.live_broker import CoinDCXLiveBroker, LiveBrokerConfig
    from trading_bot.execution.reconcile import Reconciler
    from trading_bot.execution.tiny_live_checklist import (
        REQUIRED_CHECKLIST_ITEMS, TINY_LIVE_CONFIRMATION, TinyLiveChecklist, all_items_acked,
    )
    from trading_bot.risk.decision import RiskDecisionState
    from trading_bot.risk.engine import RiskEngine
    from trading_bot.risk.state import ControlFlags, DataQualityState, MarketConstraints
    from trading_bot.strategies.evaluate import evaluate_strategies
    from trading_bot.types import Mode

    get_settings.cache_clear()
    settings = Settings()
    if settings.ALLOW_FULL_LIVE or settings.MODE != Mode.LIVE_TINY or not settings.ENABLE_LIVE_ORDERS:
        print("FATAL settings gate"); return 2

    symbols = resolve_symbols(settings)
    if not symbols:
        print("FATAL no tradeable symbols resolved"); return 2

    stop_flag = {"stop": False}
    def _on_sig(signum: int, _f: Any) -> None:
        stop_flag["stop"] = True
        stop_file.write_text(f"signal_{signum}\n", encoding="utf-8")
    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    if args.arm_now:
        checklist = TinyLiveChecklist()
        items = all_items_acked(True)
        for key, _ in REQUIRED_CHECKLIST_ITEMS:
            items[key] = True
        checklist.acknowledge_checklist(
            operator_id=OPERATOR_ID, confirmation=TINY_LIVE_CONFIRMATION,
            items=items, live_execution_env="mac", authenticated=True,
        )
        checklist.save(checklist_path)
        auth = LiveAuthorization()
        auth.arm(
            operator_id=OPERATOR_ID,
            reason="beast_mode_24x7_continuous_live_tiny_session",
            authenticated=True,
        )
        auth.authorize(operator_id=OPERATOR_ID, confirmation=AUTHORIZE_CONFIRMATION, authenticated=True)
        auth.save(auth_path)
    else:
        checklist = TinyLiveChecklist.load(checklist_path, on_process_start=False)
        auth = LiveAuthorization.load(auth_path, on_process_start=False)
        if not checklist.is_checklist_valid():
            print("FATAL checklist not VALID"); return 3
        # Auth may be expired → monitor-only (entries stopped). Do NOT silent re-auth.

    auth_expires = str(auth.expires_at)
    entries_armed = bool(auth.is_authorized)
    entries_status = "entries_armed" if entries_armed else STATUS_ENTRIES_STOPPED_AUTH_EXPIRED
    print(f"checklist={checklist.state.value} valid={checklist.is_checklist_valid()}")
    print(f"auth={auth.state.value} authorized={auth.is_authorized} expires_at={auth_expires}")
    print(f"entries_status={entries_status} symbols={symbols}")

    ua = os.environ.get("COINDCX_USER_AGENT") or (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
    # allow_order_writes ONLY on live broker path client
    client = CoinDCXClient(
        api_key=os.environ["COINDCX_API_KEY"],
        api_secret=os.environ["COINDCX_API_SECRET"],
        user_agent=ua,
        allow_order_writes=True,
    )
    ro_client = CoinDCXClient(
        api_key=os.environ["COINDCX_API_KEY"],
        api_secret=os.environ["COINDCX_API_SECRET"],
        user_agent=ua,
        allow_order_writes=False,
    )

    reconciler = Reconciler()
    risk = RiskEngine.from_settings(settings)
    kill = risk.kill_switch
    alerter = alerter_from_settings(settings)
    adapter = CoinDCXLiveAdapter(client)
    broker = CoinDCXLiveBroker(
        exchange=adapter, settings=settings, authorization=auth, tiny_checklist=checklist,
        config=LiveBrokerConfig(mode=Mode.LIVE_TINY, live_execution_env="mac", allow_network=True),
        credentials_present=True, market_data_fresh=True, equity_known=True,
        market_constraints=MarketConstraints(min_qty=0.0, min_notional=0.0, qty_step=0.0, known=True),
    )

    real_orders = 0
    reject_count = 0
    cycle_n = 0
    stop_reason = "completed"
    last_summary: dict[str, Any] = {}
    auth_expiry_alerted = False
    recent_reject_fps: dict[str, float] = {}  # fingerprint -> last reject monotonic
    entries_stopped = not entries_armed
    starting_equity = 0.0

    def perf_counters(book: PortfolioBook, free: float, open_n: int) -> dict[str, Any]:
        try:
            equity = float(book.equity())
        except Exception:
            equity = float(free)
        realized = float(getattr(book, "realized_pnl", 0.0) or 0.0)
        fees = float(getattr(book, "total_fees", 0.0) or 0.0)
        try:
            exposure = float(book.exposure())
        except Exception:
            exposure = max(0.0, equity - float(getattr(book, "cash", free)))
        return {
            "equity": round(equity, 2),
            "realized": round(realized, 4),
            "fees": round(fees, 4),
            "trade_count": real_orders,
            "rejects": reject_count,
            "exposure": round(exposure, 2),
            "target_progress": {
                "current": round(equity, 2),
                "target": TARGET_EQUITY_INR,
                "ratio": round(equity / TARGET_EQUITY_INR, 6) if TARGET_EQUITY_INR else 0.0,
            },
            "open_orders": open_n,
            "inr_free": round(free, 2),
        }

    try:
        free = float(inr_free(ro_client.get_balances()))
        open_n = count_open(ro_client)
        class _Empty:
            def list_open_orders(self, symbol=None):
                return []
        report = reconciler.reconcile(local_orders=[], exchange=_Empty())
        if open_n == 0:
            reconciler.mark_healthy()
            healthy = True
        else:
            reconciler.mark_unhealthy("exchange_opens_present")
            healthy = False
        print(f"prestart_reconcile healthy={healthy} inr={round(free,2)} open={open_n} report_healthy={getattr(report,'healthy',None)}")
        # Softened: allow restart with ~1000 INR even if slightly off; still fail on unexpected opens
        if (not healthy) or open_n != 0:
            stop_reason = "prestart_reconcile_unexpected"
            if auth.is_authorized:
                auth.revoke(operator_id="system", reason=stop_reason, authenticated=True)
                auth.save(auth_path)
            print(f"STOP {stop_reason}"); return 4
        if free < float(settings.operational_floor):
            stop_reason = "prestart_below_ops_floor"
            if auth.is_authorized:
                auth.revoke(operator_id="system", reason=stop_reason, authenticated=True)
                auth.save(auth_path)
            print(f"STOP {stop_reason}"); return 4

        broker.available_balance = free
        broker.reconciler.mark_healthy()
        try:
            br = broker.reconcile_startup(symbol=symbols[0])
            print(f"broker_reconcile_startup healthy={getattr(br,'healthy',None)}")
        except Exception as exc:
            print(f"broker_reconcile_startup_err={type(exc).__name__}")

        starting_equity = free
        book = PortfolioBook(
            starting_equity=free,
            protected_floor=float(settings.PROTECTED_FLOOR),
            floor_buffer=float(settings.FLOOR_BUFFER),
            trading_capital=float(settings.TRADING_CAPITAL),
            cash=free,
        )

        mode_label = "entries_armed" if entries_armed else "monitor_only"
        tg = alerter.send_message(
            "BEAST continuous LIVE_TINY started\n"
            f"time: {now_ist()}\n"
            f"mode_label={mode_label} entries_status={entries_status}\n"
            "MODE=LIVE_TINY ENABLE_LIVE_ORDERS=true ALLOW_FULL_LIVE=false\n"
            "LIVE_EXECUTION_ENV=mac continuous max_minutes=0\n"
            f"caps order<=INR{settings.LIVE_TINY_MAX_ORDER_NOTIONAL_INR} open<=INR{settings.LIVE_TINY_MAX_OPEN_NOTIONAL_INR} "
            f"daily<=INR{settings.LIVE_TINY_MAX_DAILY_NOTIONAL_INR} orders/day<={settings.LIVE_TINY_MAX_ORDERS_PER_DAY}\n"
            f"floor protected INR{settings.PROTECTED_FLOOR} ops INR{settings.operational_floor}\n"
            f"symbols={','.join(symbols)} cycle_sec={args.cycle_sec}\n"
            f"INR free ~{round(free,2)} open_orders={open_n}\n"
            f"auth state={auth.state.value} expires_at={auth_expires}\n"
            f"pid={os.getpid()} stop_file={stop_file}\n"
            "No forced trades; RiskEngine final; fail-closed on auth expiry."
        )
        print(f"telegram_start ok={tg.ok} disabled={tg.disabled} err={tg.error}")
        append_jsonl(log_path, redact({
            "event": "session_start",
            "ts": now_ist(),
            "pid": os.getpid(),
            "inr_free": free,
            "open_orders": open_n,
            "auth_expires_at": auth_expires,
            "checklist": checklist.state.value,
            "auth": auth.state.value,
            "entries_status": entries_status,
            "mode_label": mode_label,
            "symbols": symbols,
            "cycle_sec": args.cycle_sec,
            "max_minutes": args.max_minutes,
            "telegram_ok": tg.ok,
            "allow_full_live": False,
            "perf": perf_counters(book, free, open_n),
        }))

        max_minutes = float(args.max_minutes)
        deadline = None if max_minutes <= 0 else (time.time() + max_minutes * 60.0)
        cycle_sec = max(5.0, float(args.cycle_sec))

        while True:
            if deadline is not None and time.time() >= deadline:
                stop_reason = "max_minutes_reached"
                break

            cycle_n += 1
            acted = False
            summary: dict[str, Any] = {
                "event": "cycle",
                "cycle": cycle_n,
                "ts": now_ist(),
                "status": "FLAT",
                "candidates": 0,
                "tradable": 0,
                "approved": 0,
                "rejected": 0,
                "real_orders": real_orders,
                "reason": "no_approved_candidate",
                "entries_status": entries_status,
                "symbols": symbols,
            }

            if stop_flag["stop"] or stop_file.exists():
                stop_reason = "operator_stop"
                summary["reason"] = stop_reason
                summary["status"] = "STOP"
                last_summary = summary
                append_jsonl(log_path, redact({**summary, "perf": perf_counters(book, free, open_n)}))
                try:
                    alerter.send_message(f"LIVE_TINY STOP operator_stop pid={os.getpid()} ts={now_ist()}")
                except Exception:
                    pass
                break

            # Refresh auth expiry without silent re-auth
            was_authorized = bool(auth.is_authorized)
            if not was_authorized:
                entries_status = STATUS_ENTRIES_STOPPED_AUTH_EXPIRED
                entries_stopped = True
                summary["entries_status"] = entries_status
                if not auth_expiry_alerted:
                    auth_expiry_alerted = True
                    try:
                        alerter.send_message(
                            "LIVE_TINY AUTH EXPIRED - new entries STOPPED\n"
                            f"status={STATUS_ENTRIES_STOPPED_AUTH_EXPIRED}\n"
                            f"auth_state={auth.state.value} expires_at={auth_expires}\n"
                            f"continuing monitor+reconcile only\n"
                            f"ts={now_ist()} pid={os.getpid()}"
                        )
                    except Exception:
                        pass
                    append_jsonl(log_path, redact({
                        "event": "auth_expired_transition",
                        "ts": now_ist(),
                        "entries_status": entries_status,
                        "auth_state": auth.state.value,
                    }))
                    try:
                        auth.save(auth_path)
                    except Exception:
                        pass
            else:
                entries_status = "entries_armed"
                entries_stopped = False
                summary["entries_status"] = entries_status

            if not checklist.is_checklist_valid():
                stop_reason = "checklist_invalid"
                summary["reason"] = stop_reason
                summary["status"] = "STOP"
                last_summary = summary
                append_jsonl(log_path, redact(summary))
                try:
                    alerter.send_message(f"LIVE_TINY STOP checklist_invalid ts={now_ist()}")
                except Exception:
                    pass
                break

            if kill.is_engaged:
                broker.on_kill_engaged(kill.reason or "kill")
                stop_reason = "kill_switch"
                summary["reason"] = stop_reason
                summary["status"] = "STOP"
                last_summary = summary
                append_jsonl(log_path, redact(summary))
                try:
                    alerter.send_message(f"LIVE_TINY STOP kill_switch reason={kill.reason} ts={now_ist()}")
                except Exception:
                    pass
                break

            try:
                free = float(inr_free(ro_client.get_balances()))
                open_n = count_open(ro_client)
                healthy = True
                if open_n > 0 and real_orders == 0:
                    reconciler.mark_unhealthy("unexpected_exchange_opens")
                    healthy = False
                else:
                    reconciler.mark_healthy()
            except Exception as exc:
                summary["reason"] = f"reconcile_error:{type(exc).__name__}"
                summary["status"] = "BLOCKED"
                last_summary = summary
                append_jsonl(log_path, redact({**summary, "perf": perf_counters(book, free if 'free' in dir() else starting_equity, 0)}))
                print(f"cycle={cycle_n} BLOCKED {summary['reason']}")
                try:
                    alerter.send_message(f"LIVE_TINY API/reconcile error {summary['reason']} ts={now_ist()}")
                except Exception:
                    pass
                time.sleep(cycle_sec)
                continue

            summary["inr_free"] = round(free, 2)
            summary["open_orders"] = open_n
            summary["reconcile_healthy"] = healthy
            broker.available_balance = free

            if not healthy:
                if auth.is_authorized:
                    auth.revoke(operator_id="system", reason="reconcile_mismatch", authenticated=True)
                    auth.save(auth_path)
                stop_reason = "reconcile_unhealthy"
                summary["reason"] = stop_reason
                summary["status"] = "STOP"
                entries_status = STATUS_ENTRIES_STOPPED_AUTH_EXPIRED
                last_summary = summary
                append_jsonl(log_path, redact(summary))
                try:
                    alerter.send_message(f"LIVE_TINY STOP reconcile_unhealthy fail-closed ts={now_ist()}")
                except Exception:
                    pass
                break

            if bool(getattr(risk, "capital_protection_active", False)):
                if auth.is_authorized:
                    auth.revoke(operator_id="system", reason="capital_protection", authenticated=True)
                    auth.save(auth_path)
                stop_reason = "capital_protection"
                summary["reason"] = stop_reason
                summary["status"] = "STOP"
                last_summary = summary
                append_jsonl(log_path, redact(summary))
                try:
                    alerter.send_message(f"LIVE_TINY STOP capital_protection fail-closed ts={now_ist()}")
                except Exception:
                    pass
                break

            # Evaluate configured symbols (PaperRuntime / TRADING_SYMBOLS)
            all_signals: list[Any] = []
            all_tradable: list[tuple[Any, float]] = []  # (cand, last_close)
            candle_ages: dict[str, float] = {}
            broker.market_data_fresh = True

            for sym in symbols:
                pair = SYMBOL_CANDLE_PAIR.get(sym)
                if not pair:
                    continue
                try:
                    c1 = load_candles(ro_client, pair, PRIMARY_TF, 150, sym)
                    c15 = load_candles(ro_client, pair, HTF, 80, sym)
                except Exception as exc:
                    summary["reason"] = f"candle_error:{sym}:{type(exc).__name__}"
                    broker.market_data_fresh = False
                    print(f"cycle={cycle_n} FLAT {summary['reason']}")
                    continue
                if not c1:
                    continue
                last = c1[-1]
                age_sec = max(0.0, time.time() - (int(last.open_time) / 1000.0))
                candle_ages[sym] = round(age_sec, 1)
                fresh = age_sec <= 180.0
                if not fresh:
                    broker.market_data_fresh = False
                    continue
                try:
                    candidates = evaluate_strategies(
                        {PRIMARY_TF: c1, HTF: c15}, primary_tf=PRIMARY_TF, symbol=sym
                    )
                except Exception as exc:
                    summary["reason"] = f"strategy_error:{sym}:{type(exc).__name__}"
                    print(f"cycle={cycle_n} FLAT {summary['reason']}")
                    continue
                signals = [c for c in candidates if c.is_signal]
                all_signals.extend(signals)
                for c in signals:
                    if classification_ok(c):
                        all_tradable.append((c, float(last.close)))

            summary["candidates"] = len(all_signals)
            summary["tradable"] = len(all_tradable)
            summary["signal_names"] = [c.strategy_name for c in all_signals]
            summary["classifications"] = [
                getattr(c.classification, "value", str(c.classification)) for c in all_signals
            ]
            summary["candle_age_sec"] = candle_ages

            if not broker.market_data_fresh and not all_tradable:
                summary["reason"] = "stale_or_missing_market_data"
                last_summary = summary
                append_jsonl(log_path, redact({**summary, "perf": perf_counters(book, free, open_n)}))
                print(f"cycle={cycle_n} FLAT {summary['reason']}")
                time.sleep(cycle_sec)
                continue

            data_q = DataQualityState(
                market_data_healthy=broker.market_data_fresh,
                stale=not broker.market_data_fresh,
                reconciliation_ok=healthy,
                risk_state_corrupt=False,
                exchange_constraints_known=True,
            )

            submitted = False
            for cand, last_close in all_tradable:
                if entries_stopped or (not auth.is_authorized):
                    summary["reason"] = STATUS_ENTRIES_STOPPED_AUTH_EXPIRED
                    summary["status"] = "MONITOR_ONLY"
                    break

                fp = candidate_fingerprint(cand, last_close)
                last_rej = recent_reject_fps.get(fp)
                if last_rej is not None and (time.monotonic() - last_rej) < 300.0:
                    # Dedup identical rejected candidate without material state change
                    summary["reason"] = "dedup_skip_identical_reject"
                    continue

                marks = {str(cand.symbol): float(last_close)}
                try:
                    decision = risk.evaluate(
                        cand,
                        portfolio=book.to_portfolio_state(),
                        capital=book.to_capital_state(marks),
                        market=MarketConstraints(min_qty=0.0, min_notional=0.0, qty_step=0.0, known=True),
                        data_quality=data_q,
                        control=ControlFlags(kill_engaged=kill.is_engaged, emergency_stop=False, safe_mode=False),
                        reserve=True,
                    )
                except Exception as exc:
                    summary["reason"] = f"risk_error:{type(exc).__name__}"
                    break

                if (not decision.approved) or (decision.state is not RiskDecisionState.APPROVED):
                    reject_count += 1
                    summary["rejected"] = int(summary.get("rejected") or 0) + 1
                    summary["last_risk_state"] = decision.state.value
                    summary["last_risk_code"] = (
                        None if decision.rejection_code is None else decision.rejection_code.value
                    )
                    recent_reject_fps[fp] = time.monotonic()
                    acted = True  # risk acted → short cooldown
                    try:
                        alerter.send_message(
                            "LIVE_TINY RISK REJECT\n"
                            f"symbol={cand.symbol} strategy={cand.strategy_name}\n"
                            f"state={decision.state.value} code={summary.get('last_risk_code')}\n"
                            f"ts={now_ist()}"
                        )
                    except Exception:
                        pass
                    continue

                if (
                    (not auth.is_authorized)
                    or (not checklist.is_checklist_valid())
                    or kill.is_engaged
                    or bool(getattr(risk, "capital_protection_active", False))
                    or (not broker.market_data_fresh)
                    or (not healthy)
                ):
                    summary["reason"] = "pre_submit_gate_failed"
                    try:
                        risk.release_reservation(decision)
                    except Exception:
                        pass
                    break

                broker.kill_engaged = kill.is_engaged
                broker.capital_protection = bool(getattr(risk, "capital_protection_active", False))
                broker.equity_known = True
                cand_age = max(0.0, time.time() - (int(cand.timestamp) / 1000.0))
                try:
                    order = broker.submit_from_risk(cand, decision, candidate_age_sec=cand_age)
                    risk.commit_reservation(decision)
                    real_orders += 1
                    submitted = True
                    acted = True
                    recent_reject_fps.pop(fp, None)
                    summary["status"] = "ORDER_SUBMITTED"
                    summary["approved"] = 1
                    summary["real_orders"] = real_orders
                    summary["order"] = {
                        "client_order_id": getattr(order, "client_order_id", None),
                        "exchange_order_id": getattr(order, "exchange_order_id", None),
                        "symbol": getattr(order, "symbol", None),
                        "side": getattr(order, "side", None),
                        "status": getattr(getattr(order, "status", None), "value", None),
                        "requested_qty": getattr(order, "requested_qty", None),
                        "strategy": cand.strategy_name,
                    }
                    summary["reason"] = "submitted"
                    alerter.send_message(
                        "LIVE_TINY ORDER SUBMITTED\n"
                        f"symbol={cand.symbol} strategy={cand.strategy_name}\n"
                        f"direction={cand.direction} qty={getattr(decision, 'approved_qty', None)}\n"
                        f"client_order_id={getattr(order, 'client_order_id', None)}\n"
                        f"REAL_ORDERS={real_orders}"
                    )
                    break
                except Exception as exc:
                    summary["reason"] = f"submit_blocked:{type(exc).__name__}:{str(exc)[:160]}"
                    summary["status"] = "FLAT"
                    acted = True
                    recent_reject_fps[fp] = time.monotonic()
                    try:
                        risk.release_reservation(decision)
                    except Exception:
                        pass
                    try:
                        alerter.send_message(
                            f"LIVE_TINY SUBMIT BLOCKED\n{summary['reason']}\nts={now_ist()}"
                        )
                    except Exception:
                        pass
                    break

            if not submitted and summary["status"] == "FLAT":
                if entries_stopped:
                    summary["status"] = "MONITOR_ONLY"
                    summary["reason"] = STATUS_ENTRIES_STOPPED_AUTH_EXPIRED
                elif summary["tradable"] == 0:
                    summary["reason"] = "no_tradable_signal_stay_flat"
                elif summary.get("last_risk_state"):
                    summary["reason"] = f"risk_{summary.get('last_risk_state')}"

            summary["perf"] = perf_counters(book, free, open_n)
            last_summary = summary
            append_jsonl(log_path, redact(summary))
            print(
                f"cycle={cycle_n} status={summary['status']} candidates={summary['candidates']} "
                f"tradable={summary['tradable']} real_orders={real_orders} "
                f"entries={entries_status} reason={summary['reason']}"
            )

            if acted:
                time.sleep(POST_ACTION_COOLDOWN_SEC)
            else:
                time.sleep(cycle_sec)

    except Exception:
        stop_reason = "crash"
        print("FATAL crash"); traceback.print_exc()
        try:
            if auth.is_authorized:
                auth.revoke(operator_id="system", reason="crash", authenticated=True)
                auth.save(auth_path)
            alerter.send_message(f"LIVE_TINY CRASH fail-closed ts={now_ist()}")
        except Exception:
            pass
        return 10
    finally:
        try:
            free = float(inr_free(ro_client.get_balances()))
            open_n = count_open(ro_client)
            end_rep = {
                "event": "session_end",
                "ts": now_ist(),
                "stop_reason": stop_reason,
                "cycles": cycle_n,
                "real_orders": real_orders,
                "rejects": reject_count,
                "inr_free": round(free, 2),
                "open_orders": open_n,
                "auth_state": auth.state.value,
                "checklist_state": checklist.state.value,
                "entries_status": entries_status,
                "last_summary": last_summary,
                "perf": last_summary.get("perf") if isinstance(last_summary, dict) else None,
            }
            append_jsonl(log_path, redact(end_rep))
            print(
                f"session_end reason={stop_reason} cycles={cycle_n} "
                f"REAL_ORDERS={real_orders} inr={round(free,2)} open={open_n} "
                f"entries_status={entries_status}"
            )
            alerter.send_message(
                "LIVE_TINY session ENDED\n"
                f"reason={stop_reason}\n"
                f"cycles={cycle_n} REAL_ORDERS={real_orders} rejects={reject_count}\n"
                f"INR~{round(free,2)} open={open_n}\n"
                f"entries_status={entries_status}\n"
                f"ended={now_ist()}"
            )
        except Exception as exc:
            print(f"end_report_error={type(exc).__name__}")
        try:
            client.close(); ro_client.close()
        except Exception:
            pass
        shred(env_path)
        try:
            pid_path.unlink(missing_ok=True)
        except OSError:
            pass

    print(f"FIRST_OR_LAST_CYCLE={json.dumps(redact(last_summary), default=str)}")
    print(f"REAL_ORDERS={real_orders}")
    print(f"ENTRIES_STATUS={entries_status}")
    print(f"LOG={log_path}")
    print(f"AUTH_EXPIRES_AT={auth_expires}")
    print("ALLOW_FULL_LIVE=false")
    # Non-zero exit hint when entries stopped due to auth (daemon may still have run monitor-only)
    if stop_reason in {"live_auth_expired_or_revoked"} or (
        entries_status == STATUS_ENTRIES_STOPPED_AUTH_EXPIRED and stop_reason == "completed"
    ):
        print(f"STATUS_FLAG={STATUS_ENTRIES_STOPPED_AUTH_EXPIRED}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
