"""CoinDCX HMAC-SHA256 request signing - no secrets stored in this module."""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any, Mapping

__all__ = [
    "serialize_body",
    "sign_payload",
    "build_private_headers",
]


def serialize_body(body_dict: Mapping[str, Any]) -> str:
    """Compact JSON with separators=(',', ':') as required by CoinDCX."""
    return json.dumps(dict(body_dict), separators=(",", ":"), ensure_ascii=False)


def sign_payload(body_dict: Mapping[str, Any], secret: str) -> str:
    """HMAC-SHA256 hex digest of compact JSON body using API secret.

    Does not store or log the secret. Caller supplies secret per call.
    """
    if not isinstance(secret, str) or not secret:
        raise ValueError("API secret must be a non-empty string")
    payload = serialize_body(body_dict)
    return hmac.new(
        secret.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def build_private_headers(api_key: str, signature: str) -> dict[str, str]:
    """Build X-AUTH-* headers. Does not embed secrets beyond the provided key."""
    if not isinstance(api_key, str) or not api_key:
        raise ValueError("API key must be a non-empty string")
    if not isinstance(signature, str) or not signature:
        raise ValueError("signature must be a non-empty string")
    return {
        "Content-Type": "application/json",
        "X-AUTH-APIKEY": api_key,
        "X-AUTH-SIGNATURE": signature,
    }
