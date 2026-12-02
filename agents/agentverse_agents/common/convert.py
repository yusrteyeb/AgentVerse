"""Conversions between the generated protobuf messages and the pydantic models."""

from __future__ import annotations

from ..proto import agents_pb2 as pb
from .models import AgentOutput, Finding, Metric, ProjectBrief, Severity

_SEVERITY_TO_PB = {Severity.LOW: pb.LOW, Severity.MEDIUM: pb.MEDIUM, Severity.HIGH: pb.HIGH}
_SEVERITY_FROM_PB = {v: k for k, v in _SEVERITY_TO_PB.items()}


def brief_from_proto(msg: pb.ProjectBrief) -> ProjectBrief:
    return ProjectBrief(
        project_id=msg.project_id,
        title=msg.title,
        description=msg.description,
        sector=msg.sector,
        target_market=msg.target_market,
        budget=msg.budget,
        currency=msg.currency or "TND",
        horizon_months=msg.horizon_months or 12,
        assumptions=msg.assumptions or None,
    )


def brief_to_proto(brief: ProjectBrief) -> pb.ProjectBrief:
    return pb.ProjectBrief(
        project_id=brief.project_id,
        title=brief.title,
        description=brief.description,
        sector=brief.sector,
        target_market=brief.target_market,
        budget=brief.budget,
        currency=brief.currency,
        horizon_months=brief.horizon_months,
        assumptions=brief.assumptions or "",
    )


def output_to_response(output: AgentOutput, agent: str, model: str) -> pb.AnalyzeResponse:
    return pb.AnalyzeResponse(
        agent=agent,
        score=output.score,
        summary=output.summary,
        findings=[
            pb.Finding(title=f.title, detail=f.detail, severity=_SEVERITY_TO_PB[f.severity])
            for f in output.findings
        ],
        recommendations=list(output.recommendations),
        metrics=[pb.Metric(name=m.name, value=m.value, unit=m.unit) for m in output.metrics],
        confidence=output.confidence,
        model=model,
    )


def response_to_output(msg: pb.AnalyzeResponse) -> AgentOutput:
    """Inverse of output_to_response (SEVERITY_UNSPECIFIED is read as LOW)."""
    return AgentOutput(
        score=msg.score,
        summary=msg.summary,
        findings=[
            Finding(
                title=f.title,
                detail=f.detail,
                severity=_SEVERITY_FROM_PB.get(f.severity, Severity.LOW),
            )
            for f in msg.findings
        ],
        recommendations=list(msg.recommendations),
        metrics=[Metric(name=m.name, value=m.value, unit=m.unit) for m in msg.metrics],
        confidence=msg.confidence,
    )
