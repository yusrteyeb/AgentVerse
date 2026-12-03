"""Pydantic v2 schemas (contracts/projects.openapi.yaml, docs/ARCHITECTURE.md §4)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import ProjectStatus, Verdict


class ProjectCreate(BaseModel):
    """Editable fields of a project (= ProjectBrief)."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    title: Annotated[str, Field(min_length=3, max_length=120)]
    description: Annotated[str, Field(min_length=20, max_length=5000)]
    sector: Annotated[str, Field(min_length=2, max_length=60)]
    target_market: Annotated[str, Field(min_length=2, max_length=200)]
    budget: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")] = "TND"
    horizon_months: Annotated[int, Field(ge=1, le=120)] = 12
    assumptions: Annotated[str | None, Field(max_length=3000)] = None

    @field_validator("assumptions")
    @classmethod
    def blank_assumptions_to_none(cls, value: str | None) -> str | None:
        return value or None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    description: str
    sector: str
    target_market: str
    budget: float
    currency: str
    horizon_months: int
    assumptions: str | None
    status: ProjectStatus
    analysis_id: str | None
    report_id: str | None
    overall_score: int | None
    verdict: Verdict | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


class ProjectList(BaseModel):
    items: list[ProjectOut]
    total: int


class AnalyzeAccepted(BaseModel):
    project_id: str
    analysis_id: str
    status: Literal["ANALYZING"] = "ANALYZING"


class AnalysisCallback(BaseModel):
    """Sent by the Orchestrator when an analysis reaches DONE or FAILED."""

    analysis_id: str
    status: Literal["DONE", "FAILED"]
    overall_score: Annotated[int | None, Field(ge=0, le=100)] = None
    verdict: Verdict | None = None
    report_id: str | None = None
    error: str | None = None
