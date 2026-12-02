"""Pydantic models matching contracts/orchestrator.openapi.yaml and contracts/synthesis.schema.json."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

AgentName = Literal["financial", "technical", "market", "risk"]


class Strict(BaseModel):
    """additionalProperties: false, as in the contracts."""

    model_config = ConfigDict(extra="forbid")


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class Verdict(str, Enum):
    GO = "GO"
    GO_WITH_CONDITIONS = "GO_WITH_CONDITIONS"
    NO_GO = "NO_GO"


class AnalysisStatus(str, Enum):
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class AgentStatus(str, Enum):
    PENDING = "PENDING"
    OK = "OK"
    FAILED = "FAILED"


# --------------------------------------------------------------------------- requests


class ProjectBrief(Strict):
    title: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=20, max_length=5000)
    sector: str = Field(min_length=2, max_length=60)
    target_market: str = Field(min_length=2, max_length=200)
    budget: float = Field(ge=0)
    currency: str = Field(default="TND", pattern=r"^[A-Z]{3}$")
    horizon_months: int = Field(default=12, ge=1, le=120)
    assumptions: str | None = Field(default=None, max_length=3000)


class AnalysisCreate(Strict):
    project_id: str = Field(min_length=1)
    callback_url: str = Field(examples=["http://localhost:8001/projects/<id>/analysis"])
    project: ProjectBrief

    @field_validator("callback_url")
    @classmethod
    def _http_url(cls, v: str) -> str:
        if not v.startswith(("http://", "https://")):
            raise ValueError("callback_url must be an http(s) URL")
        return v


# --------------------------------------------------------------------------- results


class Finding(Strict):
    title: str
    detail: str
    severity: Severity


class Metric(Strict):
    name: str
    value: float
    unit: str


class AgentResult(Strict):
    agent: AgentName
    status: AgentStatus = AgentStatus.PENDING
    score: int | None = Field(default=None, ge=0, le=100)
    summary: str | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    findings: list[Finding] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    metrics: list[Metric] = Field(default_factory=list)
    error: str | None = None
    duration_ms: int | None = Field(default=None, ge=0)


class Synthesis(Strict):
    overall_score: int = Field(ge=0, le=100)
    verdict: Verdict
    executive_summary: str
    key_risks: list[str] = Field(default_factory=list, max_length=5)
    next_steps: list[str] = Field(default_factory=list, max_length=6)
    missing_agents: list[AgentName] = Field(default_factory=list)
    weights_used: dict[AgentName, float] = Field(default_factory=dict)


class AgentsResults(Strict):
    financial: AgentResult
    technical: AgentResult
    market: AgentResult
    risk: AgentResult


class AnalysisView(Strict):
    analysis_id: str
    project_id: str
    status: AnalysisStatus
    created_at: datetime
    updated_at: datetime
    agents: AgentsResults
    synthesis: Synthesis | None = None
    report_id: str | None = None
    error: str | None = None


# --------------------------------------------------------------------------- other responses


class AnalysisAccepted(Strict):
    analysis_id: str
    status: Literal["PENDING"] = "PENDING"


class AnalysisSummary(Strict):
    analysis_id: str
    project_id: str
    status: AnalysisStatus
    created_at: datetime


class AnalysisList(Strict):
    items: list[AnalysisSummary]


class AgentsHealth(Strict):
    financial: Literal["up", "down"]
    technical: Literal["up", "down"]
    market: Literal["up", "down"]
    risk: Literal["up", "down"]


class Health(Strict):
    status: Literal["ok"] = "ok"
    service: Literal["orchestrator"] = "orchestrator"
    agents: AgentsHealth


class AnalysisCallback(Strict):
    """Body PATCHed to callback_url (AnalysisCallback of contracts/projects.openapi.yaml)."""

    analysis_id: str
    status: Literal["DONE", "FAILED"]
    overall_score: int | None = Field(default=None, ge=0, le=100)
    verdict: Verdict | None = None
    report_id: str | None = None
    error: str | None = None
