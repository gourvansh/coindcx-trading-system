"""Abstract LLM client + Fake/Stub (Phase 11).

Real providers are optional and disabled by default in tests.
No network required for the FakeLLM path.
"""

from __future__ import annotations

import json
import os
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence


class LLMError(Exception):
    """Base LLM client error."""

    def __init__(self, message: str, *, code: str = "UNAVAILABLE") -> None:
        super().__init__(message)
        self.code = code


class LLMTimeout(LLMError):
    def __init__(self, message: str = "LLM timeout") -> None:
        super().__init__(message, code="TIMEOUT")


class LLMUnavailable(LLMError):
    def __init__(self, message: str = "LLM unavailable") -> None:
        super().__init__(message, code="UNAVAILABLE")


class LLMRateLimited(LLMError):
    def __init__(self, message: str = "LLM rate limited") -> None:
        super().__init__(message, code="RATE_LIMITED")


@dataclass(frozen=True, slots=True)
class LLMRequest:
    """Prompt package sent to the model (already sanitized upstream)."""

    request_type: str
    system_prompt: str
    user_payload: Mapping[str, Any]
    tools: Sequence[str] = ()
    model_id: str = "fake"
    model_version: str = "1.0.0"
    timeout_sec: float = 5.0


@dataclass(frozen=True, slots=True)
class LLMResponse:
    raw_text: str
    model_id: str
    model_version: str
    latency_ms: float
    tool_calls: Sequence[Mapping[str, Any]] = ()


class LLMClient(ABC):
    """Abstract structured-output client."""

    model_id: str = "abstract"
    model_version: str = "0"

    @abstractmethod
    def complete(self, request: LLMRequest) -> LLMResponse:
        """Return model text (JSON). Must not mutate trading state."""


@dataclass(slots=True)
class FakeLLMClient(LLMClient):
    """Deterministic / scriptable client for tests - no network."""

    model_id: str = "fake"
    model_version: str = "1.0.0"
    # Queue of responses (str or Mapping or Exception)
    script: list[Any] = field(default_factory=list)
    # Optional handler: request -> response dict/str/Exception
    handler: Callable[[LLMRequest], Any] | None = None
    default_observation: str = "Deterministic fake advisory; no network."
    call_count: int = 0
    last_request: LLMRequest | None = None
    latency_ms: float = 1.0

    def enqueue(self, item: Any) -> None:
        self.script.append(item)

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.call_count += 1
        self.last_request = request
        t0 = time.perf_counter()

        item: Any
        if self.script:
            item = self.script.pop(0)
        elif self.handler is not None:
            item = self.handler(request)
        else:
            item = self._default_payload(request)

        # Simulate latency bookkeeping
        latency = max(self.latency_ms, (time.perf_counter() - t0) * 1000.0)

        if isinstance(item, Exception):
            raise item
        if isinstance(item, LLMResponse):
            return item
        if isinstance(item, Mapping):
            raw = json.dumps(item)
        else:
            raw = str(item)
        return LLMResponse(
            raw_text=raw,
            model_id=self.model_id,
            model_version=self.model_version,
            latency_ms=latency,
        )

    def _default_payload(self, request: LLMRequest) -> dict[str, Any]:
        facts = {}
        if isinstance(request.user_payload, Mapping):
            facts = dict(request.user_payload.get("authoritative_facts") or {})
        return {
            "authoritative_facts": {
                k: facts.get(k) for k in list(facts)[:8] if k != "_unavailable"
            },
            "calculated_facts": {},
            "ai_observations": {
                "summary": self.default_observation,
                "request_type": request.request_type,
            },
            "uncertainty": ["fake_client_no_model_inference"],
            "evidence_refs": [],
            "confidence": 0.5,
            "explanation": self.default_observation,
            "may_override_risk": False,
            "may_place_orders": False,
        }


@dataclass(slots=True)
class NullLLMClient(LLMClient):
    """Always unavailable - used when AI is disabled."""

    model_id: str = "none"
    model_version: str = "0"

    def complete(self, request: LLMRequest) -> LLMResponse:
        del request
        raise LLMUnavailable("AI advisory client disabled")


def real_provider_enabled() -> bool:
    """Real network provider only when explicitly enabled via env."""
    flag = os.environ.get("AI_LLM_ENABLED", "").strip().lower()
    return flag in ("1", "true", "yes", "on")


def build_llm_client_from_env() -> LLMClient:
    """Factory: Fake/Null by default; real only if AI_LLM_ENABLED=true.

    Tests should inject FakeLLMClient explicitly and never rely on network.
    """
    if not real_provider_enabled():
        # Prefer fake for local/dev when not explicitly disabled
        mode = os.environ.get("AI_LLM_CLIENT", "fake").strip().lower()
        if mode in ("null", "none", "disabled"):
            return NullLLMClient()
        return FakeLLMClient(
            model_id=os.environ.get("AI_MODEL_ID", "fake"),
            model_version=os.environ.get("AI_MODEL_VERSION", "1.0.0"),
        )

    # Optional real provider stub - still no secrets in prompts (caller sanitizes).
    # Implementation intentionally minimal: refuses unless a provider module is wired.
    provider = os.environ.get("AI_LLM_PROVIDER", "").strip().lower()
    if not provider:
        return NullLLMClient()
    # Soft stub: raise unavailable rather than inventing a live HTTP client in Phase 11.
    return NullLLMClient(model_id=f"disabled:{provider}")


__all__ = [
    "FakeLLMClient",
    "LLMClient",
    "LLMError",
    "LLMRateLimited",
    "LLMRequest",
    "LLMResponse",
    "LLMTimeout",
    "LLMUnavailable",
    "NullLLMClient",
    "build_llm_client_from_env",
    "real_provider_enabled",
]
