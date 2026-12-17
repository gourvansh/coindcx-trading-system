"""Evidence requirements for learning proposals (Phase 12).

No proposal from AI opinion alone. Missing evidence blocks promotion.
Insufficient sample → warnings (does not silently pass).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from trading_bot.learning.proposals import LearningProposal, ProposalOrigin


# Soft thresholds - warnings, not hard fails (except missing block for promotion).
MIN_TRADES_RECOMMENDED = 30
MIN_REGIME_BUCKET_TRADES = 5


REQUIRED_EVIDENCE_KEYS = frozenset(
    {
        "trade_count",
        "expectancy_r",
        "profit_factor",
        "max_drawdown",
        "win_rate",
        "dataset_ref",
        "config_fingerprint",
    }
)

OPTIONAL_METRIC_KEYS = frozenset(
    {
        "avg_r",
        "median_r",
        "avg_win",
        "avg_loss",
        "max_drawdown_duration_bars",
        "regime_performance",
        "rejection_frequency",
        "slippage_total",
        "fees_total",
        "paper_metrics",
        "walk_forward_metrics",
        "cost_sensitivity",
    }
)


@dataclass(frozen=True, slots=True)
class EvidenceCheck:
    ok_for_promotion: bool
    missing_keys: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok_for_promotion": self.ok_for_promotion,
            "missing_keys": list(self.missing_keys),
            "warnings": list(self.warnings),
            "notes": list(self.notes),
        }


def _merge_evidence(proposal: LearningProposal) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    hist = dict(proposal.historical_performance_evidence or {})
    merged.update(hist)
    for ref in proposal.evidence_references:
        if isinstance(ref, Mapping):
            # Prefer explicit metrics blobs
            metrics = ref.get("metrics")
            if isinstance(metrics, Mapping):
                for k, v in metrics.items():
                    merged.setdefault(k, v)
            for k in REQUIRED_EVIDENCE_KEYS | OPTIONAL_METRIC_KEYS:
                if k in ref and k not in merged:
                    merged[k] = ref[k]
    if proposal.dataset_ref and "dataset_ref" not in merged:
        merged["dataset_ref"] = proposal.dataset_ref
    if proposal.configuration_fingerprint and "config_fingerprint" not in merged:
        merged["config_fingerprint"] = proposal.configuration_fingerprint
    # Candidate metrics fill gaps
    for k, v in (proposal.candidate_metrics or {}).items():
        merged.setdefault(k, v)
    return merged


def check_evidence(proposal: LearningProposal) -> EvidenceCheck:
    """Validate measurable evidence. Opinion-only AI proposals fail promotion."""
    warnings: list[str] = []
    notes: list[str] = []
    missing: list[str] = []

    merged = _merge_evidence(proposal)
    for key in sorted(REQUIRED_EVIDENCE_KEYS):
        if key not in merged or merged[key] is None or merged[key] == "":
            missing.append(key)

    if proposal.origin is ProposalOrigin.AI and not proposal.evidence_references and not proposal.historical_performance_evidence:
        missing.append("evidence_references_or_historical_performance")
        warnings.append("AI-origin proposal lacks measurable evidence references")

    trade_count = merged.get("trade_count")
    try:
        tc = int(trade_count) if trade_count is not None else 0
    except (TypeError, ValueError):
        tc = 0
        warnings.append("trade_count not numeric")

    if tc < MIN_TRADES_RECOMMENDED:
        warnings.append(
            f"insufficient sample: trade_count={tc} < recommended {MIN_TRADES_RECOMMENDED}"
        )

    regime = merged.get("regime_performance")
    if isinstance(regime, Mapping):
        for name, bucket in regime.items():
            if isinstance(bucket, Mapping):
                n = int(bucket.get("trades") or bucket.get("trade_count") or 0)
                if n < MIN_REGIME_BUCKET_TRADES:
                    warnings.append(f"regime '{name}' low sample trades={n}")
    elif "regime_performance" not in merged:
        notes.append("regime_performance not provided")

    ok = len(missing) == 0
    return EvidenceCheck(
        ok_for_promotion=ok,
        missing_keys=tuple(missing),
        warnings=tuple(warnings),
        notes=tuple(notes),
    )


def evidence_blocks_promotion(proposal: LearningProposal) -> bool:
    return not check_evidence(proposal).ok_for_promotion


__all__ = [
    "EvidenceCheck",
    "MIN_REGIME_BUCKET_TRADES",
    "MIN_TRADES_RECOMMENDED",
    "OPTIONAL_METRIC_KEYS",
    "REQUIRED_EVIDENCE_KEYS",
    "check_evidence",
    "evidence_blocks_promotion",
]
