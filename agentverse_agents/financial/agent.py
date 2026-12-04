from __future__ import annotations

from ..common.base import CURRENCY, BaseAgent
from ..common.models import AgentOutput, ProjectBrief
from . import mock, prompts


class FinancialAgent(BaseAgent):
    name = "financial"
    system_prompt = prompts.SYSTEM_PROMPT
    required_metrics = {
        "initial_investment": CURRENCY,
        "monthly_operating_cost": CURRENCY,
        "revenue_year1": CURRENCY,
        "break_even_months": "months",
        "roi_3y": "%",
    }

    def mock_analyze(self, brief: ProjectBrief) -> AgentOutput:
        return mock.analyze(brief)
