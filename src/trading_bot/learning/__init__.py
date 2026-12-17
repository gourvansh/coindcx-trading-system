"""Learning package - Phase 12.

Lifecycle: OBSERVE → ANALYZE → PROPOSE → BACKTEST → WALK-FORWARD → PAPER
→ HUMAN REVIEW → VERSIONED PROMOTION.

Every output is a proposal. Production remains unchanged until explicit
human approve_and_promote. AI may help generate proposals but NEVER promote.
Learning never enables live trading or places orders.
"""

from __future__ import annotations

from trading_bot.learning.anti_overfit import (
    AntiOverfitError,
    SelectionRecord,
    assert_chronological_timestamps,
    assert_no_test_leakage,
    forbid_blind_optimize_loop,
    record_evaluated_config,
)
from trading_bot.learning.approval import ApprovalError, ApprovalService, build_human_review_packet
from trading_bot.learning.evidence import (
    EvidenceCheck,
    check_evidence,
    evidence_blocks_promotion,
)
from trading_bot.learning.fingerprint import (
    LEARNING_ENGINE_VERSION,
    ConfigurationFingerprint,
    fingerprint_payload,
)
from trading_bot.learning.journal import (
    JournalEvent,
    LearningJournal,
    LearningJournalEntry,
    LearningJournalKind,
    PaperJournal,
)
from trading_bot.learning.proposals import (
    GateStatus,
    HumanApprovalState,
    LearningProposal,
    ProposalOrigin,
    ProposalState,
    ProposalType,
    create_proposal,
    new_proposal_id,
)
from trading_bot.learning.safety import (
    ai_may_promote_proposal,
    learning_may_enable_live,
    learning_may_modify_production,
    learning_may_modify_risk,
    learning_may_place_orders,
    learning_production_config_writable,
)
from trading_bot.learning.service import LearningService
from trading_bot.learning.store import ProposalStore, ProposalStoreError
from trading_bot.learning.validation import GateResult, ValidationPipeline
from trading_bot.learning.versioning import StrategyVersionRecord, VersionRegistry, format_version_id

__all__ = [
    "LEARNING_ENGINE_VERSION",
    "AntiOverfitError",
    "ApprovalError",
    "ApprovalService",
    "ConfigurationFingerprint",
    "EvidenceCheck",
    "GateResult",
    "GateStatus",
    "HumanApprovalState",
    "JournalEvent",
    "LearningJournal",
    "LearningJournalEntry",
    "LearningJournalKind",
    "LearningProposal",
    "LearningService",
    "PaperJournal",
    "ProposalOrigin",
    "ProposalState",
    "ProposalStore",
    "ProposalStoreError",
    "ProposalType",
    "SelectionRecord",
    "StrategyVersionRecord",
    "ValidationPipeline",
    "VersionRegistry",
    "ai_may_promote_proposal",
    "assert_chronological_timestamps",
    "assert_no_test_leakage",
    "build_human_review_packet",
    "check_evidence",
    "create_proposal",
    "evidence_blocks_promotion",
    "fingerprint_payload",
    "forbid_blind_optimize_loop",
    "format_version_id",
    "learning_may_enable_live",
    "learning_may_modify_production",
    "learning_may_modify_risk",
    "learning_may_place_orders",
    "learning_production_config_writable",
    "new_proposal_id",
    "record_evaluated_config",
]
