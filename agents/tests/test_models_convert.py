import pytest
from pydantic import ValidationError

from agentverse_agents.common.convert import (
    brief_from_proto,
    brief_to_proto,
    output_to_response,
    response_to_output,
)
from agentverse_agents.common.models import AgentOutput, Finding, Metric, ProjectBrief, Severity
from agentverse_agents.proto import agents_pb2 as pb


def make_output(**overrides) -> AgentOutput:
    data = {
        "score": 72,
        "summary": "Projet viable.",
        "findings": [{"title": "Risque A", "detail": "Détail", "severity": "HIGH"}],
        "recommendations": ["Faire X"],
        "metrics": [{"name": "break_even_months", "value": 18, "unit": "months"}],
        "confidence": 0.7,
    }
    data.update(overrides)
    return AgentOutput.model_validate(data)


@pytest.mark.parametrize(("raw", "expected"), [(150, 100), (-5, 0), (72.6, 73), ("64", 64), (float("nan"), 0)])
def test_score_is_clamped_and_rounded(raw, expected):
    assert make_output(score=raw).score == expected


@pytest.mark.parametrize(("raw", "expected"), [(1.5, 1.0), (-0.2, 0.0), (0.42, 0.42)])
def test_confidence_is_clamped(raw, expected):
    assert make_output(confidence=raw).confidence == expected


def test_lists_are_capped_and_text_trimmed():
    out = make_output(
        summary="  résumé  ",
        findings=[{"title": f" F{i} ", "detail": "d", "severity": "low"} for i in range(12)],
        recommendations=[f" R{i} " for i in range(12)] + ["   "],
    )
    assert out.summary == "résumé"
    assert len(out.findings) == 8
    assert out.findings[0].title == "F0"
    assert out.findings[0].severity is Severity.LOW
    assert len(out.recommendations) == 8
    assert out.recommendations[0] == "R0"


def test_long_text_is_truncated():
    out = make_output(summary="x" * 5000, findings=[{"title": "t" * 500, "detail": "d", "severity": "MEDIUM"}])
    assert len(out.summary) == 2000
    assert len(out.findings[0].title) == 200


def test_invalid_severity_is_rejected():
    with pytest.raises(ValidationError):
        Finding(title="t", detail="d", severity="CRITICAL")


def test_brief_normalisation():
    b = ProjectBrief(title=" T ", description=" D ", currency="tnd", assumptions="   ")
    assert (b.title, b.description, b.currency, b.assumptions) == ("T", "D", "TND", None)


def test_brief_proto_round_trip(brief):
    msg = brief_to_proto(brief)
    assert isinstance(msg, pb.ProjectBrief)
    assert brief_from_proto(msg) == brief


def test_brief_from_proto_defaults():
    b = brief_from_proto(pb.ProjectBrief(title="T", description="D"))
    assert b.currency == "TND" and b.horizon_months == 12 and b.assumptions is None


def test_output_response_round_trip():
    out = make_output(
        findings=[
            Finding(title="a", detail="b", severity=Severity.LOW),
            Finding(title="c", detail="d", severity=Severity.MEDIUM),
            Finding(title="e", detail="f", severity=Severity.HIGH),
        ],
        metrics=[Metric(name="roi_3y", value=12.5, unit="%")],
    )
    resp = output_to_response(out, "financial", "mock")
    assert resp.agent == "financial" and resp.model == "mock" and resp.score == 72
    assert [f.severity for f in resp.findings] == [pb.LOW, pb.MEDIUM, pb.HIGH]
    assert response_to_output(resp) == out
