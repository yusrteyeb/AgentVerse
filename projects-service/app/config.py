"""Service configuration (env vars, see docs/ARCHITECTURE.md §7)."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "sqlite:///./data/projects.db"
    orchestrator_mode: Literal["mock", "http"] = "mock"
    orchestrator_url: str = "http://localhost:8002"
    callback_base_url: str = "http://localhost:8001"
    report_wsdl_url: str = "http://localhost:8003/soap?wsdl"
    internal_token: str = "dev-internal-token"
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
