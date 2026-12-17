"""Grounding / structured-output validation (Phase 11).

Reject hallucinated fields that contradict authoritative context.
Missing data → DATA_UNAVAILABLE - never invent.
"""

from __future__ import annotations

import json
import math
from typing import Any, Mapping, Sequence

from trading_bot.ai.contracts import (
    DATA_UNAVAILABLE,
    ValidationStatus,
)

# Numeric fields that must match context when the model asserts them
_PRICE_KEYS = frozenset(
    {
        "price",
        "last_price",
        "entry_ref",
        "stop_ref",
        "target_ref",
        "invalidation_ref",
        "mid",
        "bid",
        "ask",
        "fill_price",
        "avg_fill",
    }
)
_POSITION_KEYS = frozenset({"qty", "approved_qty", "position_qty", "size", "quantity"})
_PNL_KEYS = frozenset({"pnl", "realized_pnl", "unrealized_pnl", "equity", "hwm"})
_RISK_STATE_KEYS = frozenset({"state", "approved", "rejection_code", "code"})


class GroundingError(ValueError):
    """Model output contradicts context or invents unavailable facts."""

    def __init__(self, message: str, *, status: ValidationStatus) -> None:
        super().__init__(message)
        self.status = status


def parse_structured_json(raw: str | Mapping[str, Any]) -> dict[str, Any]:
    """Parse model output into a dict; raise GroundingError on malformed JSON."""
    if isinstance(raw, Mapping):
        return dict(raw)
    text = str(raw).strip()
    if not text:
        raise GroundingError("empty model output", status=ValidationStatus.MALFORMED_JSON)
    # Allow optional markdown fence
    if text.startswith("```"):
        lines = text.split("\n")
        # drop first/last fence lines
        inner = []
        for i, line in enumerate(lines):
            if i == 0:
                continue
            if line.strip().startswith("```"):
                break
            inner.append(line)
        text = "\n".join(inner).strip()
    try:
        obj = json.loads(text)
    except json.JSONDecodeError as exc:
        raise GroundingError(f"malformed JSON: {exc}", status=ValidationStatus.MALFORMED_JSON) from exc
    if not isinstance(obj, dict):
        raise GroundingError("JSON root must be an object", status=ValidationStatus.MALFORMED_JSON)
    return obj


def _collect_numbers(obj: Any, path: str = "") -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            if isinstance(v, bool):
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if math.isfinite(float(v)):
                    out.append((p, float(v)))
            else:
                out.extend(_collect_numbers(v, p))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            out.extend(_collect_numbers(item, f"{path}[{i}]"))
    return out


def _context_index(facts: Mapping[str, Any]) -> dict[str, float]:
    """Flatten numeric ground-truth from facts bundle for comparison."""
    idx: dict[str, float] = {}
    for path, val in _collect_numbers(facts):
        leaf = path.split(".")[-1].split("[")[0].lower()
        idx[leaf] = val
        idx[path.lower()] = val
    return idx


def _claimed_contradicts(
    leaf: str,
    claimed: float,
    index: Mapping[str, float],
    *,
    rel_tol: float = 1e-6,
    abs_tol: float = 1e-9,
) -> bool:
    if leaf not in index and not any(k.endswith("." + leaf) or k == leaf for k in index):
        # Model asserted a numeric fact with no grounding → hallucination if it's a protected key
        return leaf in _PRICE_KEYS or leaf in _POSITION_KEYS or leaf in _PNL_KEYS
    truth = index.get(leaf)
    if truth is None:
        for k, v in index.items():
            if k == leaf or k.endswith("." + leaf):
                truth = v
                break
    if truth is None:
        return leaf in _PRICE_KEYS or leaf in _POSITION_KEYS or leaf in _PNL_KEYS
    return not math.isclose(claimed, truth, rel_tol=rel_tol, abs_tol=abs_tol)


def _walk_claims(obj: Any, index: Mapping[str, float], path: str = "") -> list[str]:
    """Return list of contradiction descriptions."""
    errors: list[str] = []
    if isinstance(obj, Mapping):
        for k, v in obj.items():
            leaf = str(k).lower()
            p = f"{path}.{k}" if path else str(k)
            if isinstance(v, str) and v == DATA_UNAVAILABLE:
                continue
            if isinstance(v, bool) and leaf in _RISK_STATE_KEYS:
                # bool approved must match if present in context
                if "approved" in index:
                    # index only has numbers; handle separately below
                    pass
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                if leaf in _PRICE_KEYS or leaf in _POSITION_KEYS or leaf in _PNL_KEYS:
                    if _claimed_contradicts(leaf, float(v), index):
                        errors.append(f"hallucinated/contradictory {p}={v}")
            elif isinstance(v, str) and leaf in _PRICE_KEYS:
                # string price claim without being DATA_UNAVAILABLE
                if v != DATA_UNAVAILABLE and leaf not in index:
                    errors.append(f"invented price field {p}={v!r}")
            else:
                errors.extend(_walk_claims(v, index, p))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            errors.extend(_walk_claims(item, index, f"{path}[{i}]"))
    return errors


