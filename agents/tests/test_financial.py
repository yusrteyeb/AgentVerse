import os

import grpc
import pytest

from agentverse_agents.common.convert import brief_to_proto
from agentverse_agents.common.models import AgentOutput, Severity
from agentverse_agents.common.server import start_server
from agentverse_agents.financial import FinancialAgent
from agentverse_agents.financial.mock import analyze
from agentverse_agents.proto import agents_pb2 as pb
from agentverse_agents.proto import agents_pb2_grpc as pb_grpc

EXPECTED_UNITS = {
    "initial_investment": "TND",
    "monthly_operating_cost": "TND",
    "revenue_year1": "TND",
    "break_even_months": "months",
    "roi_3y": "%",
}

LLM_JSON = {
    "score": 68,
    "summary": "Projet viable sous réserve d'un financement complémentaire.",
    "findings": [
        {"title": "Sous-financement", "detail": "Écart de 15 000 TND.", "severity": "HIGH"},
        {"title": "Hypothèse de prix", "detail": "Commission de 8 %.", "severity": "MEDIUM"},
        {"title": "Coûts maîtrisés", "detail": "Équipe réduite.", "severity": "LOW"},
    ],
    "recommendations": ["Lever 15 000 TND", "Tester les prix", "Mutualiser les locaux"],
    "metrics": [
        {"name": "initial_investment", "value": 65000, "unit": "TND"},
        {"name": "monthly_operating_cost", "value": 4200, "unit": "TND"},
        {"name": "revenue_year1", "value": 48000, "unit": "TND"},
        {"name": "break_even_months", "value": 20, "unit": "months"},
        {"name": "roi_3y", "value": 35, "unit": "%"},
    ],
    "confidence": 0.7,
}


class FakeLLM:
    model = "claude-sonnet-5-5"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, system, user, output_model):
        self.calls.append((system, user))
        return output_model.model_validate(LLM_JSON)


def test_mock_output_is_valid_with_all_metrics(brief):
    out = analyze(brief)
    assert isinstance(out, AgentOutput)
    assert {m.name: m.unit for m in out.metrics} == EXPECTED_UNITS
    assert 0 <= out.score <= 100 and 0 <= out.confidence <= 1
    assert 3 <= len(out.findings) <= 4 and 3 <= len(out.recommendations) <= 4
    assert brief.title in out.summary


def test_mock_is_deterministic_and_budget_sensitive(brief):
    assert analyze(brief) == analyze(brief.model_copy())
    assert analyze(brief) != analyze(brief.model_copy(update={"budget": 120000}))


def test_mock_uses_project_currency(brief):
    out = analyze(brief.model_copy(update={"currency": "EUR"}))
    assert {m.name: m.unit for m in out.metrics}["revenue_year1"] == "EUR"


def test_mock_ranges_over_many_projects(brief):
    for i in range(200):
        out = analyze(brief.model_copy(update={"title": f"Projet {i}", "budget": 1000 * (i + 1)}))
        metrics = {m.name: m.value for m in out.metrics}
        assert 6 <= metrics["break_even_months"] <= 48
        assert metrics["initial_investment"] > 0 and metrics["monthly_operating_cost"] > 0
        assert 10 <= out.score <= 95


def test_mock_flags_underfunding_as_high(brief):
    out = analyze(brief.model_copy(update={"budget": 0}))
    assert out.findings[0].severity is Severity.HIGH
    assert out.findings[0].title == "Sous-financement du projet"


def test_mock_funding_tiers_match_figures(brief):
    for i in range(200):
        b = brief.model_copy(update={"title": f"Projet {i}"})
        out = analyze(b)
        investment = {m.name: m.value for m in out.metrics}["initial_investment"]
        first = out.findings[0]
        if b.budget < 0.9 * investment:
            assert first.severity is Severity.HIGH
        elif b.budget < investment:
            assert first.severity is Severity.MEDIUM and "juste" in first.title
        else:
            assert first.severity is Severity.LOW and "cohérent" in first.title


async def test_mock_agent_reports_mock_model(brief):
    out, model = await FinancialAgent().analyze(brief)
    assert model == "mock" and out == analyze(brief)


async def test_llm_path_over_grpc(brief):
    llm = FakeLLM()
    server, port = await start_server(FinancialAgent(llm), 0, host="127.0.0.1")
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            resp = await pb_grpc.AgentServiceStub(channel).Analyze(
                pb.AnalyzeRequest(analysis_id="a-1", project=brief_to_proto(brief), language="fr")
            )
    finally:
        await server.stop(None)

    system, user = llm.calls[0]
    assert "analyste financier senior" in system and "Réponds exclusivement en français" in system
    assert brief.title in user and "roi_3y (unité : %)" in user
    assert resp.agent == "financial" and resp.model == "claude-sonnet-5-5"
    assert resp.score == 68
    assert [f.severity for f in resp.findings] == [pb.HIGH, pb.MEDIUM, pb.LOW]
    assert {m.name: (m.value, m.unit) for m in resp.metrics} == {
        m["name"]: (m["value"], m["unit"]) for m in LLM_JSON["metrics"]
    }


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set")
async def test_live_financial_agent(brief):
    from agentverse_agents.common.llm import AnthropicLLMClient
    from agentverse_agents.common.settings import Settings

    settings = Settings(llm_provider="anthropic", anthropic_api_key=os.environ["ANTHROPIC_API_KEY"])
    out, model = await FinancialAgent(AnthropicLLMClient(settings)).analyze(brief)
    assert model == settings.llm_model
    assert {m.name: m.unit for m in out.metrics} == EXPECTED_UNITS
    assert out.findings and out.recommendations
