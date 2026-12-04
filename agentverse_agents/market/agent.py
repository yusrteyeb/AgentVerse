from __future__ import annotations

import logging

from ..common.base import CURRENCY, BaseAgent
from ..common.models import AgentOutput, Metric, ProjectBrief
from . import mock, prompts

logger = logging.getLogger(__name__)

SIZE_METRICS = ("tam", "sam", "som")


def enforce_market_sizes(output: AgentOutput) -> AgentOutput:
    """Invariant tam >= sam >= som: if violated, reassign the three values in descending order."""
    by_name = {m.name: m for m in output.metrics}
    if not all(name in by_name for name in SIZE_METRICS):
        return output
    values = [by_name[name].value for name in SIZE_METRICS]
    ordered = sorted(values, reverse=True)
    if values == ordered:
        return output
    logger.warning("[market] tam >= sam >= som violated %s; reordering to %s", values, ordered)
    fixed = dict(zip(SIZE_METRICS, ordered))
    metrics = [
        Metric(name=m.name, value=fixed[m.name], unit=m.unit) if m.name in fixed else m for m in output.metrics
    ]
    return output.model_copy(update={"metrics": metrics})


class MarketAgent(BaseAgent):
    name = "market"
    system_prompt = prompts.SYSTEM_PROMPT
    required_metrics = {
        "tam": CURRENCY,
        "sam": CURRENCY,
        "som": CURRENCY,
        "competitors_count": "count",
        "demand_level": "1-5",
    }

    def mock_analyze(self, brief: ProjectBrief) -> AgentOutput:
        return mock.analyze(brief)

    def post_process(self, output: AgentOutput, brief: ProjectBrief) -> AgentOutput:
        return enforce_market_sizes(output)