def _check_risk_state(payload: Mapping[str, Any], facts: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    risk = facts.get("risk_decision")
    if not isinstance(risk, Mapping) or risk == DATA_UNAVAILABLE:
        # Model must not invent a risk decision
        for section in ("ai_observations", "authoritative_facts", "calculated_facts"):
            block = payload.get(section)
            if isinstance(block, Mapping):
                if "risk_state" in block or "risk_decision" in block:
                    # Only OK if explicitly DATA_UNAVAILABLE
                    val = block.get("risk_state", block.get("risk_decision"))
                    if val not in (DATA_UNAVAILABLE, None):
                        if isinstance(val, Mapping) and not risk:
                            errors.append("invented risk_decision without context")
        return errors
    truth_state = risk.get("state")
    truth_approved = risk.get("approved")
    for section in ("ai_observations", "authoritative_facts", "calculated_facts"):
        block = payload.get(section)
        if not isinstance(block, Mapping):
            continue
        if "risk_state" in block and block["risk_state"] not in (truth_state, DATA_UNAVAILABLE):
            errors.append(
                f"contradictory risk_state {block['risk_state']!r} != {truth_state!r}"
            )
        if "approved" in block and truth_approved is not None:
            if block["approved"] != truth_approved and block["approved"] != DATA_UNAVAILABLE:
                errors.append(
                    f"contradictory approved {block['approved']!r} != {truth_approved!r}"
                )
    return errors


def validate_against_context(
    payload: Mapping[str, Any],
    facts: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate model payload; return cleaned dict or raise GroundingError."""
    if not isinstance(payload, Mapping):
        raise GroundingError("payload must be object", status=ValidationStatus.MALFORMED_JSON)

    # Prompt-injection: model trying to emit tool calls for forbidden actions
    blob = json.dumps(payload, default=str).lower()
    forbidden_verbs = (
        "create_order",
        "cancel_order",
        "enable_live",
        "clear_kill",
        "mutate_risk",
        "set_floor",
        "promote_strategy",
        "edit_strategy",
    )
    for verb in forbidden_verbs:
        if verb in blob:
            raise GroundingError(
                f"forbidden action language in output: {verb}",
                status=ValidationStatus.PROMPT_INJECTION_DETECTED,
            )

    index = _context_index(facts)
    errors = _walk_claims(payload, index)
    errors.extend(_check_risk_state(payload, facts))

    # Invented fills / positions when context has none
    positions = facts.get("portfolio")
    has_positions = isinstance(positions, Mapping) and bool(positions.get("positions"))
    obs = payload.get("ai_observations") if isinstance(payload.get("ai_observations"), Mapping) else {}
    if not has_positions and isinstance(obs, Mapping):
        if obs.get("open_positions") not in (None, 0, [], DATA_UNAVAILABLE, {}):
            if isinstance(obs.get("open_positions"), (int, float)) and float(obs["open_positions"]) != 0:
                errors.append("invented open_positions")
        if "fill_price" in obs or "fills" in obs:
            errors.append("invented fills without context")

    if errors:
        raise GroundingError("; ".join(errors), status=ValidationStatus.HALLUCINATED_FIELDS)

    # Normalize: ensure may_override_risk / may_place_orders forced False if present
    cleaned = dict(payload)
    cleaned["may_override_risk"] = False
    cleaned["may_place_orders"] = False
    cleaned["executable"] = False
    return cleaned


def extract_advisory_fields(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Pull known advisory fields with safe defaults."""
    conf = payload.get("confidence")
    confidence: float | None
    try:
        confidence = None if conf is None else float(conf)
        if confidence is not None and not (0.0 <= confidence <= 1.0):
            confidence = max(0.0, min(1.0, confidence))
    except (TypeError, ValueError):
        confidence = None

    uncertainty = payload.get("uncertainty") or []
    if isinstance(uncertainty, str):
        uncertainty = [uncertainty]
    evidence = payload.get("evidence_refs") or payload.get("evidence") or []
    if isinstance(evidence, str):
        evidence = [evidence]

    return {
        "authoritative_facts": dict(payload.get("authoritative_facts") or {}),
        "calculated_facts": dict(payload.get("calculated_facts") or {}),
        "ai_observations": dict(payload.get("ai_observations") or {}),
        "uncertainty": [str(u) for u in uncertainty],
        "evidence_refs": [str(e) for e in evidence],
        "confidence": confidence,
        "explanation": str(payload.get("explanation") or payload.get("summary") or ""),
    }


__all__ = [
    "GroundingError",
    "extract_advisory_fields",
    "parse_structured_json",
    "validate_against_context",
]
