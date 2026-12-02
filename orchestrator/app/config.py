"""Orchestrator settings (ARCHITECTURE §7), read from env vars and an optional local .env file."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

AGENT_NAMES: tuple[str, ...] = ("financial", "technical", "market", "risk")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    orch_db: str = "./data/orchestrator.db"

    agents_mode: Literal["mock", "grpc"] = "mock"
    agent_financial_addr: str = "localhost:50051"
    agent_technical_addr: str = "localhost:50052"
    agent_market_addr: str = "localhost:50053"
    agent_risk_addr: str = "localhost:50054"
    agent_timeout_s: float = 90.0
    min_agents_ok: int = 3

    report_mode: Literal["mock", "soap"] = "mock"
    report_wsdl_url: str = "http://localhost:8003/soap?wsdl"

    internal_token: SecretStr = SecretStr("dev-internal-token")

    llm_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-sonnet-5-5"
    # Server-side refusal fallback (a declined summary request is re-run on a substitute model).
    llm_fallbacks: bool = True

    # Mock agents only: random per-agent delay range in seconds (simulates real latency).
    mock_agent_delay_min_s: float = 0.5
    mock_agent_delay_max_s: float = 2.5

    def agent_addr(self, name: str) -> str:
        return getattr(self, f"agent_{name}_addr")


@lru_cache
def get_settings() -> Settings:
    return Settings()
