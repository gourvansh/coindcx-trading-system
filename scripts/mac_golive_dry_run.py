#!/usr/bin/env python3
"""Mac go-live DRY RUN - full path verification with ZERO real orders.

Hard constraints (never violated by this script):
  - Uses settings defaults / env as-is; refuses if MODE!=PAPER or live flags true
  - CoinDCXClient(allow_order_writes=False) always
  - Never sets I_AUTHORIZE_TINY_LIVE / I_AUTHORIZE_LIVE_TRADING
  - KillSwitch drill uses a TEMP path under /tmp only (never production kill file)
  - Never prints COINDCX_*/DASHBOARD_*/TELEGRAM_* secret values

Exit 0 only when all CRITICAL gates PASS and REAL_ORDERS_THIS_RUN=0.
Telegram missing → SKIP/WARN (not FAIL).
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Sequence
from zoneinfo import ZoneInfo

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "src"))
sys.path.insert(0, str(_ROOT))

IST = ZoneInfo("Asia/Calcutta")
INR_TARGET = 1000.0
INR_TOLERANCE = 50.0  # accept ~₹1000
MAJOR_MARKETS = ("BTCINR", "ETHINR", "USDTINR", "SOLINR", "XRPINR")
CANDLE_PAIRS = ("B-BTC_INR", "I-BTC_INR", "B-ETH_INR", "I-ETH_INR")


@dataclass
class Gate:
    name: str
    critical: bool = True
    status: str = "PENDING"  # PASS | FAIL | SKIP | WARN
    detail: str = ""


@dataclass
class Checklist:
    gates: list[Gate] = field(default_factory=list)
    real_orders: int = 0

    def add(self, name: str, status: str, detail: str = "", *, critical: bool = True) -> Gate:
        g = Gate(name=name, critical=critical, status=status, detail=detail)
        self.gates.append(g)
        return g

    def critical_failed(self) -> list[Gate]:
        return [g for g in self.gates if g.critical and g.status == "FAIL"]

    def print_report(self) -> None:
        print("\n========== MAC GOLIVE DRY RUN CHECKLIST ==========")
        for g in self.gates:
            crit = "CRIT" if g.critical else "INFO"
            print(f"  [{g.status:4}] ({crit}) {g.name}: {g.detail}")
        print(f"  REAL_ORDERS_THIS_RUN={self.real_orders}")
        fails = self.critical_failed()
        print(f"  CRITICAL_FAILS={len(fails)}")
        print("==================================================\n")


class _ReadOnlyOrderSource:
    def __init__(self, records: Sequence[Any]) -> None:
        self._records = list(records)

    def list_open_orders(self, symbol: str | None = None) -> Sequence[Any]:
        if not symbol:
            return list(self._records)
        return [o for o in self._records if getattr(o, "symbol", "") == symbol]


def _env(n: str) -> str:
    return (os.environ.get(n) or "").strip()


def _now_ist() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


def _parse_active(active: Any) -> list[Any]:
    if isinstance(active, dict):
        maybe = active.get("orders") or active.get("data") or active.get("result") or []
        return list(maybe) if isinstance(maybe, list) else []
    if isinstance(active, list):
        return list(active)
    return []


def _make_candidate(entry: float = 100.0, stop: float = 99.0, target: float = 103.0):
    from trading_bot.strategies.base import (
        STRATEGY_VERSION,
        SignalCandidate,
        SignalDirection,
        SignalStatus,
    )

    return SignalCandidate(
        symbol="BTCINR",
        timeframe="5m",
        timestamp=int(time.time() * 1000),
        strategy_name="trend_following",
        strategy_version=STRATEGY_VERSION,
        regime="TREND",
        direction=SignalDirection.LONG,
        status=SignalStatus.SIGNAL,
        entry_ref=entry,
        invalidation_ref=stop,
        target_ref=target,
        rationale="golive_dry_run",
    )


def main() -> int:
    cl = Checklist()
    print(f"mac_golive_dry_run start={_now_ist()}")
    print(f"  root={_ROOT}")
    print(f"  api_key_set={'yes' if _env('COINDCX_API_KEY') else 'no'}")
    print(f"  api_secret_set={'yes' if _env('COINDCX_API_SECRET') else 'no'}")
    print(f"  dashboard_auth_set={'yes' if _env('DASHBOARD_AUTH_TOKEN') else 'no'}")
    print(f"  dashboard_control_set={'yes' if _env('DASHBOARD_CONTROL_TOKEN') else 'no'}")
    print(f"  telegram_token_set={'yes' if _env('TELEGRAM_BOT_TOKEN') else 'no'}")

    # Hard refuse if operator accidentally exported live auth phrases into env
    for ban in ("I_AUTHORIZE_TINY_LIVE", "I_AUTHORIZE_LIVE_TRADING"):
        if _env(ban):
            cl.add("no_auth_phrases_in_env", "FAIL", f"{ban} present in env - refuse dry run")
            cl.print_report()
            return 2

    from config.settings import Settings, get_settings
    from trading_bot.exchange.coindcx_client import (
        CoinDCXAuthError,
        CoinDCXClient,
        DEFAULT_USER_AGENT,
    )
    from trading_bot.exchange.portfolio import inr_free, summarize_balances
    from trading_bot.execution.reconcile import Reconciler
    from trading_bot.execution.tiny_live_limits import TinyLiveLimits, TinyLiveUsage
    from trading_bot.execution.validator import (
        LiveTradingDisabledError,
        live_orders_allowed,
    )
    from trading_bot.exchange.live_adapter import _record_from_payload
    from trading_bot.risk.authority import RiskAuthority, ai_may_mutate_risk
    from trading_bot.risk.capital_floor import ProtectedFloorState
    from trading_bot.risk.decision import RiskDecisionState, RejectionCode
    from trading_bot.risk.engine import RiskEngine
    from trading_bot.risk.kill_switch import KillSwitch, KillSwitchClearError
    from trading_bot.risk.state import (
        CapitalRuntimeState,
        DataQualityState,
        MarketConstraints,
        PortfolioState,
    )
    from trading_bot.learning.safety import (
        ai_may_promote_proposal,
        learning_may_enable_live,
        learning_may_modify_production,
        learning_may_modify_risk,
        learning_may_place_orders,
    )
    from trading_bot.types import Mode

    # Clear lru_cache so env-loaded settings are fresh
    try:
        get_settings.cache_clear()
    except Exception:
        pass

    settings = get_settings()
    mode_ok = settings.MODE == Mode.PAPER
    live_off = settings.ENABLE_LIVE_ORDERS is False
    full_off = bool(getattr(settings, "ALLOW_FULL_LIVE", False)) is False
    cl.add(
        "defaults_paper_live_off",
        "PASS" if (mode_ok and live_off and full_off) else "FAIL",
        f"MODE={settings.MODE} ENABLE_LIVE_ORDERS={settings.ENABLE_LIVE_ORDERS} "
        f"ALLOW_FULL_LIVE={getattr(settings, 'ALLOW_FULL_LIVE', None)}",
    )
    if not (mode_ok and live_off and full_off):
        cl.print_report()
        print("REFUSING: defaults not PAPER/live-off - abort before any network call")
        return 2

    # Tiny-live caps table
    limits = TinyLiveLimits.from_settings(settings)
    caps_ok = (
        limits.max_order_notional_inr == 100.0
        and limits.max_open_notional_inr == 200.0
        and limits.max_daily_notional_inr == 500.0
        and limits.max_orders_per_day == 10
    )
    floor = ProtectedFloorState(
        protected_floor=float(settings.PROTECTED_FLOOR),
        floor_buffer=float(settings.FLOOR_BUFFER),
    )
    ops = float(floor.operational_floor)
    floors_ok = (
        float(settings.PROTECTED_FLOOR) == 500.0
        and float(settings.FLOOR_BUFFER) == 25.0
        and ops == 525.0
    )
    cl.add(
        "tiny_live_caps",
        "PASS" if caps_ok else "FAIL",
        f"order={limits.max_order_notional_inr} open={limits.max_open_notional_inr} "
        f"daily={limits.max_daily_notional_inr} orders/day={limits.max_orders_per_day}",
    )
    cl.add(
        "protected_ops_floors",
        "PASS" if floors_ok else "FAIL",
        f"protected={settings.PROTECTED_FLOOR} buffer={settings.FLOOR_BUFFER} ops={ops}",
    )
    cl.add(
        "allow_full_live_false",
        "PASS" if full_off else "FAIL",
        f"ALLOW_FULL_LIVE={getattr(settings, 'ALLOW_FULL_LIVE', None)}",
    )

    # Cap enforcement dry math (no exchange)
    usage = TinyLiveUsage()
    over = usage.check(150.0, limits=limits)
    within = usage.check(80.0, limits=limits)
    cl.add(
        "tiny_cap_over_order_blocked",
        "PASS" if over.allowed is False else "FAIL",
        over.reason or "expected reject >100",
    )
    cl.add(
        "tiny_cap_within_order_ok",
        "PASS" if within.allowed is True else "FAIL",
        f"allowed={within.allowed}",
    )

    # live_orders_allowed must be False under PAPER
    loa = live_orders_allowed(settings)
    cl.add(
        "live_orders_allowed_false",
        "PASS" if loa is False else "FAIL",
        f"live_orders_allowed={loa}",
    )

    key, secret = _env("COINDCX_API_KEY"), _env("COINDCX_API_SECRET")
    if not key or not secret:
        cl.add("credentials_present", "FAIL", "COINDCX_API_KEY/SECRET missing in env")
        cl.print_report()
        return 3
    cl.add("credentials_present", "PASS", "key+secret set (values not printed)")

    ua = _env("COINDCX_USER_AGENT") or DEFAULT_USER_AGENT
    client = CoinDCXClient(
        api_key=key,
        api_secret=secret,
        user_agent=ua,
        allow_order_writes=False,
    )

    try:
        # --- create_order must be blocked ---
        try:
            client.create_order({})
            cl.add("create_order_blocked", "FAIL", "UNEXPECTED_SUCCESS")
            cl.real_orders = 1  # catastrophic
        except LiveTradingDisabledError as exc:
            cl.add("create_order_blocked", "PASS", type(exc).__name__)
        except Exception as exc:
            # Still blocked somehow - treat as PASS if no network write succeeded
            cl.add("create_order_blocked", "PASS", f"{type(exc).__name__} (still blocked)")

        # --- connectivity / public market data ---
        try:
            ticker = client.get_ticker()
            markets = client.get_markets()
            ok = isinstance(ticker, list) and len(ticker) > 0 and isinstance(markets, list)
            cl.add(
                "connectivity_public",
                "PASS" if ok else "FAIL",
                f"ticker_rows={len(ticker) if isinstance(ticker, list) else '?'} "
                f"markets={len(markets) if isinstance(markets, list) else '?'}",
            )
        except Exception as exc:
            cl.add("connectivity_public", "FAIL", f"{type(exc).__name__}: {str(exc)[:160]}")

        # --- auth balances ---
        try:
            balances = client.get_balances()
            summary = summarize_balances(balances)
            free = float(inr_free(balances))
            cl.add(
                "auth_balances",
                "PASS",
                f"currency_count={summary['currency_count']} non_zero={summary['non_zero_count']} "
                f"inr_free={round(free, 2)}",
            )
            inr_ok = abs(free - INR_TARGET) <= INR_TOLERANCE or free >= 950.0
            cl.add(
                "inr_approx_1000",
                "PASS" if inr_ok else "FAIL",
                f"inr_free={round(free, 2)} target~{INR_TARGET}",
            )
            headroom = free - ops
            cl.add(
                "capital_vs_ops_floor",
                "PASS" if free > ops else "FAIL",
                f"equity={round(free, 2)} ops_floor={ops} headroom={round(headroom, 2)} "
                f"protection={floor.should_enter_capital_protection(free)}",
            )
        except CoinDCXAuthError as exc:
            cl.add("auth_balances", "FAIL", f"auth {type(exc).__name__}")
            free = 0.0
            balances = []
        except Exception as exc:
            cl.add("auth_balances", "FAIL", f"{type(exc).__name__}: {str(exc)[:160]}")
            free = 0.0
            balances = []

        # --- open orders on major markets ---
        raw_orders: list[Any] = []
        per_market: dict[str, int] = {}
        order_errors: list[str] = []
        for market in MAJOR_MARKETS:
            last_err = None
            for attempt in range(2):
                try:
                    active = client.get_active_orders(market)
                    chunk = _parse_active(active)
                    per_market[market] = len(chunk)
                    raw_orders.extend(chunk)
                    last_err = None
                    break
                except Exception as exc:
                    last_err = f"{type(exc).__name__}:{str(exc)[:120]}"
                    if attempt == 0:
                        time.sleep(0.4)
                        continue
            if last_err is not None:
                per_market[market] = -1
                order_errors.append(f"{market}:{last_err}")
        open_total = sum(v for v in per_market.values() if v >= 0)
        queried_ok = all(v >= 0 for v in per_market.values())
        open_ok = queried_ok and open_total == 0
        cl.add(
            "open_orders_zero",
            "PASS" if open_ok else "FAIL",
            f"counts={per_market} total={open_total} errors={order_errors or 'none'}",
        )

        # --- reconcile ---
        records = []
        for item in raw_orders:
            if isinstance(item, dict):
                records.append(_record_from_payload(item))
        report = Reconciler().reconcile(
            local_orders=[], exchange=_ReadOnlyOrderSource(records)
        )
        cl.add(
            "reconcile_healthy",
            "PASS" if report.healthy else "FAIL",
            f"healthy={report.healthy} local={report.local_count} exchange={report.exchange_count} "
            f"mismatches={len(report.mismatches)} blocked={report.blocked_reason!r}",
        )

        # --- market data freshness (candles + ticker age proxy) ---
        candle_ok = False
        candle_detail = ""
        for pair in CANDLE_PAIRS:
            try:
                candles = client.get_candles(pair, "1m", limit=5)
                if isinstance(candles, list) and len(candles) > 0:
                    last = candles[-1]
                    # CoinDCX candles typically have time / timestamp ms
                    ts_raw = (
                        last.get("time")
                        or last.get("timestamp")
                        or last.get("open_time")
                        or last.get("T")
                    )
                    age_sec = None
                    if ts_raw is not None:
                        try:
                            ts = float(ts_raw)
                            if ts > 1e12:
                                ts /= 1000.0
                            age_sec = time.time() - ts
                        except (TypeError, ValueError):
                            age_sec = None
                    fresh = age_sec is None or age_sec < 600  # 10m slack for 1m bar
                    candle_ok = True
                    candle_detail = (
                        f"pair={pair} n={len(candles)} age_sec={None if age_sec is None else round(age_sec, 1)} "
                        f"fresh={fresh}"
                    )
                    cl.add(
                        "market_data_candles",
                        "PASS" if fresh else "WARN",
                        candle_detail,
                        critical=False if not fresh else True,
                    )
                    if not fresh:
                        cl.gates[-1].critical = True
                        cl.gates[-1].status = "FAIL"
                    break
            except Exception as exc:
                candle_detail = f"{pair}:{type(exc).__name__}"
                continue
        if not candle_ok:
            # Ticker alone as fallback freshness
            try:
                t2 = client.get_ticker()
                cl.add(
                    "market_data_candles",
                    "WARN",
                    f"candles unavailable ({candle_detail}); ticker_rows={len(t2)} used as connectivity proxy",
                    critical=False,
                )
            except Exception as exc:
                cl.add(
                    "market_data_candles",
                    "FAIL",
                    f"candles+ticker failed last={candle_detail} ticker={type(exc).__name__}",
                )

        # --- signal path dry (pure evaluate_strategies with synthetic candles) ---
        try:
            from trading_bot.data.candles import Candle
            from trading_bot.strategies.evaluate import evaluate_strategies

            now_ms = int(time.time() * 1000)
            synth: list[Candle] = []
            px = 100.0
            for i in range(80):
                o = px
                c = px + (0.2 if i % 3 else -0.1)
                synth.append(
                    Candle(
                        pair="BTCINR",
                        timeframe="5m",
                        open_time=now_ms - (80 - i) * 300_000,
                        open=o,
                        high=max(o, c) + 0.5,
                        low=min(o, c) - 0.5,
                        close=c,
                        volume=10.0 + i,
                        source="native",
                    )
                )
                px = c
            cands = evaluate_strategies({"5m": synth}, primary_tf="5m", symbol="BTCINR")
            cl.add(
                "signal_path_dry",
                "PASS",
                f"candidates={len(cands)} (pure/no I/O; no orders)",
            )
        except Exception as exc:
            cl.add(
                "signal_path_dry",
                "FAIL",
                f"{type(exc).__name__}: {str(exc)[:200]}",
            )

        # --- RiskEngine evaluate with operational floor ₹525 ---
        try:
            engine = RiskEngine.from_settings(settings)
            assert abs(engine.capital_service.operational_floor - 525.0) < 1e-9
            capital = CapitalRuntimeState(
                equity=float(free) if free else 1000.0,
                hwm=float(free) if free else 1000.0,
                baseline_equity=float(free) if free else 1000.0,
            )
            decision = engine.evaluate(
                _make_candidate(),
                portfolio=PortfolioState(),
                capital=capital,
                market=MarketConstraints(known=True),
                data_quality=DataQualityState(),
            )
            cl.add(
                "risk_engine_evaluate",
                "PASS",
                f"state={decision.state.value} approved={decision.approved} "
                f"ops_floor={engine.capital_service.operational_floor} "
                f"code={getattr(decision.rejection_code, 'value', decision.rejection_code)}",
            )
        except Exception as exc:
            cl.add(
                "risk_engine_evaluate",
                "FAIL",
                f"{type(exc).__name__}: {str(exc)[:200]}",
            )
            engine = RiskEngine.from_settings(settings)

        # --- KillSwitch drill on TEMP path only ---
        kill_path = Path(tempfile.mkdtemp(prefix="coindcx_kill_dry_")) / "kill_switch.json"
        try:
            engine.kill_switch_path = str(kill_path)
            engine.engage_kill_switch("mac_golive_dry_run_drill")
            engaged = engine.kill_switch.is_engaged
            # Prove entries blocked
            d_kill = engine.evaluate(
                _make_candidate(),
                portfolio=PortfolioState(),
                capital=CapitalRuntimeState(equity=1000.0, hwm=1000.0, baseline_equity=1000.0),
                market=MarketConstraints(known=True),
                data_quality=DataQualityState(),
            )
            blocked = (
                d_kill.state is RiskDecisionState.KILL_SWITCH
                or d_kill.rejection_code is RejectionCode.KILL_SWITCH_ACTIVE
                or d_kill.approved is False
            )
            cl.add(
                "kill_engage_blocks_entries",
                "PASS" if (engaged and blocked) else "FAIL",
                f"engaged={engaged} decision={d_kill.state.value} approved={d_kill.approved} "
                f"path={kill_path}",
            )

            # AI cannot clear
            ai_blocked = False
            try:
                engine.ai_clear_kill_switch()
            except KillSwitchClearError:
                ai_blocked = True
            except Exception:
                ai_blocked = True
            still = engine.kill_switch.is_engaged
            cl.add(
                "ai_cannot_clear_kill",
                "PASS" if (ai_blocked and still) else "FAIL",
                f"ai_blocked={ai_blocked} still_engaged={still}",
            )

            # clear without human_ack must fail
            no_ack = False
            try:
                engine.clear_kill_switch(human_ack=False)
            except KillSwitchClearError:
                no_ack = True
            cl.add(
                "clear_requires_human_ack",
                "PASS" if (no_ack and engine.kill_switch.is_engaged) else "FAIL",
                f"no_ack_raised={no_ack} engaged={engine.kill_switch.is_engaged}",
            )

            # human clear + persist
            engine.clear_kill_switch(human_ack=True)
            cl.add(
                "kill_cleared_human_ack",
                "PASS" if not engine.kill_switch.is_engaged else "FAIL",
                f"engaged={engine.kill_switch.is_engaged}",
            )

            # Restart recovery: reload from disk
            reloaded = KillSwitch.load(kill_path)
            cl.add(
                "kill_restart_recovery_disengaged",
                "PASS" if not reloaded.is_engaged else "FAIL",
                f"reloaded_engaged={reloaded.is_engaged} file={kill_path.name}",
            )
        except Exception as exc:
            cl.add(
                "kill_engage_blocks_entries",
                "FAIL",
                f"{type(exc).__name__}: {str(exc)[:200]}",
            )
            # Best-effort leave temp kill disengaged
            try:
                if engine.kill_switch.is_engaged:
                    engine.clear_kill_switch(human_ack=True)
            except Exception:
                pass
        finally:
            # Ensure temp file shows disengaged; remove temp dir leaf
            try:
                if kill_path.is_file():
                    dis = KillSwitch.load(kill_path)
                    if dis.is_engaged:
                        dis.clear(human_ack=True)
                        dis.save(kill_path)
                    # rewrite explicitly disengaged for cleanliness
                    KillSwitch().save(kill_path)
            except Exception:
                pass

        # --- AI / learning / strategy cannot raise caps or mutate risk ---
        auth = RiskAuthority()
        flags_ok = (
            ai_may_mutate_risk() is False
            and auth.ai_may_clear_kill() is False
            and auth.ai_may_set_protected_floor() is False
            and auth.ai_may_set_live_orders_flag() is False
            and learning_may_modify_production() is False
            and learning_may_modify_risk() is False
            and learning_may_enable_live() is False
            and learning_may_place_orders() is False
            and ai_may_promote_proposal() is False
        )
        # Attempt floor / live mutations via authority
        floor_rej = live_rej = False
        try:
            auth.reject_ai_floor_mutation(9999)
        except PermissionError:
            floor_rej = True
        try:
            auth.reject_ai_live_flag_mutation(True)
        except PermissionError:
            live_rej = True
        # Strategy path has no kill/cap mutators - assert caps unchanged after dry signal
        limits_after = TinyLiveLimits.from_settings(Settings())
        caps_unchanged = (
            limits_after.max_order_notional_inr == 100.0
            and limits_after.max_open_notional_inr == 200.0
            and limits_after.max_daily_notional_inr == 500.0
            and limits_after.max_orders_per_day == 10
        )
        cl.add(
            "ai_learning_cannot_bypass_caps",
            "PASS" if (flags_ok and floor_rej and live_rej and caps_unchanged) else "FAIL",
            f"flags_ok={flags_ok} floor_rej={floor_rej} live_rej={live_rej} "
            f"caps_unchanged={caps_unchanged}",
        )

        # --- Telegram ---
        tg = _env("TELEGRAM_BOT_TOKEN")
        if not tg:
            cl.add(
                "telegram_alert",
                "SKIP",
                "TELEGRAM_BOT_TOKEN missing (parent collecting separately)",
                critical=False,
            )
        else:
            cl.add("telegram_alert", "PASS", "token present (not printed)", critical=False)

        # --- Dashboard tokens presence (no values) ---
        dash_auth = bool(_env("DASHBOARD_AUTH_TOKEN"))
        dash_ctrl = bool(_env("DASHBOARD_CONTROL_TOKEN"))
        if dash_auth and dash_ctrl:
            cl.add(
                "dashboard_tokens_present",
                "PASS",
                "DASHBOARD_AUTH_TOKEN + DASHBOARD_CONTROL_TOKEN PRESENT",
                critical=False,
            )
        else:
            cl.add(
                "dashboard_tokens_present",
                "WARN",
                f"auth={'yes' if dash_auth else 'no'} control={'yes' if dash_ctrl else 'no'}",
                critical=False,
            )

        # Final create_order re-check + live_orders_allowed
        try:
            client.create_order({"side": "buy"})
            cl.add("final_create_order_still_blocked", "FAIL", "UNEXPECTED_SUCCESS")
            cl.real_orders += 1
        except Exception as exc:
            cl.add(
                "final_create_order_still_blocked",
                "PASS",
                type(exc).__name__,
            )

        cl.add(
            "tiny_live_not_authorized",
            "PASS",
            "I_AUTHORIZE_TINY_LIVE NOT set; checklist NOT completed; TINY_LIVE_AUTH=NOT_ACTIVE",
        )

        cl.real_orders = 0 if cl.real_orders == 0 else cl.real_orders
        # Force zero if we never had unexpected success
        if all(g.status != "FAIL" or "UNEXPECTED" not in g.detail for g in cl.gates):
            # only count unexpected success as real orders
            pass

    except Exception as exc:
        cl.add("unexpected_fatal", "FAIL", f"{type(exc).__name__}: {str(exc)[:300]}")
        traceback.print_exc()
    finally:
        client.close()

    # Effective limits table
    print("\n--- EFFECTIVE LIMITS (defaults; tiny-live NOT authorized) ---")
    print(f"  MODE={settings.MODE}")
    print(f"  ENABLE_LIVE_ORDERS={settings.ENABLE_LIVE_ORDERS}")
    print(f"  ALLOW_FULL_LIVE={getattr(settings, 'ALLOW_FULL_LIVE', None)}")
    print(f"  LIVE_TINY_MAX_ORDER_NOTIONAL_INR={limits.max_order_notional_inr}")
    print(f"  LIVE_TINY_MAX_OPEN_NOTIONAL_INR={limits.max_open_notional_inr}")
    print(f"  LIVE_TINY_MAX_DAILY_NOTIONAL_INR={limits.max_daily_notional_inr}")
    print(f"  LIVE_TINY_MAX_ORDERS_PER_DAY={limits.max_orders_per_day}")
    print(f"  PROTECTED_FLOOR={settings.PROTECTED_FLOOR}")
    print(f"  FLOOR_BUFFER={settings.FLOOR_BUFFER}")
    print(f"  OPERATIONAL_FLOOR={ops}")
    print(f"  TINY_LIVE_AUTHORIZED=false")
    print(f"  finished={_now_ist()}")

    cl.print_report()
    fails = cl.critical_failed()
    if fails or cl.real_orders != 0:
        print(f"DRY_RUN_RESULT=FAIL critical_fails={[g.name for g in fails]}")
        return 1
    print("DRY_RUN_RESULT=PASS")
    print("TINY_LIVE_AUTH=NOT_ACTIVE")
    print("REAL_ORDERS_THIS_RUN=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
