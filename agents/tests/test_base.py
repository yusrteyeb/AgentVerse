import logging

from agentverse_agents.common.base import CURRENCY, BaseAgent, seed_from
from agentverse_agents.common.models import AgentOutput, Metric, ProjectBrief
from agentverse_agents.common.prompting import COMMON_INSTRUCTIONS


class DemoAgent(BaseAgent):
    name = "financial"
    system_prompt = "Tu es un analyste financier."
    required_metrics = {"initial_investment": CURRENCY, "break_even_months": "months"}

    def mock_analyze(self, brief: ProjectBrief) -> AgentOutput:
        rng = seed_from(brief)
        return AgentOutput(
            score=rng.randint(40, 90),
            summary="Analyse simulée.",
            metrics=[
                Metric(name="initial_investment", value=brief.budget, unit=brief.currency),
                Metric(name="break_even_months", value=rng.randint(6, 36), unit="months"),
            ],
            confidence=0.5,
        )


class FakeLLM:
    model = "fake-model"

    def __init__(self, output: AgentOutput) -> None:
        self.output = output
        self.calls: list[tuple[str, str]] = []

    async def complete_json(self, system, user, output_model):
        self.calls.append((system, user))
        assert output_model is AgentOutput
        return self.output


def test_seed_from_is_deterministic_and_project_specific(brief):
    assert seed_from(brief).random() == seed_from(brief.model_copy()).random()
    other = brief.model_copy(update={"budget": 50001})
    assert seed_from(brief).random() != seed_from(other).random()


def test_user_prompt_contains_all_fields(brief):
    prompt = DemoAgent().build_user_prompt(brief)
    for text in (brief.title, brief.description, brief.sector, brief.target_market,
                 "50 000 TND", "12 mois", brief.assumptions, "initial_investment (unité : TND)"):
        assert text in prompt


def test_user_prompt_without_assumptions(brief):
    prompt = DemoAgent().build_user_prompt(brief.model_copy(update={"assumptions": None}))
    assert "Aucune hypothèse fournie." in prompt


def test_system_prompt_appends_common_block():
    prompt = DemoAgent().full_system_prompt
    assert prompt.startswith("Tu es un analyste financier.")
    assert prompt.endswith(COMMON_INSTRUCTIONS)


async def test_analyze_mock_mode(brief):
    output, model = await DemoAgent().analyze(brief)
    assert model == "mock"
    assert output == (await DemoAgent().analyze(brief))[0]  # reproducible
    assert [m.name for m in output.metrics] == ["initial_investment", "break_even_months"]


async def test_analyze_llm_mode_fills_missing_metrics(brief, caplog):
    llm_output = AgentOutput(
        score=80,
        summary="Analyse LLM.",
        metrics=[Metric(name="break_even_months", value=14, unit="mois"), Metric(name="extra", value=1, unit="x")],
        confidence=0.8,
    )
    llm = FakeLLM(llm_output)
    with caplog.at_level(logging.WARNING):
        output, model = await DemoAgent(llm).analyze(brief)
    assert model == "fake-model" and len(llm.calls) == 1
    assert output.score == 80
    metrics = {m.name: m for m in output.metrics}
    assert metrics["initial_investment"].value == 50000 and metrics["initial_investment"].unit == "TND"
    assert metrics["break_even_months"].value == 14 and metrics["break_even_months"].unit == "months"
    assert "extra" in metrics
    assert "missing mandatory metrics ['initial_investment']" in caplog.text
