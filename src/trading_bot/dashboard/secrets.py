"""Dashboard secret redaction - never leak credentials into API/UI."""

from __future__ import annotations

from typing import Any, Mapping

_BANNED_SUBSTR = (
    "secret",
    "api_key",
    "apikey",
    "password",
    "passwd",
    "token",
    "authorization",
    "signature",
    "private_key",
    "coindcx_api",
    "telegram_bot",
    "database_url",
)


def is_secret_key(key: str) -> bool:
    k = str(key).lower().replace("-", "_")
    return any(b in k for b in _BANNED_SUBSTR)


def redact_mapping(data: Mapping[str, Any] | None) -> dict[str, Any]:
    """Recursively redact secret-like keys. Never returns secret values."""
    out: dict[str, Any] = {}
    if not data:
        return out
    for k, v in data.items():
        if is_secret_key(str(k)):
            out[str(k)] = "***REDACTED***"
        elif isinstance(v, Mapping):
            out[str(k)] = redact_mapping(v)
        elif isinstance(v, list):
            out[str(k)] = [
                redact_mapping(i) if isinstance(i, Mapping) else i for i in v
            ]
        else:
            out[str(k)] = v
    return out


def assert_no_secrets(payload: Any, *, path: str = "root") -> None:
    """Raise AssertionError if a secret-like key with non-redacted value appears."""
    if isinstance(payload, Mapping):
        for k, v in payload.items():
            p = f"{path}.{k}"
            if is_secret_key(str(k)) and v not in (None, "", "***REDACTED***"):
                raise AssertionError(f"secret-like value leaked at {p}")
            assert_no_secrets(v, path=p)
    elif isinstance(payload, list):
        for i, item in enumerate(payload):
            assert_no_secrets(item, path=f"{path}[{i}]")


__all__ = ["assert_no_secrets", "is_secret_key", "redact_mapping"]
