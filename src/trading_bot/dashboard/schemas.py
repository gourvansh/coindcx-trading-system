"""Dashboard API DTOs - read-only aggregates; no risk mutation fields."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EmergencyStopRequest(BaseModel):
    confirm_token: str = Field(..., min_length=8)
    reason: str = Field(..., min_length=1, max_length=500)
    acknowledged: bool = False


class EmergencyStopPrepareResponse(BaseModel):
    confirm_token: str
    expires_at: str
    consequences: list[str]
    message: str


class ResumeRequest(BaseModel):
    confirm_token: str = Field(..., min_length=8)
    reason: str = Field(..., min_length=1, max_length=500)
    acknowledged: bool = False
    human_ack: bool = False


class ApiError(BaseModel):
    error: str
    message: str
    state: str | None = None
    verified: bool = False


class ControlActionResponse(BaseModel):
    ok: bool
    action: str
    verified: bool
    state: str
    kill_switch: dict[str, Any]
    fsm: str | None = None
    message: str
    already_active: bool = False
    audit_id: str | None = None
    telegram_alert: dict[str, Any] | None = None
