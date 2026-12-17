"""Phase 10 FastAPI dashboard - read APIs + emergency-stop control.

Does NOT place orders, enable live trading, mutate risk limits, or bypass
RiskEngine / KillSwitch. Secrets are never returned.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from trading_bot.dashboard.audit import AuditLog
from trading_bot.dashboard.auth import (
    AuthPrincipal,
    DashboardAuthConfig,
    make_auth_deps,
)
from trading_bot.dashboard.control import ControlService
from trading_bot.dashboard.realtime import EventHub
from trading_bot.dashboard.schemas import (
    ControlActionResponse,
    EmergencyStopPrepareResponse,
    EmergencyStopRequest,
    ResumeRequest,
)
from trading_bot.dashboard.secrets import assert_no_secrets, redact_mapping
from trading_bot.dashboard.state import DashboardBackends, StateAggregator

WEB_DIR = Path(__file__).resolve().parent / "web"

# Endpoints / methods that must never exist (safety regression)
FORBIDDEN_PATH_FRAGMENTS = (
    "/ai/execute",
    "/ai/override-risk",
    "/ai/clear-kill",
    "/orders/create",
    "/live/enable",
    "/risk/limits",
    "/settings/risk",
    "/enable_live",
    "/create_order",
)


def create_app(
    *,
    backends: DashboardBackends | None = None,
    auth_config: DashboardAuthConfig | None = None,
    control: ControlService | None = None,
    hub: EventHub | None = None,
    audit: AuditLog | None = None,
    mount_static: bool = True,
) -> FastAPI:
    """Application factory - inject fakes for unit tests."""
    backends = backends or DashboardBackends()
    if audit is None:
        audit = backends.audit or AuditLog()
    backends.audit = audit

    if auth_config is None:
        auth_config = DashboardAuthConfig()
        s = backends.settings
        if s is not None:
            auth_config = DashboardAuthConfig(
                auth_token=str(getattr(s, "DASHBOARD_AUTH_TOKEN", "") or ""),
                control_token=str(getattr(s, "DASHBOARD_CONTROL_TOKEN", "") or ""),
            )

    hub = hub or EventHub()
    aggregator = StateAggregator(backends)
    if control is None:
        control = ControlService(
            kill_switch=None,
            risk_engine=backends.risk_engine,
            fsm=backends.fsm,
            audit=audit,
            hub=hub,
        )
        # Prefer shared kill from engine/fsm
        if backends.risk_engine is not None:
            control.kill_switch = backends.risk_engine.kill_switch
            control.risk_engine = backends.risk_engine
        if backends.fsm is not None:
            control.fsm = backends.fsm
            if control.kill_switch is None:
                control.kill_switch = backends.fsm.kill_switch
        if backends.runtime is not None:
            if control.risk_engine is None:
                control.risk_engine = getattr(backends.runtime, "risk_engine", None)
            if control.fsm is None:
                control.fsm = getattr(backends.runtime, "fsm", None)
            if control.kill_switch is None and control.risk_engine is not None:
                control.kill_switch = control.risk_engine.kill_switch
        # Optional Telegram notifier from settings (disabled when token/chat missing)
        s = backends.settings
        if s is not None and control.alert_notifier is None:
            try:
                from trading_bot.alerts.telegram import (
                    alerter_from_settings,
                    make_emergency_stop_notifier,
                )

                alerter = alerter_from_settings(s)
                if alerter.enabled:
                    mode = getattr(getattr(s, "MODE", None), "value", None) or str(
                        getattr(s, "MODE", "PAPER")
                    )
                    control.alert_notifier = make_emergency_stop_notifier(
                        alerter, mode=str(mode)
                    )
            except Exception:  # noqa: BLE001 - never block dashboard boot on alert wiring
                pass

    require_auth, require_elevated = make_auth_deps(auth_config)

    app = FastAPI(
        title="CoinDCX Trading Ops Dashboard",
        version="0.10.0",
        description="Phase 10/11 ops dashboard + emergency stop + AI advisory panel",
    )
    app.state.backends = backends
    app.state.aggregator = aggregator
    app.state.control = control
    app.state.hub = hub
    app.state.audit = audit
    app.state.auth_config = auth_config

    def _safe(payload: dict[str, Any]) -> dict[str, Any]:
        cleaned = redact_mapping(payload)
        assert_no_secrets(cleaned)
        return cleaned

    # ----- read APIs -----------------------------------------------------

    @app.get("/api/v1/health")
    def api_health(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.system_status())

    @app.get("/api/v1/system")
    def api_system(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.system_status())

    @app.get("/api/v1/capital")
    def api_capital(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.capital())

    @app.get("/api/v1/risk")
    def api_risk(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.risk())

    @app.get("/api/v1/positions")
    def api_positions(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.positions())

    @app.get("/api/v1/orders")
    def api_orders(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.orders())

    @app.get("/api/v1/signals")
    def api_signals(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.signals())

    @app.get("/api/v1/market")
    def api_market(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.market())

    @app.get("/api/v1/audit")
    def api_audit(
        limit: int = Query(default=100, ge=1, le=1000),
        principal: AuthPrincipal = Depends(require_auth),
    ) -> dict[str, Any]:
        del principal
        return _safe(aggregator.audit(limit=limit))

    @app.get("/api/v1/charts")
    def api_charts(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.charts())


    @app.get("/api/v1/ai/advisory")
    def api_ai_advisory(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        """Read-only AI advisory panel. Never triggers stop/resume/risk/execute."""
        del principal
        return _safe(aggregator.ai_advisory())

    @app.get("/api/v1/snapshot")
    def api_snapshot(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return _safe(aggregator.snapshot())

    # ----- control APIs (elevated) ---------------------------------------

    @app.post(
        "/api/v1/control/emergency-stop/prepare",
        response_model=EmergencyStopPrepareResponse,
    )
    def prepare_emergency_stop(
        principal: AuthPrincipal = Depends(require_elevated),
    ) -> dict[str, Any]:
        return control.prepare("emergency_stop", actor=principal.actor)

    @app.post("/api/v1/control/emergency-stop", response_model=ControlActionResponse)
    def emergency_stop(
        body: EmergencyStopRequest,
        principal: AuthPrincipal = Depends(require_elevated),
    ) -> dict[str, Any]:
        try:
            result = control.emergency_stop(
                confirm_token=body.confirm_token,
                reason=body.reason,
                acknowledged=body.acknowledged,
                actor=principal.actor,
            )
        except PermissionError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"error": str(exc), "message": str(exc)},
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "VALIDATION", "message": str(exc)},
            ) from exc
        return _safe(result)

    @app.post("/api/v1/control/resume/prepare")
    def prepare_resume(
        principal: AuthPrincipal = Depends(require_elevated),
    ) -> dict[str, Any]:
        return control.prepare("resume", actor=principal.actor)

    @app.post("/api/v1/control/resume", response_model=ControlActionResponse)
    def resume(
        body: ResumeRequest,
        principal: AuthPrincipal = Depends(require_elevated),
    ) -> dict[str, Any]:
        try:
            result = control.resume(
                confirm_token=body.confirm_token,
                reason=body.reason,
                acknowledged=body.acknowledged,
                human_ack=body.human_ack,
                actor=principal.actor,
            )
        except PermissionError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={"error": str(exc), "message": str(exc)},
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "VALIDATION", "message": str(exc)},
            ) from exc
        return _safe(result)

    @app.get("/api/v1/control/resume-policy")
    def resume_policy(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return {
            "message": "RESUME REQUIRES AUTHORIZED BACKEND ACTION",
            "casual_resume": False,
            "requires": [
                "elevated auth (X-Control-Token when DASHBOARD_CONTROL_TOKEN set)",
                "confirmation token from /control/resume/prepare",
                "acknowledged=true",
                "human_ack=true",
                "reason",
                "audit persistence",
            ],
            "endpoint": "/api/v1/control/resume",
        }

    # Explicitly reject forbidden mutation / live paths
    @app.api_route(
        "/api/v1/ai/execute",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/v1/ai/override-risk",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/v1/ai/clear-kill",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/v1/orders/create",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/v1/live/enable",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/v1/risk/limits",
        methods=["POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    @app.api_route(
        "/api/v1/settings/risk",
        methods=["POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def _forbidden_mutations() -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
            content={
                "error": "FORBIDDEN",
                "message": "Dashboard cannot place orders, enable live, or mutate risk limits",
            },
        )

    # ----- realtime SSE --------------------------------------------------

    @app.get("/api/v1/events")
    async def events(
        request: Request,
        principal: AuthPrincipal = Depends(require_auth),
    ) -> StreamingResponse:
        del principal

        async def gen():
            async for chunk in hub.stream():
                if await request.is_disconnected():
                    break
                yield chunk

        return StreamingResponse(
            gen(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/v1/events/status")
    def events_status(principal: AuthPrincipal = Depends(require_auth)) -> dict[str, Any]:
        del principal
        return {
            "subscribers": hub.subscriber_count,
            "last_event_at": hub.last_event_at,
            "sequence": hub.sequence,
        }

    # ----- static SPA ----------------------------------------------------

    if mount_static and WEB_DIR.is_dir():
        assets = WEB_DIR / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")

        @app.get("/")
        def index() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

        @app.get("/dashboard")
        def dashboard_index() -> FileResponse:
            return FileResponse(WEB_DIR / "index.html")

    return app


def create_app_from_settings(settings: Any | None = None) -> FastAPI:
    """Convenience: wire settings into backends + auth."""
    from config.settings import get_settings

    s = settings or get_settings()
    auth = DashboardAuthConfig(
        auth_token=str(getattr(s, "DASHBOARD_AUTH_TOKEN", "") or ""),
        control_token=str(getattr(s, "DASHBOARD_CONTROL_TOKEN", "") or ""),
    )
    backends = DashboardBackends(settings=s)
    return create_app(backends=backends, auth_config=auth)


__all__ = ["WEB_DIR", "create_app", "create_app_from_settings"]
