"""CoinDCX REST client - Phase 2 read + Phase 13 gated writes (sync httpx).

Public market data + authenticated READ paths by default.
create/cancel network calls require allow_order_writes=True (LiveBroker only).
Default allow_order_writes=False - hard-blocked (preserves Phase 0–12 tests).
Never logs API secret or X-AUTH-SIGNATURE.
"""

from __future__ import annotations

import logging
import random
import time
import uuid
from typing import Any, Mapping, MutableMapping

import httpx

from trading_bot.exchange.auth import (
    build_private_headers,
    serialize_body,
    sign_payload,
)
from trading_bot.execution.validator import LiveTradingDisabledError

__all__ = [
    "CoinDCXAPIError",
    "CoinDCXAuthError",
    "CoinDCXClient",
    "LiveTradingDisabledError",
    "DEFAULT_USER_AGENT",
    "FORBIDDEN_ORDER_PATH_FRAGMENTS",
]

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/122.0.0.0 Safari/537.36"
)

# Paths blocked unless allow_order_writes=True (Phase 13 LiveBroker gated path only).
FORBIDDEN_ORDER_PATH_FRAGMENTS: tuple[str, ...] = (
    "/orders/create",
    "/orders/create_multiple",
    "/orders/cancel",
    "/orders/cancel_all",
    "/orders/cancel_by_ids",
    "/orders/edit",
    "/margin/create",
    "/margin/cancel",
    "/margin/exit",
    "/funding/lend",
    "/funding/settle",
)

logger = logging.getLogger("trading_bot.exchange.coindcx")


