"""Service configuration (env vars, see docs/ARCHITECTURE.md §7)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    reports_dir: str = "./data/reports"
    reports_db: str = "./data/reports.db"
    public_soap_url: str = "http://localhost:8003/soap"


@lru_cache
def get_settings() -> Settings:
    return Settings()
