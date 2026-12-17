"""Application settings - Phase 1+ hardened pydantic validation.

Loads from environment / .env. No real secrets are embedded.
Defaults are fail-closed: MODE=PAPER, ENABLE_LIVE_ORDERS=False.
Unknown/dangerous values fail validation rather than silent coerce.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from trading_bot.types import (
    CapitalConfig,
    CapitalState,
    Mode,
    RiskLimitsConfig,
    parse_strict_bool,
)

_CONFIG_DIR = Path(__file__).resolve().parent
_DEFAULT_CAPITAL_YAML = _CONFIG_DIR / "capital.yaml"


def load_capital_yaml(path: Path | str | None = None) -> CapitalConfig:
    """Load and validate config/capital.yaml into a typed CapitalConfig."""
    import yaml

    yaml_path = Path(path) if path is not None else _DEFAULT_CAPITAL_YAML
    raw: dict[str, Any]
    with yaml_path.open(encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh) or {}
    if not isinstance(loaded, dict):
        raise ValueError(f"capital.yaml root must be a mapping: {yaml_path}")
    raw = loaded
    risk_raw = raw.get("risk") or {}
    if not isinstance(risk_raw, dict):
        raise ValueError("capital.yaml 'risk' must be a mapping")
    risk = RiskLimitsConfig(
        max_risk_per_trade=float(risk_raw.get("max_risk_per_trade", 0.005)),
        max_daily_loss=float(risk_raw.get("max_daily_loss", 0.02)),
        max_weekly_loss=float(risk_raw.get("max_weekly_loss", 0.05)),
        max_total_drawdown=float(risk_raw.get("max_total_drawdown", 0.10)),
        max_open_positions=int(risk_raw.get("max_open_positions", 2)),
        max_total_exposure=float(risk_raw.get("max_total_exposure", 0.50)),
        min_rr_after_costs=float(risk_raw.get("min_rr_after_costs", 1.5)),
        signal_score_threshold=float(risk_raw.get("signal_score_threshold", 70)),
        max_consecutive_losses=int(risk_raw.get("max_consecutive_losses", 3)),
        min_net_edge_r=float(risk_raw.get("min_net_edge_r", 0.2)),
        reject_min_order_overrisk=parse_strict_bool(
            risk_raw.get("reject_min_order_overrisk", True),
            field_name="reject_min_order_overrisk",
        ),
    )
    return CapitalConfig(
        total_capital=float(raw.get("total_capital", 1000)),
        trading_capital=float(raw.get("trading_capital", 500)),
        protected_floor=float(raw.get("protected_floor", 500)),
        floor_buffer=float(raw.get("floor_buffer", 25)),
        risk=risk,
    )


class Settings(BaseSettings):
    """Fail-closed runtime settings with strict validation."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Mode / live lock
    MODE: Mode = Mode.PAPER
    ENABLE_LIVE_ORDERS: bool = False

    # Capital (INR)
    TOTAL_CAPITAL: float = Field(default=1000.0, gt=0)
    TRADING_CAPITAL: float = Field(default=500.0, gt=0)
    PROTECTED_FLOOR: float = Field(default=500.0, gt=0)
    FLOOR_BUFFER: float = Field(default=25.0, ge=0)

    # Risk limits
    MAX_RISK_PER_TRADE: float = Field(default=0.005, gt=0)
    MAX_DAILY_LOSS: float = Field(default=0.02, gt=0)
    MAX_WEEKLY_LOSS: float = Field(default=0.05, gt=0)
    MAX_TOTAL_DRAWDOWN: float = Field(default=0.10, gt=0)
    MAX_OPEN_POSITIONS: int = Field(default=2, ge=1)
    MAX_TOTAL_EXPOSURE: float = Field(default=0.50, gt=0, le=1.0)
    MIN_RR_AFTER_COSTS: float = Field(default=1.5, gt=0)
    SIGNAL_SCORE_THRESHOLD: float = Field(default=70.0, ge=0)
    # After this many consecutive closed losses, pause new entries (no revenge sizing).
    MAX_CONSECUTIVE_LOSSES: int = Field(default=3, ge=1)
    # Minimum expected net edge after fees+slippage, as a fraction of risk (R).
    MIN_NET_EDGE_R: float = Field(default=0.2, ge=0)
    # Hard rule: if CoinDCX min order size would require modeled risk
    # above MAX_RISK_PER_TRADE, REJECT - never inflate risk to meet exchange minimum.
    REJECT_MIN_ORDER_OVERRISK: bool = True

    # Phase 3 - candle freshness (seconds); stale → NO_NEW_TRADE when blocking enabled
    CANDLE_MAX_AGE_SEC_1M: int = Field(default=120, gt=0)
    CANDLE_MAX_AGE_SEC_3M: int = Field(default=240, gt=0)
    CANDLE_MAX_AGE_SEC_5M: int = Field(default=360, gt=0)
    CANDLE_MAX_AGE_SEC_15M: int = Field(default=900, gt=0)
    CANDLE_MAX_AGE_SEC_30M: int = Field(default=1800, gt=0)
    CANDLE_MAX_AGE_SEC_1H: int = Field(default=4500, gt=0)
    CANDLE_MAX_AGE_SEC_4H: int = Field(default=18000, gt=0)
    CANDLE_MAX_AGE_SEC_1D: int = Field(default=90000, gt=0)
    # When True (default), unhealthy/stale market data blocks new entries.
    MARKET_DATA_STALE_BLOCKS_ENTRIES: bool = True

    # Exchange (empty keys by default - never print/commit secrets)
    COINDCX_API_KEY: str = ""
    COINDCX_API_SECRET: str = ""
    COINDCX_BASE_URL: str = "https://api.coindcx.com"
    COINDCX_USER_AGENT: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    )
    COINDCX_TIMEOUT_SEC: float = Field(default=30.0, gt=0)

    # Phase 13 - live execution gates (defaults fail-closed)
    # Allowed: mac | vps | mock_test. Empty → live gates fail.
    LIVE_EXECUTION_ENV: str = ""
    MAX_CANDIDATE_AGE_SEC: float = Field(default=120.0, gt=0)
    LIVE_AUTH_TTL_SEC: int = Field(default=900, gt=0)

    # Phase 15 - LIVE_TINY caps + checklist TTL + full-LIVE promotion lock
    # Defaults sized for ₹500 trading capital; never auto-enable.
    LIVE_TINY_MAX_ORDER_NOTIONAL_INR: float = Field(default=100.0, gt=0)
    LIVE_TINY_MAX_OPEN_NOTIONAL_INR: float = Field(default=200.0, gt=0)
    LIVE_TINY_MAX_DAILY_NOTIONAL_INR: float = Field(default=500.0, gt=0)
    LIVE_TINY_MAX_ORDERS_PER_DAY: int = Field(default=10, ge=1)
    TINY_LIVE_CHECKLIST_TTL_HOURS: float = Field(default=8.0, gt=0)
    # MODE=LIVE refused at boot / gates unless explicitly true (post-tiny promotion).
    ALLOW_FULL_LIVE: bool = False

    # Infra placeholders
    DATABASE_URL: str = "postgresql+psycopg://trading:trading@localhost:5432/trading_bot"
    REDIS_URL: str = "redis://localhost:6379/0"
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    DASHBOARD_HOST: str = "127.0.0.1"
    DASHBOARD_PORT: int = 8000
    DASHBOARD_AUTH_TOKEN: str = ""
    # Elevated token for emergency-stop / resume (optional; empty → auth token alone for local/dev)
    DASHBOARD_CONTROL_TOKEN: str = ""

    @field_validator("MODE", mode="before")
    @classmethod
    def _parse_mode(cls, v: object) -> Mode:
        return Mode.parse(v)

    @field_validator(
        "ENABLE_LIVE_ORDERS",
        "REJECT_MIN_ORDER_OVERRISK",
        "MARKET_DATA_STALE_BLOCKS_ENTRIES",
        "ALLOW_FULL_LIVE",
        mode="before",
    )
    @classmethod
    def _parse_bool_strict(cls, v: object, info: Any) -> bool:
        name = getattr(info, "field_name", "bool") or "bool"
        return parse_strict_bool(v, field_name=str(name))

    @model_validator(mode="after")
    def _validate_capital_invariants(self) -> "Settings":
        # Reuse CapitalState invariants (TOTAL >= floor; trading <= total - floor).
        CapitalState(
            total_capital=self.TOTAL_CAPITAL,
            trading_capital=self.TRADING_CAPITAL,
            protected_floor=self.PROTECTED_FLOOR,
            floor_buffer=self.FLOOR_BUFFER,
        )
        return self

    @property
    def operational_floor(self) -> float:
        """Operational floor = PROTECTED_FLOOR + FLOOR_BUFFER."""
        return float(self.PROTECTED_FLOOR) + float(self.FLOOR_BUFFER)

    @property
    def is_live_mode(self) -> bool:
        return self.MODE.is_live

    def capital_state(self) -> CapitalState:
        return CapitalState(
            total_capital=self.TOTAL_CAPITAL,
            trading_capital=self.TRADING_CAPITAL,
            protected_floor=self.PROTECTED_FLOOR,
            floor_buffer=self.FLOOR_BUFFER,
        )

    def risk_limits(self) -> RiskLimitsConfig:
        return RiskLimitsConfig(
            max_risk_per_trade=self.MAX_RISK_PER_TRADE,
            max_daily_loss=self.MAX_DAILY_LOSS,
            max_weekly_loss=self.MAX_WEEKLY_LOSS,
            max_total_drawdown=self.MAX_TOTAL_DRAWDOWN,
            max_open_positions=self.MAX_OPEN_POSITIONS,
            max_total_exposure=self.MAX_TOTAL_EXPOSURE,
            min_rr_after_costs=self.MIN_RR_AFTER_COSTS,
            signal_score_threshold=self.SIGNAL_SCORE_THRESHOLD,
            max_consecutive_losses=self.MAX_CONSECUTIVE_LOSSES,
            min_net_edge_r=self.MIN_NET_EDGE_R,
            reject_min_order_overrisk=self.REJECT_MIN_ORDER_OVERRISK,
        )

    def candle_max_age_map(self) -> dict[str, int]:
        """Per-timeframe max candle age in seconds (for FreshnessPolicy)."""
        return {
            "1m": int(self.CANDLE_MAX_AGE_SEC_1M),
            "3m": int(self.CANDLE_MAX_AGE_SEC_3M),
            "5m": int(self.CANDLE_MAX_AGE_SEC_5M),
            "15m": int(self.CANDLE_MAX_AGE_SEC_15M),
            "30m": int(self.CANDLE_MAX_AGE_SEC_30M),
            "1h": int(self.CANDLE_MAX_AGE_SEC_1H),
            "4h": int(self.CANDLE_MAX_AGE_SEC_4H),
            "1d": int(self.CANDLE_MAX_AGE_SEC_1D),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings loader."""
    return Settings()


@lru_cache(maxsize=1)
def get_capital_config(path: str | None = None) -> CapitalConfig:
    """Cached capital.yaml loader (validated typed object)."""
    return load_capital_yaml(path)
