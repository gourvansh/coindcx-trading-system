"""Auth signing golden vectors."""

from __future__ import annotations

import hmac
import hashlib
import json

import pytest

from trading_bot.exchange.auth import (
    build_private_headers,
    serialize_body,
    sign_payload,
)

GOLDEN_SECRET = "test_secret_key_for_golden"
GOLDEN_BODY = {"timestamp": 1600000000000}
GOLDEN_SIG = "8ca6cf4e2cfe20dca4906862d0a2f505a5e52b37ac1875a0ab9edf52090c81dc"


def test_serialize_compact_json() -> None:
    assert serialize_body(GOLDEN_BODY) == '{"timestamp":1600000000000}'


def test_sign_payload_golden_vector() -> None:
    sig = sign_payload(GOLDEN_BODY, GOLDEN_SECRET)
    assert sig == GOLDEN_SIG
    # Independent recomputation
    payload = json.dumps(GOLDEN_BODY, separators=(",", ":"))
    expected = hmac.new(
        GOLDEN_SECRET.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()
    assert sig == expected


def test_sign_payload_rejects_empty_secret() -> None:
    with pytest.raises(ValueError):
        sign_payload(GOLDEN_BODY, "")


def test_build_private_headers() -> None:
    headers = build_private_headers("fake_key", GOLDEN_SIG)
    assert headers["X-AUTH-APIKEY"] == "fake_key"
    assert headers["X-AUTH-SIGNATURE"] == GOLDEN_SIG
    assert headers["Content-Type"] == "application/json"


def test_build_private_headers_rejects_empty() -> None:
    with pytest.raises(ValueError):
        build_private_headers("", GOLDEN_SIG)
    with pytest.raises(ValueError):
        build_private_headers("k", "")
