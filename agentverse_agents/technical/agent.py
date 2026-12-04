from __future__ import annotations

from ..common.base import BaseAgent
from ..common.models import AgentOutput, ProjectBrief
from . import mock, prompts


class TechnicalAgent(BaseAgent):
    name = "technical"
    system_prompt = prompts.SYSTEM_PROMPT
    required_metrics = {
        "complexity": "1-5",
        "team_size": "people",
        "mvp_duration": "months",
        "tech_readiness": "%",
    }

    def mock_analyze(self, brief: ProjectBrief) -> AgentOutput:
        return mock.analyze(brief)
