"""Dashboard state aggregator - reads authoritative backends only (Phase 10).

Never recalculates risk decisions, position sizes, or strategy scores.
Unknown / missing backends → STATE_UNVERIFIED / failure alerts; never default healthy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Mapping, Sequence

from trading_bot.dashboard.secrets import redact_mapping
from trading_bot.types import Mode


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


AlertCode = str


@dataclass(slots=True)
class MarketPairSnapshot:
    """Operator-supplied or runtime-supplied market freshness row (no fabrication)."""

    symbol: str
    last_price: float | None = None
    last_candle_ts: int | None = None
    last_md_update_ts: float | None = None
    timeframe: str | None = None
    stale: bool | None = None
    source: str | None = None


@dataclass(slots=True)
class SignalSnapshot:
    symbol: str
    status: str
    classification: str | None = None
    strategy: str | None = None
    score: float | None = None
    reason: str | None = None
    direction: str | None = None
    rejected: bool = False
    candle_ts: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class DashboardBackends:
    """Injectable authoritative backends (fakes OK for unit tests)."""

    settings: Any = None
    fsm: Any = None
    risk_engine: Any = None
    runtime: Any = None  # PaperRuntime-like
    audit: Any = None
    market_feed: Callable[[], Sequence[MarketPairSnapshot]] | None = None
    signals_feed: Callable[[], Sequence[SignalSnapshot]] | None = None
    # Failure injection
    db_ok: bool | None = True
    risk_engine_ok: bool | None = True
    paper_broker_ok: bool | None = True
    reconciliation_ok: bool | None = True
    advisory_service: Any = None  # Phase 11 AdvisoryService (read-only)


@dataclass(slots=True)
class StateAggregator:
    backends: DashboardBackends

    def _mode(self) -> str:
        s = self.backends.settings
        if s is None:
            return "UNKNOWN"
        mode = getattr(s, "MODE", Mode.PAPER)
        return mode.value if hasattr(mode, "value") else str(mode)

    def _live_lock(self) -> bool:
        s = self.backends.settings
        if s is None:
            return False
        return bool(getattr(s, "ENABLE_LIVE_ORDERS", False))

    def _kill(self) -> Any | None:
        re = self.backends.risk_engine
        if re is not None:
            return getattr(re, "kill_switch", None)
        fsm = self.backends.fsm
        if fsm is not None:
            return getattr(fsm, "kill_switch", None)
        rt = self.backends.runtime
        if rt is not None and getattr(rt, "risk_engine", None) is not None:
            return rt.risk_engine.kill_switch
        return None

    def alerts(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        ks = self._kill()
        if ks is not None and bool(getattr(ks, "is_engaged", False)):
            out.append(
                {
                    "code": "KILL_SWITCH",
                    "severity": "CRITICAL",
                    "message": f"Kill switch engaged: {getattr(ks, 'reason', None)}",
                }
            )
        re = self.backends.risk_engine
        if re is not None and bool(getattr(re, "capital_protection_active", False)):
            out.append(
                {
                    "code": "CAPITAL_PROTECTION",
                    "severity": "CRITICAL",
                    "message": "Capital protection active - manual resume only",
                }
            )
        if self.backends.db_ok is False:
            out.append(
                {
                    "code": "DATABASE_FAILURE",
                    "severity": "CRITICAL",
                    "message": "Database health check failed",
                }
            )
        if self.backends.risk_engine_ok is False or (
            self.backends.risk_engine is None and self.backends.runtime is None
        ):
            # Only flag RISK_ENGINE_FAILURE when explicitly marked down; missing
            # in standalone dashboard status is surfaced as unverified instead.
            if self.backends.risk_engine_ok is False:
                out.append(
                    {
                        "code": "RISK_ENGINE_FAILURE",
                        "severity": "CRITICAL",
                        "message": "RiskEngine unavailable",
                    }
                )
        if self.backends.paper_broker_ok is False:
            out.append(
                {
                    "code": "PAPER_BROKER_FAILURE",
                    "severity": "CRITICAL",
                    "message": "PaperBroker health check failed",
                }
            )
        if self.backends.reconciliation_ok is False:
            out.append(
                {
                    "code": "RECONCILIATION_FAILURE",
                    "severity": "CRITICAL",
                    "message": "Reconciliation failure - trading blocked",
                }
            )
        rt = self.backends.runtime
        if rt is not None:
            health = {}
            try:
                health = rt.health()
            except Exception:  # noqa: BLE001
                out.append(
                    {
                        "code": "PAPER_BROKER_FAILURE",
                        "severity": "CRITICAL",
                        "message": "Paper runtime health() failed",
                    }
                )
            if health.get("corrupt"):
                out.append(
                    {
                        "code": "RECONCILIATION_FAILURE",
                        "severity": "CRITICAL",
                        "message": "Paper state corrupt / fail-closed",
                    }
                )
            wd = health.get("watchdog") or {}
            reasons = list(wd.get("reasons") or [])
            if any("stale" in str(r).lower() or "data" in str(r).lower() for r in reasons):
                out.append(
                    {
                        "code": "DATA_STALE",
                        "severity": "WARNING",
                        "message": f"Watchdog: {', '.join(reasons)}",
                    }
                )
            if any("fail" in str(r).lower() for r in reasons):
                out.append(
                    {
                        "code": "REPEATED_FAILURES",
                        "severity": "WARNING",
                        "message": f"Watchdog failures: {', '.join(reasons)}",
                    }
                )
        # Market stale from feed
        for row in self._market_rows():
            if row.stale is True:
                out.append(
                    {
                        "code": "DATA_STALE",
                        "severity": "WARNING",
                        "message": f"Stale market data: {row.symbol}",
                        "symbol": row.symbol,
                    }
                )
                break
        return out

    def system_status(self) -> dict[str, Any]:
        verified_parts: dict[str, bool] = {}
        fsm = self.backends.fsm
        rt = self.backends.runtime
        re = self.backends.risk_engine
        ks = self._kill()

        fsm_state = None
        if fsm is not None:
            fsm_state = getattr(getattr(fsm, "state", None), "value", None) or str(
                getattr(fsm, "state", None)
            )
            verified_parts["fsm"] = True
        elif rt is not None:
            try:
                fsm_state = rt.health().get("fsm")
                verified_parts["fsm"] = True
            except Exception:  # noqa: BLE001
                verified_parts["fsm"] = False
        else:
            verified_parts["fsm"] = False

        kill_snap = None
        if ks is not None:
            kill_snap = ks.to_dict()
            verified_parts["kill_switch"] = True
        else:
            verified_parts["kill_switch"] = False

        runtime_health = None
        if rt is not None:
            try:
                runtime_health = rt.health()
                verified_parts["runtime"] = True
            except Exception as exc:  # noqa: BLE001
                runtime_health = {"error": type(exc).__name__}
                verified_parts["runtime"] = False
        else:
            verified_parts["runtime"] = False

        paper_broker = None
        if rt is not None and getattr(rt, "broker", None) is not None:
            paper_broker = {
                "available": True,
                "open_orders": len(rt.broker.open_orders()),
                "ok": self.backends.paper_broker_ok is not False,
            }
            verified_parts["paper_broker"] = self.backends.paper_broker_ok is not False
        else:
            paper_broker = {
                "available": False,
                "ok": self.backends.paper_broker_ok,
            }
            verified_parts["paper_broker"] = self.backends.paper_broker_ok is True

        risk_ok = self.backends.risk_engine_ok
        if re is None and risk_ok is not False:
            risk_status = {"available": False, "ok": None}
            verified_parts["risk_engine"] = False
        elif risk_ok is False:
            risk_status = {"available": bool(re), "ok": False}
            verified_parts["risk_engine"] = False
        else:
            risk_status = {
                "available": True,
                "ok": True,
                "capital_protection_active": bool(
                    getattr(re, "capital_protection_active", False)
                ),
            }
            verified_parts["risk_engine"] = True

        db = {
            "ok": self.backends.db_ok,
            "verified": self.backends.db_ok is not None,
        }
        if self.backends.db_ok is None:
            verified_parts["db"] = False
        else:
            verified_parts["db"] = True

        # Never claim healthy on unknown
        all_verified = all(verified_parts.values())
        critical_alerts = [a for a in self.alerts() if a.get("severity") == "CRITICAL"]
        if not all_verified:
            overall = "STATE_UNVERIFIED"
        elif critical_alerts:
            overall = "DEGRADED"
        elif kill_snap and kill_snap.get("engaged"):
            overall = "EMERGENCY_STOP"
        else:
            overall = "OK"

        # Kill display: never show stopped without verified backend kill state
        kill_display = {
            "engaged": None,
            "verified": False,
            "reason": None,
            "display": "UNKNOWN",
        }
        if verified_parts.get("kill_switch") and kill_snap is not None:
            engaged = bool(kill_snap.get("engaged"))
            kill_display = {
                "engaged": engaged,
                "verified": True,
                "reason": kill_snap.get("reason"),
                "engaged_at": kill_snap.get("engaged_at"),
                "display": "STOPPED" if engaged else "CLEAR",
                **{k: kill_snap.get(k) for k in ("cleared_at", "engage_count")},
            }

        last_md = None
        last_candle = None
        for row in self._market_rows():
            if row.last_md_update_ts is not None:
                last_md = row.last_md_update_ts
            if row.last_candle_ts is not None:
                last_candle = row.last_candle_ts

        return redact_mapping(
            {
                "timestamp": _utc_now_iso(),
                "overall": overall,
                "verified": all_verified,
                "verified_parts": verified_parts,
                "mode": self._mode(),
                "paper_or_live": "PAPER" if self._mode() == "PAPER" else self._mode(),
                "enable_live_orders": self._live_lock(),
                "live_order_lock": "LOCKED" if not self._live_lock() else "UNLOCKED",
                "fsm": fsm_state,
                "runtime": runtime_health,
                "kill_switch": kill_display,
                "risk_engine": risk_status,
                "paper_broker": paper_broker,
                "db": db,
                "last_md_update_ts": last_md,
                "last_candle_ts": last_candle,
                "loop_health": (runtime_health or {}).get("watchdog"),
                "alerts": self.alerts(),
                "resume_policy": "RESUME REQUIRES AUTHORIZED BACKEND ACTION",
            }
        )

    def capital(self) -> dict[str, Any]:
        rt = self.backends.runtime
        book = getattr(rt, "book", None) if rt is not None else None
        s = self.backends.settings
        if book is None and s is None:
            return {
                "verified": False,
                "state": "STATE_UNVERIFIED",
                "message": "No capital backend",
            }
        if book is not None:
            eq = float(book.equity())
            return {
                "verified": True,
                "equity": eq,
                "trading_equity": float(book.trading_equity()),
                "protected_floor": float(book.protected_floor),
                "operational_floor": float(book.operational_floor),
                "floor_buffer": float(book.floor_buffer),
                "trading_capital": float(book.trading_capital),
                "hwm": float(book.hwm),
                "drawdown": float(book.drawdown()),
                "daily_realized_pnl": float(book.daily_realized_pnl),
                "weekly_realized_pnl": float(book.weekly_realized_pnl),
                "realized_pnl": float(book.realized_pnl),
                "unrealized_pnl": float(book.unrealized()),
                "cash": float(book.cash),
                "starting_equity": float(book.starting_equity),
            }
        # Settings-only fallback (no open book)
        return {
            "verified": True,
            "source": "settings",
            "equity": float(s.TOTAL_CAPITAL),
            "trading_equity": float(s.TRADING_CAPITAL),
            "protected_floor": float(s.PROTECTED_FLOOR),
            "operational_floor": float(s.operational_floor),
            "floor_buffer": float(s.FLOOR_BUFFER),
            "trading_capital": float(s.TRADING_CAPITAL),
            "hwm": float(s.TOTAL_CAPITAL),
            "drawdown": 0.0,
            "daily_realized_pnl": 0.0,
            "weekly_realized_pnl": 0.0,
            "realized_pnl": 0.0,
            "unrealized_pnl": 0.0,
            "cash": float(s.TOTAL_CAPITAL),
            "starting_equity": float(s.TOTAL_CAPITAL),
        }

    def risk(self) -> dict[str, Any]:
        re = self.backends.risk_engine
        ks = self._kill()
        s = self.backends.settings
        rt = self.backends.runtime
        book = getattr(rt, "book", None) if rt is not None else None

        if re is None and ks is None and s is None:
            return {"verified": False, "state": "STATE_UNVERIFIED"}

        limits = {}
        if s is not None:
            limits = {
                "max_risk_per_trade": float(s.MAX_RISK_PER_TRADE),
                "max_daily_loss": float(s.MAX_DAILY_LOSS),
                "max_weekly_loss": float(s.MAX_WEEKLY_LOSS),
                "max_total_drawdown": float(s.MAX_TOTAL_DRAWDOWN),
                "max_open_positions": int(s.MAX_OPEN_POSITIONS),
                "max_total_exposure": float(s.MAX_TOTAL_EXPOSURE),
                "max_consecutive_losses": int(s.MAX_CONSECUTIVE_LOSSES),
            }

        exposure = float(book.exposure()) if book is not None else 0.0
        positions = len(book.positions) if book is not None else 0
        trading_cap = (
            float(book.trading_capital)
            if book is not None
            else float(getattr(s, "TRADING_CAPITAL", 0) or 0)
        )
        max_exp = float(limits.get("max_total_exposure") or 0) * trading_cap
        dd = float(book.drawdown()) if book is not None else 0.0
        daily = float(book.daily_realized_pnl) if book is not None else 0.0
        weekly = float(book.weekly_realized_pnl) if book is not None else 0.0
        consec = int(book.consecutive_losses) if book is not None else 0
        equity = float(book.equity()) if book is not None else float(
            getattr(s, "TOTAL_CAPITAL", 0) or 0
        )

        def _util(loss_pnl: float, max_frac: float) -> float | None:
            if equity <= 0 or max_frac <= 0:
                return None
            # loss_pnl negative ⇒ loss; utilization of loss budget
            loss = max(0.0, -float(loss_pnl))
            budget = float(max_frac) * equity
            return (loss / budget) if budget > 0 else None

        kill = None
        if ks is not None:
            kill = {
                "engaged": bool(ks.is_engaged),
                "verified": True,
                **ks.to_dict(),
            }
        else:
            kill = {"engaged": None, "verified": False, "display": "UNKNOWN"}

        state = "UNKNOWN"
        if kill.get("engaged") is True:
            state = "KILL_SWITCH"
        elif re is not None and getattr(re, "capital_protection_active", False):
            state = "CAPITAL_PROTECTION"
        elif re is not None:
            state = "ACTIVE"
        elif s is not None:
            state = "LIMITS_ONLY"

        return {
            "verified": ks is not None or re is not None,
            "state": state,
            "per_trade_limit": limits.get("max_risk_per_trade"),
            "limits": limits,  # read-only display of configured limits
            "exposure": exposure,
            "max_exposure": max_exp,
            "exposure_utilization": (exposure / max_exp) if max_exp > 0 else None,
            "positions": positions,
            "max_positions": limits.get("max_open_positions"),
            "consecutive_losses": consec,
            "daily_loss_utilization": _util(daily, float(limits.get("max_daily_loss") or 0)),
            "weekly_loss_utilization": _util(
                weekly, float(limits.get("max_weekly_loss") or 0)
            ),
            "drawdown": dd,
            "drawdown_utilization": (
                (dd / float(limits["max_total_drawdown"]))
                if limits.get("max_total_drawdown")
                else None
            ),
            "capital_protection_active": bool(
                getattr(re, "capital_protection_active", False)
            )
            if re is not None
            else None,
            "kill_switch": kill,
            "mutable_via_api": False,
        }

    def positions(self) -> dict[str, Any]:
        rt = self.backends.runtime
        book = getattr(rt, "book", None) if rt is not None else None
        if book is None:
            return {"verified": False, "positions": [], "state": "STATE_UNVERIFIED"}
        rows = []
        for p in book.positions:
            rows.append(
                {
                    "trade_id": p.trade_id,
                    "symbol": p.symbol,
                    "strategy_name": p.strategy_name,
                    "strategy_version": p.strategy_version,
                    "direction": p.direction,
                    "qty": float(p.qty),
                    "entry_price": float(p.entry_price),
                    "entry_ts": int(p.entry_ts),
                    "entry_bar_index": int(p.entry_bar_index),
                    "stop": float(p.stop),
                    "target": float(p.target),
                    "entry_fee": float(p.entry_fee),
                    "entry_slippage": float(p.entry_slippage),
                    "risk_per_unit": float(p.risk_per_unit),
                    "regime": p.regime,
                    "score": p.score,
                    "reservation_id": p.reservation_id,
                    "risk_decision": p.risk_decision,
                    "notional": float(p.notional),
                    "unrealized_pnl": float(p.unrealized_pnl(p.entry_price)),
                }
            )
        return {"verified": True, "count": len(rows), "positions": rows}

    def orders(self) -> dict[str, Any]:
        rt = self.backends.runtime
        broker = getattr(rt, "broker", None) if rt is not None else None
        if broker is None:
            return {"verified": False, "orders": [], "state": "STATE_UNVERIFIED"}
        snap = broker.snapshot()
        orders = list((snap.get("orders") or {}).values())
        return {
            "verified": True,
            "count": len(orders),
            "orders": orders,
            "open_count": len(broker.open_orders()),
        }

    def _market_rows(self) -> list[MarketPairSnapshot]:
        if self.backends.market_feed is not None:
            return list(self.backends.market_feed())
        return []

    def market(self) -> dict[str, Any]:
        rows = self._market_rows()
        return {
            "verified": self.backends.market_feed is not None,
            "pairs": [
                {
                    "symbol": r.symbol,
                    "last_price": r.last_price,
                    "last_candle_ts": r.last_candle_ts,
                    "last_md_update_ts": r.last_md_update_ts,
                    "timeframe": r.timeframe,
                    "stale": r.stale,
                    "source": r.source,
                    "stale_flag": bool(r.stale) if r.stale is not None else None,
                }
                for r in rows
            ],
        }

    def signals(self) -> dict[str, Any]:
        if self.backends.signals_feed is not None:
            rows = list(self.backends.signals_feed())
            return {
                "verified": True,
                "signals": [
                    {
                        "symbol": s.symbol,
                        "status": s.status,
                        "classification": s.classification,
                        "strategy": s.strategy,
                        "score": s.score,
                        "reason": s.reason,
                        "direction": s.direction,
                        "rejected": s.rejected or str(s.status).upper()
                        in ("REJECT", "REJECTED", "NO_TRADE"),
                        "candle_ts": s.candle_ts,
                        "extra": redact_mapping(s.extra),
                    }
                    for s in rows
                ],
            }
        # Fall back to paper journal SIGNAL / REJECT events if present
        rt = self.backends.runtime
        journal = getattr(rt, "journal", None) if rt is not None else None
        if journal is None:
            return {"verified": False, "signals": []}
        out = []
        for ev in journal.events:
            et = str(ev.event_type).upper()
            if et in (
                "SIGNAL",
                "SIGNAL_CANDIDATE",
                "REJECT",
                "REJECTED",
                "RISK_REJECT",
                "NO_TRADE",
            ):
                payload = dict(ev.payload)
                out.append(
                    {
                        "symbol": payload.get("symbol"),
                        "status": et,
                        "classification": payload.get("classification"),
                        "strategy": payload.get("strategy") or payload.get("strategy_name"),
                        "score": payload.get("score"),
                        "reason": payload.get("reason") or payload.get("reason_code"),
                        "direction": payload.get("direction"),
                        "rejected": et in ("REJECT", "REJECTED", "RISK_REJECT", "NO_TRADE"),
                        "candle_ts": payload.get("candle_ts") or payload.get("candle_timestamp"),
                        "extra": redact_mapping(payload),
                        "timestamp": ev.timestamp,
                    }
                )
        return {"verified": True, "signals": out, "source": "paper_journal"}

    def audit(self, *, limit: int = 100) -> dict[str, Any]:
        a = self.backends.audit
        if a is None:
            return {"verified": False, "events": []}
        return {"verified": True, "events": a.as_dicts(limit=limit)}

    def charts(self) -> dict[str, Any]:
        rt = self.backends.runtime
        book = getattr(rt, "book", None) if rt is not None else None
        if book is None:
            return {
                "verified": False,
                "equity": [],
                "drawdown": [],
                "daily_pnl": [],
                "weekly_pnl": [],
                "exposure": [],
                "trade_outcomes": [],
                "strategy_attribution": [],
                "regime_distribution": [],
            }
        equity = [{"ts": t, "value": v} for t, v in (book.equity_curve or [])]
        # Derive drawdown series from equity vs running peak
        dd_series = []
        peak = 0.0
        for pt in equity:
            peak = max(peak, float(pt["value"]))
            dd = ((peak - float(pt["value"])) / peak) if peak > 0 else 0.0
            dd_series.append({"ts": pt["ts"], "value": dd})

        outcomes = []
        strat: dict[str, dict[str, float]] = {}
        regimes: dict[str, int] = {}
        for tr in book.closed_trades or []:
            outcomes.append(
                {
                    "trade_id": getattr(tr, "trade_id", None),
                    "symbol": getattr(tr, "symbol", None),
                    "strategy": getattr(tr, "strategy_name", None),
                    "pnl": float(getattr(tr, "net_pnl", getattr(tr, "pnl", 0)) or 0),
                    "exit_reason": getattr(tr, "exit_reason", None),
                    "regime": getattr(tr, "regime", None),
                }
            )
            name = str(getattr(tr, "strategy_name", "unknown"))
            bucket = strat.setdefault(name, {"trades": 0, "pnl": 0.0})
            bucket["trades"] += 1
            bucket["pnl"] += float(getattr(tr, "net_pnl", getattr(tr, "pnl", 0)) or 0)
            reg = str(getattr(tr, "regime", "") or "unknown")
            regimes[reg] = regimes.get(reg, 0) + 1

        return {
            "verified": True,
            "equity": equity,
            "drawdown": dd_series,
            "daily_pnl": [
                {"label": "current", "value": float(book.daily_realized_pnl)}
            ],
            "weekly_pnl": [
                {"label": "current", "value": float(book.weekly_realized_pnl)}
            ],
            "exposure": [
                {
                    "label": "current",
                    "value": float(book.exposure()),
                    "peak": float(book.peak_exposure),
                }
            ],
            "trade_outcomes": outcomes,
            "strategy_attribution": [
                {"strategy": k, **v} for k, v in sorted(strat.items())
            ],
            "regime_distribution": [
                {"regime": k, "count": v} for k, v in sorted(regimes.items())
            ],
        }

    def snapshot(self) -> dict[str, Any]:
        """Full aggregate for SSE push / bootstrap."""
        return {
            "system": self.system_status(),
            "capital": self.capital(),
            "risk": self.risk(),
            "positions": self.positions(),
            "orders": self.orders(),
            "signals": self.signals(),
            "market": self.market(),
            "charts": self.charts(),
            "audit": self.audit(limit=50),
        }



    def ai_advisory(self) -> dict[str, Any]:
        """Latest AI advisory panel payload - visually distinct from risk; never authoritative."""
        svc = self.backends.advisory_service
        if svc is None:
            return {
                "available": False,
                "panel": "AI_ADVISORY",
                "authority": "ADVISORY_ONLY",
                "note": "No advisory service wired",
                "advisory": None,
            }
        latest = getattr(svc, "latest", None)
        latest = latest() if callable(latest) else latest
        if latest is None:
            # try journal
            journal = getattr(svc, "journal", None)
            row = journal.latest() if journal is not None else None
            return {
                "available": False,
                "panel": "AI_ADVISORY",
                "authority": "ADVISORY_ONLY",
                "note": "No advisory generated yet",
                "advisory": row,
                "can_trigger_emergency_stop": False,
                "can_resume": False,
                "can_modify_risk": False,
                "can_execute": False,
            }
        payload = latest.to_dict() if hasattr(latest, "to_dict") else dict(latest)
        return {
            "available": bool(payload.get("success")),
            "panel": "AI_ADVISORY",
            "authority": "ADVISORY_ONLY",
            "advisory": payload,
            "can_trigger_emergency_stop": False,
            "can_resume": False,
            "can_modify_risk": False,
            "can_execute": False,
            "distinct_from": "RISK_DECISION",
        }


__all__ = [
    "DashboardBackends",
    "MarketPairSnapshot",
    "SignalSnapshot",
    "StateAggregator",
]
