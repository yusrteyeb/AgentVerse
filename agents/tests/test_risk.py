import logging
import os

import grpc
import pytest

from agentverse_agents.common.convert import brief_to_proto
from agentverse_agents.common.models import AgentOutput, Severity
from agentverse_agents.common.server import start_server
from agentverse_agents.proto import agents_pb2 as pb
from agentverse_agents.proto import agents_pb2_grpc as pb_grpc
from agentverse_agents.risk import RiskAgent
from agentverse_agents.risk.agent import recompute_risk_counts
from agentverse_agents.risk.mock import analyze

EXPECTED_UNITS = {"high_risks": "count", "medium_risks": "count", "low_risks": "count", "residual_risk": "1-5"}

# Findings: 2 HIGH, 1 MEDIUM, 1 LOW, but the model claims 0 / 5 / 9 and residual 7.3.
WRONG_LLM_JSON = {
    "score": 55,
    "summary": "Deux risques majeurs.",
    "findings": [
        {"title": "Agrément", "detail": "Probabilité élevée, impact bloquant.", "severity": "HIGH"},
        {"title": "Trésorerie", "detail": "Probabilité élevée, impact élevé.", "severity": "HIGH"},
        {"title": "Adoption", "detail": "Probabilité moyenne.", "severity": "MEDIUM"},
        {"title": "Fournisseur cloud", "detail": "Probabilité faible.", "severity": "LOW"},
    ],
    "recommendations": ["Partenaire agréé", "Lever des fonds", "Pilote client"],
    "metrics": [
        {"name": "high_risks", "value": 0, "unit": "count"},
        {"name": "medium_risks", "value": 5, "unit": "count"},
        {"name": "low_risks", "value": 9, "unit": "count"},
        {"name": "residual_risk", "value": 7.3, "unit": "1-5"},
    ],
    "confidence": 0.65,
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


def assert_counts_match(out: AgentOutput) -> None:
    m = metrics_of(out)
    for sev, name in ((Severity.HIGH, "high_risks"), (Severity.MEDIUM, "medium_risks"), (Severity.LOW, "low_risks")):
        assert m[name] == sum(f.severity is sev for f in out.findings), name


VARIANTS = [
    {},
    {"sector": "FinTech", "description": "Paiement mobile et crédit pour les commerçants.", "budget": 20000},
    {"sector": "Santé", "description": "Téléconsultation pour les patients en zone rurale.", "budget": 300000},
    {"sector": "Tourisme", "description": "Réservation d'hôtels de charme.", "horizon_months": 2},
    {"sector": "EdTech", "description": "Cours en ligne avec IA pour lycéens.", "budget": 5000},
    {"title": "Annuaire des artisans", "sector": "Services", "description": "Un annuaire simple des artisans.",
     "target_market": "Artisans de la région", "assumptions": None, "budget": 500000},
]


@pytest.mark.parametrize("update", VARIANTS)
async def test_agent_output_is_consistent(brief, update):
    b = brief.model_copy(update=update)
    out, model = await RiskAgent().analyze(b)
    assert model == "mock"
    assert {m.name: m.unit for m in out.metrics} == EXPECTED_UNITS
    assert 4 <= len(out.findings) <= 8 and len(out.recommendations) >= 3
    assert_counts_match(out)
    m = metrics_of(out)
    assert 1 <= m["residual_risk"] <= 5
    if m["high_risks"]:
        assert out.recommendations
    severities = [f.severity for f in out.findings]
    assert severities == sorted(severities, key=["HIGH", "MEDIUM", "LOW"].index)  # HIGH first


def test_mitigations_follow_high_and_medium_risks_in_order(brief):
    out = analyze(brief.model_copy(update=VARIANTS[1]))
    serious = [f for f in out.findings if f.severity is not Severity.LOW]
    assert len(out.recommendations) >= len(serious)
    assert sum(f.severity is Severity.HIGH for f in out.findings) >= 2  # under-funded fintech


def test_score_is_consistent_with_severities(brief):
    safe = analyze(brief.model_copy(update=VARIANTS[5]))
    risky = analyze(brief.model_copy(update=VARIANTS[1]))
    assert safe.score >= 75 > 50 > risky.score
    assert metrics_of(safe)["residual_risk"] < metrics_of(risky)["residual_risk"]


def test_mock_is_deterministic_and_input_sensitive(brief):
    assert analyze(brief) == analyze(brief.model_copy())
    assert analyze(brief) != analyze(brief.model_copy(update={"budget": 5000}))


def test_recompute_overrides_wrong_counts(caplog):
    out = AgentOutput.model_validate(WRONG_LLM_JSON)
    with caplog.at_level(logging.WARNING):
        fixed = recompute_risk_counts(out)
    assert metrics_of(fixed) == {"high_risks": 2, "medium_risks": 1, "low_risks": 1, "residual_risk": 5}
    assert "overridden" in caplog.text


def test_recompute_adds_missing_counts():
    out = AgentOutput.model_validate({**WRONG_LLM_JSON, "metrics": []})
    assert metrics_of(recompute_risk_counts(out)) == {"high_risks": 2, "medium_risks": 1, "low_risks": 1}


async def test_llm_path_over_grpc_recomputes_counts(brief):
    llm = FakeLLM()
    server, port = await start_server(RiskAgent(llm), 0, host="127.0.0.1")
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            resp = await pb_grpc.AgentServiceStub(channel).Analyze(
                pb.AnalyzeRequest(analysis_id="a-1", project=brief_to_proto(brief), language="fr")
            )
    finally:
        await server.stop(None)

    system, _ = llm.calls[0]
    assert "risk manager" in system and "plafonnent" in system and "protection des données" in system
    assert resp.agent == "risk" and resp.model == "claude-sonnet-5-5" and resp.score == 55
    assert {m.name: (m.value, m.unit) for m in resp.metrics} == {
        "high_risks": (2, "count"), "medium_risks": (1, "count"), "low_risks": (1, "count"), "residual_risk": (5, "1-5"),
    }
    assert list(resp.recommendations) == WRONG_LLM_JSON["recommendations"]


@pytest.mark.live
@pytest.mark.skipif(not os.environ.get("ANTHROPIC_API_KEY"), reason="ANTHROPIC_API_KEY not set")
async def test_live_risk_agent(brief):
    from agentverse_agents.common.llm import AnthropicLLMClient
    from agentverse_agents.common.settings import Settings

    settings = Settings(llm_provider="anthropic", anthropic_api_key=os.environ["ANTHROPIC_API_KEY"])
    out, model = await RiskAgent(AnthropicLLMClient(settings)).analyze(brief)
    assert model == settings.llm_model
    assert {m.name: m.unit for m in out.metrics} == EXPECTED_UNITS
    assert_counts_match(out)
