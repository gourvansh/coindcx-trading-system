"""Dashboard authentication / authorization (Phase 10).

All APIs require Bearer DASHBOARD_AUTH_TOKEN.
Emergency-stop / resume require elevated DASHBOARD_CONTROL_TOKEN when set;
otherwise the auth token is accepted for local/dev (still needs confirmation).
Empty auth token → all requests rejected (fail-closed).
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status


@dataclass(frozen=True, slots=True)
class AuthPrincipal:
    actor: str
    elevated: bool


@dataclass(slots=True)
class DashboardAuthConfig:
    auth_token: str = ""
    control_token: str = ""

    @property
    def configured(self) -> bool:
        return bool(str(self.auth_token or "").strip())

    def verify_bearer(self, authorization: str | None) -> AuthPrincipal:
        if not self.configured:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "error": "AUTH_NOT_CONFIGURED",
                    "message": "DASHBOARD_AUTH_TOKEN must be set",
                },
            )
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error": "UNAUTHORIZED", "message": "Bearer token required"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        token = authorization.split(" ", 1)[1].strip()
        expected = str(self.auth_token).strip()
        if not token or not hmac.compare_digest(token, expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error": "UNAUTHORIZED", "message": "Invalid token"},
                headers={"WWW-Authenticate": "Bearer"},
            )
        return AuthPrincipal(actor="dashboard_operator", elevated=False)

    def verify_elevated(
        self,
        authorization: str | None,
        control_token: str | None,
    ) -> AuthPrincipal:
        principal = self.verify_bearer(authorization)
        expected_ctrl = str(self.control_token or "").strip()
        if expected_ctrl:
            provided = (control_token or "").strip()
            if not provided or not hmac.compare_digest(provided, expected_ctrl):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={
                        "error": "ELEVATED_AUTH_REQUIRED",
                        "message": "Valid X-Control-Token required for control actions",
                    },
                )
            return AuthPrincipal(actor="dashboard_operator", elevated=True)
        # Control token unset: auth token alone is elevated for local/dev only.
        return AuthPrincipal(actor=principal.actor, elevated=True)


def make_auth_deps(config: DashboardAuthConfig):
    def require_auth(
        authorization: Annotated[str | None, Header()] = None,
    ) -> AuthPrincipal:
        return config.verify_bearer(authorization)

    def require_elevated(
        authorization: Annotated[str | None, Header()] = None,
        x_control_token: Annotated[str | None, Header()] = None,
    ) -> AuthPrincipal:
        return config.verify_elevated(authorization, x_control_token)

    return require_auth, require_elevated


__all__ = [
    "AuthPrincipal",
    "DashboardAuthConfig",
    "make_auth_deps",
]
