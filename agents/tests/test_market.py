import logging
import os

import grpc
import pytest

from agentverse_agents.common.convert import brief_to_proto
from agentverse_agents.common.models import AgentOutput, Severity
from agentverse_agents.common.server import start_server
from agentverse_agents.market import MarketAgent
from agentverse_agents.market.agent import enforce_market_sizes
from agentverse_agents.market.mock import analyze, detect_breadth, detect_sector
from agentverse_agents.proto import agents_pb2 as pb
from agentverse_agents.proto import agents_pb2_grpc as pb_grpc

EXPECTED_UNITS = {"tam": "TND", "sam": "TND", "som": "TND", "competitors_count": "count", "demand_level": "1-5"}

# Deliberately wrong: som > tam > sam.
WRONG_LLM_JSON = {
    "score": 70,
    "summary": "Marché porteur.",
    "findings": [
        {"title": "Segments", "detail": "Restaurants indépendants.", "severity": "LOW"},
        {"title": "Hypothèses TAM", "detail": "4 000 restaurants.", "severity": "MEDIUM"},
        {"title": "Concurrence", "detail": "Grossistes.", "severity": "MEDIUM"},
    ],
    "recommendations": ["Pilote avec 10 restaurants", "Tester les prix", "Partenariat avec une fédération"],
    "metrics": [
        {"name": "tam", "value": 80_000_000, "unit": "TND"},
        {"name": "sam", "value": 5_000_000, "unit": "TND"},
        {"name": "som", "value": 120_000_000, "unit": "TND"},
        {"name": "competitors_count", "value": 6, "unit": "count"},
        {"name": "demand_level", "value": 4, "unit": "1-5"},
    ],
    "confidence": 0.6,
}


class FakeLLM:
    model = "claude-sonnet-5-5"

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, system, user, output_model):
        self.calls.append((system, user))
        return output_model.model_validate(WRONG_LLM_JSON)


def metrics_of(out: AgentOutput) -> dict[str, float]:
    return {m.name: m.value for m in out.metrics}


def test_mock_output_is_valid_with_all_metrics(brief):
    out = analyze(brief)
    assert isinstance(out, AgentOutput)
    assert {m.name: m.unit for m in out.metrics} == EXPECTED_UNITS
    assert 3 <= len(out.findings) <= 6 and 3 <= len(out.recommendations) <= 5
    assert brief.title in out.summary


def test_mock_is_deterministic_and_input_sensitive(brief):
    assert analyze(brief) == analyze(brief.model_copy())
    assert analyze(brief) != analyze(brief.model_copy(update={"budget": 150000}))


def test_mock_sizes_are_ordered_and_ranges_hold(brief):
    sectors = ["Agritech", "FinTech", "Santé", "Tourisme", "EdTech", "E-commerce", "Logistique"]
    targets = ["PME tunisiennes", "Restaurants du Grand Tunis", "Marché maghrébin et Afrique", "Particuliers"]
    for i in range(210):
        out = analyze(brief.model_copy(update={
            "title": f"Projet {i}", "sector": sectors[i % 7], "target_market": targets[i % 4], "budget": 3000 * i,
        }))
        m = metrics_of(out)
        assert m["tam"] >= m["sam"] >= m["som"] > 0
        assert 2 <= m["competitors_count"] <= 25
        assert 1 <= m["demand_level"] <= 5
        assert 10 <= out.score <= 95


def test_sector_and_breadth_detection(brief):
    assert detect_sector(brief).label == "agritech"
    assert detect_sector(brief.model_copy(update={"sector": "FinTech"})).label == "fintech"
    # An unknown declared sector keeps its name (generic sizing profile); see the CT-06 regression below.
    assert detect_sector(brief.model_copy(update={"sector": "Logistique", "title": "X", "description": "Un outil."})).label == "Logistique"
    assert detect_sector(brief.model_copy(update={"sector": "", "title": "X", "description": "Un outil."})).label == "services"
    assert detect_breadth(brief)[0] == "locale"
    assert detect_breadth(brief.model_copy(update={"target_market": "PME tunisiennes"}))[0] == "nationale"
    assert detect_breadth(brief.model_copy(update={"target_market": "Afrique francophone"}))[0] == "internationale"


