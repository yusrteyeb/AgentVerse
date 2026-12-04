"""Agent settings, read from environment variables (and an optional local .env file)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Set per entrypoint; each agent's __main__ supplies the default when unset.
    agent_name: str = ""
    grpc_port: int | None = None

    llm_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: SecretStr | None = None
    llm_model: str = "claude-sonnet-5-5"
    llm_max_tokens: int = 2000
    llm_timeout_s: float = 60.0
    # Thinking depth / token spend of the model (low | medium | high | xhigh | max).
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "low"
    # Server-side refusal fallback: a declined request is re-run on a substitute model.
    llm_fallbacks: bool = True


@lru_cache
def get_settings() -> Settings:
    return Settings()