class CoinDCXAPIError(RuntimeError):
    """Non-auth HTTP / API failure (message must not contain secrets)."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        request_id: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.request_id = request_id


class CoinDCXAuthError(CoinDCXAPIError):
    """Authentication / authorization failure (401/403)."""


def _redact_headers(headers: Mapping[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in headers.items():
        lk = k.lower()
        if lk in ("x-auth-signature", "x-auth-apikey"):
            out[k] = "***REDACTED***"
        else:
            out[k] = v
    return out


def _redact_text(text: str, *, secret: str = "", api_key: str = "") -> str:
    redacted = text
    if secret:
        redacted = redacted.replace(secret, "***REDACTED***")
    if api_key and len(api_key) >= 4:
        redacted = redacted.replace(api_key, "***REDACTED***")
    return redacted


def _path_is_forbidden(path: str) -> bool:
    normalized = path.lower()
    return any(frag in normalized for frag in FORBIDDEN_ORDER_PATH_FRAGMENTS)


class CoinDCXClient:
    """Sync CoinDCX REST client.

    Inject an ``httpx.Client`` (or MockTransport-backed client) for tests.
    Credentials are optional for public endpoints only.
    Order writes require ``allow_order_writes=True`` (never default).
    """

    def __init__(
        self,
        *,
        base_url: str = "https://api.coindcx.com",
        api_key: str = "",
        api_secret: str = "",
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_sec: float = 30.0,
        max_retries: int = 2,
        client: httpx.Client | None = None,
        allow_order_writes: bool = False,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key or ""
        self._api_secret = api_secret or ""
        self.user_agent = user_agent or DEFAULT_USER_AGENT
        self.timeout_sec = float(timeout_sec)
        self.max_retries = max(0, int(max_retries))
        self._allow_order_writes = bool(allow_order_writes)
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout_sec,
            headers={"User-Agent": self.user_agent, "Accept": "application/json"},
        )

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def __enter__(self) -> "CoinDCXClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    # --- public endpoints -------------------------------------------------

    def get_ticker(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/exchange/ticker")
        if not isinstance(data, list):
            raise CoinDCXAPIError("Unexpected ticker payload type")
        return data

    def get_markets(self) -> list[str]:
        data = self._request("GET", "/exchange/v1/markets")
        if not isinstance(data, list):
            raise CoinDCXAPIError("Unexpected markets payload type")
        return [str(x) for x in data]

    def get_markets_details(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/exchange/v1/markets_details")
        if not isinstance(data, list):
            raise CoinDCXAPIError("Unexpected markets_details payload type")
        return data

    def get_candles(
        self,
        pair: str,
        interval: str,
        *,
        start_time: int | None = None,
        end_time: int | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"pair": pair, "interval": interval}
        if start_time is not None:
            params["startTime"] = start_time
        if end_time is not None:
            params["endTime"] = end_time
        if limit is not None:
            params["limit"] = limit
        data = self._request("GET", "/market_data/candles", params=params)
        if not isinstance(data, list):
            raise CoinDCXAPIError("Unexpected candles payload type")
        return data

    def get_orderbook(self, pair: str, *, depth: int | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"pair": pair}
        if depth is not None:
            params["Depth"] = depth
        data = self._request("GET", "/market_data/orderbook", params=params)
        if not isinstance(data, dict):
            raise CoinDCXAPIError("Unexpected orderbook payload type")
        return data

    def get_trades(self, pair: str, *, limit: int | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"pair": pair}
        if limit is not None:
            params["limit"] = limit
        data = self._request("GET", "/market_data/trade_history", params=params)
        if not isinstance(data, list):
            raise CoinDCXAPIError("Unexpected trades payload type")
        return data

    # --- private READ endpoints -------------------------------------------

    def get_balances(self) -> list[dict[str, Any]]:
        data = self._private_post("/exchange/v1/users/balances", {})
        if not isinstance(data, list):
            raise CoinDCXAPIError("Unexpected balances payload type")
        return data

    def get_active_orders(
        self,
        market: str,
        *,
        side: str | None = None,
        page: int | None = None,
        size: int | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"market": market}
        if side is not None:
            body["side"] = side
        if page is not None:
            body["page"] = page
        if size is not None:
            body["size"] = size
        data = self._private_post("/exchange/v1/orders/active_orders", body)
        if not isinstance(data, dict):
            raise CoinDCXAPIError("Unexpected active_orders payload type")
        return data

    def get_order_status(
        self,
        *,
        order_id: int | str | None = None,
        client_order_id: str | None = None,
    ) -> dict[str, Any]:
        if order_id is None and client_order_id is None:
            raise ValueError("order_id or client_order_id is required")
        body: dict[str, Any] = {}
        if order_id is not None:
            body["id"] = order_id
        if client_order_id is not None:
            body["client_order_id"] = client_order_id
        data = self._private_post("/exchange/v1/orders/status", body)
        if not isinstance(data, dict):
            raise CoinDCXAPIError("Unexpected order status payload type")
        return data

    def get_trade_history(
        self,
        *,
        symbol: str | None = None,
        limit: int | None = None,
        from_id: int | None = None,
        sort: str | None = None,
        from_timestamp: int | None = None,
        to_timestamp: int | None = None,
    ) -> list[dict[str, Any]]:
        body: dict[str, Any] = {}
        if symbol is not None:
            body["symbol"] = symbol
        if limit is not None:
            body["limit"] = limit
        if from_id is not None:
            body["from_id"] = from_id
        if sort is not None:
            body["sort"] = sort
        if from_timestamp is not None:
            body["from_timestamp"] = from_timestamp
        if to_timestamp is not None:
            body["to_timestamp"] = to_timestamp
        data = self._private_post("/exchange/v1/orders/trade_history", body)
        if not isinstance(data, list):
            raise CoinDCXAPIError("Unexpected trade_history payload type")
        return data

    # --- gated write paths (allow_order_writes=True only) -----------------

    def create_order(self, *args: Any, **kwargs: Any) -> Any:
        """Create order - blocked unless allow_order_writes=True.

        Accepts any call signature when disabled so callers still get
        LiveTradingDisabledError (not TypeError).
        """
        if not self._allow_order_writes:
            raise LiveTradingDisabledError(
                "create_order is hard-disabled (allow_order_writes=False). "
                "No CoinDCX create-order until Phase 13 LiveBroker gates pass."
            )
        side = kwargs.get("side")
        order_type = kwargs.get("order_type")
        market = kwargs.get("market")
        total_quantity = kwargs.get("total_quantity")
        if side is None or order_type is None or market is None or total_quantity is None:
            raise ValueError(
                "create_order requires side, order_type, market, total_quantity"
            )
        body: dict[str, Any] = {
            "side": str(side).lower(),
            "order_type": str(order_type),
            "market": str(market),
            "total_quantity": float(total_quantity),
        }
        if kwargs.get("price_per_unit") is not None:
            body["price_per_unit"] = float(kwargs["price_per_unit"])
        if kwargs.get("client_order_id"):
            body["client_order_id"] = str(kwargs["client_order_id"])
        # Pass through extra known CoinDCX fields only (no secrets)
        for key in ("eCode", "target_currency", "source_currency"):
            if kwargs.get(key) is not None:
                body[key] = kwargs[key]
        return self._private_post("/exchange/v1/orders/create", body)

    def place_order(self, *args: Any, **kwargs: Any) -> Any:
        if not self._allow_order_writes:
            raise LiveTradingDisabledError(
                "place_order is hard-disabled (allow_order_writes=False)."
            )
        return self.create_order(*args, **kwargs)

    def cancel_order(self, *args: Any, **kwargs: Any) -> Any:
        if not self._allow_order_writes:
            raise LiveTradingDisabledError(
                "cancel_order is hard-disabled (allow_order_writes=False)."
            )
        body: dict[str, Any] = {}
        if args:
            body["id"] = args[0]
        if kwargs.get("id") is not None:
            body["id"] = kwargs["id"]
        if kwargs.get("client_order_id") is not None:
            body["client_order_id"] = kwargs["client_order_id"]
        return self._private_post("/exchange/v1/orders/cancel", body)

    # --- internals --------------------------------------------------------

    def _require_credentials(self) -> None:
        if not self._api_key or not self._api_secret:
            raise CoinDCXAuthError(
                "CoinDCX API key/secret required for private endpoints"
            )

    def _timestamp_ms(self) -> int:
        return int(round(time.time() * 1000))

    def _assert_path_allowed(self, path: str) -> None:
        if _path_is_forbidden(path) and not self._allow_order_writes:
            raise LiveTradingDisabledError(
                f"network call to order write path is forbidden "
                f"(allow_order_writes=False): {path}"
            )

    def _private_post(self, path: str, body: MutableMapping[str, Any]) -> Any:
        self._assert_path_allowed(path)
        self._require_credentials()
        payload = dict(body)
        payload.setdefault("timestamp", self._timestamp_ms())
        signature = sign_payload(payload, self._api_secret)
        headers = build_private_headers(self._api_key, signature)
        headers["User-Agent"] = self.user_agent
        json_body = serialize_body(payload)
        return self._request(
            "POST",
            path,
            content=json_body,
            headers=headers,
            signed=True,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        content: str | bytes | None = None,
        headers: Mapping[str, str] | None = None,
        signed: bool = False,
    ) -> Any:
        self._assert_path_allowed(path)
        request_id = uuid.uuid4().hex[:12]
        merged: dict[str, str] = {
            "User-Agent": self.user_agent,
            "Accept": "application/json",
            "X-Request-ID": request_id,
        }
        if headers:
            merged.update(headers)

        attempt = 0
        last_exc: Exception | None = None
        while attempt <= self.max_retries:
            try:
                logger.info(
                    "coindcx_request method=%s path=%s request_id=%s attempt=%s signed=%s",
                    method,
                    path,
                    request_id,
                    attempt,
                    signed,
                )
                # Never log headers (may contain signature) or body content with secrets.
                response = self._client.request(
                    method,
                    path,
                    params=dict(params) if params else None,
                    content=content,
                    headers=merged,
                )
                return self._handle_response(response, request_id=request_id)
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_exc = exc
                if attempt >= self.max_retries:
                    break
                # Rate-limit / retry stub with jitter (careful - exponential + jitter).
                sleep_s = (0.25 * (2**attempt)) + random.uniform(0, 0.25)
                logger.warning(
                    "coindcx_retry request_id=%s attempt=%s reason=%s sleep=%.3f",
                    request_id,
                    attempt,
                    type(exc).__name__,
                    sleep_s,
                )
                time.sleep(sleep_s)
                attempt += 1
            except CoinDCXAPIError:
                raise
            except LiveTradingDisabledError:
                raise

        safe = _redact_text(
            str(last_exc or "request failed"),
            secret=self._api_secret,
            api_key=self._api_key,
        )
        raise CoinDCXAPIError(
            f"CoinDCX request failed after retries: {safe}",
            request_id=request_id,
        )

    def _handle_response(self, response: httpx.Response, *, request_id: str) -> Any:
        status = response.status_code
        # Rate-limit stub: surface clearly; caller may retry at higher layer.
        if status == 429:
            raise CoinDCXAPIError(
                "CoinDCX rate limited (429)",
                status_code=429,
                request_id=request_id,
            )
        if status in (401, 403):
            # Do not dump headers or body that might echo signature.
            raise CoinDCXAuthError(
                f"CoinDCX auth failed (HTTP {status})",
                status_code=status,
                request_id=request_id,
            )
        if status >= 400:
            # Truncate body; redact any accidental secret echo.
            snippet = _redact_text(
                (response.text or "")[:200],
                secret=self._api_secret,
                api_key=self._api_key,
            )
            raise CoinDCXAPIError(
                f"CoinDCX HTTP {status}: {snippet}",
                status_code=status,
                request_id=request_id,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise CoinDCXAPIError(
                "CoinDCX response was not JSON",
                status_code=status,
                request_id=request_id,
            ) from None


def client_from_settings(settings: Any | None = None) -> CoinDCXClient:
    """Build a client from Settings / env defaults."""
    if settings is None:
        from config.settings import get_settings

        settings = get_settings()
    return CoinDCXClient(
        base_url=getattr(settings, "COINDCX_BASE_URL", "https://api.coindcx.com"),
        api_key=getattr(settings, "COINDCX_API_KEY", "") or "",
        api_secret=getattr(settings, "COINDCX_API_SECRET", "") or "",
        user_agent=getattr(settings, "COINDCX_USER_AGENT", DEFAULT_USER_AGENT)
        or DEFAULT_USER_AGENT,
        timeout_sec=float(getattr(settings, "COINDCX_TIMEOUT_SEC", 30.0)),
    )
