"""Pydantic models shared by all agents.

Validators are lenient on purpose: LLM output is clamped, rounded, trimmed and capped
instead of being rejected, so a slightly-off answer still produces a valid response.
"""

from __future__ import annotations

import math
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator

MAX_FINDINGS = 8
MAX_RECOMMENDATIONS = 8
MAX_METRICS = 20
MAX_SHORT_LEN = 200
MAX_TEXT_LEN = 2000


def _trim(value: Any, max_len: int) -> Any:
    if isinstance(value, str):
        return value.strip()[:max_len].rstrip()
    return value


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class Finding(BaseModel):
    title: str
    detail: str
    severity: Severity

    @field_validator("title", mode="before")
    @classmethod
    def _trim_title(cls, v: Any) -> Any:
        return _trim(v, MAX_SHORT_LEN)

    @field_validator("detail", mode="before")
    @classmethod
    def _trim_detail(cls, v: Any) -> Any:
        return _trim(v, MAX_TEXT_LEN)

    @field_validator("severity", mode="before")
    @classmethod
    def _upper_severity(cls, v: Any) -> Any:
        return v.strip().upper() if isinstance(v, str) else v


class Metric(BaseModel):
    name: str
    value: float
    unit: str

    @field_validator("name", "unit", mode="before")
    @classmethod
    def _trim_short(cls, v: Any) -> Any:
        return _trim(v, MAX_SHORT_LEN)

    @field_validator("value", mode="before")
    @classmethod
    def _finite(cls, v: Any) -> Any:
        if _is_number(v) and not math.isfinite(v):
            return 0.0
        return v


class ProjectBrief(BaseModel):
    """Project fields sent to the agents (ARCHITECTURE §4)."""

    project_id: str = ""
    title: str
    description: str
    sector: str = ""
    target_market: str = ""
    budget: float = 0.0
    currency: str = "TND"
    horizon_months: int = 12
    assumptions: str | None = None

    @field_validator("title", "description", "sector", "target_market", mode="before")
    @classmethod
    def _strip(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("currency", mode="before")
    @classmethod
    def _currency(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip().upper() or "TND"
        return v

    @field_validator("assumptions", mode="before")
    @classmethod
    def _empty_to_none(cls, v: Any) -> Any:
        if isinstance(v, str):
            return v.strip() or None
        return v


class AgentOutput(BaseModel):
    """What an agent produces; also the JSON schema the LLM is constrained to."""

    score: int = Field(description="Score de 0 à 100, plus élevé = plus favorable")
    summary: str = Field(description="Synthèse de l'analyse en français (3 à 5 phrases)")
    findings: list[Finding] = Field(
        default_factory=list, description=f"Constats, au plus {MAX_FINDINGS}"
    )
    recommendations: list[str] = Field(
        default_factory=list, description=f"Recommandations concrètes, au plus {MAX_RECOMMENDATIONS}"
    )
    metrics: list[Metric] = Field(
        default_factory=list, description="Indicateurs chiffrés obligatoires (noms et unités exacts)"
    )
    confidence: float = Field(description="Confiance dans l'analyse, entre 0.0 et 1.0")

    @field_validator("score", mode="before")
    @classmethod
    def _clamp_score(cls, v: Any) -> Any:
        if isinstance(v, str):
            try:
                v = float(v.strip())
            except ValueError:
                return v
        if _is_number(v):
            if not math.isfinite(v):
                return 0
            return int(min(100, max(0, round(v))))
        return v

    @field_validator("confidence", mode="before")
    @classmethod
    def _clamp_confidence(cls, v: Any) -> Any:
        if _is_number(v):
            if not math.isfinite(v):
                return 0.0
            return float(min(1.0, max(0.0, v)))
        return v

    @field_validator("summary", mode="before")
    @classmethod
    def _trim_summary(cls, v: Any) -> Any:
        return _trim(v, MAX_TEXT_LEN)

    @field_validator("findings", mode="before")
    @classmethod
    def _cap_findings(cls, v: Any) -> Any:
        return v[:MAX_FINDINGS] if isinstance(v, list) else v

    @field_validator("recommendations", mode="before")
    @classmethod
    def _cap_recommendations(cls, v: Any) -> Any:
        if isinstance(v, list):
            cleaned = [_trim(r, MAX_TEXT_LEN) for r in v]
            return [r for r in cleaned if r != ""][:MAX_RECOMMENDATIONS]
        return v

    @field_validator("metrics", mode="before")
    @classmethod
    def _cap_metrics(cls, v: Any) -> Any:
        return v[:MAX_METRICS] if isinstance(v, list) else v