def test_broader_target_means_larger_sam(brief):
    local = brief.model_copy(update={"target_market": "Restaurants de Sfax"})
    wide = brief.model_copy(update={"target_market": "Restaurants du Maghreb"})
    m_local, m_wide = metrics_of(analyze(local)), metrics_of(analyze(wide))
    assert m_wide["sam"] / m_wide["tam"] > m_local["sam"] / m_local["tam"]


def test_enforce_market_sizes_reorders_and_warns(caplog):
    out = AgentOutput.model_validate(WRONG_LLM_JSON)
    with caplog.at_level(logging.WARNING):
        fixed = enforce_market_sizes(out)
    m = metrics_of(fixed)
    assert (m["tam"], m["sam"], m["som"]) == (120_000_000, 80_000_000, 5_000_000)
    assert m["competitors_count"] == 6
    assert "tam >= sam >= som violated" in caplog.text
    assert enforce_market_sizes(fixed) == fixed  # already ordered: unchanged


async def test_llm_path_over_grpc_fixes_order(brief, caplog):
    llm = FakeLLM()
    server, port = await start_server(MarketAgent(llm), 0, host="127.0.0.1")
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            with caplog.at_level(logging.WARNING):
                resp = await pb_grpc.AgentServiceStub(channel).Analyze(
                    pb.AnalyzeRequest(analysis_id="a-1", project=brief_to_proto(brief), language="fr")
                )
    finally:
        await server.stop(None)

    system, user = llm.calls[0]
    assert "analyste de marché" in system and "TAM ≥ SAM ≥ SOM" in system
    assert brief.target_market in user and "demand_level (unité : 1-5)" in user
    assert resp.agent == "market" and resp.model == "claude-sonnet-5-5" and resp.score == 70
    metrics = {m.name: (m.value, m.unit) for m in resp.metrics}
    assert metrics["tam"] == (120_000_000, "TND")
    assert metrics["sam"] == (80_000_000, "TND")
    assert metrics["som"] == (5_000_000, "TND")
    assert "violated" in caplog.text


def test_competition_severity(brief):
    for i in range(100):
        out = analyze(brief.model_copy(update={"title": f"Projet {i}", "sector": "E-commerce"}))
        competition = next(f for f in out.findings if f.title.startswith("Concurrence"))
        count = metrics_of(out)["competitors_count"]
        expected = Severity.HIGH if count > 15 else Severity.MEDIUM if count > 8 else Severity.LOW
        assert competition.severity is expected


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set")
async def test_live_market_agent(brief):
    from agentverse_agents.common.llm import AnthropicLLMClient
    from agentverse_agents.common.settings import Settings

    settings = Settings(llm_provider="anthropic", anthropic_api_key=os.environ["ANTHROPIC_API_KEY"])
    out, model = await MarketAgent(AnthropicLLMClient(settings)).analyze(brief)
    m = metrics_of(out)
    assert model == settings.llm_model
    assert {x.name: x.unit for x in out.metrics} == EXPECTED_UNITS
    assert m["tam"] >= m["sam"] >= m["som"]


# Regression (CT-06, integration issue "Mock market agent ignores an unknown declared sector").
COVOITURAGE = "Application mobile de covoiturage pour étudiants, avec paiement intégré et notation des conducteurs."


@pytest.mark.parametrize("description", [COVOITURAGE, COVOITURAGE.replace(", avec paiement intégré", "")])
def test_unknown_declared_sector_is_kept(brief, description):
    b = brief.model_copy(update={"title": "Covoit'Campus", "sector": "Mobilité", "description": description})
    assert detect_sector(b).label == "Mobilité"
    out = analyze(b)
    text = " ".join([out.summary] + [f.detail for f in out.findings])
    assert "(Mobilité)" in out.summary and "secteur Mobilité" in text
    for wrong in ("fintech", "edtech", "banques", "portefeuilles mobiles"):
        assert wrong not in text


def test_sector_guessed_only_when_not_declared(brief):
    b = brief.model_copy(update={"sector": "", "description": COVOITURAGE})
    assert detect_sector(b).label == "fintech"  # "paiement" in the description
    # "Plateforme de livraison agricole": "livraison" (e-commerce) is checked before "agricole".
    assert detect_sector(brief.model_copy(update={"sector": "  "})).label == "e-commerce"
