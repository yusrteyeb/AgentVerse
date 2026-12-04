import os

import grpc
import pytest

from agentverse_agents.common.convert import brief_to_proto
from agentverse_agents.common.models import AgentOutput, Severity
from agentverse_agents.common.server import start_server
from agentverse_agents.proto import agents_pb2 as pb
from agentverse_agents.proto import agents_pb2_grpc as pb_grpc
from agentverse_agents.technical import TechnicalAgent
from agentverse_agents.technical.mock import analyze, detect_features

EXPECTED_UNITS = {"complexity": "1-5", "team_size": "people", "mvp_duration": "months", "tech_readiness": "%"}

LLM_JSON = {
    "score": 64,
    "summary": "Faisable avec une équipe de cinq personnes.",
    "findings": [
        {"title": "Stack recommandée", "detail": "React Native, FastAPI, PostgreSQL.", "severity": "LOW"},
        {"title": "Intégration paiement", "detail": "Agrément requis.", "severity": "MEDIUM"},
        {"title": "Montée en charge", "detail": "Pics aux heures de commande.", "severity": "MEDIUM"},
    ],
    "recommendations": ["Réduire le MVP", "Recruter un développeur mobile", "Prévoir des tests de charge"],
    "metrics": [
        {"name": "complexity", "value": 3, "unit": "1-5"},
        {"name": "team_size", "value": 5, "unit": "people"},
        {"name": "mvp_duration", "value": 6, "unit": "months"},
        {"name": "tech_readiness", "value": 80, "unit": "%"},
    ],
    "confidence": 0.75,
}


class FakeLLM:
    model = "claude-sonnet-5-5"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, system, user, output_model):
        self.calls.append((system, user))
        return output_model.model_validate(LLM_JSON)


def metrics_of(out: AgentOutput) -> dict[str, float]:
    return {m.name: m.value for m in out.metrics}


def test_mock_output_is_valid_with_all_metrics(brief):
    out = analyze(brief)
    assert isinstance(out, AgentOutput)
    assert {m.name: m.unit for m in out.metrics} == EXPECTED_UNITS
    assert 3 <= len(out.findings) <= 6 and 3 <= len(out.recommendations) <= 5
    stack = [f for f in out.findings if f.title == "Stack recommandée"]
    assert len(stack) == 1 and stack[0].severity is Severity.LOW


def test_mock_is_deterministic_and_input_sensitive(brief):
    assert analyze(brief) == analyze(brief.model_copy())
    assert analyze(brief) != analyze(brief.model_copy(update={"budget": 400000}))


def test_keywords_are_detected(brief):
    labels = {f.label for f in detect_features(brief.model_copy(update={
        "description": "Application mobile avec IA, paiement en ligne et capteurs IoT sur une blockchain.",
    }))}
    assert labels >= {"application mobile", "intelligence artificielle", "paiement en ligne", "objets connectés", "blockchain"}
    # "ia" must match as a word only, not inside other words.
    assert not detect_features(brief.model_copy(update={
        "title": "Projet social", "description": "Un réseau social via partenariat local.", "sector": "Services",
        "assumptions": None,
    }))


def test_keywords_raise_complexity(brief):
    plain = brief.model_copy(update={
        "title": "Site vitrine", "description": "Un site web présentant les produits d'un artisan local.",
        "sector": "Artisanat", "assumptions": None,
    })
    heavy = plain.model_copy(update={
        "description": "Plateforme mobile avec IA, blockchain et capteurs IoT pour tracer les produits d'un artisan.",
    })
    low, high = metrics_of(analyze(plain)), metrics_of(analyze(heavy))
    assert low["complexity"] <= 2 and high["complexity"] == 5
    assert high["team_size"] > low["team_size"]
    assert high["mvp_duration"] > low["mvp_duration"]
    assert high["tech_readiness"] < low["tech_readiness"]
    assert analyze(heavy).score < analyze(plain).score


def test_mock_ranges_over_many_projects(brief):
    for i in range(200):
        out = analyze(brief.model_copy(update={"title": f"Projet {i}", "budget": 2000 * i}))
        m = metrics_of(out)
        assert 1 <= m["complexity"] <= 5
        assert 2 <= m["team_size"] <= 12
        assert 2 <= m["mvp_duration"] <= 18
        assert 20 <= m["tech_readiness"] <= 95
        assert 10 <= out.score <= 95


def test_mvp_beyond_horizon_is_flagged(brief):
    out = analyze(brief.model_copy(update={"horizon_months": 1}))
    flagged = [f for f in out.findings if f.title == "Durée du MVP supérieure à l'horizon du projet"]
    assert flagged and flagged[0].severity is Severity.HIGH


async def test_llm_path_over_grpc(brief):
    llm = FakeLLM()
    server, port = await start_server(TechnicalAgent(llm), 0, host="127.0.0.1")
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            resp = await pb_grpc.AgentServiceStub(channel).Analyze(
                pb.AnalyzeRequest(analysis_id="a-1", project=brief_to_proto(brief), language="fr")
            )
    finally:
        await server.stop(None)

    system, user = llm.calls[0]
    assert "CTO" in system and "Stack recommandée" in system and "Réponds exclusivement en français" in system
    assert brief.description in user and "tech_readiness (unité : %)" in user
    assert resp.agent == "technical" and resp.model == "claude-sonnet-5-5" and resp.score == 64
    assert [f.severity for f in resp.findings] == [pb.LOW, pb.MEDIUM, pb.MEDIUM]
    assert {m.name: (m.value, m.unit) for m in resp.metrics} == {
        m["name"]: (m["value"], m["unit"]) for m in LLM_JSON["metrics"]
    }


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set")
async def test_live_technical_agent(brief):
    from agentverse_agents.common.llm import AnthropicLLMClient
    from agentverse_agents.common.settings import Settings

    settings = Settings(llm_provider="anthropic", anthropic_api_key=os.environ["ANTHROPIC_API_KEY"])
    out, model = await TechnicalAgent(AnthropicLLMClient(settings)).analyze(brief)
    assert model == settings.llm_model
    assert {m.name: m.unit for m in out.metrics} == EXPECTED_UNITS
    assert out.findings and out.recommendations
